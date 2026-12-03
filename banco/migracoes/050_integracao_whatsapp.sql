-- =====================================================================
-- 050 - Integração com o kairos AWH (mensagens de WhatsApp)
--
--   Nova permissão de chave: "whatsapp". Com ela, o kairos AWH:
--     1. lista as PESSOAS de contato marcadas com WhatsApp (ficha do cliente ou do lead), para virar o
--        público de uma campanha (crm.whatsapp_contatos). Só leitura; nada de vendas ou valores.
--     2. devolve o que aconteceu com cada mensagem (crm.whatsapp_registrar):
--          enviado      a mensagem saiu    -> contato "WhatsApp / Mensagem enviada" na ficha
--          descadastro  a pessoa respondeu SAIR -> contato "WhatsApp / Pediu para não receber" na ficha
--                       e a pessoa deixa de ir para o AWH (contatos_pessoas.whatsapp_sair_em)
--   Cada evento tem um id do AWH: reenviar o mesmo lote não duplica nada (crm.whatsapp_eventos).
--   O ref de cada pessoa é "pessoa:<id>"; quem não existe mais é ignorado (vai em "ignorados").
-- =====================================================================

ALTER TABLE crm.contatos_pessoas ADD COLUMN whatsapp_sair_em TIMESTAMPTZ;

CREATE TABLE crm.whatsapp_eventos (
    chave_id     BIGINT      NOT NULL REFERENCES crm.integracao_chaves (id) ON DELETE CASCADE,
    evento_id    TEXT        NOT NULL CHECK (length(evento_id) BETWEEN 1 AND 80),
    recebido_em  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (chave_id, evento_id)
);
CREATE INDEX whatsapp_eventos_recebido ON crm.whatsapp_eventos (recebido_em);

-- ------------------------------------------------------------- permissões da chave (+ whatsapp)
CREATE OR REPLACE FUNCTION crm._integracao_escopos(p TEXT[]) RETURNS TEXT[]
LANGUAGE plpgsql STABLE SET search_path = crm, pg_temp AS $$
DECLARE v TEXT[] := ARRAY(SELECT DISTINCT x FROM unnest(coalesce(p, '{}')) x ORDER BY x);
BEGIN
    IF cardinality(v) = 0 THEN
        PERFORM crm._erro('Escolha pelo menos uma permissão para a chave.');
    END IF;
    IF NOT v <@ ARRAY['leads', 'consulta', 'whatsapp'] THEN
        PERFORM crm._erro('Permissão inválida.');
    END IF;
    RETURN v;
END $$;

CREATE OR REPLACE FUNCTION crm._integracao_chave(p_chave TEXT, p_escopo TEXT) RETURNS crm.integracao_chaves
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE k crm.integracao_chaves;
BEGIN
    SELECT * INTO k FROM crm.integracao_chaves
     WHERE chave_hash = ext.digest(coalesce(p_chave, ''), 'sha256') AND revogada_em IS NULL;
    IF NOT FOUND THEN
        RAISE EXCEPTION USING ERRCODE = 'CRM02', MESSAGE = 'Chave de acesso inválida ou cancelada.';
    END IF;
    IF p_escopo IS NOT NULL AND NOT p_escopo = ANY (k.escopos) THEN   -- chave certa, sem esta permissão
        RAISE EXCEPTION USING ERRCODE = 'CRM03', MESSAGE = format(
            'Esta chave não tem permissão para %s. O administrador libera em Usuários e acessos > Integrações.',
            CASE p_escopo WHEN 'consulta' THEN 'consultar os leads'
                          WHEN 'whatsapp' THEN 'trocar contatos com o WhatsApp (kairos AWH)'
                          ELSE 'enviar leads' END);
    END IF;
    UPDATE crm.integracao_chaves SET ultimo_uso = now(), usos = usos + 1 WHERE id = k.id;
    RETURN k;
END $$;

-- ------------------------------------------------------------- pessoas com WhatsApp
-- p_filtros (todos opcionais):
--   origem    todos (padrão) | clientes | leads
--   situacao  todas (padrão) | ativos | inativos   (clientes: comprou nos últimos lead_inativo_dias dias)
--   vendedor  nome do vendedor da carteira (exato, sem diferença de maiúsculas)
--   status    status do cliente ou do lead (ex.: Novo, Em contato)
--   busca     nome da pessoa ou da empresa
--   limite    1 a 5000 (padrão 2000);  pagina  1, 2, ...
-- Devolve também as opções de filtro (vendedores e status em uso), para a tela do AWH.
CREATE FUNCTION crm.whatsapp_contatos(p_chave TEXT, p_filtros JSONB) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    k crm.integracao_chaves := crm._integracao_chave(p_chave, 'whatsapp');
    f JSONB := coalesce(p_filtros, '{}');
    v_origem TEXT := coalesce(nullif(btrim(f->>'origem'), ''), 'todos');
    v_sit TEXT := coalesce(nullif(btrim(f->>'situacao'), ''), 'todas');
    v_vend TEXT := nullif(lower(btrim(f->>'vendedor')), '');
    v_status TEXT := nullif(btrim(f->>'status'), '');
    v_busca TEXT := nullif(lower(btrim(f->>'busca')), '');
    v_dias INTEGER := crm._param('lead_inativo_dias');
    v_limite INTEGER;
    v_pagina INTEGER;
    v_total BIGINT;
    v_itens JSONB;
BEGIN
    IF v_origem NOT IN ('todos', 'clientes', 'leads') THEN
        PERFORM crm._erro('Origem inválida. Use: todos, clientes ou leads.');
    END IF;
    IF v_sit NOT IN ('todas', 'ativos', 'inativos') THEN
        PERFORM crm._erro('Situação inválida. Use: todas, ativos ou inativos.');
    END IF;
    BEGIN
        v_limite := least(greatest(coalesce(nullif(btrim(f->>'limite'), '')::INTEGER, 2000), 1), 5000);
        v_pagina := greatest(coalesce(nullif(btrim(f->>'pagina'), '')::INTEGER, 1), 1);
    EXCEPTION WHEN data_exception THEN
        PERFORM crm._erro('Filtro inválido: "limite" e "pagina" são números.');
    END;

    WITH base AS (
        SELECT p.id, p.nome, p.cargo, p.telefone,
               CASE WHEN p.cliente_codigo IS NOT NULL THEN 'cliente' ELSE 'lead' END AS tipo,
               coalesce(c.nome, l.nome) AS empresa,
               coalesce(c.cidade_uf, nullif(concat_ws('/', l.cidade, l.uf), '')) AS cidade,
               coalesce(c.status, l.status) AS status,
               coalesce(vc.nome, vl.nome) AS vendedor,
               c.ultima_compra,
               c.ultima_compra IS NOT NULL AND c.ultima_compra >= crm._hoje() - v_dias AS ativo
          FROM crm.contatos_pessoas p
          LEFT JOIN crm.clientes c ON c.codigo = p.cliente_codigo
          LEFT JOIN crm.leads l ON l.id = p.lead_id
          LEFT JOIN crm.vendedores vc ON vc.id = c.vendedor_id
          LEFT JOIN crm.vendedores vl ON vl.id = l.vendedor_id
         WHERE p.whatsapp AND p.whatsapp_sair_em IS NULL
           AND length(crm._digitos(p.telefone)) >= 10
           AND (l.id IS NULL OR l.descartado_em IS NULL)
    ), filtrados AS (
        SELECT * FROM base
         WHERE (v_origem = 'todos' OR (v_origem = 'clientes') = (tipo = 'cliente'))
           AND (v_sit = 'todas' OR (tipo = 'cliente' AND ativo = (v_sit = 'ativos')))
           AND (v_vend IS NULL OR lower(vendedor) = v_vend)
           AND (v_status IS NULL OR status = v_status)
           AND (v_busca IS NULL OR lower(nome || ' ' || coalesce(empresa, '')) LIKE '%' || v_busca || '%')
    ), pagina AS (
        SELECT * FROM filtrados ORDER BY empresa, nome, id
         LIMIT v_limite OFFSET (v_pagina - 1) * v_limite
    )
    SELECT (SELECT count(*) FROM filtrados),
           coalesce(jsonb_agg(jsonb_build_object(
               'ref', 'pessoa:' || id, 'nome', nome, 'cargo', cargo, 'telefone', crm._digitos(telefone),
               'tipo', tipo, 'empresa', empresa, 'cidade', cidade, 'status', status, 'vendedor', vendedor,
               'situacao', CASE WHEN tipo = 'lead' THEN 'lead' WHEN ativo THEN 'ativo' ELSE 'inativo' END)
               ORDER BY empresa, nome, id), '[]')
      INTO v_total, v_itens
      FROM pagina;

    RETURN jsonb_build_object(
        'total', v_total, 'pagina', v_pagina, 'limite', v_limite, 'tem_mais', v_pagina * v_limite < v_total,
        'itens', v_itens,
        'opcoes', jsonb_build_object(
            'vendedores', coalesce((SELECT jsonb_agg(nome ORDER BY nome) FROM crm.vendedores WHERE ativo), '[]'),
            'status', coalesce((SELECT jsonb_agg(DISTINCT s ORDER BY s) FROM (
                SELECT status AS s FROM crm.clientes UNION SELECT status FROM crm.leads) x WHERE s IS NOT NULL), '[]')));
END $$;

-- ------------------------------------------------------------- o que aconteceu com cada mensagem
-- p_eventos: {"eventos": [{"id": "...", "ref": "pessoa:12", "tipo": "enviado"|"descadastro",
--                          "em": "2026-12-02T10:00:00-03:00", "campanha": "Revisão de dezembro", "texto": "..."}]}
CREATE FUNCTION crm.whatsapp_registrar(p_chave TEXT, p_eventos JSONB) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    k crm.integracao_chaves := crm._integracao_chave(p_chave, 'whatsapp');
    e JSONB;
    p crm.contatos_pessoas;
    v_id TEXT;
    v_tipo TEXT;
    v_em TIMESTAMPTZ;
    v_res TEXT;
    v_obs TEXT;
    v_registrados INTEGER := 0;
    v_repetidos INTEGER := 0;
    v_ignorados JSONB := '[]';
BEGIN
    IF jsonb_typeof(p_eventos->'eventos') <> 'array' OR jsonb_array_length(p_eventos->'eventos') NOT BETWEEN 1 AND 500 THEN
        PERFORM crm._erro('Envie de 1 a 500 eventos em "eventos".');
    END IF;
    FOR e IN SELECT * FROM jsonb_array_elements(p_eventos->'eventos') LOOP
        v_id := left(btrim(e->>'id'), 80);
        v_tipo := e->>'tipo';
        IF coalesce(v_id, '') = '' OR v_tipo NOT IN ('enviado', 'descadastro') THEN
            v_ignorados := v_ignorados || jsonb_build_object('id', v_id, 'motivo', 'evento inválido');
            CONTINUE;
        END IF;
        INSERT INTO crm.whatsapp_eventos (chave_id, evento_id) VALUES (k.id, v_id) ON CONFLICT DO NOTHING;
        IF NOT FOUND THEN v_repetidos := v_repetidos + 1; CONTINUE; END IF;

        SELECT * INTO p FROM crm.contatos_pessoas
         WHERE id = CASE WHEN e->>'ref' ~ '^pessoa:[0-9]{1,18}$' THEN substr(e->>'ref', 8)::BIGINT END;
        IF NOT FOUND THEN
            v_ignorados := v_ignorados || jsonb_build_object('id', v_id, 'motivo', 'pessoa não encontrada');
            CONTINUE;
        END IF;
        BEGIN
            v_em := least(coalesce(nullif(e->>'em', '')::TIMESTAMPTZ, now()), now());
        EXCEPTION WHEN data_exception THEN v_em := now();
        END;
        v_res := CASE v_tipo WHEN 'enviado' THEN 'Mensagem enviada' ELSE 'Pediu para não receber' END;
        v_obs := left(concat_ws(' · ', p.nome,
                                nullif(format('Campanha "%s"', left(btrim(e->>'campanha'), 120)), 'Campanha ""'),
                                CASE WHEN v_tipo = 'descadastro' THEN 'respondeu SAIR' END,
                                'pelo ' || k.nome), 500);

        IF p.cliente_codigo IS NOT NULL THEN
            INSERT INTO crm.interacoes (cliente_codigo, usuario_id, autor, em, canal, resultado, obs)
            VALUES (p.cliente_codigo, NULL, k.nome, v_em, 'WhatsApp', v_res, v_obs);
        ELSE
            INSERT INTO crm.lead_contatos (lead_id, usuario_id, autor, canal, resultado, obs, em)
            VALUES (p.lead_id, NULL, k.nome, 'WhatsApp', v_res, v_obs, v_em);
        END IF;
        IF v_tipo = 'descadastro' THEN
            UPDATE crm.contatos_pessoas SET whatsapp_sair_em = v_em, atualizado_em = now()
             WHERE id = p.id AND whatsapp_sair_em IS NULL;
        END IF;
        v_registrados := v_registrados + 1;
    END LOOP;
    DELETE FROM crm.whatsapp_eventos WHERE recebido_em < now() - interval '90 days';
    RETURN jsonb_build_object('registrados', v_registrados, 'repetidos', v_repetidos, 'ignorados', v_ignorados);
END $$;

-- ------------------------------------------------------------- permissões
REVOKE ALL ON FUNCTION crm._integracao_escopos(TEXT[]) FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm._integracao_chave(TEXT, TEXT) FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm.whatsapp_contatos(TEXT, JSONB), crm.whatsapp_registrar(TEXT, JSONB) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION crm.whatsapp_contatos(TEXT, JSONB), crm.whatsapp_registrar(TEXT, JSONB) TO crm_web;
