-- =====================================================================
-- 018 - "Esqueceu a senha?" com o código do app autenticador
--
--   Fluxo (só pelo site):
--     1. A pessoa informa o usuário e o código de 6 dígitos do app
--        autenticador. A API pega o segredo cifrado (crm.recuperacao_iniciar),
--        decifra com a chave que só ela tem e confere o código.
--     2. Código certo: o banco gera um tíquete de 10 minutos
--        (crm.recuperacao_autorizar). Código errado conta como senha errada:
--        5 erros bloqueiam o usuário por 15 min (crm.recuperacao_falhou).
--     3. Com o tíquete, a pessoa cria a nova senha (crm.recuperacao_concluir):
--        todas as sessões caem, os dispositivos confiáveis são esquecidos e
--        o admin vê um aviso na tela Usuários e acessos.
--   Fora do horário de expediente não dá para redefinir (mesma regra do login).
--   Quem nunca ativou a verificação em duas etapas fala com o admin.
--
--   PAPEL crm_web: o banco não consegue conferir o código sozinho (o segredo
--   é cifrado com a chave da API), então as funções de recuperação só podem
--   ser chamadas pela API do site, com o papel crm_web. O crm_app (que fica
--   nos computadores, no programa desktop) NÃO tem acesso a elas.
--   crm_web herda tudo o que o crm_app pode. O configurar_banco.bat cria o
--   papel com senha e grava o acesso em Kairos_web/api/.env.
-- =====================================================================

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'crm_web') THEN
        CREATE ROLE crm_web NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;   -- o configurador dá LOGIN e senha
    END IF;
END $$;
ALTER ROLE crm_web INHERIT;
GRANT crm_app TO crm_web;

ALTER TABLE crm.usuarios
    ADD COLUMN senha_recuperada_em TIMESTAMPTZ,            -- última vez que a própria pessoa redefiniu
    ADD COLUMN senha_recuperada_vista BOOLEAN NOT NULL DEFAULT TRUE;   -- o admin já viu o aviso?

CREATE TABLE crm.recuperacoes_senha (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    usuario_id  BIGINT      NOT NULL REFERENCES crm.usuarios (id) ON DELETE CASCADE,
    token_hash  BYTEA       NOT NULL UNIQUE,
    origem      TEXT,
    criada_em   TIMESTAMPTZ NOT NULL DEFAULT now(),
    expira_em   TIMESTAMPTZ NOT NULL,
    usada_em    TIMESTAMPTZ
);

-- Passo 1: dados para a API conferir o código. Não revela se o login existe (mesma mensagem da senha).
CREATE FUNCTION crm.recuperacao_iniciar(p_login TEXT, p_origem TEXT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_login TEXT := lower(btrim(coalesce(p_login, '')));
    v_u crm.usuarios;
    v_m crm.usuarios_mfa;
    v_msg CONSTANT TEXT := 'Usuário ou código incorretos.';
BEGIN
    SELECT * INTO v_u FROM crm.usuarios WHERE login = v_login;
    IF NOT FOUND THEN
        PERFORM crm._auditar(NULL, left(v_login, 50), 'recuperacao_falhou',
                             jsonb_build_object('motivo', 'usuario_inexistente', 'origem', left(p_origem, 100)));
        RETURN jsonb_build_object('ok', FALSE, 'mensagem', v_msg);
    END IF;
    IF v_u.bloqueado_ate > now() THEN
        RETURN jsonb_build_object('ok', FALSE, 'mensagem',
            format('Muitas tentativas erradas. Tente de novo em %s min.',
                   ceil(extract(EPOCH FROM v_u.bloqueado_ate - now()) / 60)::INT));
    END IF;
    IF NOT v_u.ativo THEN
        RETURN jsonb_build_object('ok', FALSE, 'mensagem', 'Usuário desativado. Fale com o administrador.');
    END IF;
    SELECT * INTO v_m FROM crm.usuarios_mfa WHERE usuario_id = v_u.id;
    IF NOT FOUND THEN
        RETURN jsonb_build_object('ok', FALSE, 'mensagem',
            'Este usuário ainda não ativou a verificação em duas etapas. Fale com o administrador para redefinir a senha.');
    END IF;
    IF crm._fim_acesso(v_u.id) IS NULL THEN
        RETURN jsonb_build_object('ok', FALSE, 'mensagem', crm._msg_fora_horario());
    END IF;
    RETURN jsonb_build_object('ok', TRUE, 'usuario_id', v_u.id, 'login', v_u.login,
                              'segredo_cifrado', v_m.segredo_cifrado, 'ultimo_passo', v_m.ultimo_passo);
END $$;

-- Código errado: conta como senha errada (5 erros = bloqueio de 15 min, igual ao login).
CREATE FUNCTION crm.recuperacao_falhou(p_usuario BIGINT, p_origem TEXT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios;
BEGIN
    SELECT * INTO v_u FROM crm.usuarios WHERE id = p_usuario FOR UPDATE;
    IF NOT FOUND THEN RETURN; END IF;
    IF v_u.tentativas_falhas + 1 >= crm._param('max_tentativas') THEN
        UPDATE crm.usuarios SET tentativas_falhas = 0,
               bloqueado_ate = now() + make_interval(mins => crm._param('bloqueio_minutos'))
         WHERE id = v_u.id;
        PERFORM crm._auditar(v_u.id, v_u.login, 'usuario_bloqueado', jsonb_build_object('origem', left(p_origem, 100)));
    ELSE
        UPDATE crm.usuarios SET tentativas_falhas = tentativas_falhas + 1 WHERE id = v_u.id;
    END IF;
    PERFORM crm._auditar(v_u.id, v_u.login, 'recuperacao_falhou',
                         jsonb_build_object('motivo', 'codigo', 'origem', left(p_origem, 100)));
END $$;

-- Código certo: marca a janela do código como usada (não vale de novo) e devolve o tíquete (10 min).
CREATE FUNCTION crm.recuperacao_autorizar(p_usuario BIGINT, p_passo BIGINT, p_origem TEXT) RETURNS TEXT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios;
    v_token TEXT := encode(ext.gen_random_bytes(32), 'hex');
BEGIN
    SELECT * INTO v_u FROM crm.usuarios WHERE id = p_usuario;
    IF NOT FOUND OR NOT v_u.ativo OR v_u.bloqueado_ate > now() THEN
        PERFORM crm._erro('Não foi possível continuar. Comece de novo.');
    END IF;
    UPDATE crm.usuarios_mfa SET ultimo_passo = p_passo WHERE usuario_id = p_usuario AND ultimo_passo < p_passo;
    IF NOT FOUND THEN
        PERFORM crm._erro('Este código já foi usado. Espere o próximo código no app autenticador.');
    END IF;
    UPDATE crm.usuarios SET tentativas_falhas = 0 WHERE id = p_usuario;
    UPDATE crm.recuperacoes_senha SET usada_em = now() WHERE usuario_id = p_usuario AND usada_em IS NULL;
    INSERT INTO crm.recuperacoes_senha (usuario_id, token_hash, origem, expira_em)
    VALUES (p_usuario, ext.digest(v_token, 'sha256'), left(p_origem, 100), now() + INTERVAL '10 minutes');
    PERFORM crm._auditar(v_u.id, v_u.login, 'recuperacao_codigo_ok', jsonb_build_object('origem', left(p_origem, 100)));
    RETURN v_token;
END $$;

-- Passo final: nova senha. Derruba as sessões, esquece os dispositivos e avisa o admin.
CREATE FUNCTION crm.recuperacao_concluir(p_token TEXT, p_nova TEXT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_r crm.recuperacoes_senha;
    v_u crm.usuarios;
BEGIN
    SELECT * INTO v_r FROM crm.recuperacoes_senha
     WHERE token_hash = ext.digest(coalesce(p_token, ''), 'sha256') AND usada_em IS NULL AND expira_em > now()
     FOR UPDATE;
    IF NOT FOUND THEN
        PERFORM crm._erro('O tempo para criar a nova senha acabou. Comece de novo.');
    END IF;
    SELECT * INTO v_u FROM crm.usuarios WHERE id = v_r.usuario_id FOR UPDATE;
    IF NOT v_u.ativo THEN PERFORM crm._erro('Usuário desativado. Fale com o administrador.'); END IF;
    IF crm._fim_acesso(v_u.id) IS NULL THEN PERFORM crm._erro(crm._msg_fora_horario()); END IF;
    PERFORM crm._validar_senha(p_nova);
    IF v_u.senha_hash = ext.crypt(p_nova, v_u.senha_hash) THEN
        PERFORM crm._erro('A nova senha precisa ser diferente da atual.');
    END IF;
    UPDATE crm.recuperacoes_senha SET usada_em = now() WHERE id = v_r.id;
    UPDATE crm.usuarios
       SET senha_hash = crm._hash_senha(p_nova), senha_alterada_em = now(), trocar_senha = FALSE,
           tentativas_falhas = 0, bloqueado_ate = NULL,
           senha_recuperada_em = now(), senha_recuperada_vista = (login = 'admin')
     WHERE id = v_u.id;
    PERFORM crm._encerrar_sessoes(v_u.id);
    UPDATE crm.dispositivos_confiaveis SET revogado_em = now() WHERE usuario_id = v_u.id AND revogado_em IS NULL;
    PERFORM crm._auditar(v_u.id, v_u.login, 'senha_recuperada', jsonb_build_object('origem', v_r.origem));
    RETURN jsonb_build_object('ok', TRUE, 'nome', v_u.nome);
END $$;

-- Admin: quem redefiniu a própria senha e o admin ainda não viu.
CREATE FUNCTION crm.recuperacoes_avisos() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    PERFORM crm._exigir_tela('usuarios');
    RETURN coalesce((SELECT jsonb_agg(jsonb_build_object('id', id, 'nome', nome, 'login', login,
                                                         'em', senha_recuperada_em) ORDER BY senha_recuperada_em DESC)
                       FROM crm.usuarios WHERE NOT senha_recuperada_vista), '[]'::JSONB);
END $$;

CREATE FUNCTION crm.recuperacoes_avisos_vistos() RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_g crm.usuarios := crm._exigir_tela('usuarios');
BEGIN
    UPDATE crm.usuarios SET senha_recuperada_vista = TRUE WHERE NOT senha_recuperada_vista;
    PERFORM crm._auditar(v_g.id, v_g.login, 'recuperacoes_avisos_vistos');
END $$;

-- ------------------------------------------------------------- permissões
REVOKE ALL ON TABLE crm.recuperacoes_senha FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm.recuperacao_iniciar(TEXT, TEXT), crm.recuperacao_falhou(BIGINT, TEXT),
    crm.recuperacao_autorizar(BIGINT, BIGINT, TEXT), crm.recuperacao_concluir(TEXT, TEXT)
FROM PUBLIC, crm_app, crm_servico;
GRANT EXECUTE ON FUNCTION crm.recuperacao_iniciar(TEXT, TEXT), crm.recuperacao_falhou(BIGINT, TEXT),
    crm.recuperacao_autorizar(BIGINT, BIGINT, TEXT), crm.recuperacao_concluir(TEXT, TEXT)
TO crm_web;
GRANT EXECUTE ON FUNCTION crm.recuperacoes_avisos(), crm.recuperacoes_avisos_vistos() TO crm_app;
