-- =====================================================================
-- 005 - Nome do perfil
--
--   * O admin pode dar um nome ao perfil de quem não é vendedor
--     (ex.: "Financeiro", "Diretor"). Vazio = "Gestor" ("Administrador"
--     na conta admin).
--   * Vendedor é sempre "Vendedor": o nome do perfil não muda (só o nome
--     da pessoa).
-- =====================================================================

ALTER TABLE crm.usuarios ADD COLUMN nome_perfil TEXT
    CHECK (nome_perfil IS NULL OR length(btrim(nome_perfil)) BETWEEN 1 AND 40);

-- Nome do perfil que aparece no app
CREATE FUNCTION crm._nome_perfil(v_u crm.usuarios) RETURNS TEXT
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE WHEN v_u.perfil = 'vendedor' THEN 'Vendedor'
                ELSE coalesce(v_u.nome_perfil, CASE WHEN v_u.login = 'admin' THEN 'Administrador' ELSE 'Gestor' END)
           END
$$;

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
                              'nome_perfil', crm._nome_perfil(v_u))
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
                   'telas_personalizadas', u.telas IS NOT NULL AND u.login <> 'admin',
                   'admin', u.login = 'admin',
                   'nome_perfil', crm._nome_perfil(u),
                   'nome_perfil_proprio', u.nome_perfil)
               ORDER BY u.login <> 'admin', u.perfil, u.nome)
          FROM crm.usuarios u LEFT JOIN crm.vendedores v ON v.id = u.vendedor_id), '[]'::JSONB);
END $$;

-- Cria (p_id NULL) ou altera um usuário.
-- p_dados: {nome, login, perfil, nome_perfil, vendedor_id, telas: [..] ou null (= padrão), senha (só ao criar)}
CREATE OR REPLACE FUNCTION crm.usuario_salvar(p_id BIGINT, p_dados JSONB) RETURNS BIGINT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_g crm.usuarios := crm._exigir_tela('usuarios');
    v_atual crm.usuarios;
    v_nome TEXT := btrim(coalesce(p_dados->>'nome', ''));
    v_login TEXT := lower(btrim(coalesce(p_dados->>'login', '')));
    v_perfil TEXT := coalesce(p_dados->>'perfil', 'vendedor');
    v_nome_perfil TEXT := nullif(btrim(coalesce(p_dados->>'nome_perfil', '')), '');
    v_vend BIGINT := nullif(p_dados->>'vendedor_id', '')::BIGINT;
    v_telas TEXT[];
    v_id BIGINT;
BEGIN
    IF v_nome = '' OR length(v_nome) > 100 THEN
        PERFORM crm._erro('Informe o nome (até 100 caracteres).');
    END IF;
    IF length(v_nome_perfil) > 40 THEN
        PERFORM crm._erro('O nome do perfil pode ter no máximo 40 caracteres.');
    END IF;

    IF p_id IS NOT NULL THEN
        SELECT * INTO v_atual FROM crm.usuarios WHERE id = p_id FOR UPDATE;
        IF NOT FOUND THEN PERFORM crm._erro('Usuário não encontrado.'); END IF;
        -- o admin e a própria conta: só o nome (e o nome do perfil) mudam;
        -- ninguém tira o próprio acesso sem querer
        IF v_atual.login = 'admin' OR v_atual.id = v_g.id THEN
            UPDATE crm.usuarios
               SET nome = v_nome,
                   nome_perfil = CASE WHEN perfil = 'gestor' THEN v_nome_perfil END
             WHERE id = p_id;
            PERFORM crm._auditar(v_g.id, v_g.login, 'usuario_alterado',
                                 jsonb_build_object('id', p_id, 'nome', v_nome, 'nome_perfil', v_nome_perfil));
            RETURN p_id;
        END IF;
    END IF;

    IF v_perfil NOT IN ('gestor', 'vendedor') THEN
        PERFORM crm._erro('Perfil inválido.');
    END IF;
    IF v_perfil = 'vendedor' THEN
        v_nome_perfil := NULL;   -- vendedor é sempre "Vendedor"
    END IF;
    IF v_login !~ '^[a-z0-9._-]{3,50}$' THEN
        PERFORM crm._erro('Usuário (login) inválido: 3 a 50 caracteres entre letras sem acento, números, ponto, hífen ou _.');
    END IF;
    IF EXISTS (SELECT 1 FROM crm.usuarios WHERE login = v_login AND id IS DISTINCT FROM p_id) THEN
        PERFORM crm._erro(format('O usuário (login) "%s" já existe.', v_login));
    END IF;

    IF jsonb_typeof(p_dados->'telas') = 'array' THEN
        v_telas := ARRAY(SELECT DISTINCT t FROM jsonb_array_elements_text(p_dados->'telas') t
                          WHERE t = ANY (crm._telas_do_perfil(v_perfil)));
        IF cardinality(v_telas) = 0 THEN
            PERFORM crm._erro('Marque pelo menos uma tela.');
        END IF;
        IF v_telas @> crm._telas_do_perfil(v_perfil) THEN
            v_telas := NULL;   -- todas marcadas = padrão do perfil
        END IF;
    END IF;

    IF v_perfil = 'vendedor' THEN
        IF v_vend IS NULL OR NOT EXISTS (SELECT 1 FROM crm.vendedores
                                          WHERE id = v_vend AND (ativo OR v_vend = v_atual.vendedor_id)) THEN
            PERFORM crm._erro('Escolha a carteira (vendedor do ERP) deste usuário.');
        END IF;
        IF EXISTS (SELECT 1 FROM crm.usuarios WHERE perfil = 'vendedor' AND vendedor_id = v_vend
                                                  AND id IS DISTINCT FROM p_id) THEN
            PERFORM crm._erro(format('A carteira de %s já está ligada a outro usuário.',
                                     (SELECT nome FROM crm.vendedores WHERE id = v_vend)));
        END IF;
    ELSE
        v_vend := NULL;
    END IF;

    IF p_id IS NULL THEN
        PERFORM crm._validar_senha(p_dados->>'senha');
        INSERT INTO crm.usuarios (login, nome, perfil, nome_perfil, senha_hash, criado_por, vendedor_id, telas)
        VALUES (v_login, v_nome, v_perfil, v_nome_perfil, crm._hash_senha(p_dados->>'senha'), v_g.id, v_vend, v_telas)
        RETURNING id INTO v_id;
        PERFORM crm._auditar(v_g.id, v_g.login, 'usuario_criado',
                             jsonb_build_object('id', v_id, 'login', v_login, 'nome', v_nome, 'perfil', v_perfil,
                                                'nome_perfil', v_nome_perfil, 'vendedor_id', v_vend,
                                                'telas', v_telas));
        RETURN v_id;
    END IF;

    UPDATE crm.usuarios SET nome = v_nome, login = v_login, perfil = v_perfil, nome_perfil = v_nome_perfil,
           vendedor_id = v_vend, telas = v_telas,
           pode_consultar_spc = pode_consultar_spc AND v_perfil = 'vendedor'
     WHERE id = p_id;
    -- mudou o que a pessoa pode ver: ela entra de novo para o app montar o menu certo
    IF v_login <> v_atual.login OR v_perfil <> v_atual.perfil
       OR v_vend IS DISTINCT FROM v_atual.vendedor_id OR v_telas IS DISTINCT FROM v_atual.telas THEN
        PERFORM crm._encerrar_sessoes(p_id);
    END IF;
    PERFORM crm._auditar(v_g.id, v_g.login, 'usuario_alterado',
                         jsonb_build_object('id', p_id, 'login', v_login, 'nome', v_nome, 'perfil', v_perfil,
                                            'nome_perfil', v_nome_perfil, 'vendedor_id', v_vend,
                                            'telas', v_telas));
    RETURN p_id;
END $$;

REVOKE ALL ON FUNCTION crm._nome_perfil(crm.usuarios) FROM PUBLIC, crm_app, crm_servico;
