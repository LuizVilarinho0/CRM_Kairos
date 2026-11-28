-- =====================================================================
-- 006 - Perfis de acesso
--
--   O admin cria perfis (ex.: "Financeiro") com:
--     * nome,
--     * tipo de acesso: 'vendedor' (vê só a carteira ligada ao usuário)
--       ou 'gestor' (vê a empresa toda),
--     * telas que o perfil abre.
--   Cada usuário recebe um perfil; as telas vêm do perfil.
--
--   Perfis fixos (sistema): "Administrador" (só a conta admin; todas as
--   telas) e "Vendedor" (padrão dos vendedores). Não mudam de nome nem
--   de telas e não podem ser excluídos.
--
--   Substitui as telas e o nome de perfil por usuário (004/005): quem
--   tinha algo personalizado ganha um perfil com essas mesmas opções.
-- =====================================================================

CREATE TABLE crm.perfis (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nome        TEXT        NOT NULL CHECK (length(btrim(nome)) BETWEEN 1 AND 40),
    tipo        TEXT        NOT NULL CHECK (tipo IN ('gestor', 'vendedor')),
    telas       TEXT[]      NOT NULL,
    sistema     TEXT        UNIQUE CHECK (sistema IN ('admin', 'vendedor')),  -- perfis fixos
    criado_em   TIMESTAMPTZ NOT NULL DEFAULT now(),
    criado_por  BIGINT      REFERENCES crm.usuarios (id)
);
CREATE UNIQUE INDEX perfis_nome ON crm.perfis (lower(btrim(nome)));

ALTER TABLE crm.usuarios ADD COLUMN perfil_id BIGINT REFERENCES crm.perfis (id);

-- Telas que cada tipo pode ter (na ordem do menu). "usuarios" não entra: é só do admin.
CREATE OR REPLACE FUNCTION crm._telas_do_perfil(p_perfil TEXT) RETURNS TEXT[]
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE WHEN p_perfil = 'gestor'
        THEN ARRAY['dashboard', 'relatorio', 'ultimas', 'carteira', 'oportunidades', 'campanhas', 'metas', 'spc']
        ELSE ARRAY['dashboard', 'relatorio', 'ultimas', 'carteira', 'oportunidades', 'campanhas'] END
$$;

-- ------------------------------------------------------------- perfis iniciais e migração dos usuários
INSERT INTO crm.perfis (nome, tipo, telas, sistema) VALUES
    ('Administrador', 'gestor',
     ARRAY['dashboard', 'relatorio', 'ultimas', 'carteira', 'oportunidades', 'campanhas', 'metas', 'usuarios', 'spc'],
     'admin'),
    ('Vendedor', 'vendedor', crm._telas_do_perfil('vendedor'), 'vendedor'),
    ('Gestor', 'gestor', crm._telas_do_perfil('gestor'), NULL);

UPDATE crm.usuarios SET perfil_id = (SELECT id FROM crm.perfis WHERE sistema = 'admin') WHERE login = 'admin';
UPDATE crm.usuarios SET perfil_id = (SELECT id FROM crm.perfis WHERE sistema = 'vendedor')
 WHERE perfil = 'vendedor' AND telas IS NULL;
UPDATE crm.usuarios SET perfil_id = (SELECT id FROM crm.perfis WHERE nome = 'Gestor' AND sistema IS NULL)
 WHERE perfil = 'gestor' AND login <> 'admin' AND telas IS NULL AND nome_perfil IS NULL;

-- quem tinha telas ou nome de perfil próprios ganha um perfil com as mesmas opções
DO $$
DECLARE
    r RECORD;
    v_base TEXT;
    v_nome TEXT;
    v_n INTEGER;
    v_id BIGINT;
BEGIN
    FOR r IN SELECT DISTINCT perfil, nome_perfil,
                    coalesce(telas, crm._telas_do_perfil(perfil)) AS telas
               FROM crm.usuarios WHERE perfil_id IS NULL
    LOOP
        v_base := coalesce(r.nome_perfil, CASE WHEN r.perfil = 'vendedor' THEN 'Vendedor' ELSE 'Gestor' END);
        v_nome := v_base;
        v_n := 1;
        WHILE EXISTS (SELECT 1 FROM crm.perfis WHERE lower(nome) = lower(v_nome)) LOOP
            v_n := v_n + 1;
            v_nome := left(v_base, 34) || ' (' || v_n || ')';
        END LOOP;
        INSERT INTO crm.perfis (nome, tipo, telas) VALUES (v_nome, r.perfil, r.telas) RETURNING id INTO v_id;
        UPDATE crm.usuarios SET perfil_id = v_id
         WHERE perfil_id IS NULL AND perfil = r.perfil AND nome_perfil IS NOT DISTINCT FROM r.nome_perfil
           AND coalesce(telas, crm._telas_do_perfil(perfil)) = r.telas;
    END LOOP;
END $$;

-- ------------------------------------------------------------- telas e nome do perfil do usuário
CREATE OR REPLACE FUNCTION crm._telas(v_u crm.usuarios) RETURNS TEXT[]
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT CASE
        WHEN v_u.login = 'admin'
            THEN ARRAY['dashboard', 'relatorio', 'ultimas', 'carteira', 'oportunidades', 'campanhas',
                       'metas', 'usuarios', 'spc']
        ELSE coalesce((
            SELECT ARRAY(SELECT t.tela
                           FROM unnest(crm._telas_do_perfil(v_u.perfil)) WITH ORDINALITY AS t (tela, ordem)
                          WHERE t.tela = ANY (p.telas)
                          ORDER BY t.ordem)
              FROM crm.perfis p WHERE p.id = v_u.perfil_id), crm._telas_do_perfil(v_u.perfil))
    END
$$;

-- assinatura antiga (005) usava a coluna nome_perfil, que sai abaixo
DROP FUNCTION crm._nome_perfil(crm.usuarios);
CREATE FUNCTION crm._nome_perfil(v_u crm.usuarios) RETURNS TEXT
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT coalesce((SELECT nome FROM crm.perfis WHERE id = v_u.perfil_id),
                    CASE WHEN v_u.perfil = 'vendedor' THEN 'Vendedor' ELSE 'Gestor' END)
$$;

ALTER TABLE crm.usuarios DROP COLUMN telas;
ALTER TABLE crm.usuarios DROP COLUMN nome_perfil;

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
                              'nome_perfil', crm._nome_perfil(v_u))
$$;

-- ------------------------------------------------------------- perfis (só o admin)
CREATE FUNCTION crm.perfis_listar() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    PERFORM crm._exigir_tela('usuarios');
    RETURN coalesce((
        SELECT jsonb_agg(jsonb_build_object(
                   'id', p.id, 'nome', p.nome, 'tipo', p.tipo, 'sistema', p.sistema,
                   'telas', to_jsonb(ARRAY(SELECT t.tela
                                             FROM unnest(CASE WHEN p.sistema = 'admin' THEN p.telas
                                                              ELSE crm._telas_do_perfil(p.tipo) END)
                                                  WITH ORDINALITY AS t (tela, ordem)
                                            WHERE t.tela = ANY (p.telas) ORDER BY t.ordem)),
                   'usuarios', (SELECT count(*) FROM crm.usuarios u WHERE u.perfil_id = p.id))
               ORDER BY p.sistema IS NULL, p.sistema, lower(p.nome))
          FROM crm.perfis p), '[]'::JSONB);
END $$;

-- Cria (p_id NULL) ou altera um perfil. p_dados: {nome, tipo, telas: [..]}
CREATE FUNCTION crm.perfil_salvar(p_id BIGINT, p_dados JSONB) RETURNS BIGINT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_g crm.usuarios := crm._exigir_tela('usuarios');
    v_atual crm.perfis;
    v_nome TEXT := btrim(coalesce(p_dados->>'nome', ''));
    v_tipo TEXT := coalesce(p_dados->>'tipo', 'gestor');
    v_telas TEXT[];
    v_id BIGINT;
BEGIN
    IF v_nome = '' OR length(v_nome) > 40 THEN
        PERFORM crm._erro('Informe o nome do perfil (até 40 caracteres).');
    END IF;
    IF v_tipo NOT IN ('gestor', 'vendedor') THEN
        PERFORM crm._erro('Tipo de acesso inválido.');
    END IF;
    IF jsonb_typeof(p_dados->'telas') <> 'array' THEN
        PERFORM crm._erro('Marque as telas do perfil.');
    END IF;
    v_telas := ARRAY(SELECT t.tela
                       FROM unnest(crm._telas_do_perfil(v_tipo)) WITH ORDINALITY AS t (tela, ordem)
                      WHERE t.tela IN (SELECT jsonb_array_elements_text(p_dados->'telas'))
                      ORDER BY t.ordem);
    IF cardinality(v_telas) = 0 THEN
        PERFORM crm._erro('Marque pelo menos uma tela.');
    END IF;
    IF EXISTS (SELECT 1 FROM crm.perfis WHERE lower(btrim(nome)) = lower(v_nome) AND id IS DISTINCT FROM p_id) THEN
        PERFORM crm._erro(format('Já existe um perfil chamado "%s".', v_nome));
    END IF;

    IF p_id IS NULL THEN
        INSERT INTO crm.perfis (nome, tipo, telas, criado_por) VALUES (v_nome, v_tipo, v_telas, v_g.id)
        RETURNING id INTO v_id;
        PERFORM crm._auditar(v_g.id, v_g.login, 'perfil_criado',
                             jsonb_build_object('id', v_id, 'nome', v_nome, 'tipo', v_tipo, 'telas', v_telas));
        RETURN v_id;
    END IF;

    SELECT * INTO v_atual FROM crm.perfis WHERE id = p_id FOR UPDATE;
    IF NOT FOUND THEN PERFORM crm._erro('Perfil não encontrado.'); END IF;
    IF v_atual.sistema IS NOT NULL THEN
        PERFORM crm._erro(format('O perfil "%s" é padrão do sistema e não pode ser alterado.', v_atual.nome));
    END IF;
    IF v_tipo <> v_atual.tipo AND EXISTS (SELECT 1 FROM crm.usuarios WHERE perfil_id = p_id) THEN
        PERFORM crm._erro('Este perfil já tem usuários: o tipo de acesso não pode mudar. '
                          'Crie outro perfil e passe os usuários para ele.');
    END IF;
    UPDATE crm.perfis SET nome = v_nome, tipo = v_tipo, telas = v_telas WHERE id = p_id;
    -- quem usa o perfil entra de novo para o menu mostrar as telas novas
    IF v_telas IS DISTINCT FROM v_atual.telas THEN
        PERFORM crm._encerrar_sessoes(u.id) FROM crm.usuarios u WHERE u.perfil_id = p_id AND u.id <> v_g.id;
    END IF;
    PERFORM crm._auditar(v_g.id, v_g.login, 'perfil_alterado',
                         jsonb_build_object('id', p_id, 'nome', v_nome, 'tipo', v_tipo, 'telas', v_telas));
    RETURN p_id;
END $$;

CREATE FUNCTION crm.perfil_excluir(p_id BIGINT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_g crm.usuarios := crm._exigir_tela('usuarios');
    v_p crm.perfis;
    v_n INTEGER;
BEGIN
    SELECT * INTO v_p FROM crm.perfis WHERE id = p_id FOR UPDATE;
    IF NOT FOUND THEN PERFORM crm._erro('Perfil não encontrado.'); END IF;
    IF v_p.sistema IS NOT NULL THEN
        PERFORM crm._erro(format('O perfil "%s" é padrão do sistema e não pode ser excluído.', v_p.nome));
    END IF;
    SELECT count(*) INTO v_n FROM crm.usuarios WHERE perfil_id = p_id;
    IF v_n > 0 THEN
        PERFORM crm._erro(format('O perfil "%s" tem %s usuário(s). Passe-os para outro perfil antes de excluir.',
                                 v_p.nome, v_n));
    END IF;
    DELETE FROM crm.perfis WHERE id = p_id;
    PERFORM crm._auditar(v_g.id, v_g.login, 'perfil_excluido', jsonb_build_object('id', p_id, 'nome', v_p.nome));
END $$;

-- ------------------------------------------------------------- usuários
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
                   'nome_perfil', crm._nome_perfil(u))
               ORDER BY u.login <> 'admin', u.perfil, u.nome)
          FROM crm.usuarios u LEFT JOIN crm.vendedores v ON v.id = u.vendedor_id), '[]'::JSONB);
END $$;

-- Cria (p_id NULL) ou altera um usuário.
-- p_dados: {nome, login, perfil_id, vendedor_id, senha (só ao criar)}
CREATE OR REPLACE FUNCTION crm.usuario_salvar(p_id BIGINT, p_dados JSONB) RETURNS BIGINT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_g crm.usuarios := crm._exigir_tela('usuarios');
    v_atual crm.usuarios;
    v_p crm.perfis;
    v_nome TEXT := btrim(coalesce(p_dados->>'nome', ''));
    v_login TEXT := lower(btrim(coalesce(p_dados->>'login', '')));
    v_vend BIGINT := nullif(p_dados->>'vendedor_id', '')::BIGINT;
    v_id BIGINT;
BEGIN
    IF v_nome = '' OR length(v_nome) > 100 THEN
        PERFORM crm._erro('Informe o nome (até 100 caracteres).');
    END IF;

    IF p_id IS NOT NULL THEN
        SELECT * INTO v_atual FROM crm.usuarios WHERE id = p_id FOR UPDATE;
        IF NOT FOUND THEN PERFORM crm._erro('Usuário não encontrado.'); END IF;
        -- o admin e a própria conta: só o nome muda (ninguém tira o próprio acesso sem querer)
        IF v_atual.login = 'admin' OR v_atual.id = v_g.id THEN
            UPDATE crm.usuarios SET nome = v_nome WHERE id = p_id;
            PERFORM crm._auditar(v_g.id, v_g.login, 'usuario_alterado', jsonb_build_object('id', p_id, 'nome', v_nome));
            RETURN p_id;
        END IF;
    END IF;

    SELECT * INTO v_p FROM crm.perfis WHERE id = nullif(p_dados->>'perfil_id', '')::BIGINT;
    IF NOT FOUND THEN
        PERFORM crm._erro('Escolha o perfil do usuário.');
    END IF;
    IF v_p.sistema = 'admin' THEN
        PERFORM crm._erro('O perfil Administrador é só da conta admin.');
    END IF;
    IF v_login !~ '^[a-z0-9._-]{3,50}$' THEN
        PERFORM crm._erro('Usuário (login) inválido: 3 a 50 caracteres entre letras sem acento, números, ponto, hífen ou _.');
    END IF;
    IF EXISTS (SELECT 1 FROM crm.usuarios WHERE login = v_login AND id IS DISTINCT FROM p_id) THEN
        PERFORM crm._erro(format('O usuário (login) "%s" já existe.', v_login));
    END IF;

    IF v_p.tipo = 'vendedor' THEN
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
        INSERT INTO crm.usuarios (login, nome, perfil, perfil_id, senha_hash, criado_por, vendedor_id)
        VALUES (v_login, v_nome, v_p.tipo, v_p.id, crm._hash_senha(p_dados->>'senha'), v_g.id, v_vend)
        RETURNING id INTO v_id;
        PERFORM crm._auditar(v_g.id, v_g.login, 'usuario_criado',
                             jsonb_build_object('id', v_id, 'login', v_login, 'nome', v_nome,
                                                'perfil', v_p.nome, 'vendedor_id', v_vend));
        RETURN v_id;
    END IF;

    UPDATE crm.usuarios SET nome = v_nome, login = v_login, perfil = v_p.tipo, perfil_id = v_p.id,
           vendedor_id = v_vend,
           pode_consultar_spc = pode_consultar_spc AND v_p.tipo = 'vendedor'
     WHERE id = p_id;
    -- mudou o que a pessoa pode ver: ela entra de novo para o app montar o menu certo
    IF v_login <> v_atual.login OR v_p.id IS DISTINCT FROM v_atual.perfil_id
       OR v_vend IS DISTINCT FROM v_atual.vendedor_id THEN
        PERFORM crm._encerrar_sessoes(p_id);
    END IF;
    PERFORM crm._auditar(v_g.id, v_g.login, 'usuario_alterado',
                         jsonb_build_object('id', p_id, 'login', v_login, 'nome', v_nome,
                                            'perfil', v_p.nome, 'vendedor_id', v_vend));
    RETURN p_id;
END $$;

-- ------------------------------------------------------------- permissões
REVOKE ALL ON TABLE crm.perfis FROM PUBLIC, crm_app, crm_servico;
REVOKE ALL ON FUNCTION crm._nome_perfil(crm.usuarios), crm._telas(crm.usuarios), crm._telas_do_perfil(TEXT)
    FROM PUBLIC, crm_app, crm_servico;
GRANT EXECUTE ON FUNCTION crm.perfis_listar(), crm.perfil_salvar(BIGINT, JSONB), crm.perfil_excluir(BIGINT)
TO crm_app;
