-- =====================================================================
-- 031 - Módulo Fiscal (Calculadora da Reforma Tributária: CBS, IBS e IS)
--
--   Fases 1 e 3 da especificação (só na web):
--   * Classificação fiscal dos produtos (NCM/NBS, CST, cClassTrib, regime),
--     com validação pelo fiscal. Enquanto a API do ERP não traz o NCM, o
--     fiscal preenche aqui; os produtos continuam vindo da sincronização.
--   * Cálculos/simulações feitos pela calculadora oficial da Receita, guardados
--     com a entrada, a resposta completa (memória de cálculo) e a versão da
--     calculadora. IMUTÁVEIS: recalcular gera outro registro.
--   * Duas telas novas, dadas por perfil em Usuários e acessos:
--       fiscal_simulador     Simulador fiscal (financeiro, fiscal)
--       fiscal_classificacao Classificação fiscal (só o fiscal edita e valida)
--   O banco não calcula tributo nenhum: só guarda o que a calculadora devolveu.
--   Só a API do site (crm_web) grava cálculos.
-- =====================================================================

-- ------------------------------------------------------------- telas
CREATE OR REPLACE FUNCTION crm._telas_do_perfil(p_perfil TEXT) RETURNS TEXT[]
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE WHEN p_perfil = 'gestor'
        THEN ARRAY['dashboard', 'relatorio', 'ultimas', 'carteira', 'oportunidades', 'campanhas', 'metas', 'spc',
                   'fiscal_simulador', 'fiscal_classificacao']
        ELSE ARRAY['dashboard', 'relatorio', 'ultimas', 'carteira', 'oportunidades', 'contatos', 'campanhas'] END
$$;

CREATE OR REPLACE FUNCTION crm._telas(v_u crm.usuarios) RETURNS TEXT[]
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT CASE
        WHEN v_u.login = 'admin'
            THEN ARRAY['dashboard', 'relatorio', 'ultimas', 'carteira', 'oportunidades', 'campanhas',
                       'metas', 'usuarios', 'spc', 'fiscal_simulador', 'fiscal_classificacao']
        ELSE ARRAY(
            SELECT t.tela
              FROM unnest(crm._telas_do_perfil(v_u.perfil)) WITH ORDINALITY AS t (tela, ordem)
             WHERE (t.tela = ANY (coalesce((SELECT p.telas FROM crm.perfis p WHERE p.id = v_u.perfil_id),
                                           crm._telas_do_perfil(v_u.perfil)))
                    OR t.tela = ANY (v_u.telas_mais))
               AND NOT t.tela = ANY (v_u.telas_menos)
             ORDER BY t.ordem)
    END
$$;

-- ------------------------------------------------------------- tabelas
CREATE TABLE crm.fiscal_produtos (
    produto_codigo  TEXT        PRIMARY KEY REFERENCES crm.produtos (codigo) ON DELETE CASCADE,
    ncm             TEXT        CHECK (ncm ~ '^[0-9]{8}$'),
    nbs             TEXT        CHECK (nbs ~ '^[0-9]{9}$'),
    cst             TEXT        CHECK (cst ~ '^[0-9]{3}$'),
    cclass_trib     TEXT        CHECK (cclass_trib ~ '^[0-9]{6}$'),
    regime          TEXT        NOT NULL DEFAULT 'padrao' CHECK (regime IN ('padrao', 'reduzido', 'isento', 'outro')),
    obs             TEXT        CHECK (length(obs) <= 1000),
    status          TEXT        NOT NULL DEFAULT 'pendente' CHECK (status IN ('pendente', 'validado')),
    validado_por    BIGINT      REFERENCES crm.usuarios (id),
    validado_em     TIMESTAMPTZ,
    atualizado_por  BIGINT      REFERENCES crm.usuarios (id),
    atualizado_em   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (status = 'pendente' OR (cst IS NOT NULL AND cclass_trib IS NOT NULL AND (ncm IS NOT NULL OR nbs IS NOT NULL)))
);

CREATE TABLE crm.fiscal_calculos (
    id                   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    usuario_id           BIGINT        NOT NULL REFERENCES crm.usuarios (id),
    tipo                 TEXT          NOT NULL CHECK (tipo IN ('simulacao', 'conferencia_nota', 'orcamento')),
    titulo               TEXT          CHECK (length(titulo) <= 150),
    entrada              JSONB         NOT NULL,
    resposta             JSONB         NOT NULL,
    valor_base           NUMERIC(15, 2),
    valor_cbs            NUMERIC(15, 2),
    valor_ibs            NUMERIC(15, 2),
    valor_is             NUMERIC(15, 2),
    valor_total_tributos NUMERIC(15, 2),
    itens_com_erro       INTEGER       NOT NULL DEFAULT 0,
    versao_calculadora   TEXT          NOT NULL,
    criado_em            TIMESTAMPTZ   NOT NULL DEFAULT now()
);
CREATE INDEX fiscal_calculos_em ON crm.fiscal_calculos (criado_em DESC);

-- cálculos não mudam: recalcular gera outro registro
CREATE FUNCTION crm._fiscal_calculo_imutavel() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION USING ERRCODE = 'CRM01', MESSAGE = 'Cálculos fiscais não podem ser alterados nem apagados.';
END $$;
CREATE TRIGGER fiscal_calculos_imutavel BEFORE UPDATE OR DELETE ON crm.fiscal_calculos
    FOR EACH ROW EXECUTE FUNCTION crm._fiscal_calculo_imutavel();

-- ------------------------------------------------------------- internas
-- Ver a classificação: quem tem o simulador ou a classificação (o simulador usa a lista de produtos)
CREATE FUNCTION crm._exigir_fiscal() RETURNS crm.usuarios
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_u crm.usuarios := crm._usuario_atual();
BEGIN
    IF NOT (crm._telas(v_u) && ARRAY['fiscal_simulador', 'fiscal_classificacao']) THEN
        PERFORM crm._erro('Seu acesso não inclui o módulo fiscal. Fale com o administrador.');
    END IF;
    RETURN v_u;
END $$;

CREATE FUNCTION crm._fiscal_produto_json(p crm.produtos, f crm.fiscal_produtos) RETURNS JSONB
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT jsonb_build_object(
        'codigo', p.codigo, 'descricao', p.descricao, 'grupo', p.grupo, 'unidade', p.unidade,
        'ncm', f.ncm, 'nbs', f.nbs, 'cst', f.cst, 'cclass_trib', f.cclass_trib,
        'regime', coalesce(f.regime, 'padrao'), 'obs', f.obs,
        'status', CASE WHEN f.produto_codigo IS NULL THEN 'sem_classificacao' ELSE f.status END,
        'validado_por', (SELECT nome FROM crm.usuarios WHERE id = f.validado_por), 'validado_em', f.validado_em,
        'atualizado_por', (SELECT nome FROM crm.usuarios WHERE id = f.atualizado_por),
        'atualizado_em', f.atualizado_em)
$$;

-- ------------------------------------------------------------- classificação
-- p_status: 'todos' | 'pendente' (sem classificação ou não validado) | 'validado'
CREATE FUNCTION crm.fiscal_produtos_listar(p_busca TEXT, p_status TEXT, p_limite INTEGER DEFAULT 300) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_busca TEXT := nullif(crm._norm(btrim(coalesce(p_busca, ''))), '');
BEGIN
    PERFORM crm._exigir_fiscal();
    RETURN jsonb_build_object(
        'contagem', (SELECT jsonb_build_object(
                         'todos', count(*),
                         'pendente', count(*) FILTER (WHERE f.status IS DISTINCT FROM 'validado'),
                         'validado', count(*) FILTER (WHERE f.status = 'validado'))
                       FROM crm.produtos p LEFT JOIN crm.fiscal_produtos f ON f.produto_codigo = p.codigo),
        'produtos', coalesce((
            SELECT jsonb_agg(crm._fiscal_produto_json(p, f) ORDER BY p.descricao)
              FROM (SELECT p.codigo
                      FROM crm.produtos p LEFT JOIN crm.fiscal_produtos f ON f.produto_codigo = p.codigo
                     WHERE (coalesce(p_status, 'todos') = 'todos'
                            OR (p_status = 'validado' AND f.status = 'validado')
                            OR (p_status = 'pendente' AND f.status IS DISTINCT FROM 'validado'))
                       AND (v_busca IS NULL
                            OR crm._norm(concat_ws(' ', p.codigo, p.descricao, p.grupo, f.ncm, f.nbs, f.cclass_trib))
                               LIKE '%' || v_busca || '%')
                     ORDER BY p.descricao
                     LIMIT greatest(1, least(coalesce(p_limite, 300), 1000))) x
              JOIN crm.produtos p ON p.codigo = x.codigo
              LEFT JOIN crm.fiscal_produtos f ON f.produto_codigo = x.codigo), '[]'::JSONB));
END $$;

-- p_dados: {ncm, nbs, cst, cclass_trib, regime, obs}. Mudou alguma coisa: volta a "pendente" (o fiscal valida de novo).
CREATE FUNCTION crm.fiscal_produto_salvar(p_codigo TEXT, p_dados JSONB) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._exigir_tela('fiscal_classificacao');
    v_p crm.produtos;
    v_antes crm.fiscal_produtos;
    v_depois crm.fiscal_produtos;
    v_ncm TEXT := nullif(regexp_replace(coalesce(p_dados->>'ncm', ''), '[^0-9]', '', 'g'), '');
    v_nbs TEXT := nullif(regexp_replace(coalesce(p_dados->>'nbs', ''), '[^0-9]', '', 'g'), '');
    v_cst TEXT := nullif(btrim(coalesce(p_dados->>'cst', '')), '');
    v_cct TEXT := nullif(btrim(coalesce(p_dados->>'cclass_trib', '')), '');
    v_regime TEXT := coalesce(nullif(p_dados->>'regime', ''), 'padrao');
    v_obs TEXT := nullif(btrim(coalesce(p_dados->>'obs', '')), '');
BEGIN
    SELECT * INTO v_p FROM crm.produtos WHERE codigo = p_codigo;
    IF NOT FOUND THEN PERFORM crm._erro('Produto não encontrado.'); END IF;
    IF v_ncm IS NOT NULL AND v_ncm !~ '^[0-9]{8}$' THEN PERFORM crm._erro('O NCM tem 8 dígitos.'); END IF;
    IF v_nbs IS NOT NULL AND v_nbs !~ '^[0-9]{9}$' THEN PERFORM crm._erro('A NBS tem 9 dígitos.'); END IF;
    IF v_cst IS NOT NULL AND v_cst !~ '^[0-9]{3}$' THEN PERFORM crm._erro('O CST tem 3 dígitos.'); END IF;
    IF v_cct IS NOT NULL AND v_cct !~ '^[0-9]{6}$' THEN PERFORM crm._erro('A classificação tributária (cClassTrib) tem 6 dígitos.'); END IF;
    IF v_regime NOT IN ('padrao', 'reduzido', 'isento', 'outro') THEN PERFORM crm._erro('Regime inválido.'); END IF;
    IF length(v_obs) > 1000 THEN PERFORM crm._erro('Observação muito longa (até 1000 caracteres).'); END IF;

    SELECT * INTO v_antes FROM crm.fiscal_produtos WHERE produto_codigo = p_codigo FOR UPDATE;
    INSERT INTO crm.fiscal_produtos AS f (produto_codigo, ncm, nbs, cst, cclass_trib, regime, obs, atualizado_por)
    VALUES (p_codigo, v_ncm, v_nbs, v_cst, v_cct, v_regime, v_obs, v_u.id)
    ON CONFLICT (produto_codigo) DO UPDATE SET
        ncm = EXCLUDED.ncm, nbs = EXCLUDED.nbs, cst = EXCLUDED.cst, cclass_trib = EXCLUDED.cclass_trib,
        regime = EXCLUDED.regime, obs = EXCLUDED.obs, atualizado_por = v_u.id, atualizado_em = now(),
        -- mudou a classificação: precisa validar de novo (só a observação não conta)
        status = CASE WHEN (f.ncm, f.nbs, f.cst, f.cclass_trib, f.regime)
                           IS DISTINCT FROM (EXCLUDED.ncm, EXCLUDED.nbs, EXCLUDED.cst, EXCLUDED.cclass_trib, EXCLUDED.regime)
                      THEN 'pendente' ELSE f.status END,
        validado_por = CASE WHEN (f.ncm, f.nbs, f.cst, f.cclass_trib, f.regime)
                                 IS DISTINCT FROM (EXCLUDED.ncm, EXCLUDED.nbs, EXCLUDED.cst, EXCLUDED.cclass_trib, EXCLUDED.regime)
                            THEN NULL ELSE f.validado_por END,
        validado_em = CASE WHEN (f.ncm, f.nbs, f.cst, f.cclass_trib, f.regime)
                                IS DISTINCT FROM (EXCLUDED.ncm, EXCLUDED.nbs, EXCLUDED.cst, EXCLUDED.cclass_trib, EXCLUDED.regime)
                           THEN NULL ELSE f.validado_em END
    RETURNING * INTO v_depois;
    PERFORM crm._auditar(v_u.id, v_u.login, 'fiscal_classificacao_alterada',
                         jsonb_build_object('produto', p_codigo,
                                            'antes', CASE WHEN v_antes.produto_codigo IS NULL THEN NULL
                                                          ELSE jsonb_build_object('ncm', v_antes.ncm, 'nbs', v_antes.nbs,
                                                               'cst', v_antes.cst, 'cclass_trib', v_antes.cclass_trib,
                                                               'regime', v_antes.regime, 'status', v_antes.status) END,
                                            'depois', jsonb_build_object('ncm', v_ncm, 'nbs', v_nbs, 'cst', v_cst,
                                                               'cclass_trib', v_cct, 'regime', v_regime)));
    RETURN crm._fiscal_produto_json(v_p, v_depois);
END $$;

CREATE FUNCTION crm.fiscal_produto_validar(p_codigo TEXT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._exigir_tela('fiscal_classificacao');
    v_p crm.produtos;
    f crm.fiscal_produtos;
BEGIN
    SELECT * INTO v_p FROM crm.produtos WHERE codigo = p_codigo;
    SELECT * INTO f FROM crm.fiscal_produtos WHERE produto_codigo = p_codigo FOR UPDATE;
    IF NOT FOUND OR f.cst IS NULL OR f.cclass_trib IS NULL OR (f.ncm IS NULL AND f.nbs IS NULL) THEN
        PERFORM crm._erro('Preencha NCM (ou NBS), CST e classificação tributária antes de validar.');
    END IF;
    UPDATE crm.fiscal_produtos SET status = 'validado', validado_por = v_u.id, validado_em = now()
     WHERE produto_codigo = p_codigo
    RETURNING * INTO f;
    PERFORM crm._auditar(v_u.id, v_u.login, 'fiscal_classificacao_validada',
                         jsonb_build_object('produto', p_codigo, 'ncm', f.ncm, 'nbs', f.nbs, 'cst', f.cst,
                                            'cclass_trib', f.cclass_trib));
    RETURN crm._fiscal_produto_json(v_p, f);
END $$;

-- ------------------------------------------------------------- cálculos
-- Só a API do site grava (crm_web), sempre com a resposta da calculadora.
CREATE FUNCTION crm.fiscal_calculo_salvar(p_dados JSONB) RETURNS BIGINT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._exigir_tela('fiscal_simulador');
    v_id BIGINT;
BEGIN
    IF jsonb_typeof(p_dados->'entrada') <> 'object' OR jsonb_typeof(p_dados->'resposta') NOT IN ('object', 'array') THEN
        PERFORM crm._erro('Cálculo inválido.');
    END IF;
    IF octet_length(p_dados::TEXT) > 2000000 THEN PERFORM crm._erro('Cálculo grande demais para guardar.'); END IF;
    IF coalesce(p_dados->>'versao_calculadora', '') = '' THEN PERFORM crm._erro('Versão da calculadora não informada.'); END IF;
    INSERT INTO crm.fiscal_calculos (usuario_id, tipo, titulo, entrada, resposta, valor_base, valor_cbs, valor_ibs,
                                     valor_is, valor_total_tributos, itens_com_erro, versao_calculadora)
    VALUES (v_u.id, coalesce(p_dados->>'tipo', 'simulacao'), left(nullif(btrim(p_dados->>'titulo'), ''), 150),
            p_dados->'entrada', p_dados->'resposta',
            (p_dados->>'valor_base')::NUMERIC, (p_dados->>'valor_cbs')::NUMERIC, (p_dados->>'valor_ibs')::NUMERIC,
            (p_dados->>'valor_is')::NUMERIC, (p_dados->>'valor_total_tributos')::NUMERIC,
            coalesce((p_dados->>'itens_com_erro')::INTEGER, 0), left(p_dados->>'versao_calculadora', 100))
    RETURNING id INTO v_id;
    PERFORM crm._auditar(v_u.id, v_u.login, 'fiscal_calculo', jsonb_build_object('calculo', v_id));
    RETURN v_id;
END $$;

CREATE FUNCTION crm.fiscal_calculos_listar(p_limite INTEGER DEFAULT 100) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    PERFORM crm._exigir_tela('fiscal_simulador');
    RETURN coalesce((
        SELECT jsonb_agg(jsonb_build_object(
                   'id', c.id, 'criado_em', c.criado_em, 'tipo', c.tipo, 'titulo', c.titulo,
                   'por', (SELECT nome FROM crm.usuarios WHERE id = c.usuario_id),
                   'valor_base', c.valor_base, 'valor_cbs', c.valor_cbs, 'valor_ibs', c.valor_ibs,
                   'valor_is', c.valor_is, 'valor_total_tributos', c.valor_total_tributos,
                   'itens', jsonb_array_length(coalesce(c.entrada->'itens', '[]'::JSONB)),
                   'itens_com_erro', c.itens_com_erro, 'versao_calculadora', c.versao_calculadora)
               ORDER BY c.criado_em DESC)
          FROM (SELECT * FROM crm.fiscal_calculos ORDER BY criado_em DESC
                 LIMIT greatest(1, least(coalesce(p_limite, 100), 500))) c), '[]'::JSONB);
END $$;

CREATE FUNCTION crm.fiscal_calculo_abrir(p_id BIGINT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE c crm.fiscal_calculos;
BEGIN
    PERFORM crm._exigir_tela('fiscal_simulador');
    SELECT * INTO c FROM crm.fiscal_calculos WHERE id = p_id;
    IF NOT FOUND THEN PERFORM crm._erro('Cálculo não encontrado.'); END IF;
    RETURN jsonb_build_object(
        'id', c.id, 'criado_em', c.criado_em, 'tipo', c.tipo, 'titulo', c.titulo,
        'por', (SELECT nome FROM crm.usuarios WHERE id = c.usuario_id),
        'entrada', c.entrada, 'resposta', c.resposta,
        'valor_base', c.valor_base, 'valor_cbs', c.valor_cbs, 'valor_ibs', c.valor_ibs, 'valor_is', c.valor_is,
        'valor_total_tributos', c.valor_total_tributos, 'itens_com_erro', c.itens_com_erro,
        'versao_calculadora', c.versao_calculadora);
END $$;

-- ------------------------------------------------------------- permissões
REVOKE ALL ON TABLE crm.fiscal_produtos, crm.fiscal_calculos FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm._exigir_fiscal(), crm._fiscal_produto_json(crm.produtos, crm.fiscal_produtos),
                       crm._fiscal_calculo_imutavel()
    FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm.fiscal_produtos_listar(TEXT, TEXT, INTEGER), crm.fiscal_produto_salvar(TEXT, JSONB),
                       crm.fiscal_produto_validar(TEXT), crm.fiscal_calculo_salvar(JSONB),
                       crm.fiscal_calculos_listar(INTEGER), crm.fiscal_calculo_abrir(BIGINT)
    FROM PUBLIC, crm_app, crm_servico;
GRANT EXECUTE ON FUNCTION
    crm.fiscal_produtos_listar(TEXT, TEXT, INTEGER), crm.fiscal_produto_salvar(TEXT, JSONB),
    crm.fiscal_produto_validar(TEXT), crm.fiscal_calculos_listar(INTEGER), crm.fiscal_calculo_abrir(BIGINT)
TO crm_app;
-- gravar cálculo: só a API do site (o resultado tem que vir da calculadora)
GRANT EXECUTE ON FUNCTION crm.fiscal_calculo_salvar(JSONB) TO crm_web;
