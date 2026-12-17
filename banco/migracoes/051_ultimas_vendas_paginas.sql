-- =====================================================================
-- 051 - Últimas vendas em páginas
--
--   A tela mostrava só os 500 primeiros clientes. Agora ela pede uma página de cada vez:
--   crm.ultimas_vendas ganha p_desloc (quantos pular) e devolve também "total", o número de clientes
--   do filtro escolhido (com a busca), para a tela mostrar "1–20 de 76.097" e o número de páginas.
--   O resto não muda: mesmos filtros, mesma ordem, mesmas contagens e o mesmo teto de 2.000 por página
--   (a planilha do Excel continua pedindo 2.000 de uma vez, a partir do começo).
-- =====================================================================

DROP FUNCTION crm.ultimas_vendas(BIGINT, TEXT, TEXT, TEXT, INTEGER);

CREATE FUNCTION crm.ultimas_vendas(p_vendedor_id BIGINT, p_filtro TEXT, p_busca TEXT, p_ordem TEXT,
                                   p_limite INTEGER DEFAULT 300, p_desloc INTEGER DEFAULT 0) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_vend BIGINT := crm._escopo(v_u, p_vendedor_id);
    v_hoje DATE := crm._hoje();
    v_novo INTEGER := crm._param('novo_cadastro_dias');
BEGIN
    IF coalesce(p_filtro, 'todos') NOT IN ('todos', '60', '90', '180', '365', 'nunca', 'novos') THEN
        PERFORM crm._erro('Filtro inválido.');
    END IF;
    IF coalesce(p_ordem, 'recentes') NOT IN ('recentes', 'parados', 'valor', 'cadastro') THEN
        PERFORM crm._erro('Ordem inválida.');
    END IF;
    IF coalesce(p_desloc, 0) < 0 OR coalesce(p_desloc, 0) > 10000000 THEN
        PERFORM crm._erro('Página inválida.');
    END IF;
    RETURN (
        WITH base AS (
            SELECT * FROM crm.clientes c
             WHERE ((v_vend IS NULL AND v_u.perfil = 'gestor') OR c.vendedor_id = v_vend)
               AND crm._busca_casa(c, p_busca)),
        filtrado AS (
            SELECT * FROM base c
             WHERE CASE coalesce(p_filtro, 'todos')
                       WHEN 'todos' THEN TRUE
                       WHEN 'nunca' THEN c.ultima_compra IS NULL
                       WHEN 'novos' THEN c.cadastrado_em >= v_hoje - v_novo
                       ELSE c.ultima_compra < v_hoje - p_filtro::INTEGER END)
        SELECT jsonb_build_object(
            'contagem', (SELECT jsonb_build_object(
                             'todos', count(*),
                             '60', count(*) FILTER (WHERE ultima_compra < v_hoje - 60),
                             '90', count(*) FILTER (WHERE ultima_compra < v_hoje - 90),
                             '180', count(*) FILTER (WHERE ultima_compra < v_hoje - 180),
                             '365', count(*) FILTER (WHERE ultima_compra < v_hoje - 365),
                             'nunca', count(*) FILTER (WHERE ultima_compra IS NULL),
                             'novos', count(*) FILTER (WHERE cadastrado_em >= v_hoje - v_novo)) FROM base),
            'total', (SELECT count(*) FROM filtrado),
            'itens', coalesce((
                SELECT jsonb_agg(x.j ORDER BY x.n)
                  FROM (SELECT row_number() OVER (ORDER BY
                                   CASE WHEN p_ordem = 'parados' THEN c.ultima_compra END ASC NULLS LAST,
                                   CASE WHEN p_ordem = 'valor' THEN c.valor_24m END DESC,
                                   CASE WHEN p_ordem = 'cadastro' THEN c.cadastrado_em END DESC NULLS LAST,
                                   c.ultima_compra DESC NULLS LAST, c.nome, c.codigo) AS n,
                               jsonb_build_object(
                                   'codigo', c.codigo, 'nome', c.nome, 'documento', c.documento,
                                   'vendedor', (SELECT nome FROM crm.vendedores WHERE id = c.vendedor_id),
                                   'oportunidade', c.vendedor_id IS NULL, 'categoria', c.categoria,
                                   'cadastrado_em', c.cadastrado_em, 'ultima_compra', c.ultima_compra,
                                   'dias_sem_comprar', v_hoje - c.ultima_compra,
                                   'valor_ultima_compra', c.valor_ultima_compra, 'valor_12m', c.valor_12m,
                                   'compras_12m', c.compras_12m, 'valor_24m', c.valor_24m, 'status', c.status) AS j
                          FROM filtrado c
                         ORDER BY 1
                         LIMIT least(coalesce(p_limite, 300), 2000)
                        OFFSET coalesce(p_desloc, 0)) x), '[]'))
    );
END $$;

REVOKE ALL ON FUNCTION crm.ultimas_vendas(BIGINT, TEXT, TEXT, TEXT, INTEGER, INTEGER) FROM PUBLIC, crm_app, crm_servico;
GRANT EXECUTE ON FUNCTION crm.ultimas_vendas(BIGINT, TEXT, TEXT, TEXT, INTEGER, INTEGER) TO crm_app;
