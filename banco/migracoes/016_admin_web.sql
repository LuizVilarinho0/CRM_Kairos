-- =====================================================================
-- 016 - Administração pela web
--
--   O admin passa a cuidar de usuários e perfis também pelo site (as
--   funções já existem e exigem a tela "usuarios", que é só do admin).
--   Aqui só entra o que faltava: saber quem já ativou a verificação em
--   duas etapas (para mostrar na lista e zerar quando trocar de celular).
-- =====================================================================

CREATE FUNCTION crm.mfa_situacao() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    PERFORM crm._exigir_tela('usuarios');
    RETURN coalesce((SELECT jsonb_object_agg(usuario_id::TEXT, ativado_em) FROM crm.usuarios_mfa), '{}'::JSONB);
END $$;

GRANT EXECUTE ON FUNCTION crm.mfa_situacao() TO crm_app;
