-- =====================================================================
-- 029 - Consulta SPC também na ficha do lead (OpenBot)
--
--   * Mesmas regras da 028: autorização (pode_consultar_spc), limite do mês,
--     reaproveitamento por 30 dias (pelo CNPJ: se o mesmo CNPJ foi consultado
--     num cliente ou em outro lead, reaproveita) e histórico.
--   * O CNPJ vem do cadastro do lead; quem consulta precisa poder ver o lead
--     (mesma regra da ficha do lead: crm._lead).
--   * A consulta guarda o lead (lead_id) e, se o lead já estiver ligado a um
--     cliente do ERP, também o cliente.
-- =====================================================================

ALTER TABLE crm.spc_consultas
    ALTER COLUMN cliente_codigo DROP NOT NULL,
    ADD COLUMN lead_id BIGINT REFERENCES crm.leads (id);   -- consulta feita na ficha do lead
CREATE INDEX spc_consultas_lead ON crm.spc_consultas (lead_id, em DESC) WHERE lead_id IS NOT NULL;

-- ------------------------------------------------------------- site (crm_web)
CREATE FUNCTION crm.spc_consultar_lead(p_id BIGINT, p_motivo TEXT, p_origem TEXT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._exigir_spc();
    l crm.leads := crm._lead(v_u, p_id, FALSE);
    r JSONB;
BEGIN
    IF l.cnpj IS NULL THEN
        PERFORM crm._erro('O lead está sem CNPJ: não dá para consultar o SPC.');
    END IF;
    -- consulta sem cliente por enquanto (a coluna aceita nulo); o lead entra logo abaixo, na mesma transação
    r := crm._spc_abrir(v_u, NULL, l.cnpj, p_motivo, p_origem);
    UPDATE crm.spc_consultas SET lead_id = l.id, cliente_codigo = l.cliente_codigo
     WHERE id = coalesce((r->>'consulta_id')::BIGINT, (r->'resultado'->>'consulta_id')::BIGINT);
    RETURN r;
END $$;

CREATE FUNCTION crm.spc_ultima_lead(p_id BIGINT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._exigir_spc();
    l crm.leads := crm._lead(v_u, p_id, FALSE);
    c crm.spc_consultas;
BEGIN
    SELECT * INTO c FROM crm.spc_consultas
     WHERE lead_id = l.id AND status IN ('ok', 'erro')
       AND em > now() - make_interval(days => crm._param('spc_cache_dias'))
     ORDER BY em DESC LIMIT 1;
    RETURN CASE WHEN FOUND THEN crm._spc_json(c) END;
END $$;

-- Relatório: nome do cliente ou do lead
CREATE OR REPLACE FUNCTION crm.spc_relatorio(p_limite INTEGER DEFAULT 300) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    PERFORM crm._exigir_tela('spc');
    RETURN jsonb_build_object(
        'usadas_mes', crm._spc_uso_mes(),
        'limite', crm._param('spc_limite_mensal'),
        'custo_mes', (SELECT coalesce(sum(custo), 0) FROM crm.spc_consultas
                       WHERE em >= date_trunc('month', now())),
        'consultas', coalesce((
            SELECT jsonb_agg((crm._spc_json(c) - 'resposta') || jsonb_build_object(
                       'cliente_codigo', c.cliente_codigo, 'lead_id', c.lead_id,
                       'motivo', c.motivo, 'custo', c.custo,
                       'cliente_nome', coalesce((SELECT nome FROM crm.clientes WHERE codigo = c.cliente_codigo),
                                                (SELECT nome FROM crm.leads WHERE id = c.lead_id)),
                       'cpf', d.doc, 'documento', d.doc) ORDER BY c.em DESC)
              FROM (SELECT * FROM crm.spc_consultas ORDER BY em DESC LIMIT p_limite) c,
                   LATERAL (SELECT CASE WHEN length(c.documento) = 14
                                        THEN substr(c.documento, 1, 2) || '.' || substr(c.documento, 3, 3) || '.' ||
                                             substr(c.documento, 6, 3) || '/' || substr(c.documento, 9, 4) || '-' ||
                                             substr(c.documento, 13, 2)
                                        ELSE substr(c.documento, 1, 3) || '.***.***-' || substr(c.documento, 10, 2)
                                   END AS doc) d), '[]'::JSONB));
END $$;

-- ------------------------------------------------------------- permissões
REVOKE ALL ON FUNCTION crm.spc_consultar_lead(BIGINT, TEXT, TEXT), crm.spc_ultima_lead(BIGINT)
    FROM PUBLIC, crm_app, crm_servico;
GRANT EXECUTE ON FUNCTION crm.spc_consultar_lead(BIGINT, TEXT, TEXT) TO crm_web;
GRANT EXECUTE ON FUNCTION crm.spc_ultima_lead(BIGINT) TO crm_app;
