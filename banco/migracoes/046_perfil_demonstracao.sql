-- =====================================================================
-- 046 - Perfil "Demonstração" (site aberto para apresentar o Kairos)
--
--   Quem está num perfil marcado como demonstração:
--     * entra só com usuário e senha (sem a verificação em duas etapas);
--     * entra a qualquer dia e hora (sem o horário de expediente);
--     * não troca a senha nem é obrigado a trocar no primeiro acesso
--       (a senha é a mesma para todos os visitantes). Só o admin troca.
--   O perfil "Demonstração" já vem criado, com as telas de gestor (vê a
--   empresa toda), menos a Consulta SPC (cada consulta tem custo).
--   Para tirar o modo demonstração: mova as pessoas para outro perfil.
-- =====================================================================

ALTER TABLE crm.perfis ADD COLUMN demonstracao BOOLEAN NOT NULL DEFAULT FALSE;

INSERT INTO crm.perfis (nome, tipo, telas, cor, demonstracao)
SELECT 'Demonstração', 'gestor', array_remove(crm._telas_do_perfil('gestor'), 'spc'), '#D9A23F', TRUE
 WHERE NOT EXISTS (SELECT 1 FROM crm.perfis WHERE lower(btrim(nome)) = 'demonstração');
UPDATE crm.perfis SET demonstracao = TRUE WHERE lower(btrim(nome)) = 'demonstração' AND sistema IS NULL;

CREATE FUNCTION crm._demonstracao(p_usuario BIGINT) RETURNS BOOLEAN
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT coalesce((SELECT p.demonstracao FROM crm.usuarios u JOIN crm.perfis p ON p.id = u.perfil_id
                      WHERE u.id = p_usuario AND u.login <> 'admin'), FALSE)
$$;

-- quem entra no perfil de demonstração não fica preso à troca de senha do primeiro acesso
CREATE FUNCTION crm._usuario_demonstracao() RETURNS TRIGGER
LANGUAGE plpgsql SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    IF NEW.login <> 'admin' AND (SELECT demonstracao FROM crm.perfis WHERE id = NEW.perfil_id) THEN
        NEW.trocar_senha := FALSE;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER usuarios_demonstracao BEFORE INSERT OR UPDATE ON crm.usuarios
    FOR EACH ROW EXECUTE FUNCTION crm._usuario_demonstracao();

-- ------------------------------------------------------------- horário: demonstração = sem limite
ALTER FUNCTION crm._fim_acesso(BIGINT) RENAME TO _fim_acesso_expediente;
REVOKE ALL ON FUNCTION crm._fim_acesso_expediente(BIGINT) FROM PUBLIC, crm_app;

CREATE FUNCTION crm._fim_acesso(p_usuario BIGINT) RETURNS TIMESTAMPTZ
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT CASE WHEN crm._demonstracao(p_usuario) THEN 'infinity'::TIMESTAMPTZ
                ELSE crm._fim_acesso_expediente(p_usuario) END
$$;

-- ------------------------------------------------------------- login da web: demonstração = sem 2 etapas
CREATE OR REPLACE FUNCTION crm.login_web(p_login TEXT, p_senha TEXT, p_origem TEXT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    r JSONB := crm.login(p_login, p_senha, left('web ' || coalesce(p_origem, ''), 100));
    v_u crm.usuarios;
    v_demo BOOLEAN;
BEGIN
    IF NOT (r->>'ok')::BOOLEAN THEN
        RETURN r;
    END IF;
    SELECT * INTO v_u FROM crm.usuarios WHERE id = (r->'usuario'->>'id')::BIGINT;
    v_demo := crm._demonstracao(v_u.id);
    UPDATE crm.sessoes SET mfa_pendente = NOT v_demo, canal = 'web'
     WHERE token_hash = ext.digest(r->>'token', 'sha256');
    RETURN jsonb_build_object('ok', TRUE, 'token', r->>'token', 'demonstracao', v_demo,
                              'mfa_configurado', EXISTS (SELECT 1 FROM crm.usuarios_mfa WHERE usuario_id = v_u.id),
                              'usuario_id', v_u.id, 'login', v_u.login, 'nome', v_u.nome);
END $$;

-- ------------------------------------------------------------- senha: visitante não troca
ALTER FUNCTION crm.trocar_senha(TEXT, TEXT) RENAME TO _trocar_senha;
REVOKE ALL ON FUNCTION crm._trocar_senha(TEXT, TEXT) FROM PUBLIC, crm_app;

CREATE FUNCTION crm.trocar_senha(p_atual TEXT, p_nova TEXT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    IF crm._demonstracao((crm._usuario_atual()).id) THEN
        PERFORM crm._erro('Na demonstração a senha não pode ser trocada.');
    END IF;
    PERFORM crm._trocar_senha(p_atual, p_nova);
END $$;

REVOKE ALL ON FUNCTION crm._demonstracao(BIGINT), crm._usuario_demonstracao(),
                       crm._fim_acesso(BIGINT) FROM PUBLIC, crm_app;
REVOKE ALL ON FUNCTION crm.trocar_senha(TEXT, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION crm.trocar_senha(TEXT, TEXT) TO crm_app;
