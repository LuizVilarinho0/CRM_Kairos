-- =====================================================================
-- 024 - Receita Federal (OpenCNPJ) também para os leads com CNPJ
--
--   Mesma consulta dos clientes (gratuita): situação cadastral, CNAE (e com
--   ele o ramo: o lead entra na aba Indústrias), cidade, sócios/responsável,
--   telefone e e-mail oficiais.
--   Quem consulta:
--     * a API, logo depois de receber os leads (OpenBot ou importação);
--     * a sincronização (sincronizar.bat), para os que ficaram pendentes ou
--       venceram (mesmo prazo dos clientes: parâmetro receita_cache_dias);
--     * o gestor, pelo botão "Consultar de novo" da ficha do lead.
--   O gestor também corrige o ramo do lead (como na ficha do cliente).
-- =====================================================================

ALTER TABLE crm.leads
    ADD COLUMN situacao_receita  TEXT,
    ADD COLUMN cnae              TEXT,
    ADD COLUMN cnae_codigo       TEXT,
    ADD COLUMN cidade_uf_receita TEXT,
    ADD COLUMN nome_fantasia     TEXT,
    ADD COLUMN responsavel       TEXT,
    ADD COLUMN socios            JSONB NOT NULL DEFAULT '[]',
    ADD COLUMN telefone_receita  TEXT,
    ADD COLUMN email_receita     TEXT,
    ADD COLUMN receita_em        TIMESTAMPTZ,
    ADD COLUMN receita_status    TEXT,
    ADD COLUMN categoria_auto    TEXT CHECK (categoria_auto IN ('geral', 'plastico', 'borracha', 'alimenticio')),
    ADD COLUMN categoria_manual  TEXT CHECK (categoria_manual IN ('geral', 'plastico', 'borracha', 'alimenticio')),
    ADD COLUMN categoria         TEXT GENERATED ALWAYS AS (coalesce(categoria_manual, categoria_auto, 'geral')) STORED;

-- ------------------------------------------------------------- gravar o que a Receita respondeu
-- p_dados: o que herdado/receita.py devolve ({situacao, cnae, cnae_codigo, cidade_uf, socios, responsavel,
-- telefone, email, nome_fantasia}) ou {erro: "..."}.
CREATE FUNCTION crm._lead_receita_gravar(p_id BIGINT, p_dados JSONB) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    l crm.leads;
    v_tel TEXT := nullif(btrim(p_dados->>'telefone'), '');
BEGIN
    SELECT * INTO l FROM crm.leads WHERE id = p_id FOR UPDATE;
    IF NOT FOUND THEN PERFORM crm._erro('Lead não encontrado.'); END IF;
    IF p_dados ? 'erro' THEN
        UPDATE crm.leads SET receita_em = now(), receita_status = left('Receita: ' || (p_dados->>'erro'), 200)
         WHERE id = p_id;
        RETURN;
    END IF;
    IF crm._lead_fone(v_tel) = ANY (l.telefones) THEN v_tel := NULL; END IF;   -- o Pesquisador já tinha achado
    UPDATE crm.leads SET
        situacao_receita = left(p_dados->>'situacao', 60),
        cnae = left(p_dados->>'cnae', 300), cnae_codigo = left(p_dados->>'cnae_codigo', 20),
        cidade_uf_receita = left(p_dados->>'cidade_uf', 120),
        nome_fantasia = left(nullif(btrim(p_dados->>'nome_fantasia'), ''), 150),
        responsavel = left(nullif(p_dados->>'responsavel', ''), 300),
        socios = CASE WHEN jsonb_typeof(p_dados->'socios') = 'array' THEN p_dados->'socios' ELSE '[]' END,
        telefone_receita = left(v_tel, 60),
        email_receita = left(lower(nullif(btrim(p_dados->>'email'), '')), 120),
        categoria_auto = crm._categoria_cnae(p_dados->>'cnae_codigo'),
        receita_em = now(), receita_status = format('Receita consultada em %s', to_char(crm._hoje(), 'DD/MM/YYYY'))
     WHERE id = p_id;
END $$;

-- API (crm_web) e sincronização (crm_servico): sem sessão.
CREATE FUNCTION crm.lead_receita_salvar(p_id BIGINT, p_dados JSONB) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    PERFORM crm._lead_receita_gravar(p_id, p_dados);
END $$;

-- Leads com CNPJ nunca consultados ou com consulta vencida (os nunca consultados primeiro).
CREATE FUNCTION crm.leads_receita_pendentes(p_limite INTEGER) RETURNS JSONB
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT coalesce(jsonb_agg(jsonb_build_object('id', id, 'cnpj', cnpj)), '[]')
      FROM (SELECT id, cnpj FROM crm.leads
             WHERE cnpj IS NOT NULL AND descartado_em IS NULL
               AND (receita_em IS NULL OR receita_em < now() - make_interval(days => crm._param('receita_cache_dias')))
             ORDER BY receita_em NULLS FIRST, id
             LIMIT least(coalesce(p_limite, 100), 2000)) x
$$;

-- Gestor: "Consultar de novo" (a API consulta e chama esta; confere a pessoa e o lead).
CREATE FUNCTION crm.lead_receita_atualizar(p_id BIGINT, p_dados JSONB) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_g crm.usuarios := crm._exigir_tela('oportunidades');
    l crm.leads := crm._lead(v_g, p_id, FALSE);
BEGIN
    IF l.cnpj IS NULL THEN PERFORM crm._erro('Este lead não tem CNPJ.'); END IF;
    PERFORM crm._lead_receita_gravar(l.id, p_dados);
END $$;

-- Gestor: ramo do lead (NULL = automático, pelo CNAE da Receita).
CREATE FUNCTION crm.lead_definir_categoria(p_id BIGINT, p_categoria TEXT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_g crm.usuarios := crm._exigir_tela('oportunidades');
    l crm.leads := crm._lead(v_g, p_id, TRUE);
BEGIN
    IF p_categoria IS NOT NULL AND p_categoria NOT IN ('geral', 'plastico', 'borracha', 'alimenticio') THEN
        PERFORM crm._erro('Ramo inválido.');
    END IF;
    UPDATE crm.leads SET categoria_manual = p_categoria, atualizado_em = now() WHERE id = l.id;
END $$;

-- ------------------------------------------------------------- JSON do lead (022 + Receita e ramo)
CREATE OR REPLACE FUNCTION crm._lead_json(l crm.leads) RETURNS JSONB
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    c crm.clientes;
    v_dias INTEGER;
    v_ativo BOOLEAN;
    v_sit TEXT;
    v_rotulo TEXT;
    v_vend TEXT;
    v_cli JSONB;
    v_ult JSONB;
BEGIN
    IF l.cliente_codigo IS NOT NULL THEN
        SELECT * INTO c FROM crm.clientes WHERE codigo = l.cliente_codigo;
    END IF;
    IF c.codigo IS NULL THEN
        v_sit := 'novo';
        v_rotulo := 'Novo: sem cadastro no ERP';
    ELSE
        v_dias := current_date - c.ultima_compra;
        v_ativo := v_dias IS NOT NULL AND v_dias <= crm._param('lead_inativo_dias');
        v_vend := (SELECT nome FROM crm.vendedores WHERE id = c.vendedor_id AND ativo);
        v_rotulo := CASE WHEN c.ultima_compra IS NULL THEN 'cadastrado, nunca comprou'
                         WHEN v_ativo THEN format('comprou há %s dias (%s)', v_dias, to_char(c.ultima_compra, 'DD/MM/YYYY'))
                         ELSE format('sem comprar há %s dias (última compra em %s)', v_dias,
                                     to_char(c.ultima_compra, 'DD/MM/YYYY')) END;
        IF l.correspondencia = 'cnpj' THEN
            v_sit := CASE WHEN v_ativo THEN 'cliente_ativo' ELSE 'cliente_inativo' END;
            v_rotulo := CASE WHEN v_ativo THEN 'Cliente ativo: ' ELSE 'Cliente inativo: ' END || v_rotulo;
        ELSE
            v_sit := 'provavel_cliente';
            v_rotulo := format('Provável cliente (mesmo %s que %s): %s',
                               CASE l.correspondencia WHEN 'telefone' THEN 'telefone' ELSE 'nome e cidade' END,
                               c.nome, v_rotulo);
        END IF;
        v_cli := jsonb_build_object('codigo', c.codigo, 'nome', c.nome, 'documento', c.documento,
                                    'cidade_uf', c.cidade_uf, 'ultima_compra', c.ultima_compra,
                                    'dias_sem_comprar', v_dias, 'ativo', v_ativo,
                                    'vendedor_id', CASE WHEN v_vend IS NOT NULL THEN c.vendedor_id END,
                                    'vendedor', v_vend);
    END IF;
    SELECT jsonb_build_object('em', em, 'autor', autor, 'canal', canal, 'resultado', resultado) INTO v_ult
      FROM crm.lead_contatos WHERE lead_id = l.id ORDER BY em DESC, id DESC LIMIT 1;
    RETURN jsonb_build_object(
        'id', l.id, 'origem', l.origem, 'rodada', l.rodada, 'nome', l.nome, 'cnpj', l.cnpj,
        'telefones', to_jsonb(l.telefones), 'cidade', l.cidade, 'uf', l.uf, 'nota', l.nota,
        'oferta', l.oferta, 'observacao', l.observacao,
        'situacao', v_sit, 'rotulo', v_rotulo, 'correspondencia', l.correspondencia, 'cliente', v_cli,
        'status', l.status, 'proximo_contato', l.proximo_contato, 'ultimo_contato', v_ult,
        'contato_feito_por', l.contato_feito_por, 'contato_feito_em', l.contato_feito_em,
        'contato_feito_por_nome', (SELECT nome FROM crm.usuarios WHERE id = l.contato_feito_por),
        'vendedor_id', l.vendedor_id, 'vendedor', (SELECT nome FROM crm.vendedores WHERE id = l.vendedor_id),
        'descartado_em', l.descartado_em, 'descarte_motivo', l.descarte_motivo,
        'recebimentos', l.recebimentos, 'recebido_em', l.recebido_em, 'atualizado_em', l.atualizado_em,
        'categoria', l.categoria, 'categoria_auto', l.categoria_auto, 'categoria_manual', l.categoria_manual,
        'receita', CASE WHEN l.receita_em IS NULL THEN NULL ELSE jsonb_build_object(
            'situacao', l.situacao_receita, 'cnae', l.cnae, 'cnae_codigo', l.cnae_codigo,
            'cidade_uf', l.cidade_uf_receita, 'nome_fantasia', l.nome_fantasia, 'responsavel', l.responsavel,
            'socios', l.socios, 'telefone', l.telefone_receita, 'email', l.email_receita,
            'consultado_em', l.receita_em, 'status', l.receita_status) END);
END $$;

-- ------------------------------------------------------------- permissões
REVOKE ALL ON FUNCTION crm._lead_receita_gravar(BIGINT, JSONB) FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm.lead_receita_salvar(BIGINT, JSONB), crm.leads_receita_pendentes(INTEGER),
    crm.lead_receita_atualizar(BIGINT, JSONB), crm.lead_definir_categoria(BIGINT, TEXT)
FROM PUBLIC;
GRANT EXECUTE ON FUNCTION crm.lead_receita_salvar(BIGINT, JSONB), crm.leads_receita_pendentes(INTEGER)
TO crm_web, crm_servico;
GRANT EXECUTE ON FUNCTION crm.lead_receita_atualizar(BIGINT, JSONB), crm.lead_definir_categoria(BIGINT, TEXT) TO crm_app;
