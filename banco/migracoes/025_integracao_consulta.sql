-- =====================================================================
-- 025 - Chave de integração que CONSULTA os leads da aba Oportunidades
--
--   Cada chave passa a ter permissões (escopos), escolhidas pelo admin ao
--   gerar a chave e editáveis depois (sem trocar a chave):
--     leads      enviar leads (o que já existia: POST /api/integracao/leads)
--     consulta   consultar os leads da aba Oportunidades e o andamento de
--                cada um: status, com quem está, contatos feitos, descarte
--                (GET /api/integracao/leads). Só leitura: não muda nada.
--   As chaves que já existem continuam só com "leads".
--
--   A consulta mostra só o que é do lead (o que o outro sistema mandou, a
--   Receita e o andamento no CRM). Do cliente do ERP achado no cruzamento
--   vão só a situação (novo / cliente ativo / inativo / provável) e o nome do
--   vendedor responsável: nada de vendas, valores ou outros clientes.
-- =====================================================================

-- ------------------------------------------------------------- escopos
CREATE FUNCTION crm._integracao_escopos(p TEXT[]) RETURNS TEXT[]
LANGUAGE plpgsql STABLE SET search_path = crm, pg_temp AS $$
DECLARE v TEXT[] := ARRAY(SELECT DISTINCT x FROM unnest(coalesce(p, '{}')) x ORDER BY x);
BEGIN
    IF cardinality(v) = 0 THEN
        PERFORM crm._erro('Escolha pelo menos uma permissão para a chave.');
    END IF;
    IF NOT v <@ ARRAY['leads', 'consulta'] THEN
        PERFORM crm._erro('Permissão inválida.');
    END IF;
    RETURN v;
END $$;

-- p_escopo NULL: qualquer chave ativa (o "ping" de teste). Chave certa sem a permissão: CRM03 (a API devolve 403).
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
            CASE p_escopo WHEN 'consulta' THEN 'consultar os leads' ELSE 'enviar leads' END);
    END IF;
    UPDATE crm.integracao_chaves SET ultimo_uso = now(), usos = usos + 1 WHERE id = k.id;
    RETURN k;
END $$;

CREATE OR REPLACE FUNCTION crm.integracao_conferir(p_chave TEXT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE k crm.integracao_chaves := crm._integracao_chave(p_chave, NULL);
BEGIN
    RETURN jsonb_build_object('ok', TRUE, 'nome', k.nome, 'escopos', to_jsonb(k.escopos));
END $$;

-- ------------------------------------------------------------- chaves (admin): criar com permissões / editar
DROP FUNCTION crm.integracao_chave_criar(TEXT);

CREATE FUNCTION crm.integracao_chave_criar(p_nome TEXT, p_escopos TEXT[]) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_g crm.usuarios := crm._exigir_tela('usuarios');
    v_chave TEXT := 'kai_' || encode(ext.gen_random_bytes(24), 'hex');
    v_nome TEXT := btrim(coalesce(p_nome, ''));
    v_esc TEXT[] := crm._integracao_escopos(p_escopos);
    v_id BIGINT;
BEGIN
    IF length(v_nome) NOT BETWEEN 2 AND 60 THEN
        PERFORM crm._erro('Dê um nome para a chave (ex.: OpenBot).');
    END IF;
    IF (SELECT count(*) FROM crm.integracao_chaves WHERE revogada_em IS NULL) >= 10 THEN
        PERFORM crm._erro('Já existem 10 chaves ativas. Cancele alguma antes de criar outra.');
    END IF;
    INSERT INTO crm.integracao_chaves (nome, prefixo, chave_hash, escopos, criada_por)
    VALUES (v_nome, left(v_chave, 12), ext.digest(v_chave, 'sha256'), v_esc, v_g.id)
    RETURNING id INTO v_id;
    PERFORM crm._auditar(v_g.id, v_g.login, 'integracao_chave_criada',
                         jsonb_build_object('id', v_id, 'nome', v_nome, 'escopos', to_jsonb(v_esc)));
    RETURN jsonb_build_object('id', v_id, 'nome', v_nome, 'prefixo', left(v_chave, 12), 'chave', v_chave,
                              'escopos', to_jsonb(v_esc));
END $$;

CREATE FUNCTION crm.integracao_chave_escopos(p_id BIGINT, p_escopos TEXT[]) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_g crm.usuarios := crm._exigir_tela('usuarios');
    v_esc TEXT[] := crm._integracao_escopos(p_escopos);
BEGIN
    UPDATE crm.integracao_chaves SET escopos = v_esc WHERE id = p_id AND revogada_em IS NULL;
    IF NOT FOUND THEN PERFORM crm._erro('Chave não encontrada ou já cancelada.'); END IF;
    PERFORM crm._auditar(v_g.id, v_g.login, 'integracao_chave_permissoes',
                         jsonb_build_object('id', p_id, 'escopos', to_jsonb(v_esc)));
END $$;

-- ------------------------------------------------------------- consulta (sem sessão: a chave é a autenticação)
-- p_filtros (todos opcionais):
--   situacao  todas (padrão: os da aba, sem os descartados) | novo | cliente_ativo | cliente_inativo |
--             provavel_cliente | descartados | tudo (com os descartados)
--   status    Novo | Em contato | Em negociação | Sem interesse | Contato a revisar | Convertido
--   origem    nome de quem enviou (ex.: OpenBot; "Importação" = colados pelo gestor)
--   rodada, cnpj (só dígitos ou formatado), busca (nome, cidade, telefone)
--   desde     só os que mudaram desde esta data/hora (ISO 8601): para buscar só as novidades
--   limite    1 a 500 (padrão 100);  pagina  1, 2, ...
-- Ordem: o que mudou por último primeiro.
CREATE FUNCTION crm.leads_consultar(p_chave TEXT, p_filtros JSONB) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    k crm.integracao_chaves := crm._integracao_chave(p_chave, 'consulta');
    f JSONB := coalesce(p_filtros, '{}');
    v_sit TEXT := coalesce(nullif(btrim(f->>'situacao'), ''), 'todas');
    v_status TEXT := nullif(btrim(f->>'status'), '');
    v_origem TEXT := nullif(lower(btrim(f->>'origem')), '');
    v_rodada TEXT := nullif(btrim(f->>'rodada'), '');
    v_cnpj TEXT := nullif(crm._digitos(f->>'cnpj'), '');
    v_busca TEXT := nullif(crm._lead_norm(f->>'busca'), '');
    v_fone TEXT := CASE WHEN length(crm._digitos(f->>'busca')) >= 4 THEN crm._digitos(f->>'busca') END;
    v_desde TIMESTAMPTZ;
    v_limite INTEGER;
    v_pagina INTEGER;
    v_total BIGINT;
    v_itens JSONB;
BEGIN
    IF v_sit NOT IN ('todas', 'novo', 'cliente_ativo', 'cliente_inativo', 'provavel_cliente', 'descartados', 'tudo') THEN
        PERFORM crm._erro('Situação inválida. Use: todas, novo, cliente_ativo, cliente_inativo, provavel_cliente, descartados ou tudo.');
    END IF;
    IF v_status IS NOT NULL AND v_status NOT IN ('Novo', 'Em contato', 'Em negociação', 'Sem interesse',
                                                'Contato a revisar', 'Convertido') THEN
        PERFORM crm._erro('Status inválido.');
    END IF;
    BEGIN
        v_desde := nullif(btrim(f->>'desde'), '')::TIMESTAMPTZ;
        v_limite := least(greatest(coalesce(nullif(btrim(f->>'limite'), '')::INTEGER, 100), 1), 500);
        v_pagina := greatest(coalesce(nullif(btrim(f->>'pagina'), '')::INTEGER, 1), 1);
    EXCEPTION WHEN data_exception THEN
        PERFORM crm._erro('Filtro inválido: "desde" é data/hora (ex.: 2026-11-13T08:00:00-03:00); "limite" e "pagina" são números.');
    END;

    WITH base AS (
        SELECT l, crm._lead_json(l) AS j
          FROM crm.leads l
         WHERE (v_sit = 'tudo' OR (l.descartado_em IS NULL) = (v_sit <> 'descartados'))
           AND (v_status IS NULL OR l.status = v_status)
           AND (v_origem IS NULL OR lower(l.origem) = v_origem)
           AND (v_rodada IS NULL OR l.rodada = v_rodada)
           AND (v_cnpj IS NULL OR l.cnpj = v_cnpj)
           AND (v_desde IS NULL OR l.atualizado_em >= v_desde)
           AND (v_busca IS NULL OR ' ' || l.nome_norm || ' ' || coalesce(l.cidade_norm, '') || ' ' LIKE '%' || v_busca || '%'
                OR (v_fone IS NOT NULL AND (coalesce(l.cnpj, '') LIKE '%' || v_fone || '%'
                                            OR array_to_string(l.telefones, ' ') LIKE '%' || v_fone || '%')))
    ), filtrados AS (
        SELECT * FROM base
         WHERE v_sit IN ('todas', 'descartados', 'tudo') OR j->>'situacao' = v_sit
    ), pagina AS (
        SELECT * FROM filtrados
         ORDER BY (l).atualizado_em DESC, (l).id DESC
         LIMIT v_limite OFFSET (v_pagina - 1) * v_limite
    )
    SELECT (SELECT count(*) FROM filtrados),
           coalesce(jsonb_agg(jsonb_build_object(
               'id', (l).id, 'origem', (l).origem, 'rodada', (l).rodada, 'nome', (l).nome, 'cnpj', (l).cnpj,
               'telefones', j->'telefones', 'cidade', (l).cidade, 'uf', (l).uf, 'nota', (l).nota,
               'oferta', (l).oferta, 'observacao', (l).observacao, 'categoria', (l).categoria,
               'situacao', j->'situacao', 'rotulo', j->'rotulo',
               'status', (l).status, 'proximo_contato', (l).proximo_contato,
               'vendedor', coalesce(j->>'vendedor', j->'cliente'->>'vendedor'),
               'contato_feito_por', j->'contato_feito_por_nome', 'contato_feito_em', (l).contato_feito_em,
               'contatos', coalesce((SELECT jsonb_agg(jsonb_build_object('em', c.em, 'autor', c.autor, 'canal', c.canal,
                                                                         'resultado', c.resultado, 'obs', c.obs)
                                                      ORDER BY c.em DESC, c.id DESC)
                                       FROM crm.lead_contatos c WHERE c.lead_id = (l).id), '[]'),
               'descartado', (l).descartado_em IS NOT NULL, 'descartado_em', (l).descartado_em,
               'descarte_motivo', (l).descarte_motivo,
               'receita', j->'receita',
               'recebimentos', (l).recebimentos, 'recebido_em', (l).recebido_em, 'atualizado_em', (l).atualizado_em)
               ORDER BY (l).atualizado_em DESC, (l).id DESC), '[]')
      INTO v_total, v_itens
      FROM pagina;

    RETURN jsonb_build_object('total', v_total, 'pagina', v_pagina, 'limite', v_limite,
                              'tem_mais', v_pagina * v_limite < v_total, 'itens', v_itens,
                              'consultado_em', now());
END $$;

-- ------------------------------------------------------------- permissões
REVOKE ALL ON FUNCTION crm._integracao_escopos(TEXT[]) FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm._integracao_chave(TEXT, TEXT) FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm.leads_consultar(TEXT, JSONB), crm.integracao_chave_criar(TEXT, TEXT[]),
    crm.integracao_chave_escopos(BIGINT, TEXT[])
FROM PUBLIC;
GRANT EXECUTE ON FUNCTION crm.leads_consultar(TEXT, JSONB) TO crm_web;
GRANT EXECUTE ON FUNCTION crm.integracao_chave_criar(TEXT, TEXT[]), crm.integracao_chave_escopos(BIGINT, TEXT[]) TO crm_app;
