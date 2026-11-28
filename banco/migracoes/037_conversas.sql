-- =====================================================================
-- 037 - Conversas: chat interno da equipe (só na web)
--
--   TRÊS TIPOS DE CONVERSA
--   * equipe  "Toda a equipe": todo usuário ativo participa (não dá para sair;
--             dá para silenciar).
--   * direta  entre duas pessoas. Uma por par (a mesma conversa volta a abrir).
--   * grupo   qualquer pessoa cria e escolhe quem entra. Muda o nome e as
--             pessoas: quem criou ou um gestor. Qualquer um pode sair.
--
--   PRIVACIDADE
--   * Só quem participa lê a conversa. Gestor e admin NÃO leem conversas de
--     que não participam (não existe função para isso).
--   * Quem entra num grupo vê o que já foi escrito nele (como num grupo de
--     WhatsApp com histórico), mas nada chega como "não lido".
--
--   SESSÃO
--   * O site pergunta sozinho se há mensagens novas (a cada poucos segundos).
--     Isso NÃO conta como uso: as funções de leitura conferem a sessão sem
--     renovar o "último uso" (a regra de 1 hora parado continua valendo).
--     Escrever, criar grupo etc. contam como uso, como no resto do sistema.
--
--   Mensagens: até 4.000 caracteres; editar e apagar só a própria; apagada
--   some o texto (fica "mensagem apagada"). No máximo 30 por minuto.
-- =====================================================================

-- ------------------------------------------------------------- tabelas
CREATE TABLE crm.conversas (
    id          BIGSERIAL   PRIMARY KEY,
    tipo        TEXT        NOT NULL CHECK (tipo IN ('equipe', 'direta', 'grupo')),
    nome        TEXT        CHECK (nome IS NULL OR length(nome) BETWEEN 1 AND 60),
    par         TEXT        UNIQUE,                        -- direta: "menor id:maior id"
    criada_por  BIGINT      REFERENCES crm.usuarios (id),
    criada_em   TIMESTAMPTZ NOT NULL DEFAULT now(),
    ultima_id   BIGINT      NOT NULL DEFAULT 0,            -- id da última mensagem (0 = nenhuma)
    ultima_em   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK ((tipo = 'direta') = (par IS NOT NULL)),
    CHECK (tipo = 'direta' OR nome IS NOT NULL)
);
CREATE UNIQUE INDEX conversas_uma_equipe ON crm.conversas ((TRUE)) WHERE tipo = 'equipe';

CREATE TABLE crm.conversa_membros (
    conversa_id BIGINT      NOT NULL REFERENCES crm.conversas (id) ON DELETE CASCADE,
    usuario_id  BIGINT      NOT NULL REFERENCES crm.usuarios (id) ON DELETE CASCADE,
    entrou_em   TIMESTAMPTZ NOT NULL DEFAULT now(),
    lida_ate    BIGINT      NOT NULL DEFAULT 0,            -- id da última mensagem que a pessoa já viu
    silenciada  BOOLEAN     NOT NULL DEFAULT FALSE,        -- não conta no aviso do menu nem avisa no navegador
    PRIMARY KEY (conversa_id, usuario_id)
);
CREATE INDEX conversa_membros_usuario ON crm.conversa_membros (usuario_id);

CREATE TABLE crm.mensagens (
    id          BIGSERIAL   PRIMARY KEY,
    conversa_id BIGINT      NOT NULL REFERENCES crm.conversas (id) ON DELETE CASCADE,
    autor_id    BIGINT      NOT NULL REFERENCES crm.usuarios (id),
    texto       TEXT        NOT NULL CHECK (length(texto) <= 4000),
    sistema     BOOLEAN     NOT NULL DEFAULT FALSE,        -- "criou o grupo", "adicionou..." (escrito pelo Kairos)
    em          TIMESTAMPTZ NOT NULL DEFAULT now(),
    editada_em  TIMESTAMPTZ,
    apagada_em  TIMESTAMPTZ,
    CHECK (apagada_em IS NOT NULL OR length(texto) >= 1)
);
CREATE INDEX mensagens_conversa ON crm.mensagens (conversa_id, id);
CREATE INDEX mensagens_autor ON crm.mensagens (autor_id, em);

INSERT INTO crm.conversas (tipo, nome) VALUES ('equipe', 'Toda a equipe');
INSERT INTO crm.conversa_membros (conversa_id, usuario_id)
SELECT c.id, u.id FROM crm.conversas c CROSS JOIN crm.usuarios u WHERE c.tipo = 'equipe' AND u.ativo;

-- ------------------------------------------------------------- auxiliares
-- Quem está pedindo, SEM renovar o "último uso" da sessão (leituras automáticas do site).
CREATE FUNCTION crm._chat_eu() RETURNS crm.usuarios
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_s crm.sessoes := crm._sessao_atual(FALSE);
    v_u crm.usuarios;
BEGIN
    SELECT * INTO v_u FROM crm.usuarios WHERE id = v_s.usuario_id;
    IF NOT FOUND OR NOT v_u.ativo THEN
        RAISE EXCEPTION USING ERRCODE = 'CRM02', MESSAGE = 'Usuário desativado.';
    END IF;
    RETURN v_u;
END $$;

-- Toda pessoa ativa participa de "Toda a equipe" (quem chega depois entra sem nada "não lido").
CREATE FUNCTION crm._chat_entrar_equipe(v_u crm.usuarios) RETURNS VOID
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    INSERT INTO crm.conversa_membros (conversa_id, usuario_id, lida_ate)
    SELECT c.id, v_u.id, c.ultima_id FROM crm.conversas c WHERE c.tipo = 'equipe'
    ON CONFLICT DO NOTHING;
$$;

-- A conversa, se a pessoa participa dela.
CREATE FUNCTION crm._chat_conversa(v_u crm.usuarios, p_id BIGINT) RETURNS crm.conversas
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_c crm.conversas;
BEGIN
    SELECT c.* INTO v_c
      FROM crm.conversas c
      JOIN crm.conversa_membros m ON m.conversa_id = c.id AND m.usuario_id = v_u.id
     WHERE c.id = p_id;
    IF NOT FOUND THEN
        PERFORM crm._erro('Conversa não encontrada.');
    END IF;
    RETURN v_c;
END $$;

CREATE FUNCTION crm._chat_msg_json(x crm.mensagens) RETURNS JSONB
LANGUAGE sql IMMUTABLE SET search_path = crm, pg_temp AS $$
    SELECT jsonb_build_object(
        'id', x.id, 'conversa_id', x.conversa_id, 'autor_id', x.autor_id,
        'texto', CASE WHEN x.apagada_em IS NULL THEN x.texto END, 'em', x.em,
        'editada', x.editada_em IS NOT NULL, 'apagada', x.apagada_em IS NOT NULL, 'sistema', x.sistema)
$$;

CREATE FUNCTION crm._chat_conversa_json(v_u crm.usuarios, c crm.conversas, m crm.conversa_membros) RETURNS JSONB
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT jsonb_build_object(
        'id', c.id, 'tipo', c.tipo, 'nome', c.nome, 'criada_por', c.criada_por, 'ultima_em', c.ultima_em,
        'membros', coalesce((SELECT jsonb_agg(x.usuario_id ORDER BY x.usuario_id)
                               FROM crm.conversa_membros x JOIN crm.usuarios u ON u.id = x.usuario_id
                              WHERE x.conversa_id = c.id AND (c.tipo <> 'equipe' OR u.ativo)), '[]'::JSONB),
        'pode_editar', c.tipo = 'grupo' AND (c.criada_por = v_u.id OR v_u.perfil = 'gestor'),
        'silenciada', m.silenciada, 'lida_ate', m.lida_ate,
        'nao_lidas', (SELECT count(*) FROM crm.mensagens x
                       WHERE x.conversa_id = c.id AND x.id > m.lida_ate AND x.autor_id <> v_u.id AND x.apagada_em IS NULL),
        'ultima', (SELECT crm._chat_msg_json(x) || jsonb_build_object('texto', CASE WHEN x.apagada_em IS NULL THEN left(x.texto, 200) END)
                     FROM crm.mensagens x WHERE x.conversa_id = c.id ORDER BY x.id DESC LIMIT 1))
$$;

-- Até onde cada outra pessoa da conversa já leu (o "Visto").
CREATE FUNCTION crm._chat_lidas(v_u crm.usuarios, p_conversa BIGINT) RETURNS JSONB
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT coalesce(jsonb_agg(jsonb_build_object('usuario_id', m.usuario_id, 'lida_ate', m.lida_ate)), '[]'::JSONB)
      FROM crm.conversa_membros m JOIN crm.usuarios u ON u.id = m.usuario_id
     WHERE m.conversa_id = p_conversa AND m.usuario_id <> v_u.id AND u.ativo
$$;

-- Grava uma mensagem e marca a conversa (última mensagem; quem escreveu já leu).
CREATE FUNCTION crm._chat_postar(p_conversa BIGINT, p_autor BIGINT, p_texto TEXT, p_sistema BOOLEAN) RETURNS crm.mensagens
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_m crm.mensagens;
BEGIN
    INSERT INTO crm.mensagens (conversa_id, autor_id, texto, sistema)
    VALUES (p_conversa, p_autor, p_texto, p_sistema) RETURNING * INTO v_m;
    UPDATE crm.conversas SET ultima_id = greatest(ultima_id, v_m.id), ultima_em = v_m.em WHERE id = p_conversa;
    UPDATE crm.conversa_membros SET lida_ate = greatest(lida_ate, v_m.id)
     WHERE conversa_id = p_conversa AND usuario_id = p_autor;
    RETURN v_m;
END $$;

-- "Beatriz, Diego e Lívia"
CREATE FUNCTION crm._chat_nomes(p_ids BIGINT[]) RETURNS TEXT
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT CASE WHEN count(*) <= 1 THEN min(nome)
                ELSE string_agg(nome, ', ' ORDER BY n) FILTER (WHERE n < total) || ' e ' || min(nome) FILTER (WHERE n = total)
           END
      FROM (SELECT nome, row_number() OVER (ORDER BY nome) AS n, count(*) OVER () AS total
              FROM crm.usuarios WHERE id = ANY (p_ids)) x
$$;

-- ------------------------------------------------------------- leitura (não contam como uso)
-- O que o site pergunta sozinho: quantas não lidas (aviso no menu), a última (aviso do navegador) e, se uma
-- conversa está aberta, as mensagens novas dela, as que mudaram (editadas/apagadas) e até onde os outros leram.
CREATE FUNCTION crm.chat_novidades(p_conversa BIGINT, p_depois BIGINT, p_desde TIMESTAMPTZ) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._chat_eu();
    v_c crm.conversas;
    v_r JSONB;
    v_aberta JSONB;
BEGIN
    PERFORM crm._chat_entrar_equipe(v_u);   -- quem foi cadastrado depois entra na equipe já no primeiro acesso
    SELECT jsonb_build_object(
               'nao_lidas', coalesce(sum(n) FILTER (WHERE NOT silenciada), 0),
               'conversas', count(*) FILTER (WHERE n > 0 AND NOT silenciada),
               'ultima', coalesce(max(ultima_id), 0))
      INTO v_r
      FROM (SELECT m.silenciada, c.ultima_id,
                   (SELECT count(*) FROM crm.mensagens x
                     WHERE x.conversa_id = c.id AND x.id > m.lida_ate AND x.autor_id <> v_u.id AND x.apagada_em IS NULL) AS n
              FROM crm.conversa_membros m JOIN crm.conversas c ON c.id = m.conversa_id
             WHERE m.usuario_id = v_u.id) t;

    v_r := v_r || jsonb_build_object('agora', now(), 'aviso', (
        SELECT jsonb_build_object('id', x.id, 'conversa_id', x.conversa_id, 'autor', a.nome,
                                  'texto', left(x.texto, 140), 'sistema', x.sistema,
                                  'grupo', CASE WHEN c.tipo <> 'direta' THEN c.nome END)
          FROM crm.conversa_membros m
          JOIN crm.mensagens x ON x.conversa_id = m.conversa_id AND x.id > m.lida_ate
                              AND x.autor_id <> v_u.id AND x.apagada_em IS NULL
          JOIN crm.conversas c ON c.id = m.conversa_id
          JOIN crm.usuarios a ON a.id = x.autor_id
         WHERE m.usuario_id = v_u.id AND NOT m.silenciada
         ORDER BY x.id DESC LIMIT 1));

    IF p_conversa IS NOT NULL THEN
        SELECT c.* INTO v_c FROM crm.conversas c
          JOIN crm.conversa_membros m ON m.conversa_id = c.id AND m.usuario_id = v_u.id
         WHERE c.id = p_conversa;
        IF NOT FOUND THEN
            v_aberta := jsonb_build_object('saiu', TRUE);   -- foi tirada do grupo enquanto olhava
        ELSE
            v_aberta := jsonb_build_object(
                'conversa_id', v_c.id,
                'mensagens', coalesce((SELECT jsonb_agg(crm._chat_msg_json(x) ORDER BY x.id)
                                         FROM (SELECT * FROM crm.mensagens
                                                WHERE conversa_id = v_c.id AND id > coalesce(p_depois, 0)
                                                ORDER BY id LIMIT 200) x), '[]'::JSONB),
                'alteradas', coalesce((SELECT jsonb_agg(crm._chat_msg_json(x) ORDER BY x.id)
                                         FROM crm.mensagens x
                                        WHERE x.conversa_id = v_c.id AND x.id <= coalesce(p_depois, 0)
                                          AND greatest(x.editada_em, x.apagada_em) > coalesce(p_desde, now()) - interval '5 seconds'),
                                      '[]'::JSONB),
                'lidas', crm._chat_lidas(v_u, v_c.id));
        END IF;
        v_r := v_r || jsonb_build_object('aberta', v_aberta);
    END IF;
    RETURN v_r;
END $$;

-- Lista de conversas da pessoa (a mais recente primeiro). Conversa direta vazia só aparece para quem a abriu.
CREATE FUNCTION crm.chat_conversas() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_u crm.usuarios := crm._chat_eu();
BEGIN
    PERFORM crm._chat_entrar_equipe(v_u);
    RETURN coalesce((
        SELECT jsonb_agg(crm._chat_conversa_json(v_u, c, m) ORDER BY c.ultima_em DESC, c.id DESC)
          FROM crm.conversa_membros m JOIN crm.conversas c ON c.id = m.conversa_id
         WHERE m.usuario_id = v_u.id AND (c.tipo <> 'direta' OR c.ultima_id > 0 OR c.criada_por = v_u.id)), '[]'::JSONB);
END $$;

-- Quem aparece no chat: as pessoas ativas (e as desativadas, para os nomes das conversas antigas).
CREATE FUNCTION crm.chat_pessoas() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_u crm.usuarios := crm._chat_eu();
BEGIN
    RETURN coalesce((
        SELECT jsonb_agg(jsonb_build_object(
                   'id', u.id, 'nome', u.nome, 'ativo', u.ativo, 'eu', u.id = v_u.id,
                   'nome_perfil', crm._nome_perfil(u), 'cor_perfil', crm._cor_perfil(u),
                   'foto', CASE WHEN u.ativo THEN encode(u.foto, 'base64') END)
                 ORDER BY u.nome)
          FROM crm.usuarios u), '[]'::JSONB);
END $$;

-- As mensagens de uma conversa: as 50 mais recentes (ou as 50 antes de p_antes, ao rolar para cima).
CREATE FUNCTION crm.chat_mensagens(p_conversa BIGINT, p_antes BIGINT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._chat_eu();
    v_c crm.conversas;
    v_m crm.conversa_membros;
    v_msgs JSONB;
    v_primeira BIGINT;
BEGIN
    PERFORM crm._chat_entrar_equipe(v_u);
    v_c := crm._chat_conversa(v_u, p_conversa);
    SELECT * INTO v_m FROM crm.conversa_membros WHERE conversa_id = v_c.id AND usuario_id = v_u.id;
    SELECT coalesce(jsonb_agg(crm._chat_msg_json(x) ORDER BY x.id), '[]'::JSONB), min(x.id)
      INTO v_msgs, v_primeira
      FROM (SELECT * FROM crm.mensagens
             WHERE conversa_id = v_c.id AND (p_antes IS NULL OR id < p_antes)
             ORDER BY id DESC LIMIT 50) x;
    RETURN jsonb_build_object(
        'conversa', crm._chat_conversa_json(v_u, v_c, v_m),
        'mensagens', v_msgs,
        'tem_mais', EXISTS (SELECT 1 FROM crm.mensagens WHERE conversa_id = v_c.id AND id < v_primeira),
        'lidas', crm._chat_lidas(v_u, v_c.id),
        'agora', now());
END $$;

-- A pessoa viu a conversa até a mensagem p_ate (o site marca sozinho quando a conversa está na tela).
CREATE FUNCTION crm.chat_lida(p_conversa BIGINT, p_ate BIGINT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._chat_eu();
    v_c crm.conversas := crm._chat_conversa(v_u, p_conversa);
BEGIN
    UPDATE crm.conversa_membros SET lida_ate = greatest(lida_ate, least(coalesce(p_ate, 0), v_c.ultima_id))
     WHERE conversa_id = v_c.id AND usuario_id = v_u.id;
END $$;

-- ------------------------------------------------------------- escrita (contam como uso)
CREATE FUNCTION crm.chat_enviar(p_conversa BIGINT, p_texto TEXT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_c crm.conversas;
    v_txt TEXT := btrim(coalesce(p_texto, ''), E' \t\r\n');
BEGIN
    PERFORM crm._chat_entrar_equipe(v_u);
    v_c := crm._chat_conversa(v_u, p_conversa);
    IF v_txt = '' THEN
        PERFORM crm._erro('Escreva a mensagem.');
    END IF;
    IF length(v_txt) > 4000 THEN
        PERFORM crm._erro('Mensagem longa demais (máximo 4.000 caracteres).');
    END IF;
    IF v_c.tipo = 'direta' AND EXISTS (
        SELECT 1 FROM crm.conversa_membros m JOIN crm.usuarios u ON u.id = m.usuario_id
         WHERE m.conversa_id = v_c.id AND m.usuario_id <> v_u.id AND NOT u.ativo) THEN
        PERFORM crm._erro('Esta pessoa não usa mais o Kairos.');
    END IF;
    IF (SELECT count(*) FROM crm.mensagens
         WHERE autor_id = v_u.id AND NOT sistema AND em > now() - interval '1 minute') >= 30 THEN
        PERFORM crm._erro('Muitas mensagens seguidas. Espere um minuto.');
    END IF;
    RETURN crm._chat_msg_json(crm._chat_postar(v_c.id, v_u.id, v_txt, FALSE));
END $$;

CREATE FUNCTION crm.chat_mensagem_editar(p_id BIGINT, p_texto TEXT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_m crm.mensagens;
    v_txt TEXT := btrim(coalesce(p_texto, ''), E' \t\r\n');
BEGIN
    SELECT * INTO v_m FROM crm.mensagens WHERE id = p_id FOR UPDATE;
    IF NOT FOUND OR v_m.autor_id <> v_u.id OR v_m.sistema OR v_m.apagada_em IS NOT NULL THEN
        PERFORM crm._erro('Você só pode editar as suas mensagens.');
    END IF;
    PERFORM crm._chat_conversa(v_u, v_m.conversa_id);
    IF v_txt = '' THEN
        PERFORM crm._erro('Escreva a mensagem.');
    END IF;
    IF length(v_txt) > 4000 THEN
        PERFORM crm._erro('Mensagem longa demais (máximo 4.000 caracteres).');
    END IF;
    IF v_txt = v_m.texto THEN
        RETURN crm._chat_msg_json(v_m);
    END IF;
    UPDATE crm.mensagens SET texto = v_txt, editada_em = now() WHERE id = p_id RETURNING * INTO v_m;
    RETURN crm._chat_msg_json(v_m);
END $$;

CREATE FUNCTION crm.chat_mensagem_apagar(p_id BIGINT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_m crm.mensagens;
BEGIN
    SELECT * INTO v_m FROM crm.mensagens WHERE id = p_id FOR UPDATE;
    IF NOT FOUND OR v_m.autor_id <> v_u.id OR v_m.sistema THEN
        PERFORM crm._erro('Você só pode apagar as suas mensagens.');
    END IF;
    PERFORM crm._chat_conversa(v_u, v_m.conversa_id);
    IF v_m.apagada_em IS NULL THEN
        UPDATE crm.mensagens SET texto = '', apagada_em = now() WHERE id = p_id RETURNING * INTO v_m;
    END IF;
    RETURN crm._chat_msg_json(v_m);
END $$;

-- Abre (ou cria) a conversa direta com outra pessoa ativa.
CREATE FUNCTION crm.chat_direta(p_usuario BIGINT) RETURNS BIGINT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_par TEXT;
    v_id BIGINT;
BEGIN
    IF p_usuario IS NULL OR p_usuario = v_u.id THEN
        PERFORM crm._erro('Escolha outra pessoa.');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM crm.usuarios WHERE id = p_usuario AND ativo) THEN
        PERFORM crm._erro('Pessoa não encontrada.');
    END IF;
    v_par := least(v_u.id, p_usuario) || ':' || greatest(v_u.id, p_usuario);
    INSERT INTO crm.conversas (tipo, par, criada_por) VALUES ('direta', v_par, v_u.id)
    ON CONFLICT (par) DO NOTHING RETURNING id INTO v_id;
    IF v_id IS NULL THEN
        SELECT id INTO v_id FROM crm.conversas WHERE par = v_par;
    END IF;
    INSERT INTO crm.conversa_membros (conversa_id, usuario_id)
    VALUES (v_id, v_u.id), (v_id, p_usuario) ON CONFLICT DO NOTHING;
    RETURN v_id;
END $$;

-- Cria (p_id NULL) ou altera um grupo. p_membros: as pessoas do grupo além de quem pede (NULL = não mexer).
CREATE FUNCTION crm.chat_grupo_salvar(p_id BIGINT, p_nome TEXT, p_membros BIGINT[]) RETURNS BIGINT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_c crm.conversas;
    v_nome TEXT := btrim(coalesce(p_nome, ''));
    v_quer BIGINT[];
    v_entram BIGINT[];
    v_saem BIGINT[];
BEGIN
    IF length(v_nome) NOT BETWEEN 1 AND 60 THEN
        PERFORM crm._erro('Dê um nome ao grupo (até 60 caracteres).');
    END IF;
    IF p_membros IS NOT NULL THEN
        SELECT coalesce(array_agg(DISTINCT u.id), '{}') INTO v_quer
          FROM crm.usuarios u WHERE u.id = ANY (p_membros) AND u.ativo AND u.id <> v_u.id;
        IF cardinality(v_quer) > 200 THEN
            PERFORM crm._erro('Pessoas demais para um grupo.');
        END IF;
    END IF;

    IF p_id IS NULL THEN
        IF coalesce(cardinality(v_quer), 0) < 1 THEN
            PERFORM crm._erro('Escolha pelo menos uma pessoa para o grupo.');
        END IF;
        INSERT INTO crm.conversas (tipo, nome, criada_por) VALUES ('grupo', v_nome, v_u.id) RETURNING * INTO v_c;
        INSERT INTO crm.conversa_membros (conversa_id, usuario_id)
        SELECT v_c.id, x FROM unnest(array_append(v_quer, v_u.id)) x;
        PERFORM crm._chat_postar(v_c.id, v_u.id, 'criou o grupo', TRUE);
        RETURN v_c.id;
    END IF;

    v_c := crm._chat_conversa(v_u, p_id);
    IF v_c.tipo <> 'grupo' THEN
        PERFORM crm._erro('Esta conversa não é um grupo.');
    END IF;
    IF NOT (v_c.criada_por = v_u.id OR v_u.perfil = 'gestor') THEN
        PERFORM crm._erro('Só quem criou o grupo (ou um gestor) pode alterá-lo.');
    END IF;
    IF v_nome <> v_c.nome THEN
        UPDATE crm.conversas SET nome = v_nome WHERE id = v_c.id;
        PERFORM crm._chat_postar(v_c.id, v_u.id, 'mudou o nome do grupo para "' || v_nome || '"', TRUE);
    END IF;
    IF p_membros IS NOT NULL THEN
        SELECT coalesce(array_agg(x), '{}') INTO v_entram FROM unnest(v_quer) x
         WHERE NOT EXISTS (SELECT 1 FROM crm.conversa_membros WHERE conversa_id = v_c.id AND usuario_id = x);
        SELECT coalesce(array_agg(usuario_id), '{}') INTO v_saem FROM crm.conversa_membros
         WHERE conversa_id = v_c.id AND usuario_id <> v_u.id AND NOT (usuario_id = ANY (v_quer));
        IF cardinality(v_entram) > 0 THEN
            INSERT INTO crm.conversa_membros (conversa_id, usuario_id, lida_ate)
            SELECT v_c.id, x, (SELECT ultima_id FROM crm.conversas WHERE id = v_c.id) FROM unnest(v_entram) x;
            PERFORM crm._chat_postar(v_c.id, v_u.id, 'adicionou ' || crm._chat_nomes(v_entram), TRUE);
        END IF;
        IF cardinality(v_saem) > 0 THEN
            DELETE FROM crm.conversa_membros WHERE conversa_id = v_c.id AND usuario_id = ANY (v_saem);
            PERFORM crm._chat_postar(v_c.id, v_u.id, 'removeu ' || crm._chat_nomes(v_saem), TRUE);
        END IF;
    END IF;
    RETURN v_c.id;
END $$;

CREATE FUNCTION crm.chat_sair(p_conversa BIGINT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_c crm.conversas := crm._chat_conversa(v_u, p_conversa);
BEGIN
    IF v_c.tipo <> 'grupo' THEN
        PERFORM crm._erro('Só dá para sair de grupos.');
    END IF;
    DELETE FROM crm.conversa_membros WHERE conversa_id = v_c.id AND usuario_id = v_u.id;
    PERFORM crm._chat_postar(v_c.id, v_u.id, 'saiu do grupo', TRUE);
END $$;

CREATE FUNCTION crm.chat_silenciar(p_conversa BIGINT, p_silenciar BOOLEAN) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_c crm.conversas := crm._chat_conversa(v_u, p_conversa);
BEGIN
    UPDATE crm.conversa_membros SET silenciada = coalesce(p_silenciar, FALSE)
     WHERE conversa_id = v_c.id AND usuario_id = v_u.id;
END $$;

-- ------------------------------------------------------------- permissões
REVOKE ALL ON TABLE crm.conversas, crm.conversa_membros, crm.mensagens FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON SEQUENCE crm.conversas_id_seq, crm.mensagens_id_seq FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm._chat_eu(), crm._chat_entrar_equipe(crm.usuarios), crm._chat_conversa(crm.usuarios, BIGINT),
    crm._chat_msg_json(crm.mensagens), crm._chat_conversa_json(crm.usuarios, crm.conversas, crm.conversa_membros),
    crm._chat_lidas(crm.usuarios, BIGINT), crm._chat_postar(BIGINT, BIGINT, TEXT, BOOLEAN), crm._chat_nomes(BIGINT[])
    FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm.chat_novidades(BIGINT, BIGINT, TIMESTAMPTZ), crm.chat_conversas(), crm.chat_pessoas(),
    crm.chat_mensagens(BIGINT, BIGINT), crm.chat_lida(BIGINT, BIGINT), crm.chat_enviar(BIGINT, TEXT),
    crm.chat_mensagem_editar(BIGINT, TEXT), crm.chat_mensagem_apagar(BIGINT), crm.chat_direta(BIGINT),
    crm.chat_grupo_salvar(BIGINT, TEXT, BIGINT[]), crm.chat_sair(BIGINT), crm.chat_silenciar(BIGINT, BOOLEAN)
    FROM PUBLIC, crm_servico;
GRANT EXECUTE ON FUNCTION crm.chat_novidades(BIGINT, BIGINT, TIMESTAMPTZ), crm.chat_conversas(), crm.chat_pessoas(),
    crm.chat_mensagens(BIGINT, BIGINT), crm.chat_lida(BIGINT, BIGINT), crm.chat_enviar(BIGINT, TEXT),
    crm.chat_mensagem_editar(BIGINT, TEXT), crm.chat_mensagem_apagar(BIGINT), crm.chat_direta(BIGINT),
    crm.chat_grupo_salvar(BIGINT, TEXT, BIGINT[]), crm.chat_sair(BIGINT), crm.chat_silenciar(BIGINT, BOOLEAN)
TO crm_app;
