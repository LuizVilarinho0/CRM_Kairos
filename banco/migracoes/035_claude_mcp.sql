-- =====================================================================
-- 035 - Conector do Claude (MCP): o Claude consulta o Kairos como a pessoa
--
--   OAuth 2.1 (o padrão do MCP): o Claude manda a pessoa para a tela
--   "Conectar o Claude" do Kairos; ela precisa estar logada (com a
--   verificação em 2 etapas) e aprovar. A API gera um código de uso único
--   (5 min), que o Claude troca por um token de acesso (1 h) e um token de
--   renovação (30 dias, trocado a cada uso).
--
--   SEGURANÇA
--   * O banco guarda só o HASH (sha256) dos códigos e tokens.
--   * Cada pedido do Claude vira uma SESSÃO normal da pessoa (canal 'claude'):
--     valem as mesmas regras de sempre (carteira, telas, horário de acesso,
--     bloqueio, usuário desativado). Nada aqui pula essas regras.
--   * A conexão cai se a pessoa for desativada, se a senha mudar depois da
--     conexão (ex.: "Esqueceu a senha?") ou se ela/o admin desligar.
--   * As funções de token só podem ser chamadas pela API do site (crm_web).
-- =====================================================================

ALTER TABLE crm.sessoes DROP CONSTRAINT IF EXISTS sessoes_canal_check;
ALTER TABLE crm.sessoes ADD CONSTRAINT sessoes_canal_check CHECK (canal IN ('app', 'web', 'claude'));

-- ------------------------------------------------------------- tabelas
CREATE TABLE crm.claude_clientes (            -- programas registrados (registro dinâmico do OAuth)
    client_id  TEXT        PRIMARY KEY CHECK (length(client_id) BETWEEN 16 AND 100),
    info       JSONB       NOT NULL CHECK (octet_length(info::TEXT) <= 8000),
    criado_em  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE crm.claude_codigos (             -- código de autorização (uso único, 5 min)
    code_hash   TEXT        PRIMARY KEY CHECK (code_hash ~ '^[0-9a-f]{64}$'),
    client_id   TEXT        NOT NULL REFERENCES crm.claude_clientes (client_id) ON DELETE CASCADE,
    usuario_id  BIGINT      NOT NULL REFERENCES crm.usuarios (id) ON DELETE CASCADE,
    dados       JSONB       NOT NULL,         -- redirect_uri, code_challenge, scopes, resource...
    criado_em   TIMESTAMPTZ NOT NULL DEFAULT now(),
    expira_em   TIMESTAMPTZ NOT NULL,
    usado_em    TIMESTAMPTZ
);

CREATE TABLE crm.claude_conexoes (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    usuario_id      BIGINT      NOT NULL REFERENCES crm.usuarios (id) ON DELETE CASCADE,
    client_id       TEXT        NOT NULL REFERENCES crm.claude_clientes (client_id) ON DELETE CASCADE,
    cliente_nome    TEXT,
    access_hash     TEXT        UNIQUE CHECK (access_hash ~ '^[0-9a-f]{64}$'),
    access_expira   TIMESTAMPTZ,
    refresh_hash    TEXT        UNIQUE CHECK (refresh_hash ~ '^[0-9a-f]{64}$'),
    refresh_expira  TIMESTAMPTZ,
    escopos         TEXT[]      NOT NULL DEFAULT '{}',
    recurso         TEXT,
    sessao_id       BIGINT      REFERENCES crm.sessoes (id) ON DELETE SET NULL,
    criado_em       TIMESTAMPTZ NOT NULL DEFAULT now(),
    ultimo_uso      TIMESTAMPTZ,
    revogada_em     TIMESTAMPTZ
);
CREATE INDEX claude_conexoes_usuario ON crm.claude_conexoes (usuario_id) WHERE revogada_em IS NULL;

-- ------------------------------------------------------------- internas
-- Conexão válida (não revogada, pessoa ativa, senha não mudou depois da conexão)
CREATE FUNCTION crm._claude_conexao_valida(c crm.claude_conexoes) RETURNS BOOLEAN
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT c.revogada_em IS NULL
       AND EXISTS (SELECT 1 FROM crm.usuarios u WHERE u.id = c.usuario_id AND u.ativo
                     AND u.senha_alterada_em <= c.criado_em)
$$;

CREATE FUNCTION crm._claude_encerrar_sessao(p_sessao BIGINT) RETURNS VOID
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    UPDATE crm.sessoes SET encerrada_em = now() WHERE id = p_sessao AND encerrada_em IS NULL
$$;

CREATE FUNCTION crm._claude_conexao_json(c crm.claude_conexoes) RETURNS JSONB
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT jsonb_build_object('conexao_id', c.id, 'usuario_id', c.usuario_id, 'client_id', c.client_id,
                              'escopos', to_jsonb(c.escopos), 'recurso', c.recurso,
                              'access_expira', floor(extract(EPOCH FROM c.access_expira))::BIGINT,
                              'refresh_expira', floor(extract(EPOCH FROM c.refresh_expira))::BIGINT)
$$;

-- ------------------------------------------------------------- registro do programa (sem sessão)
CREATE FUNCTION crm.claude_cliente_salvar(p_id TEXT, p_info JSONB) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    -- programa registrado e nunca usado some depois de 1 dia (evita encher a tabela)
    DELETE FROM crm.claude_clientes k
     WHERE k.criado_em < now() - interval '1 day'
       AND NOT EXISTS (SELECT 1 FROM crm.claude_conexoes c WHERE c.client_id = k.client_id)
       AND NOT EXISTS (SELECT 1 FROM crm.claude_codigos x WHERE x.client_id = k.client_id);
    IF (SELECT count(*) FROM crm.claude_clientes) >= 2000 THEN
        PERFORM crm._erro('Limite de registros atingido. Tente mais tarde.');
    END IF;
    INSERT INTO crm.claude_clientes (client_id, info) VALUES (p_id, p_info);
END $$;

CREATE FUNCTION crm.claude_cliente_obter(p_id TEXT) RETURNS JSONB
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT info FROM crm.claude_clientes WHERE client_id = p_id
$$;

-- ------------------------------------------------------------- aprovação (com a sessão da pessoa no site)
CREATE FUNCTION crm.claude_autorizar(p_client_id TEXT, p_code_hash TEXT, p_dados JSONB) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_nome TEXT;
BEGIN
    SELECT info->>'client_name' INTO v_nome FROM crm.claude_clientes WHERE client_id = p_client_id;
    IF NOT FOUND THEN PERFORM crm._erro('Programa não encontrado. Comece a conexão de novo pelo Claude.'); END IF;
    DELETE FROM crm.claude_codigos WHERE expira_em < now() - interval '1 day';
    INSERT INTO crm.claude_codigos (code_hash, client_id, usuario_id, dados, expira_em)
    VALUES (p_code_hash, p_client_id, v_u.id, p_dados, now() + interval '5 minutes');
    PERFORM crm._auditar(v_u.id, v_u.login, 'claude_autorizado', jsonb_build_object('programa', left(v_nome, 100)));
    RETURN jsonb_build_object('usuario', v_u.nome);
END $$;

-- ------------------------------------------------------------- tokens (sem sessão: chamadas pela API no /token)
CREATE FUNCTION crm.claude_codigo_obter(p_code_hash TEXT) RETURNS JSONB
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT jsonb_build_object('client_id', client_id, 'usuario_id', usuario_id, 'dados', dados,
                              'expira_em', floor(extract(EPOCH FROM expira_em))::BIGINT)
      FROM crm.claude_codigos
     WHERE code_hash = p_code_hash AND usado_em IS NULL AND expira_em > now()
$$;

CREATE FUNCTION crm.claude_codigo_trocar(p_code_hash TEXT, p_client_id TEXT, p_access_hash TEXT, p_access_expira TIMESTAMPTZ,
                                        p_refresh_hash TEXT, p_refresh_expira TIMESTAMPTZ) RETURNS BIGINT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    k crm.claude_codigos;
    v_id BIGINT;
BEGIN
    SELECT * INTO k FROM crm.claude_codigos WHERE code_hash = p_code_hash FOR UPDATE;
    IF NOT FOUND OR k.usado_em IS NOT NULL OR k.expira_em <= now() OR k.client_id <> p_client_id THEN
        PERFORM crm._erro('Código de autorização inválido ou já usado.');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM crm.usuarios WHERE id = k.usuario_id AND ativo) THEN
        PERFORM crm._erro('Usuário desativado.');
    END IF;
    UPDATE crm.claude_codigos SET usado_em = now() WHERE code_hash = k.code_hash;
    INSERT INTO crm.claude_conexoes (usuario_id, client_id, cliente_nome, access_hash, access_expira, refresh_hash,
                                     refresh_expira, escopos, recurso)
    VALUES (k.usuario_id, k.client_id, (SELECT left(info->>'client_name', 100) FROM crm.claude_clientes WHERE client_id = k.client_id),
            p_access_hash, p_access_expira, p_refresh_hash, p_refresh_expira,
            coalesce(ARRAY(SELECT jsonb_array_elements_text(k.dados->'scopes')), '{}'), k.dados->>'resource')
    RETURNING id INTO v_id;
    RETURN v_id;
END $$;

CREATE FUNCTION crm.claude_refresh_obter(p_refresh_hash TEXT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE c crm.claude_conexoes;
BEGIN
    SELECT * INTO c FROM crm.claude_conexoes WHERE refresh_hash = p_refresh_hash;
    IF NOT FOUND OR c.refresh_expira <= now() OR NOT crm._claude_conexao_valida(c) THEN RETURN NULL; END IF;
    RETURN crm._claude_conexao_json(c);
END $$;

-- Renovação: troca os dois tokens (o de renovação antigo deixa de valer)
CREATE FUNCTION crm.claude_refresh_trocar(p_refresh_hash TEXT, p_client_id TEXT, p_access_hash TEXT, p_access_expira TIMESTAMPTZ,
                                         p_refresh_novo TEXT, p_refresh_expira TIMESTAMPTZ) RETURNS BIGINT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE c crm.claude_conexoes;
BEGIN
    SELECT * INTO c FROM crm.claude_conexoes WHERE refresh_hash = p_refresh_hash FOR UPDATE;
    IF NOT FOUND OR c.client_id <> p_client_id OR c.refresh_expira <= now() OR NOT crm._claude_conexao_valida(c) THEN
        PERFORM crm._erro('Token de renovação inválido.');
    END IF;
    UPDATE crm.claude_conexoes SET access_hash = p_access_hash, access_expira = p_access_expira,
           refresh_hash = p_refresh_novo, refresh_expira = p_refresh_expira
     WHERE id = c.id;
    RETURN c.id;
END $$;

CREATE FUNCTION crm.claude_access_obter(p_access_hash TEXT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE c crm.claude_conexoes;
BEGIN
    SELECT * INTO c FROM crm.claude_conexoes WHERE access_hash = p_access_hash;
    IF NOT FOUND OR c.access_expira <= now() OR NOT crm._claude_conexao_valida(c) THEN RETURN NULL; END IF;
    RETURN crm._claude_conexao_json(c);
END $$;

-- Sessão normal da pessoa para os pedidos do Claude (as regras de sempre valem). Devolve o token da sessão.
CREATE FUNCTION crm.claude_sessao(p_access_hash TEXT) RETURNS TEXT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    c crm.claude_conexoes;
    v_u crm.usuarios;
    v_token TEXT;
    v_sessao BIGINT;
BEGIN
    SELECT * INTO c FROM crm.claude_conexoes WHERE access_hash = p_access_hash FOR UPDATE;
    IF NOT FOUND OR c.access_expira <= now() OR NOT crm._claude_conexao_valida(c) THEN
        RAISE EXCEPTION USING ERRCODE = 'CRM02', MESSAGE = 'Conexão do Claude expirada ou desligada. Conecte de novo.';
    END IF;
    SELECT * INTO v_u FROM crm.usuarios WHERE id = c.usuario_id;
    IF v_u.bloqueado_ate > now() THEN
        RAISE EXCEPTION USING ERRCODE = 'CRM02', MESSAGE = 'Usuário bloqueado temporariamente.';
    END IF;
    IF crm._fim_acesso(v_u.id) IS NULL THEN
        RAISE EXCEPTION USING ERRCODE = 'CRM02', MESSAGE = crm._msg_fora_horario();
    END IF;
    IF c.sessao_id IS NOT NULL THEN PERFORM crm._claude_encerrar_sessao(c.sessao_id); END IF;
    v_token := encode(ext.gen_random_bytes(32), 'hex');
    INSERT INTO crm.sessoes (usuario_id, token_hash, maquina, expira_em, canal)
    VALUES (v_u.id, ext.digest(v_token, 'sha256'), left('Claude · ' || coalesce(c.cliente_nome, 'conector'), 100),
            least(c.access_expira, now() + interval '1 hour'), 'claude')
    RETURNING id INTO v_sessao;
    UPDATE crm.claude_conexoes SET sessao_id = v_sessao, ultimo_uso = now() WHERE id = c.id;
    RETURN v_token;
END $$;

CREATE FUNCTION crm.claude_token_revogar(p_hash TEXT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE c crm.claude_conexoes;
BEGIN
    SELECT * INTO c FROM crm.claude_conexoes WHERE (access_hash = p_hash OR refresh_hash = p_hash) AND revogada_em IS NULL FOR UPDATE;
    IF NOT FOUND THEN RETURN; END IF;
    UPDATE crm.claude_conexoes SET revogada_em = now() WHERE id = c.id;
    IF c.sessao_id IS NOT NULL THEN PERFORM crm._claude_encerrar_sessao(c.sessao_id); END IF;
END $$;

-- ------------------------------------------------------------- tela "Conectar o Claude" (com sessão)
CREATE FUNCTION crm.claude_conexoes_listar() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_u crm.usuarios := crm._usuario_atual();
BEGIN
    RETURN coalesce((
        SELECT jsonb_agg(jsonb_build_object('id', c.id, 'programa', coalesce(c.cliente_nome, 'Claude'),
                                            'criado_em', c.criado_em, 'ultimo_uso', c.ultimo_uso,
                                            'ativa', crm._claude_conexao_valida(c) AND c.refresh_expira > now())
                         ORDER BY c.criado_em DESC)
          FROM crm.claude_conexoes c
         WHERE c.usuario_id = v_u.id AND c.revogada_em IS NULL), '[]');
END $$;

CREATE FUNCTION crm.claude_conexao_revogar(p_id BIGINT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    c crm.claude_conexoes;
BEGIN
    SELECT * INTO c FROM crm.claude_conexoes WHERE id = p_id FOR UPDATE;
    IF NOT FOUND OR NOT (c.usuario_id = v_u.id OR v_u.login = 'admin') THEN
        PERFORM crm._erro('Conexão não encontrada.');
    END IF;
    UPDATE crm.claude_conexoes SET revogada_em = coalesce(revogada_em, now()) WHERE id = c.id;
    IF c.sessao_id IS NOT NULL THEN PERFORM crm._claude_encerrar_sessao(c.sessao_id); END IF;
    PERFORM crm._auditar(v_u.id, v_u.login, 'claude_desconectado', jsonb_build_object('conexao', c.id, 'usuario', c.usuario_id));
END $$;

-- ------------------------------------------------------------- permissões
REVOKE ALL ON TABLE crm.claude_clientes, crm.claude_codigos, crm.claude_conexoes FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm._claude_conexao_valida(crm.claude_conexoes), crm._claude_encerrar_sessao(BIGINT),
    crm._claude_conexao_json(crm.claude_conexoes)
    FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm.claude_cliente_salvar(TEXT, JSONB), crm.claude_cliente_obter(TEXT),
    crm.claude_autorizar(TEXT, TEXT, JSONB), crm.claude_codigo_obter(TEXT),
    crm.claude_codigo_trocar(TEXT, TEXT, TEXT, TIMESTAMPTZ, TEXT, TIMESTAMPTZ), crm.claude_refresh_obter(TEXT),
    crm.claude_refresh_trocar(TEXT, TEXT, TEXT, TIMESTAMPTZ, TEXT, TIMESTAMPTZ), crm.claude_access_obter(TEXT),
    crm.claude_sessao(TEXT), crm.claude_token_revogar(TEXT), crm.claude_conexoes_listar(), crm.claude_conexao_revogar(BIGINT)
    FROM PUBLIC, crm_app, crm_servico;
-- tokens: só a API do site
GRANT EXECUTE ON FUNCTION crm.claude_cliente_salvar(TEXT, JSONB), crm.claude_cliente_obter(TEXT),
    crm.claude_autorizar(TEXT, TEXT, JSONB), crm.claude_codigo_obter(TEXT),
    crm.claude_codigo_trocar(TEXT, TEXT, TEXT, TIMESTAMPTZ, TEXT, TIMESTAMPTZ), crm.claude_refresh_obter(TEXT),
    crm.claude_refresh_trocar(TEXT, TEXT, TEXT, TIMESTAMPTZ, TEXT, TIMESTAMPTZ), crm.claude_access_obter(TEXT),
    crm.claude_sessao(TEXT), crm.claude_token_revogar(TEXT)
TO crm_web;
GRANT EXECUTE ON FUNCTION crm.claude_conexoes_listar(), crm.claude_conexao_revogar(BIGINT) TO crm_app;
