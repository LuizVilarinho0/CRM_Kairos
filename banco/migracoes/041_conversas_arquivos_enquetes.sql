-- =====================================================================
-- 041 - Conversas: fotos, vídeos, câmera, áudio, mensagem de voz,
--       documentos e enquetes (como no WhatsApp)
--
--   ARQUIVOS (guardados no próprio banco, com limites):
--     imagem      até 5 MB (o site reduz a foto antes de enviar: ~300 KB)
--     video       até 16 MB
--     audio/voz   até 10 MB (voz: gravada no próprio Kairos)
--     documento   até 10 MB (PDF, Word, Excel, desenhos...)
--   Espaço total das conversas: parâmetro chat_arquivos_mb (500 MB). Apagar
--   a mensagem apaga o arquivo e libera o espaço. O conteúdo fica numa
--   tabela separada, sem compressão (jpg/mp4 já são comprimidos), e é lido
--   em pedaços: o vídeo toca sem o servidor ler o arquivo inteiro a cada
--   pedaço que o celular pede.
--   Só quem participa da conversa abre o arquivo. Os tipos de arquivo são
--   conferidos pela API (crm_web) antes de gravar.
--
--   ENQUETES: pergunta, de 2 a 12 opções, escolha única ou várias. Todos da
--   conversa veem quem votou em quê; dá para mudar ou tirar o voto.
-- =====================================================================

INSERT INTO crm.parametros VALUES ('chat_arquivos_mb', '500') ON CONFLICT DO NOTHING;

ALTER TABLE crm.mensagens
    ADD COLUMN tipo      TEXT NOT NULL DEFAULT 'texto' CHECK (tipo IN ('texto', 'arquivo', 'enquete')),
    ADD COLUMN mexida_em TIMESTAMPTZ;   -- votos da enquete: a tela dos outros atualiza (como uma edição)

-- texto obrigatório só para mensagem de texto (foto e voz podem ir sem legenda)
DO $$
DECLARE r RECORD;
BEGIN
    FOR r IN SELECT conname FROM pg_constraint
              WHERE conrelid = 'crm.mensagens'::regclass AND contype = 'c'
                AND pg_get_constraintdef(oid) LIKE '%length(texto) >= 1%' LOOP
        EXECUTE format('ALTER TABLE crm.mensagens DROP CONSTRAINT %I', r.conname);
    END LOOP;
END $$;
ALTER TABLE crm.mensagens ADD CONSTRAINT mensagens_texto_obrigatorio
    CHECK (apagada_em IS NOT NULL OR tipo <> 'texto' OR length(texto) >= 1);

CREATE TABLE crm.chat_arquivos (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    mensagem_id BIGINT      NOT NULL UNIQUE REFERENCES crm.mensagens (id) ON DELETE CASCADE,
    categoria   TEXT        NOT NULL CHECK (categoria IN ('imagem', 'video', 'audio', 'voz', 'documento')),
    nome        TEXT        NOT NULL CHECK (length(nome) BETWEEN 1 AND 180),
    tipo        TEXT        NOT NULL CHECK (length(tipo) BETWEEN 3 AND 100),   -- MIME, da lista aceita pela API
    tamanho     INTEGER     NOT NULL CHECK (tamanho BETWEEN 1 AND 16777216),
    largura     INTEGER     CHECK (largura BETWEEN 1 AND 20000),
    altura      INTEGER     CHECK (altura BETWEEN 1 AND 20000),
    duracao_ms  INTEGER     CHECK (duracao_ms BETWEEN 0 AND 36000000),
    criado_em   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE crm.chat_arquivo_conteudo (
    arquivo_id BIGINT PRIMARY KEY REFERENCES crm.chat_arquivos (id) ON DELETE CASCADE,
    dados      BYTEA  NOT NULL
);
-- sem compressão: dá para ler um pedaço do meio sem ler o arquivo todo
ALTER TABLE crm.chat_arquivo_conteudo ALTER COLUMN dados SET STORAGE EXTERNAL;

CREATE TABLE crm.chat_enquetes (
    mensagem_id BIGINT  PRIMARY KEY REFERENCES crm.mensagens (id) ON DELETE CASCADE,
    pergunta    TEXT    NOT NULL CHECK (length(pergunta) BETWEEN 1 AND 200),
    opcoes      TEXT[]  NOT NULL CHECK (cardinality(opcoes) BETWEEN 2 AND 12),
    multipla    BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE TABLE crm.chat_votos (
    mensagem_id BIGINT      NOT NULL REFERENCES crm.chat_enquetes (mensagem_id) ON DELETE CASCADE,
    usuario_id  BIGINT      NOT NULL REFERENCES crm.usuarios (id) ON DELETE CASCADE,
    opcao       SMALLINT    NOT NULL CHECK (opcao BETWEEN 0 AND 11),
    em          TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (mensagem_id, usuario_id, opcao)
);

-- ------------------------------------------------------------- mensagem em JSON (agora com arquivo e enquete)
CREATE OR REPLACE FUNCTION crm._chat_msg_json(x crm.mensagens) RETURNS JSONB
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT jsonb_build_object(
        'id', x.id, 'conversa_id', x.conversa_id, 'autor_id', x.autor_id,
        'texto', CASE WHEN x.apagada_em IS NULL THEN x.texto END, 'em', x.em,
        'editada', x.editada_em IS NOT NULL, 'apagada', x.apagada_em IS NOT NULL, 'sistema', x.sistema,
        'tipo', x.tipo)
    || CASE WHEN x.tipo = 'arquivo' AND x.apagada_em IS NULL THEN coalesce((
           SELECT jsonb_build_object('arquivo', jsonb_build_object(
                      'id', a.id, 'categoria', a.categoria, 'nome', a.nome, 'tipo', a.tipo, 'tamanho', a.tamanho,
                      'largura', a.largura, 'altura', a.altura, 'duracao_ms', a.duracao_ms))
             FROM crm.chat_arquivos a WHERE a.mensagem_id = x.id), '{}'::JSONB) ELSE '{}'::JSONB END
    || CASE WHEN x.tipo = 'enquete' AND x.apagada_em IS NULL THEN coalesce((
           SELECT jsonb_build_object('enquete', jsonb_build_object(
                      'pergunta', e.pergunta, 'opcoes', to_jsonb(e.opcoes), 'multipla', e.multipla,
                      'votos', coalesce((SELECT jsonb_agg(jsonb_build_object('usuario_id', v.usuario_id, 'opcao', v.opcao)
                                                          ORDER BY v.em, v.usuario_id, v.opcao)
                                           FROM crm.chat_votos v WHERE v.mensagem_id = x.id), '[]'::JSONB)))
             FROM crm.chat_enquetes e WHERE e.mensagem_id = x.id), '{}'::JSONB) ELSE '{}'::JSONB END
$$;

-- Uma linha que descreve a mensagem (aviso no celular e aviso na tela): "Foto", "Mensagem de voz (0:12)"...
CREATE FUNCTION crm._chat_resumo(x crm.mensagens) RETURNS TEXT
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT CASE
        WHEN x.tipo = 'enquete' THEN 'Enquete: ' || coalesce((SELECT pergunta FROM crm.chat_enquetes WHERE mensagem_id = x.id), '')
        WHEN x.tipo = 'arquivo' THEN coalesce((
            SELECT CASE a.categoria
                       WHEN 'imagem' THEN 'Foto'
                       WHEN 'video' THEN 'Vídeo'
                       WHEN 'voz' THEN 'Mensagem de voz' || coalesce(' (' || (a.duracao_ms / 60000) || ':'
                                        || lpad(((a.duracao_ms / 1000) % 60)::TEXT, 2, '0') || ')', '')
                       WHEN 'audio' THEN 'Áudio: ' || a.nome
                       ELSE 'Documento: ' || a.nome END
              FROM crm.chat_arquivos a WHERE a.mensagem_id = x.id), 'Arquivo')
             || CASE WHEN nullif(x.texto, '') IS NOT NULL THEN ': ' || x.texto ELSE '' END
        ELSE x.texto END
$$;

-- Grava uma mensagem de qualquer tipo (a de 4 argumentos, da 037, continua para texto e avisos do sistema).
CREATE FUNCTION crm._chat_postar(p_conversa BIGINT, p_autor BIGINT, p_texto TEXT, p_sistema BOOLEAN, p_tipo TEXT)
RETURNS crm.mensagens
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_m crm.mensagens;
BEGIN
    INSERT INTO crm.mensagens (conversa_id, autor_id, texto, sistema, tipo)
    VALUES (p_conversa, p_autor, p_texto, p_sistema, p_tipo) RETURNING * INTO v_m;
    UPDATE crm.conversas SET ultima_id = greatest(ultima_id, v_m.id), ultima_em = v_m.em WHERE id = p_conversa;
    UPDATE crm.conversa_membros SET lida_ate = greatest(lida_ate, v_m.id)
     WHERE conversa_id = p_conversa AND usuario_id = p_autor;
    RETURN v_m;
END $$;

-- Pode escrever nesta conversa agora? (participa, conversa direta com pessoa ativa, até 30 por minuto)
CREATE FUNCTION crm._chat_pode_escrever(v_u crm.usuarios, p_conversa BIGINT) RETURNS crm.conversas
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_c crm.conversas;
BEGIN
    PERFORM crm._chat_entrar_equipe(v_u);
    v_c := crm._chat_conversa(v_u, p_conversa);
    IF v_c.tipo = 'direta' AND EXISTS (
        SELECT 1 FROM crm.conversa_membros m JOIN crm.usuarios u ON u.id = m.usuario_id
         WHERE m.conversa_id = v_c.id AND m.usuario_id <> v_u.id AND NOT u.ativo) THEN
        PERFORM crm._erro('Esta pessoa não usa mais o Kairos.');
    END IF;
    IF (SELECT count(*) FROM crm.mensagens
         WHERE autor_id = v_u.id AND NOT sistema AND em > now() - interval '1 minute') >= 30 THEN
        PERFORM crm._erro('Muitas mensagens seguidas. Espere um minuto.');
    END IF;
    RETURN v_c;
END $$;

-- ------------------------------------------------------------- arquivos
CREATE FUNCTION crm.chat_arquivo_enviar(p_conversa BIGINT, p_categoria TEXT, p_nome TEXT, p_tipo TEXT, p_dados BYTEA,
                                        p_legenda TEXT, p_largura INTEGER, p_altura INTEGER, p_duracao INTEGER)
RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_c crm.conversas;
    v_tam INTEGER := octet_length(p_dados);
    v_max INTEGER := CASE p_categoria WHEN 'imagem' THEN 5 WHEN 'video' THEN 16 ELSE 10 END * 1048576;
    v_legenda TEXT := btrim(coalesce(p_legenda, ''), E' \t\r\n');
    v_m crm.mensagens;
    v_a BIGINT;
BEGIN
    v_c := crm._chat_pode_escrever(v_u, p_conversa);
    IF p_categoria NOT IN ('imagem', 'video', 'audio', 'voz', 'documento') THEN
        PERFORM crm._erro('Tipo de arquivo não aceito.');
    END IF;
    IF coalesce(v_tam, 0) = 0 THEN
        PERFORM crm._erro('Arquivo vazio.');
    END IF;
    IF v_tam > v_max THEN
        PERFORM crm._erro(format('Arquivo grande demais (máximo %s MB).', v_max / 1048576));
    END IF;
    IF length(v_legenda) > 4000 THEN
        PERFORM crm._erro('Legenda longa demais (máximo 4.000 caracteres).');
    END IF;
    IF (SELECT coalesce(sum(tamanho), 0) FROM crm.chat_arquivos) + v_tam
       > crm._param('chat_arquivos_mb')::BIGINT * 1048576 THEN
        PERFORM crm._erro(format('O espaço para arquivos das conversas acabou (%s MB). Fale com o administrador.',
                                 crm._param('chat_arquivos_mb')));
    END IF;
    v_m := crm._chat_postar(v_c.id, v_u.id, v_legenda, FALSE, 'arquivo');
    INSERT INTO crm.chat_arquivos (mensagem_id, categoria, nome, tipo, tamanho, largura, altura, duracao_ms)
    VALUES (v_m.id, p_categoria, left(btrim(p_nome), 180), p_tipo, v_tam, p_largura, p_altura, p_duracao)
    RETURNING id INTO v_a;
    INSERT INTO crm.chat_arquivo_conteudo (arquivo_id, dados) VALUES (v_a, p_dados);
    RETURN crm._chat_msg_json(v_m);
END $$;

-- Dados do arquivo para abrir (só quem participa da conversa). Não conta como uso (abrir foto, tocar vídeo).
CREATE FUNCTION crm.chat_arquivo(p_arquivo BIGINT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._chat_eu();
    v_r JSONB;
BEGIN
    SELECT jsonb_build_object('id', a.id, 'categoria', a.categoria, 'nome', a.nome, 'tipo', a.tipo, 'tamanho', a.tamanho)
      INTO v_r
      FROM crm.chat_arquivos a
      JOIN crm.mensagens x ON x.id = a.mensagem_id AND x.apagada_em IS NULL
      JOIN crm.conversa_membros m ON m.conversa_id = x.conversa_id AND m.usuario_id = v_u.id
     WHERE a.id = p_arquivo;
    IF v_r IS NULL THEN
        PERFORM crm._erro('Arquivo não encontrado.');
    END IF;
    RETURN v_r;
END $$;

-- Um pedaço do arquivo (o vídeo é pedido aos pedaços). p_inicio começa em 0.
CREATE FUNCTION crm.chat_arquivo_pedaco(p_arquivo BIGINT, p_inicio INTEGER, p_tamanho INTEGER) RETURNS BYTEA
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._chat_eu();
    v_b BYTEA;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM crm.chat_arquivos a
                     JOIN crm.mensagens x ON x.id = a.mensagem_id AND x.apagada_em IS NULL
                     JOIN crm.conversa_membros m ON m.conversa_id = x.conversa_id AND m.usuario_id = v_u.id
                    WHERE a.id = p_arquivo) THEN
        PERFORM crm._erro('Arquivo não encontrado.');
    END IF;
    SELECT substring(dados FROM greatest(p_inicio, 0) + 1 FOR least(greatest(p_tamanho, 0), 16777216)) INTO v_b
      FROM crm.chat_arquivo_conteudo WHERE arquivo_id = p_arquivo;
    RETURN v_b;
END $$;

-- ------------------------------------------------------------- enquetes
CREATE FUNCTION crm.chat_enquete_criar(p_conversa BIGINT, p_pergunta TEXT, p_opcoes TEXT[], p_multipla BOOLEAN) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_c crm.conversas;
    v_p TEXT := btrim(coalesce(p_pergunta, ''));
    v_o TEXT[];
    v_m crm.mensagens;
BEGIN
    v_c := crm._chat_pode_escrever(v_u, p_conversa);
    SELECT coalesce(array_agg(o ORDER BY n), '{}') INTO v_o
      FROM (SELECT btrim(o) AS o, min(n) AS n FROM unnest(p_opcoes) WITH ORDINALITY u(o, n)
             WHERE btrim(coalesce(o, '')) <> '' GROUP BY btrim(o)) x;
    IF length(v_p) NOT BETWEEN 1 AND 200 THEN
        PERFORM crm._erro('Escreva a pergunta da enquete (até 200 caracteres).');
    END IF;
    IF cardinality(v_o) NOT BETWEEN 2 AND 12 THEN
        PERFORM crm._erro('A enquete precisa de 2 a 12 opções diferentes.');
    END IF;
    IF EXISTS (SELECT 1 FROM unnest(v_o) o WHERE length(o) > 100) THEN
        PERFORM crm._erro('Cada opção pode ter até 100 caracteres.');
    END IF;
    v_m := crm._chat_postar(v_c.id, v_u.id, '', FALSE, 'enquete');
    INSERT INTO crm.chat_enquetes (mensagem_id, pergunta, opcoes, multipla) VALUES (v_m.id, v_p, v_o, coalesce(p_multipla, FALSE));
    RETURN crm._chat_msg_json(v_m);
END $$;

-- Vota (troca o voto; lista vazia = tira o voto). Escolha única: no máximo uma opção.
CREATE FUNCTION crm.chat_votar(p_mensagem BIGINT, p_opcoes INTEGER[]) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_m crm.mensagens;
    v_e crm.chat_enquetes;
    v_o INTEGER[];
BEGIN
    SELECT * INTO v_m FROM crm.mensagens WHERE id = p_mensagem FOR UPDATE;
    IF NOT FOUND OR v_m.tipo <> 'enquete' OR v_m.apagada_em IS NOT NULL THEN
        PERFORM crm._erro('Enquete não encontrada.');
    END IF;
    PERFORM crm._chat_conversa(v_u, v_m.conversa_id);
    SELECT * INTO v_e FROM crm.chat_enquetes WHERE mensagem_id = v_m.id;
    SELECT coalesce(array_agg(DISTINCT o), '{}') INTO v_o FROM unnest(coalesce(p_opcoes, '{}')) o;
    IF EXISTS (SELECT 1 FROM unnest(v_o) o WHERE o < 0 OR o >= cardinality(v_e.opcoes)) THEN
        PERFORM crm._erro('Opção inválida.');
    END IF;
    IF NOT v_e.multipla AND cardinality(v_o) > 1 THEN
        PERFORM crm._erro('Nesta enquete só dá para escolher uma opção.');
    END IF;
    DELETE FROM crm.chat_votos WHERE mensagem_id = v_m.id AND usuario_id = v_u.id;
    INSERT INTO crm.chat_votos (mensagem_id, usuario_id, opcao) SELECT v_m.id, v_u.id, o FROM unnest(v_o) o;
    UPDATE crm.mensagens SET mexida_em = clock_timestamp() WHERE id = v_m.id RETURNING * INTO v_m;
    RETURN crm._chat_msg_json(v_m);
END $$;

-- ------------------------------------------------------------- editar e apagar (agora sabem de arquivo e enquete)
CREATE OR REPLACE FUNCTION crm.chat_mensagem_editar(p_id BIGINT, p_texto TEXT) RETURNS JSONB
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
    IF v_m.tipo = 'enquete' THEN
        PERFORM crm._erro('Enquete não se edita: apague e crie outra.');
    END IF;
    PERFORM crm._chat_conversa(v_u, v_m.conversa_id);
    IF v_txt = '' AND v_m.tipo = 'texto' THEN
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

CREATE OR REPLACE FUNCTION crm.chat_mensagem_apagar(p_id BIGINT) RETURNS JSONB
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
        DELETE FROM crm.chat_arquivos WHERE mensagem_id = p_id;   -- o arquivo some e o espaço volta
        DELETE FROM crm.chat_enquetes WHERE mensagem_id = p_id;
        UPDATE crm.mensagens SET texto = '', apagada_em = now() WHERE id = p_id RETURNING * INTO v_m;
    END IF;
    RETURN crm._chat_msg_json(v_m);
END $$;

-- ------------------------------------------------------------- novidades e avisos: votos e o resumo de arquivo/enquete
CREATE OR REPLACE FUNCTION crm.chat_novidades(p_conversa BIGINT, p_depois BIGINT, p_desde TIMESTAMPTZ) RETURNS JSONB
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
                                  'texto', left(crm._chat_resumo(x), 140), 'sistema', x.sistema,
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
                                          AND greatest(x.editada_em, x.apagada_em, x.mexida_em)
                                              > coalesce(p_desde, now()) - interval '5 seconds'),
                                      '[]'::JSONB),
                'lidas', crm._chat_lidas(v_u, v_c.id));
        END IF;
        v_r := v_r || jsonb_build_object('aberta', v_aberta);
    END IF;
    RETURN v_r;
END $$;

CREATE OR REPLACE FUNCTION crm.chat_push_destinos(p_mensagem BIGINT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._chat_eu();
    v_m crm.mensagens;
    v_c crm.conversas;
    v_texto TEXT;
    v_ociosa INTEGER := crm._param('sessao_ociosa_minutos');
BEGIN
    SELECT * INTO v_m FROM crm.mensagens WHERE id = p_mensagem;
    IF NOT FOUND OR v_m.autor_id <> v_u.id OR v_m.sistema OR v_m.apagada_em IS NOT NULL
       OR v_m.em < now() - interval '5 minutes' THEN
        RETURN jsonb_build_object('aparelhos', '[]'::JSONB);
    END IF;
    SELECT * INTO v_c FROM crm.conversas WHERE id = v_m.conversa_id;
    v_texto := crm._chat_resumo(v_m);
    v_texto := CASE WHEN length(v_texto) > 300 THEN left(v_texto, 299) || '…' ELSE v_texto END;
    RETURN jsonb_build_object(
        'conversa_id', v_c.id,
        'mensagem_id', v_m.id,
        'titulo', CASE WHEN v_c.tipo = 'direta' THEN v_u.nome ELSE v_c.nome END,
        'texto', CASE WHEN v_c.tipo = 'direta' THEN v_texto ELSE v_u.nome || ': ' || v_texto END,
        'aparelhos', coalesce((
            SELECT jsonb_agg(jsonb_build_object('endpoint', a.endpoint, 'p256dh', a.p256dh, 'auth', a.auth))
              FROM crm.conversa_membros m
              JOIN crm.usuarios u ON u.id = m.usuario_id
              JOIN crm.push_aparelhos a ON a.usuario_id = m.usuario_id
              LEFT JOIN crm.dispositivos_confiaveis d
                     ON d.id = a.dispositivo_id AND d.usuario_id = a.usuario_id
                    AND d.revogado_em IS NULL AND d.expira_em > now()
              LEFT JOIN crm.sessoes s
                     ON s.id = a.sessao_id AND s.usuario_id = a.usuario_id AND s.encerrada_em IS NULL
                    AND s.expira_em > now() AND s.ultimo_uso > now() - make_interval(mins => v_ociosa)
             WHERE m.conversa_id = v_c.id AND m.usuario_id <> v_u.id AND NOT m.silenciada AND u.ativo
               AND (d.id IS NOT NULL OR s.id IS NOT NULL)
               AND NOT EXISTS (SELECT 1 FROM crm.chat_presenca p
                                WHERE p.usuario_id = m.usuario_id AND p.conversa_id = v_c.id AND p.ate > now())
        ), '[]'::JSONB));
END $$;

-- ------------------------------------------------------------- permissões
REVOKE ALL ON TABLE crm.chat_arquivos, crm.chat_arquivo_conteudo, crm.chat_enquetes, crm.chat_votos
    FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm._chat_resumo(crm.mensagens), crm._chat_postar(BIGINT, BIGINT, TEXT, BOOLEAN, TEXT),
    crm._chat_pode_escrever(crm.usuarios, BIGINT) FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm.chat_arquivo_enviar(BIGINT, TEXT, TEXT, TEXT, BYTEA, TEXT, INTEGER, INTEGER, INTEGER),
    crm.chat_arquivo(BIGINT), crm.chat_arquivo_pedaco(BIGINT, INTEGER, INTEGER),
    crm.chat_enquete_criar(BIGINT, TEXT, TEXT[], BOOLEAN), crm.chat_votar(BIGINT, INTEGER[])
    FROM PUBLIC, crm_app, crm_servico;
GRANT EXECUTE ON FUNCTION crm.chat_arquivo(BIGINT), crm.chat_arquivo_pedaco(BIGINT, INTEGER, INTEGER),
    crm.chat_enquete_criar(BIGINT, TEXT, TEXT[], BOOLEAN), crm.chat_votar(BIGINT, INTEGER[]) TO crm_app;
-- enviar arquivo: só pela API do site (ela confere o tipo do arquivo antes)
GRANT EXECUTE ON FUNCTION crm.chat_arquivo_enviar(BIGINT, TEXT, TEXT, TEXT, BYTEA, TEXT, INTEGER, INTEGER, INTEGER) TO crm_web;
