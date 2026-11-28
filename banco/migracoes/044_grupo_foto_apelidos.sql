-- =====================================================================
-- 044 - Conversas: foto do grupo e apelidos
--
--   FOTO DO GRUPO: JPEG ou PNG de até 300 KB (o site recorta em quadrado e
--   reduz, como a foto do perfil). Muda quem pode alterar o grupo (quem o
--   criou ou um gestor). Fica um aviso na conversa ("mudou a foto do grupo").
--   A foto é entregue por endereço próprio (com a versão no endereço), não
--   dentro da lista de conversas: a lista continua leve.
--
--   APELIDOS: cada pessoa pode dar um apelido a qualquer colega. O apelido é
--   só dela (ninguém mais vê) e aparece no lugar do nome nas Conversas dela.
-- =====================================================================

ALTER TABLE crm.conversas
    ADD COLUMN foto    BYTEA CHECK (foto IS NULL OR octet_length(foto) <= 300000),
    ADD COLUMN foto_em TIMESTAMPTZ;

CREATE TABLE crm.chat_apelidos (
    dono_id    BIGINT      NOT NULL REFERENCES crm.usuarios (id) ON DELETE CASCADE,
    usuario_id BIGINT      NOT NULL REFERENCES crm.usuarios (id) ON DELETE CASCADE,
    apelido    TEXT        NOT NULL CHECK (length(apelido) BETWEEN 1 AND 40),
    em         TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (dono_id, usuario_id),
    CHECK (dono_id <> usuario_id)
);

-- ------------------------------------------------------------- lista de conversas: + versão da foto do grupo
CREATE OR REPLACE FUNCTION crm._chat_conversa_json(v_u crm.usuarios, c crm.conversas, m crm.conversa_membros) RETURNS JSONB
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT jsonb_build_object(
        'id', c.id, 'tipo', c.tipo, 'nome', c.nome, 'criada_por', c.criada_por, 'ultima_em', c.ultima_em,
        'foto_em', CASE WHEN c.foto IS NOT NULL THEN c.foto_em END,
        'membros', coalesce((SELECT jsonb_agg(x.usuario_id ORDER BY x.usuario_id)
                               FROM crm.conversa_membros x JOIN crm.usuarios u ON u.id = x.usuario_id
                              WHERE x.conversa_id = c.id AND (c.tipo <> 'equipe' OR u.ativo)), '[]'::JSONB),
        'pode_editar', c.tipo = 'grupo' AND (c.criada_por = v_u.id OR v_u.perfil = 'gestor'),
        'silenciada', m.silenciada, 'lida_ate', m.lida_ate,
        'nao_lidas', (SELECT count(*) FROM crm.mensagens x
                       WHERE x.conversa_id = c.id AND x.id > greatest(m.lida_ate, m.desde_id)
                         AND x.autor_id <> v_u.id AND x.apagada_em IS NULL),
        'ultima', (SELECT crm._chat_msg_json(x) || jsonb_build_object('texto', CASE WHEN x.apagada_em IS NULL THEN left(x.texto, 200) END)
                     FROM crm.mensagens x WHERE x.conversa_id = c.id AND x.id > m.desde_id ORDER BY x.id DESC LIMIT 1))
$$;

-- ------------------------------------------------------------- foto do grupo
CREATE FUNCTION crm.chat_grupo_foto(p_conversa BIGINT, p_foto TEXT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_c crm.conversas := crm._chat_conversa(v_u, p_conversa);
    v_bin BYTEA;
BEGIN
    IF v_c.tipo <> 'grupo' THEN
        PERFORM crm._erro('Só grupos têm foto.');
    END IF;
    IF NOT (v_c.criada_por = v_u.id OR v_u.perfil = 'gestor') THEN
        PERFORM crm._erro('Só quem criou o grupo (ou um gestor) pode alterá-lo.');
    END IF;
    IF nullif(btrim(coalesce(p_foto, '')), '') IS NOT NULL THEN
        BEGIN
            v_bin := decode(p_foto, 'base64');
        EXCEPTION WHEN OTHERS THEN
            PERFORM crm._erro('Imagem inválida.');
        END;
        IF octet_length(v_bin) > 300000 THEN
            PERFORM crm._erro('A foto é grande demais (máximo 300 KB).');
        END IF;
        IF NOT (substring(v_bin FROM 1 FOR 3) = '\xFFD8FF'::BYTEA OR substring(v_bin FROM 1 FOR 4) = '\x89504E47'::BYTEA) THEN
            PERFORM crm._erro('A foto precisa ser JPEG ou PNG.');
        END IF;
    END IF;
    IF v_bin IS NULL AND v_c.foto IS NULL THEN
        RETURN;
    END IF;
    UPDATE crm.conversas SET foto = v_bin, foto_em = clock_timestamp() WHERE id = v_c.id;
    PERFORM crm._chat_postar(v_c.id, v_u.id, CASE WHEN v_bin IS NULL THEN 'tirou a foto do grupo' ELSE 'mudou a foto do grupo' END, TRUE);
END $$;

-- A foto do grupo (quem participa). Não conta como uso.
CREATE FUNCTION crm.chat_grupo_foto_dados(p_conversa BIGINT) RETURNS BYTEA
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._chat_eu();
    v_c crm.conversas := crm._chat_conversa(v_u, p_conversa);
BEGIN
    RETURN v_c.foto;
END $$;

-- ------------------------------------------------------------- apelidos (só de quem deu)
CREATE FUNCTION crm.chat_apelido_definir(p_usuario BIGINT, p_apelido TEXT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_a TEXT := btrim(regexp_replace(coalesce(p_apelido, ''), '\s+', ' ', 'g'));
BEGIN
    IF p_usuario = v_u.id THEN
        PERFORM crm._erro('O apelido é para os colegas, não para você.');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM crm.usuarios WHERE id = p_usuario) THEN
        PERFORM crm._erro('Pessoa não encontrada.');
    END IF;
    IF v_a = '' THEN
        DELETE FROM crm.chat_apelidos WHERE dono_id = v_u.id AND usuario_id = p_usuario;
        RETURN;
    END IF;
    IF length(v_a) > 40 THEN
        PERFORM crm._erro('Apelido longo demais (até 40 caracteres).');
    END IF;
    INSERT INTO crm.chat_apelidos (dono_id, usuario_id, apelido) VALUES (v_u.id, p_usuario, v_a)
    ON CONFLICT (dono_id, usuario_id) DO UPDATE SET apelido = EXCLUDED.apelido, em = now();
END $$;

CREATE OR REPLACE FUNCTION crm.chat_pessoas() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_u crm.usuarios := crm._chat_eu();
BEGIN
    RETURN coalesce((
        SELECT jsonb_agg(jsonb_build_object(
                   'id', u.id, 'nome', u.nome, 'ativo', u.ativo, 'eu', u.id = v_u.id,
                   'apelido', (SELECT a.apelido FROM crm.chat_apelidos a WHERE a.dono_id = v_u.id AND a.usuario_id = u.id),
                   'nome_perfil', crm._nome_perfil(u), 'cor_perfil', crm._cor_perfil(u),
                   'foto', CASE WHEN u.ativo THEN encode(u.foto, 'base64') END)
                 ORDER BY u.nome)
          FROM crm.usuarios u), '[]'::JSONB);
END $$;

-- ------------------------------------------------------------- permissões
REVOKE ALL ON TABLE crm.chat_apelidos FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm.chat_grupo_foto(BIGINT, TEXT), crm.chat_grupo_foto_dados(BIGINT),
    crm.chat_apelido_definir(BIGINT, TEXT) FROM PUBLIC, crm_servico;
GRANT EXECUTE ON FUNCTION crm.chat_grupo_foto(BIGINT, TEXT), crm.chat_grupo_foto_dados(BIGINT),
    crm.chat_apelido_definir(BIGINT, TEXT) TO crm_app;
