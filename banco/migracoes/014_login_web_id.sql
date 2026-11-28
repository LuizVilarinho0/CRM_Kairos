-- =====================================================================
-- 014 - Correção do login da web
--
--   A 013 que foi aplicada saiu sem o id do usuário na resposta do
--   crm.login_web (a API usa o id para cifrar o segredo da verificação em
--   duas etapas). Sem ele, a entrada pela web falhava depois da senha.
-- =====================================================================

CREATE OR REPLACE FUNCTION crm.login_web(p_login TEXT, p_senha TEXT, p_origem TEXT) RETURNS JSONB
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
