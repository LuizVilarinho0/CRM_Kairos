-- =====================================================================
-- 023 - Indicação do OpenBot na ficha do cliente
--
--   Os leads agora aparecem junto das Oportunidades (aba Geral). Lead com o
--   MESMO CNPJ de um cliente do ERP não vira uma linha nova: vira a
--   "indicação" desse cliente (na lista e na ficha). Quem pode abrir a ficha
--   do cliente vê as indicações dele (ex.: o vendedor da carteira vê que o
--   OpenBot indicou um cliente inativo dele).
-- =====================================================================

CREATE FUNCTION crm.cliente_indicacoes(p_codigo BIGINT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    c crm.clientes := crm._cliente(v_u, p_codigo, FALSE);   -- mesma regra da ficha
BEGIN
    RETURN coalesce((SELECT jsonb_agg(crm._lead_json(l) ORDER BY l.recebido_em DESC)
                       FROM crm.leads l
                      WHERE l.cliente_codigo = c.codigo AND l.correspondencia = 'cnpj' AND l.descartado_em IS NULL),
                    '[]');
END $$;

REVOKE ALL ON FUNCTION crm.cliente_indicacoes(BIGINT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION crm.cliente_indicacoes(BIGINT) TO crm_app;
