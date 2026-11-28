-- =====================================================================
-- 007 - Cor dos perfis e cadastro mais simples
--
--   * Cada perfil tem uma cor (avatar e etiqueta do perfil no app).
--   * Perfis criados pelo admin enxergam a empresa toda: o admin decide o
--     que cada um vê pelas telas. Só o perfil Vendedor (fixo) fica preso à
--     carteira do vendedor. O cadastro de perfil passa a ser: nome, cor e telas.
--   * Perfis fixos (Administrador e Vendedor): nome e telas não mudam;
--     só a cor pode ser trocada.
--   * Cores sugeridas: Vendedor azul, Gestor cinza, Diretor preto.
-- =====================================================================

ALTER TABLE crm.perfis ADD COLUMN cor TEXT NOT NULL DEFAULT '#64748B'
    CHECK (cor ~ '^#[0-9A-Fa-f]{6}$');

UPDATE crm.perfis SET cor = '#0A66E8' WHERE sistema = 'vendedor';
UPDATE crm.perfis SET cor = '#6D28D9' WHERE sistema = 'admin';
UPDATE crm.perfis SET cor = '#64748B' WHERE sistema IS NULL AND lower(nome) = 'gestor';

INSERT INTO crm.perfis (nome, tipo, telas, cor)
SELECT 'Diretor', 'gestor', crm._telas_do_perfil('gestor'), '#111827'
 WHERE NOT EXISTS (SELECT 1 FROM crm.perfis WHERE lower(btrim(nome)) = 'diretor');
UPDATE crm.perfis SET cor = '#111827' WHERE sistema IS NULL AND lower(btrim(nome)) = 'diretor';

CREATE FUNCTION crm._cor_perfil(v_u crm.usuarios) RETURNS TEXT
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT coalesce((SELECT cor FROM crm.perfis WHERE id = v_u.perfil_id),
                    CASE WHEN v_u.perfil = 'vendedor' THEN '#0A66E8' ELSE '#64748B' END)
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
                              'perfil_id', v_u.perfil_id,
                              'nome_perfil', crm._nome_perfil(v_u),
                              'cor_perfil', crm._cor_perfil(v_u))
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
                   'cor_perfil', crm._cor_perfil(u))
               ORDER BY u.login <> 'admin', u.perfil, u.nome)
          FROM crm.usuarios u LEFT JOIN crm.vendedores v ON v.id = u.vendedor_id), '[]'::JSONB);
END $$;

CREATE OR REPLACE FUNCTION crm.perfis_listar() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    PERFORM crm._exigir_tela('usuarios');
    RETURN coalesce((
        SELECT jsonb_agg(jsonb_build_object(
                   'id', p.id, 'nome', p.nome, 'tipo', p.tipo, 'sistema', p.sistema, 'cor', p.cor,
                   'telas', to_jsonb(ARRAY(SELECT t.tela
                                             FROM unnest(CASE WHEN p.sistema = 'admin' THEN p.telas
                                                              ELSE crm._telas_do_perfil(p.tipo) END)
                                                  WITH ORDINALITY AS t (tela, ordem)
                                            WHERE t.tela = ANY (p.telas) ORDER BY t.ordem)),
                   'usuarios', (SELECT count(*) FROM crm.usuarios u WHERE u.perfil_id = p.id))
               ORDER BY p.sistema IS NULL, p.sistema, lower(p.nome))
          FROM crm.perfis p), '[]'::JSONB);
END $$;

-- Cria (p_id NULL) ou altera um perfil. p_dados: {nome, cor, telas: [..]}
-- Perfil novo enxerga a empresa toda. Perfil fixo: só a cor muda.
CREATE OR REPLACE FUNCTION crm.perfil_salvar(p_id BIGINT, p_dados JSONB) RETURNS BIGINT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_g crm.usuarios := crm._exigir_tela('usuarios');
    v_atual crm.perfis;
    v_nome TEXT := btrim(coalesce(p_dados->>'nome', ''));
    v_cor TEXT := upper(btrim(coalesce(p_dados->>'cor', '')));
    v_tipo TEXT := 'gestor';
    v_telas TEXT[];
    v_id BIGINT;
BEGIN
    IF v_cor !~ '^#[0-9A-F]{6}$' THEN
        PERFORM crm._erro('Escolha a cor do perfil.');
    END IF;
    IF p_id IS NOT NULL THEN
        SELECT * INTO v_atual FROM crm.perfis WHERE id = p_id FOR UPDATE;
        IF NOT FOUND THEN PERFORM crm._erro('Perfil não encontrado.'); END IF;
        IF v_atual.sistema IS NOT NULL THEN
            UPDATE crm.perfis SET cor = v_cor WHERE id = p_id;
            PERFORM crm._auditar(v_g.id, v_g.login, 'perfil_alterado',
                                 jsonb_build_object('id', p_id, 'nome', v_atual.nome, 'cor', v_cor));
            RETURN p_id;
        END IF;
        v_tipo := v_atual.tipo;   -- perfis antigos de carteira continuam de carteira
    END IF;

    IF v_nome = '' OR length(v_nome) > 40 THEN
        PERFORM crm._erro('Informe o nome do perfil (até 40 caracteres).');
    END IF;
    IF jsonb_typeof(p_dados->'telas') IS DISTINCT FROM 'array' THEN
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
        INSERT INTO crm.perfis (nome, tipo, telas, cor, criado_por) VALUES (v_nome, v_tipo, v_telas, v_cor, v_g.id)
        RETURNING id INTO v_id;
        PERFORM crm._auditar(v_g.id, v_g.login, 'perfil_criado',
                             jsonb_build_object('id', v_id, 'nome', v_nome, 'cor', v_cor, 'telas', v_telas));
        RETURN v_id;
    END IF;

    UPDATE crm.perfis SET nome = v_nome, telas = v_telas, cor = v_cor WHERE id = p_id;
    -- quem usa o perfil entra de novo para o menu mostrar as telas novas
    IF v_telas IS DISTINCT FROM v_atual.telas THEN
        PERFORM crm._encerrar_sessoes(u.id) FROM crm.usuarios u WHERE u.perfil_id = p_id AND u.id <> v_g.id;
    END IF;
    PERFORM crm._auditar(v_g.id, v_g.login, 'perfil_alterado',
                         jsonb_build_object('id', p_id, 'nome', v_nome, 'cor', v_cor, 'telas', v_telas));
    RETURN p_id;
END $$;

REVOKE ALL ON FUNCTION crm._cor_perfil(crm.usuarios) FROM PUBLIC, crm_app, crm_servico;
