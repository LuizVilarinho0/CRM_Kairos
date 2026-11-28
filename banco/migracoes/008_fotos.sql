-- =====================================================================
-- 008 - Foto do usuário
--
--   * Cada usuário pode ter uma foto pequena (o app recorta em quadrado e
--     reduz para ~200 px em JPEG antes de enviar; aqui o limite é 300 KB).
--   * Qualquer usuário troca a PRÓPRIA foto. O admin (tela "usuarios")
--     troca a de qualquer um. O resto do cadastro continua só com o admin.
-- =====================================================================

ALTER TABLE crm.usuarios ADD COLUMN foto BYTEA
    CHECK (foto IS NULL OR octet_length(foto) <= 300000);

CREATE OR REPLACE FUNCTION crm._json_usuario(v_u crm.usuarios) RETURNS JSONB
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT jsonb_build_object('id', v_u.id, 'login', v_u.login, 'nome', v_u.nome,
                              'perfil', v_u.perfil, 'trocar_senha', v_u.trocar_senha,
                              'pode_consultar_spc', v_u.perfil = 'gestor' OR v_u.pode_consultar_spc,
                              'vendedor_id', v_u.vendedor_id,
                              'vendedor_ativo', v_u.perfil = 'gestor' OR EXISTS (
                                  SELECT 1 FROM crm.vendedores WHERE id = v_u.vendedor_id AND ativo),
                              'telas', to_jsonb(crm._telas(v_u)),
                              'admin', v_u.login = 'admin',
                              'perfil_id', v_u.perfil_id,
                              'nome_perfil', crm._nome_perfil(v_u),
                              'cor_perfil', crm._cor_perfil(v_u),
                              'foto', encode(v_u.foto, 'base64'))
$$;

CREATE OR REPLACE FUNCTION crm.usuarios_listar() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    PERFORM crm._exigir_tela('usuarios');
    RETURN coalesce((
        SELECT jsonb_agg(jsonb_build_object(
                   'id', u.id, 'login', u.login, 'nome', u.nome, 'perfil', u.perfil, 'ativo', u.ativo,
                   'trocar_senha', u.trocar_senha,
                   'bloqueado', coalesce(u.bloqueado_ate > now(), FALSE),
                   'ultimo_acesso', u.ultimo_acesso,
                   'pode_consultar_spc', u.perfil = 'gestor' OR u.pode_consultar_spc,
                   'vendedor_id', u.vendedor_id,
                   'vendedor', v.nome,
                   'vendedor_ativo', u.perfil = 'gestor' OR coalesce(v.ativo, FALSE),
                   'telas', to_jsonb(crm._telas(u)),
                   'admin', u.login = 'admin',
                   'perfil_id', u.perfil_id,
                   'nome_perfil', crm._nome_perfil(u),
                   'cor_perfil', crm._cor_perfil(u),
                   'foto', encode(u.foto, 'base64'))
               ORDER BY u.login <> 'admin', u.perfil, u.nome)
          FROM crm.usuarios u LEFT JOIN crm.vendedores v ON v.id = u.vendedor_id), '[]'::JSONB);
END $$;

-- Define (ou tira, com p_foto NULL) a foto de um usuário. p_foto: JPEG ou PNG em base64.
-- A própria foto: qualquer usuário. A de outra pessoa: só quem administra usuários (o admin).
CREATE FUNCTION crm.usuario_foto_definir(p_id BIGINT, p_foto TEXT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_bin BYTEA;
BEGIN
    IF p_id IS DISTINCT FROM v_u.id AND NOT 'usuarios' = ANY (crm._telas(v_u)) THEN
        PERFORM crm._erro('Você só pode trocar a sua própria foto.');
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
        IF NOT (substring(v_bin FROM 1 FOR 3) = '\xFFD8FF'::BYTEA
                OR substring(v_bin FROM 1 FOR 4) = '\x89504E47'::BYTEA) THEN
            PERFORM crm._erro('A foto precisa ser JPEG ou PNG.');
        END IF;
    END IF;
    UPDATE crm.usuarios SET foto = v_bin WHERE id = p_id;
    IF NOT FOUND THEN PERFORM crm._erro('Usuário não encontrado.'); END IF;
    PERFORM crm._auditar(v_u.id, v_u.login, CASE WHEN v_bin IS NULL THEN 'foto_removida' ELSE 'foto_alterada' END,
                         jsonb_build_object('id', p_id));
END $$;

GRANT EXECUTE ON FUNCTION crm.usuario_foto_definir(BIGINT, TEXT) TO crm_app;
