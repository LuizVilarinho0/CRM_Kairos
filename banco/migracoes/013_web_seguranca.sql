-- =====================================================================
-- 013 - Segurança da versão web
--
--   * Senha: mínimo de 12 caracteres, letras e números, sem senhas óbvias
--     ("senha", "kairos", "123456", sequências e repetições).
--   * Sessão: além do limite de 12 h, termina depois de 60 min parada.
--   * Verificação em duas etapas (código do app autenticador), obrigatória
--     para TODOS na web:
--       - crm.login_web cria a sessão PENDENTE: ela não abre nenhuma tela
--         até o código ser conferido (crm.mfa_concluir);
--       - o segredo de cada pessoa fica CIFRADO no banco com uma chave que
--         só o servidor da API conhece (quem copiar o banco não gera códigos);
--       - o mesmo código não vale duas vezes (crm.mfa_registrar_uso);
--       - perdeu o celular: o admin zera (crm.mfa_redefinir) e a pessoa
--         cadastra de novo no próximo login.
-- =====================================================================

-- ------------------------------------------------------------- parâmetros
UPDATE crm.parametros SET valor = '12' WHERE chave = 'senha_min';
INSERT INTO crm.parametros VALUES ('sessao_ociosa_minutos', '60') ON CONFLICT (chave) DO NOTHING;

-- ------------------------------------------------------------- senha
CREATE OR REPLACE FUNCTION crm._validar_senha(p_senha TEXT) RETURNS VOID
LANGUAGE plpgsql SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_min INTEGER := crm._param('senha_min');
    v_baixa TEXT := lower(coalesce(p_senha, ''));
BEGIN
    IF p_senha IS NULL OR length(p_senha) < v_min THEN
        PERFORM crm._erro(format('A senha precisa ter pelo menos %s caracteres.', v_min));
    END IF;
    IF octet_length(p_senha) > 72 THEN
        PERFORM crm._erro('A senha pode ter no máximo 72 caracteres.');
    END IF;
    IF p_senha !~ '[A-Za-zÀ-ÿ]' OR p_senha !~ '[0-9]' THEN
        PERFORM crm._erro('A senha precisa ter letras e números.');
    END IF;
    -- senhas que aparecem em todo vazamento ou que qualquer um adivinha
    IF v_baixa ~ '(senha|password|passw0rd|kairos|aurora|admin|qwert|asdf|zxcv|abc123|123456|654321|102030|mudar|trocar|teste|brasil)'
       OR v_baixa ~ '(.)\1{3,}'                                   -- aaaa, 1111
       OR v_baixa ~ '(0123|1234|2345|3456|4567|5678|6789|abcd|bcde|cdef)' THEN
        PERFORM crm._erro('Senha fácil de adivinhar: evite nomes da empresa, "senha", sequências (1234, abcd) '
                          'e caracteres repetidos. Dica: use uma frase, ex.: "Cafe-com-leite-as-9h".');
    END IF;
END $$;

-- ------------------------------------------------------------- sessões: pendente de 2 etapas + inatividade
ALTER TABLE crm.sessoes ADD COLUMN mfa_pendente BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE crm.sessoes ADD COLUMN canal TEXT NOT NULL DEFAULT 'app' CHECK (canal IN ('app', 'web'));

-- Sessão da conexão atual (crm.token). p_pendente_ok: só as funções da verificação em 2 etapas aceitam
-- uma sessão que ainda não conferiu o código.
CREATE FUNCTION crm._sessao_atual(p_pendente_ok BOOLEAN) RETURNS crm.sessoes
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_token TEXT := nullif(current_setting('crm.token', TRUE), '');
    v_s crm.sessoes;
BEGIN
    IF v_token IS NULL THEN
        RAISE EXCEPTION USING ERRCODE = 'CRM02', MESSAGE = 'Sessão não iniciada. Entre novamente.';
    END IF;
    SELECT * INTO v_s FROM crm.sessoes
     WHERE token_hash = ext.digest(v_token, 'sha256') AND encerrada_em IS NULL AND expira_em > now()
     FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION USING ERRCODE = 'CRM02', MESSAGE = 'Sua sessão expirou. Entre novamente.';
    END IF;
    IF v_s.ultimo_uso < now() - make_interval(mins => crm._param('sessao_ociosa_minutos')) THEN
        RAISE EXCEPTION USING ERRCODE = 'CRM02',
            MESSAGE = 'Sua sessão terminou depois de 1 hora sem uso. Entre novamente.';
    END IF;
    IF v_s.mfa_pendente AND NOT p_pendente_ok THEN
        RAISE EXCEPTION USING ERRCODE = 'CRM02', MESSAGE = 'Confirme o código de verificação para entrar.';
    END IF;
    RETURN v_s;
END $$;

CREATE OR REPLACE FUNCTION crm._usuario_atual() RETURNS crm.usuarios
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_s crm.sessoes := crm._sessao_atual(FALSE);
    v_u crm.usuarios;
BEGIN
    SELECT * INTO v_u FROM crm.usuarios WHERE id = v_s.usuario_id;
    IF NOT v_u.ativo THEN
        RAISE EXCEPTION USING ERRCODE = 'CRM02', MESSAGE = 'Usuário desativado.';
    END IF;
    UPDATE crm.sessoes SET ultimo_uso = now() WHERE id = v_s.id;
    RETURN v_u;
END $$;

-- Login da web: confere a senha (mesmas regras, bloqueio e auditoria do crm.login) e deixa a sessão
-- PENDENTE da verificação em 2 etapas.
CREATE FUNCTION crm.login_web(p_login TEXT, p_senha TEXT, p_origem TEXT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    r JSONB := crm.login(p_login, p_senha, left('web ' || coalesce(p_origem, ''), 100));
    v_u crm.usuarios;
BEGIN
    IF NOT (r->>'ok')::BOOLEAN THEN
        RETURN r;
    END IF;
    UPDATE crm.sessoes SET mfa_pendente = TRUE, canal = 'web'
     WHERE token_hash = ext.digest(r->>'token', 'sha256');
    SELECT * INTO v_u FROM crm.usuarios WHERE id = (r->'usuario'->>'id')::BIGINT;
    RETURN jsonb_build_object('ok', TRUE, 'token', r->>'token',
                              'mfa_configurado', EXISTS (SELECT 1 FROM crm.usuarios_mfa WHERE usuario_id = v_u.id),
                              'usuario_id', v_u.id, 'login', v_u.login, 'nome', v_u.nome);
END $$;

-- ------------------------------------------------------------- verificação em 2 etapas
CREATE TABLE crm.usuarios_mfa (
    usuario_id       BIGINT      PRIMARY KEY REFERENCES crm.usuarios (id) ON DELETE CASCADE,
    segredo_cifrado  TEXT        NOT NULL CHECK (length(segredo_cifrado) BETWEEN 40 AND 400),
    ultimo_passo     BIGINT      NOT NULL DEFAULT 0,   -- janela de 30 s do último código aceito (anti-reuso)
    ativado_em       TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- O segredo cifrado da pessoa da sessão pendente (a API decifra e confere o código).
CREATE FUNCTION crm.mfa_segredo() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_s crm.sessoes := crm._sessao_atual(TRUE);
BEGIN
    RETURN (SELECT jsonb_build_object('segredo_cifrado', segredo_cifrado, 'ultimo_passo', ultimo_passo)
              FROM crm.usuarios_mfa WHERE usuario_id = v_s.usuario_id);
END $$;

-- Primeiro cadastro do app autenticador (só se ainda não tiver; trocar = o admin zera antes).
CREATE FUNCTION crm.mfa_definir(p_segredo_cifrado TEXT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_s crm.sessoes := crm._sessao_atual(TRUE);
    v_login TEXT := (SELECT login FROM crm.usuarios WHERE id = v_s.usuario_id);
BEGIN
    IF NOT v_s.mfa_pendente THEN PERFORM crm._erro('Verificação já concluída.'); END IF;
    INSERT INTO crm.usuarios_mfa (usuario_id, segredo_cifrado)
    VALUES (v_s.usuario_id, p_segredo_cifrado)
    ON CONFLICT (usuario_id) DO NOTHING;
    IF NOT FOUND THEN
        PERFORM crm._erro('A verificação em duas etapas já está cadastrada. Para trocar de celular, fale com o administrador.');
    END IF;
    PERFORM crm._auditar(v_s.usuario_id, v_login, 'mfa_cadastrado');
END $$;

-- Código aceito: guarda a janela usada (o mesmo código não entra duas vezes) e libera a sessão.
CREATE FUNCTION crm.mfa_concluir(p_passo BIGINT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_s crm.sessoes := crm._sessao_atual(TRUE);
    v_u crm.usuarios;
BEGIN
    UPDATE crm.usuarios_mfa SET ultimo_passo = p_passo
     WHERE usuario_id = v_s.usuario_id AND ultimo_passo < p_passo;
    IF NOT FOUND THEN
        PERFORM crm._erro('Este código já foi usado. Espere o próximo código no app autenticador.');
    END IF;
    UPDATE crm.sessoes SET mfa_pendente = FALSE, ultimo_uso = now() WHERE id = v_s.id;
    SELECT * INTO v_u FROM crm.usuarios WHERE id = v_s.usuario_id;
    PERFORM crm._auditar(v_u.id, v_u.login, 'mfa_ok', jsonb_build_object('maquina', v_s.maquina));
    RETURN crm._json_usuario(v_u);
END $$;

-- Código errado: registra (a API limita as tentativas; aqui fica a trilha de auditoria).
CREATE FUNCTION crm.mfa_falhou() RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_s crm.sessoes := crm._sessao_atual(TRUE);
BEGIN
    PERFORM crm._auditar(v_s.usuario_id, (SELECT login FROM crm.usuarios WHERE id = v_s.usuario_id),
                         'mfa_falhou', jsonb_build_object('maquina', v_s.maquina));
END $$;

-- Admin: zera a verificação de alguém (perdeu ou trocou de celular). Derruba as sessões da pessoa.
CREATE FUNCTION crm.mfa_redefinir(p_usuario BIGINT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_g crm.usuarios := crm._exigir_tela('usuarios');
BEGIN
    DELETE FROM crm.usuarios_mfa WHERE usuario_id = p_usuario;
    PERFORM crm._encerrar_sessoes(p_usuario);
    PERFORM crm._auditar(v_g.id, v_g.login, 'mfa_redefinido', jsonb_build_object('usuario', p_usuario));
END $$;

-- ------------------------------------------------------------- permissões
REVOKE ALL ON TABLE crm.usuarios_mfa FROM PUBLIC, crm_app, crm_servico;
REVOKE ALL ON FUNCTION crm._sessao_atual(BOOLEAN) FROM PUBLIC, crm_app, crm_servico;
GRANT EXECUTE ON FUNCTION
    crm.login_web(TEXT, TEXT, TEXT), crm.mfa_segredo(), crm.mfa_definir(TEXT), crm.mfa_concluir(BIGINT),
    crm.mfa_falhou(), crm.mfa_redefinir(BIGINT)
TO crm_app;
