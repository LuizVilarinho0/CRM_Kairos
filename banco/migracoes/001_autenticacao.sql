-- =====================================================================
-- 001 - Autenticação: usuários, sessões e auditoria
--
-- Modelo de segurança
--   * Tudo fica no schema "crm"; as tabelas NÃO têm permissão para o
--     papel do aplicativo (crm_app).
--   * O app só executa as funções públicas abaixo (SECURITY DEFINER).
--     Mesmo quem extrair a senha do crm_app de um computador não lê
--     hashes, não lista usuários e não vira gestor: precisa de login.
--   * Senhas: bcrypt (pgcrypto), verificadas dentro do servidor.
--   * Sessão: token aleatório de 256 bits; no banco fica só o SHA-256.
--     O app informa o token com  set_config('crm.token', <token>, false)
--     e toda função identifica o usuário por ele (crm._usuario_atual()).
--     As próximas tabelas (clientes etc.) podem usar a mesma função em
--     políticas de Row Level Security.
--
-- Erros de negócio usam SQLSTATE CRM01 (mensagem pronta para o usuário)
-- e sessão inválida usa CRM02 (o app volta para a tela de login).
-- =====================================================================

CREATE SCHEMA IF NOT EXISTS ext;
CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA ext;

REVOKE ALL ON SCHEMA crm FROM PUBLIC;
GRANT USAGE ON SCHEMA crm TO crm_app;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
ALTER DEFAULT PRIVILEGES IN SCHEMA crm REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

-- ------------------------------------------------------------- tabelas
CREATE TABLE crm.usuarios (
    id                 BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    login              TEXT        NOT NULL UNIQUE
                       CHECK (login ~ '^[a-z0-9._-]{3,50}$'),
    nome               TEXT        NOT NULL CHECK (length(btrim(nome)) BETWEEN 1 AND 100),
    perfil             TEXT        NOT NULL CHECK (perfil IN ('gestor', 'vendedor')),
    senha_hash         TEXT        NOT NULL,
    trocar_senha       BOOLEAN     NOT NULL DEFAULT TRUE,
    ativo              BOOLEAN     NOT NULL DEFAULT TRUE,
    tentativas_falhas  INTEGER     NOT NULL DEFAULT 0,
    bloqueado_ate      TIMESTAMPTZ,
    criado_em          TIMESTAMPTZ NOT NULL DEFAULT now(),
    criado_por         BIGINT      REFERENCES crm.usuarios (id),
    senha_alterada_em  TIMESTAMPTZ NOT NULL DEFAULT now(),
    ultimo_acesso      TIMESTAMPTZ
);
-- um acesso por vendedor (o "nome" é o nome da carteira)
CREATE UNIQUE INDEX usuarios_um_por_vendedor ON crm.usuarios (nome) WHERE perfil = 'vendedor';

CREATE TABLE crm.sessoes (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    usuario_id    BIGINT      NOT NULL REFERENCES crm.usuarios (id) ON DELETE CASCADE,
    token_hash    BYTEA       NOT NULL UNIQUE,
    maquina       TEXT,
    criada_em     TIMESTAMPTZ NOT NULL DEFAULT now(),
    expira_em     TIMESTAMPTZ NOT NULL,
    ultimo_uso    TIMESTAMPTZ NOT NULL DEFAULT now(),
    encerrada_em  TIMESTAMPTZ
);
CREATE INDEX sessoes_usuario ON crm.sessoes (usuario_id) WHERE encerrada_em IS NULL;

CREATE TABLE crm.auditoria (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    em          TIMESTAMPTZ NOT NULL DEFAULT now(),
    usuario_id  BIGINT REFERENCES crm.usuarios (id) ON DELETE SET NULL,
    login       TEXT,
    evento      TEXT        NOT NULL,
    detalhe     JSONB
);
CREATE INDEX auditoria_em ON crm.auditoria (em DESC);

-- parâmetros de segurança num só lugar
CREATE TABLE crm.parametros (
    chave  TEXT PRIMARY KEY,
    valor  TEXT NOT NULL
);
INSERT INTO crm.parametros VALUES
    ('senha_min', '8'),
    ('max_tentativas', '5'),
    ('bloqueio_minutos', '15'),
    ('sessao_horas', '12'),
    ('bcrypt_custo', '11');

-- ------------------------------------------------------------- internas
CREATE FUNCTION crm._param(p_chave TEXT) RETURNS INTEGER
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT valor::INTEGER FROM crm.parametros WHERE chave = p_chave
$$;

CREATE FUNCTION crm._erro(p_msg TEXT) RETURNS VOID
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION USING ERRCODE = 'CRM01', MESSAGE = p_msg;
END $$;

CREATE FUNCTION crm._auditar(p_usuario BIGINT, p_login TEXT, p_evento TEXT, p_detalhe JSONB DEFAULT NULL)
RETURNS VOID
LANGUAGE sql SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    INSERT INTO crm.auditoria (usuario_id, login, evento, detalhe)
    VALUES (p_usuario, p_login, p_evento, p_detalhe)
$$;

CREATE FUNCTION crm._hash_senha(p_senha TEXT) RETURNS TEXT
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT ext.crypt(p_senha, ext.gen_salt('bf', crm._param('bcrypt_custo')))
$$;

CREATE FUNCTION crm._validar_senha(p_senha TEXT) RETURNS VOID
LANGUAGE plpgsql SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_min INTEGER := crm._param('senha_min');
BEGIN
    IF p_senha IS NULL OR length(p_senha) < v_min THEN
        PERFORM crm._erro(format('A senha precisa ter pelo menos %s caracteres.', v_min));
    END IF;
    IF octet_length(p_senha) > 72 THEN
        PERFORM crm._erro('A senha pode ter no máximo 72 caracteres.');
    END IF;
    IF p_senha !~ '[A-Za-z]' OR p_senha !~ '[0-9]' THEN
        PERFORM crm._erro('A senha precisa ter letras e números.');
    END IF;
END $$;

-- Usuário dono da sessão informada em crm.token (erro CRM02 se inválida)
CREATE FUNCTION crm._usuario_atual() RETURNS crm.usuarios
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_token TEXT := nullif(current_setting('crm.token', TRUE), '');
    v_sessao crm.sessoes;
    v_u crm.usuarios;
BEGIN
    IF v_token IS NULL THEN
        RAISE EXCEPTION USING ERRCODE = 'CRM02', MESSAGE = 'Sessão não iniciada. Entre novamente.';
    END IF;
    SELECT * INTO v_sessao FROM crm.sessoes
     WHERE token_hash = ext.digest(v_token, 'sha256')
       AND encerrada_em IS NULL AND expira_em > now();
    IF NOT FOUND THEN
        RAISE EXCEPTION USING ERRCODE = 'CRM02', MESSAGE = 'Sua sessão expirou. Entre novamente.';
    END IF;
    SELECT * INTO v_u FROM crm.usuarios WHERE id = v_sessao.usuario_id;
    IF NOT v_u.ativo THEN
        RAISE EXCEPTION USING ERRCODE = 'CRM02', MESSAGE = 'Usuário desativado.';
    END IF;
    UPDATE crm.sessoes SET ultimo_uso = now() WHERE id = v_sessao.id;
    RETURN v_u;
END $$;

CREATE FUNCTION crm._exigir_gestor() RETURNS crm.usuarios
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_u crm.usuarios := crm._usuario_atual();
BEGIN
    IF v_u.perfil <> 'gestor' THEN
        PERFORM crm._erro('Apenas o gestor pode fazer isso.');
    END IF;
    RETURN v_u;
END $$;

CREATE FUNCTION crm._encerrar_sessoes(p_usuario BIGINT) RETURNS VOID
LANGUAGE sql SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    UPDATE crm.sessoes SET encerrada_em = now()
     WHERE usuario_id = p_usuario AND encerrada_em IS NULL
$$;

CREATE FUNCTION crm._json_usuario(v_u crm.usuarios) RETURNS JSONB
LANGUAGE sql IMMUTABLE AS $$
    SELECT jsonb_build_object('id', v_u.id, 'login', v_u.login, 'nome', v_u.nome,
                              'perfil', v_u.perfil, 'trocar_senha', v_u.trocar_senha)
$$;

-- ------------------------------------------------------------- API do app
-- Login: nunca levanta erro em senha errada (para gravar a tentativa).
CREATE FUNCTION crm.login(p_login TEXT, p_senha TEXT, p_maquina TEXT DEFAULT NULL) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_login TEXT := lower(btrim(coalesce(p_login, '')));
    v_u crm.usuarios;
    v_token TEXT;
    v_falhas INTEGER;
    v_msg_erro CONSTANT TEXT := 'Usuário ou senha incorretos.';
BEGIN
    SELECT * INTO v_u FROM crm.usuarios WHERE login = v_login FOR UPDATE;
    IF NOT FOUND THEN
        PERFORM ext.crypt(coalesce(p_senha, ''), ext.gen_salt('bf', crm._param('bcrypt_custo')));  -- mesmo tempo
        PERFORM crm._auditar(NULL, left(v_login, 50), 'login_falhou', jsonb_build_object('motivo', 'usuario_inexistente', 'maquina', p_maquina));
        RETURN jsonb_build_object('ok', FALSE, 'mensagem', v_msg_erro);
    END IF;

    IF v_u.bloqueado_ate > now() THEN
        PERFORM crm._auditar(v_u.id, v_login, 'login_falhou', jsonb_build_object('motivo', 'bloqueado', 'maquina', p_maquina));
        RETURN jsonb_build_object('ok', FALSE, 'mensagem',
            format('Muitas tentativas erradas. Tente de novo em %s min.',
                   ceil(extract(EPOCH FROM v_u.bloqueado_ate - now()) / 60)::INT));
    END IF;

    IF v_u.senha_hash <> ext.crypt(coalesce(p_senha, ''), v_u.senha_hash) THEN
        v_falhas := v_u.tentativas_falhas + 1;
        IF v_falhas >= crm._param('max_tentativas') THEN
            UPDATE crm.usuarios SET tentativas_falhas = 0,
                   bloqueado_ate = now() + make_interval(mins => crm._param('bloqueio_minutos'))
             WHERE id = v_u.id;
            PERFORM crm._auditar(v_u.id, v_login, 'usuario_bloqueado', jsonb_build_object('maquina', p_maquina));
        ELSE
            UPDATE crm.usuarios SET tentativas_falhas = v_falhas WHERE id = v_u.id;
        END IF;
        PERFORM crm._auditar(v_u.id, v_login, 'login_falhou', jsonb_build_object('motivo', 'senha', 'maquina', p_maquina));
        RETURN jsonb_build_object('ok', FALSE, 'mensagem', v_msg_erro);
    END IF;

    IF NOT v_u.ativo THEN
        PERFORM crm._auditar(v_u.id, v_login, 'login_falhou', jsonb_build_object('motivo', 'desativado', 'maquina', p_maquina));
        RETURN jsonb_build_object('ok', FALSE, 'mensagem', 'Usuário desativado. Fale com o gestor.');
    END IF;

    v_token := encode(ext.gen_random_bytes(32), 'hex');
    INSERT INTO crm.sessoes (usuario_id, token_hash, maquina, expira_em)
    VALUES (v_u.id, ext.digest(v_token, 'sha256'), left(p_maquina, 100),
            now() + make_interval(hours => crm._param('sessao_horas')));
    UPDATE crm.usuarios SET tentativas_falhas = 0, bloqueado_ate = NULL, ultimo_acesso = now()
     WHERE id = v_u.id;
    PERFORM crm._auditar(v_u.id, v_login, 'login', jsonb_build_object('maquina', p_maquina));
    RETURN jsonb_build_object('ok', TRUE, 'token', v_token, 'usuario', crm._json_usuario(v_u));
END $$;

CREATE FUNCTION crm.logout() RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_token TEXT := nullif(current_setting('crm.token', TRUE), '');
BEGIN
    IF v_token IS NOT NULL THEN
        UPDATE crm.sessoes SET encerrada_em = now()
         WHERE token_hash = ext.digest(v_token, 'sha256') AND encerrada_em IS NULL;
    END IF;
END $$;

CREATE FUNCTION crm.eu() RETURNS JSONB
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT crm._json_usuario(crm._usuario_atual())
$$;

CREATE FUNCTION crm.trocar_senha(p_atual TEXT, p_nova TEXT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_u crm.usuarios := crm._usuario_atual();
BEGIN
    IF v_u.senha_hash <> ext.crypt(coalesce(p_atual, ''), v_u.senha_hash) THEN
        PERFORM crm._erro('Senha atual incorreta.');
    END IF;
    IF p_nova = p_atual THEN
        PERFORM crm._erro('A nova senha precisa ser diferente da atual.');
    END IF;
    PERFORM crm._validar_senha(p_nova);
    UPDATE crm.usuarios SET senha_hash = crm._hash_senha(p_nova), trocar_senha = FALSE,
           senha_alterada_em = now()
     WHERE id = v_u.id;
    -- derruba as outras sessões abertas desse usuário
    UPDATE crm.sessoes SET encerrada_em = now()
     WHERE usuario_id = v_u.id AND encerrada_em IS NULL
       AND token_hash <> ext.digest(current_setting('crm.token'), 'sha256');
    PERFORM crm._auditar(v_u.id, v_u.login, 'senha_trocada');
END $$;

-- ------------------------------------------------------------- API do gestor
CREATE FUNCTION crm.usuarios_listar() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    PERFORM crm._exigir_gestor();
    RETURN coalesce((
        SELECT jsonb_agg(jsonb_build_object(
                   'id', id, 'login', login, 'nome', nome, 'perfil', perfil, 'ativo', ativo,
                   'trocar_senha', trocar_senha,
                   'bloqueado', coalesce(bloqueado_ate > now(), FALSE),
                   'ultimo_acesso', ultimo_acesso)
               ORDER BY perfil, nome)
          FROM crm.usuarios), '[]'::JSONB);
END $$;

CREATE FUNCTION crm.usuario_criar(p_nome TEXT, p_login TEXT, p_senha TEXT) RETURNS BIGINT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_g crm.usuarios := crm._exigir_gestor();
    v_login TEXT := lower(btrim(coalesce(p_login, '')));
    v_nome TEXT := btrim(coalesce(p_nome, ''));
    v_id BIGINT;
BEGIN
    IF v_login !~ '^[a-z0-9._-]{3,50}$' THEN
        PERFORM crm._erro('Login inválido: 3 a 50 caracteres entre letras, números, ponto, hífen ou _.');
    END IF;
    IF v_nome = '' THEN
        PERFORM crm._erro('Informe o nome do vendedor.');
    END IF;
    IF EXISTS (SELECT 1 FROM crm.usuarios WHERE login = v_login) THEN
        PERFORM crm._erro(format('O login "%s" já existe.', v_login));
    END IF;
    IF EXISTS (SELECT 1 FROM crm.usuarios WHERE nome = v_nome AND perfil = 'vendedor') THEN
        PERFORM crm._erro(format('%s já tem acesso cadastrado. Use "Redefinir senha".', v_nome));
    END IF;
    PERFORM crm._validar_senha(p_senha);
    INSERT INTO crm.usuarios (login, nome, perfil, senha_hash, criado_por)
    VALUES (v_login, v_nome, 'vendedor', crm._hash_senha(p_senha), v_g.id)
    RETURNING id INTO v_id;
    PERFORM crm._auditar(v_g.id, v_g.login, 'usuario_criado', jsonb_build_object('id', v_id, 'login', v_login, 'nome', v_nome));
    RETURN v_id;
END $$;

CREATE FUNCTION crm.usuario_redefinir_senha(p_id BIGINT, p_senha TEXT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_g crm.usuarios := crm._exigir_gestor();
BEGIN
    PERFORM crm._validar_senha(p_senha);
    UPDATE crm.usuarios
       SET senha_hash = crm._hash_senha(p_senha), senha_alterada_em = now(),
           trocar_senha = (id <> v_g.id),  -- o vendedor troca no próximo login
           tentativas_falhas = 0, bloqueado_ate = NULL
     WHERE id = p_id;
    IF NOT FOUND THEN PERFORM crm._erro('Usuário não encontrado.'); END IF;
    IF p_id <> v_g.id THEN PERFORM crm._encerrar_sessoes(p_id); END IF;
    PERFORM crm._auditar(v_g.id, v_g.login, 'senha_redefinida', jsonb_build_object('id', p_id));
END $$;

CREATE FUNCTION crm.usuario_definir_ativo(p_id BIGINT, p_ativo BOOLEAN) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_g crm.usuarios := crm._exigir_gestor();
BEGIN
    UPDATE crm.usuarios SET ativo = p_ativo, tentativas_falhas = 0, bloqueado_ate = NULL
     WHERE id = p_id AND perfil = 'vendedor';
    IF NOT FOUND THEN PERFORM crm._erro('Só é possível ativar/desativar vendedores.'); END IF;
    IF NOT p_ativo THEN PERFORM crm._encerrar_sessoes(p_id); END IF;
    PERFORM crm._auditar(v_g.id, v_g.login, CASE WHEN p_ativo THEN 'usuario_reativado' ELSE 'usuario_desativado' END,
                         jsonb_build_object('id', p_id));
END $$;

-- ------------------------------------------------------------- permissões
REVOKE ALL ON ALL TABLES IN SCHEMA crm FROM PUBLIC, crm_app;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA crm FROM PUBLIC, crm_app;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA crm FROM PUBLIC, crm_app;
GRANT EXECUTE ON FUNCTION
    crm.login(TEXT, TEXT, TEXT),
    crm.logout(),
    crm.eu(),
    crm.trocar_senha(TEXT, TEXT),
    crm.usuarios_listar(),
    crm.usuario_criar(TEXT, TEXT, TEXT),
    crm.usuario_redefinir_senha(BIGINT, TEXT),
    crm.usuario_definir_ativo(BIGINT, BOOLEAN)
TO crm_app;
