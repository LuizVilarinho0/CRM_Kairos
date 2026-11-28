-- =====================================================================
-- 026 - Oportunidades: filtro pela última compra
--
--   A aba Geral das Oportunidades troca o filtro "Origem" (ERP / OpenBot)
--   por faixas da última compra do cliente, cada cliente numa faixa só:
--     ano1   comprou nos últimos 12 meses
--     ano2   última compra entre 1 e 2 anos atrás
--     ano3   última compra entre 2 e 3 anos atrás
--     mais3  sem comprar há mais de 3 anos, ou nunca comprou
--   "Sem registro" (os leads do OpenBot, que não têm cadastro no ERP) é
--   montado pela API, que junta os leads à lista.
--
--   crm.oportunidades ganha o parâmetro p_periodo (padrão 'todas': o
--   programa do computador continua chamando com 4 parâmetros) e a contagem
--   de cada faixa.
-- =====================================================================

CREATE FUNCTION crm._faixa_compra(p DATE) RETURNS TEXT
LANGUAGE sql STABLE SET search_path = crm, pg_temp AS $$
    SELECT CASE WHEN p IS NULL THEN 'mais3'
                WHEN p > current_date - INTERVAL '1 year' THEN 'ano1'
                WHEN p > current_date - INTERVAL '2 years' THEN 'ano2'
                WHEN p > current_date - INTERVAL '3 years' THEN 'ano3'
                ELSE 'mais3' END
$$;

DROP FUNCTION crm.oportunidades(TEXT, TEXT, TEXT, INTEGER);

CREATE FUNCTION crm.oportunidades(p_categoria TEXT, p_busca TEXT, p_situacao TEXT, p_limite INTEGER DEFAULT 300,
                                  p_periodo TEXT DEFAULT 'todas')
RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_periodo TEXT := coalesce(nullif(p_periodo, ''), 'todas');
BEGIN
    PERFORM crm._vendedor_do(v_u);
    IF v_periodo NOT IN ('todas', 'ano1', 'ano2', 'ano3', 'mais3', 'sem_registro') THEN
        PERFORM crm._erro('Período inválido.');
    END IF;
    RETURN jsonb_build_object(
        'contagem', (SELECT jsonb_build_object(
                         'todas', count(*),
                         'industrias', count(*) FILTER (WHERE categoria IN ('plastico', 'borracha', 'alimenticio')),
                         'plastico', count(*) FILTER (WHERE categoria = 'plastico'),
                         'borracha', count(*) FILTER (WHERE categoria = 'borracha'),
                         'alimenticio', count(*) FILTER (WHERE categoria = 'alimenticio'),
                         'livres', count(*) FILTER (WHERE contato_feito_por IS NULL),
                         'com_contato', count(*) FILTER (WHERE contato_feito_por IS NOT NULL),
                         'minhas', count(*) FILTER (WHERE contato_feito_por = v_u.id),
                         'ano1', count(*) FILTER (WHERE crm._faixa_compra(ultima_compra) = 'ano1'),
                         'ano2', count(*) FILTER (WHERE crm._faixa_compra(ultima_compra) = 'ano2'),
                         'ano3', count(*) FILTER (WHERE crm._faixa_compra(ultima_compra) = 'ano3'),
                         'mais3', count(*) FILTER (WHERE crm._faixa_compra(ultima_compra) = 'mais3'))
                       FROM crm.clientes WHERE vendedor_id IS NULL),
        'itens', coalesce((
            SELECT jsonb_agg(crm._cliente_json(c) - 'socios' ORDER BY s.n)
              FROM (SELECT c.codigo, row_number() OVER (ORDER BY (c.contato_feito_por IS NOT NULL), c.valor_24m DESC,
                                                         c.ultima_compra DESC NULLS LAST, c.nome) AS n
                      FROM crm.clientes c
                     WHERE c.vendedor_id IS NULL
                       AND (coalesce(p_categoria, 'todas') = 'todas'
                            OR (p_categoria = 'industrias' AND c.categoria IN ('plastico', 'borracha', 'alimenticio'))
                            OR c.categoria = p_categoria)
                       AND (coalesce(p_situacao, 'todas') = 'todas'
                            OR (p_situacao = 'livres' AND c.contato_feito_por IS NULL)
                            OR (p_situacao = 'minhas' AND c.contato_feito_por = v_u.id)
                            OR (p_situacao = 'com_contato' AND c.contato_feito_por IS NOT NULL))
                       AND (v_periodo = 'todas' OR crm._faixa_compra(c.ultima_compra) = v_periodo)
                       AND crm._busca_casa(c, p_busca)
                     ORDER BY 2
                     LIMIT least(coalesce(p_limite, 300), 1000)) s
              JOIN crm.clientes c ON c.codigo = s.codigo), '[]'));
END $$;

-- ------------------------------------------------------------- permissões
REVOKE ALL ON FUNCTION crm._faixa_compra(DATE) FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm.oportunidades(TEXT, TEXT, TEXT, INTEGER, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION crm.oportunidades(TEXT, TEXT, TEXT, INTEGER, TEXT) TO crm_app;
