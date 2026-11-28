-- =====================================================================
-- 028 - Consulta SPC pelo site (só consulta; sem inclusão/exclusão)
--
--   * A API do site (papel crm_web) passa a fazer a consulta, sem o serviço
--     separado: as credenciais do SPC ficam nas variáveis do servidor (Render).
--   * O documento consultado vem SEMPRE do cadastro do cliente (quem consulta
--     só escolhe o cliente e o motivo; não dá para digitar um CPF qualquer) e
--     o cliente precisa estar na carteira de quem consulta.
--   * CPF e CNPJ (antes era só CPF): a coluna cpf vira documento.
--   * Resumo da resposta (restrições, valores) em "detalhes". A resposta
--     completa só é guardada nas consultas do ambiente de TESTE do SPC
--     (homologação), para conferir o formato; nunca nas reais.
--   * Origem: spc (real, conta no limite e tem custo), teste (homologação),
--     simulado (resultado fictício) ou cache (reaproveitada). Só reaproveita
--     consulta da mesma origem: um resultado simulado ou de teste nunca é
--     devolvido como se fosse real.
--   Continua igual: quem pode (usuarios.pode_consultar_spc), limite mensal,
--   reaproveitamento por 30 dias, histórico e o relatório da tela Consultas SPC.
-- =====================================================================

ALTER TABLE crm.spc_consultas RENAME COLUMN cpf TO documento;
ALTER TABLE crm.spc_consultas DROP CONSTRAINT IF EXISTS spc_consultas_cpf_check;
ALTER TABLE crm.spc_consultas DROP CONSTRAINT IF EXISTS spc_consultas_origem_check;
ALTER TABLE crm.spc_consultas
    ADD CONSTRAINT spc_consultas_documento_check CHECK (documento ~ '^([0-9]{11}|[0-9]{14})$'),
    ADD CONSTRAINT spc_consultas_origem_check CHECK (origem IN ('spc', 'teste', 'simulado', 'cache')),
    ADD COLUMN detalhes JSONB,
    ADD COLUMN resposta JSONB;

-- ------------------------------------------------------------- internas
-- Só as consultas reais contam no limite. Pendente há mais de 5 min = a consulta caiu no meio: não conta.
CREATE OR REPLACE FUNCTION crm._spc_uso_mes() RETURNS INTEGER
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT count(*)::INTEGER FROM crm.spc_consultas
     WHERE origem = 'spc' AND em >= date_trunc('month', now())
       AND (status = 'ok' OR (status = 'pendente' AND em > now() - interval '5 minutes'))
$$;

CREATE OR REPLACE FUNCTION crm._spc_json(c crm.spc_consultas) RETURNS JSONB
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT jsonb_build_object(
        'consulta_id', c.id, 'em', c.em, 'origem', c.origem, 'status', c.status,
        'score', c.score, 'faixa', crm._spc_faixa(c.score),
        'telefone', c.telefone, 'email', c.email, 'erro', c.erro,
        'simulado', c.origem = 'simulado',
        'tipo', CASE WHEN length(c.documento) = 14 THEN 'CNPJ' ELSE 'CPF' END,
        'detalhes', c.detalhes, 'resposta', c.resposta,
        'por', (SELECT nome FROM crm.usuarios WHERE id = c.usuario_id))
$$;

-- Começa uma consulta: reaproveita a da mesma origem nos últimos N dias (sem custo) ou registra uma pendente.
-- p_origem: 'spc' | 'teste' | 'simulado'
CREATE FUNCTION crm._spc_abrir(v_u crm.usuarios, p_codigo BIGINT, p_doc TEXT, p_motivo TEXT, p_origem TEXT)
RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_doc TEXT := regexp_replace(coalesce(p_doc, ''), '[^0-9]', '', 'g');
    v_motivo TEXT := left(btrim(coalesce(p_motivo, '')), 200);
    v_cache crm.spc_consultas;
    v_id BIGINT;
BEGIN
    IF length(v_doc) NOT IN (11, 14) THEN PERFORM crm._erro('CPF ou CNPJ inválido no cadastro do cliente.'); END IF;
    IF v_motivo = '' THEN PERFORM crm._erro('Informe o motivo da consulta.'); END IF;
    IF p_origem NOT IN ('spc', 'teste', 'simulado') THEN PERFORM crm._erro('Origem da consulta inválida.'); END IF;

    SELECT * INTO v_cache FROM crm.spc_consultas
     WHERE documento = v_doc AND status = 'ok' AND origem = p_origem
       AND em > now() - make_interval(days => crm._param('spc_cache_dias'))
     ORDER BY em DESC LIMIT 1;
    IF FOUND THEN
        INSERT INTO crm.spc_consultas (usuario_id, cliente_codigo, documento, motivo, origem, status, score,
                                       telefone, email, detalhes, concluida_em)
        VALUES (v_u.id, p_codigo, v_doc, v_motivo, 'cache', 'ok', v_cache.score,
                v_cache.telefone, v_cache.email, v_cache.detalhes, now())
        RETURNING id INTO v_id;
        PERFORM crm._auditar(v_u.id, v_u.login, 'spc_consulta',
                             jsonb_build_object('consulta', v_id, 'cliente', p_codigo, 'origem', 'cache'));
        RETURN jsonb_build_object('pronto', TRUE, 'resultado',
            crm._spc_json(v_cache) || jsonb_build_object('consulta_id', v_id, 'reaproveitada', TRUE,
                                                         'reaproveitada_de', v_cache.em));
    END IF;

    IF p_origem = 'spc' THEN
        -- trava: duas consultas ao mesmo tempo não passam do limite
        PERFORM pg_advisory_xact_lock(hashtext('crm.spc_limite'));
        IF crm._spc_uso_mes() >= crm._param('spc_limite_mensal') THEN
            PERFORM crm._erro(format('Limite de %s consultas SPC no mês atingido. Fale com o gestor.',
                                     crm._param('spc_limite_mensal')));
        END IF;
    END IF;
    INSERT INTO crm.spc_consultas (usuario_id, cliente_codigo, documento, motivo, origem)
    VALUES (v_u.id, p_codigo, v_doc, v_motivo, p_origem)
    RETURNING id INTO v_id;
    RETURN jsonb_build_object('pronto', FALSE, 'consulta_id', v_id, 'documento', v_doc,
                              'tipo', CASE WHEN length(v_doc) = 14 THEN 'J' ELSE 'F' END);
END $$;

-- ------------------------------------------------------------- serviço antigo (crm_servico): mesma assinatura
CREATE OR REPLACE FUNCTION crm.spc_iniciar(p_codigo BIGINT, p_cpf TEXT, p_motivo TEXT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    RETURN crm._spc_abrir(crm._exigir_spc(), p_codigo, p_cpf, p_motivo, 'spc');
END $$;

-- ------------------------------------------------------------- site (crm_web)
-- O documento vem do cadastro; o cliente precisa estar visível para quem consulta.
CREATE FUNCTION crm.spc_consultar_cliente(p_codigo BIGINT, p_motivo TEXT, p_origem TEXT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._exigir_spc();
    c crm.clientes := crm._cliente(v_u, p_codigo);
BEGIN
    IF c.tipo_doc NOT IN ('CPF', 'CNPJ') THEN
        PERFORM crm._erro('O cliente está sem CPF/CNPJ válido no cadastro: não dá para consultar o SPC.');
    END IF;
    RETURN crm._spc_abrir(v_u, c.codigo, c.doc_digitos, p_motivo, p_origem);
END $$;

-- Última consulta do cliente (dentro do prazo do reaproveitamento). Agora confere se o cliente é visível
-- para quem pede (antes bastava ter autorização no SPC).
CREATE OR REPLACE FUNCTION crm.spc_ultima(p_codigo BIGINT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._exigir_spc();
    v_cli crm.clientes := crm._cliente(v_u, p_codigo);
    c crm.spc_consultas;
BEGIN
    SELECT * INTO c FROM crm.spc_consultas
     WHERE cliente_codigo = v_cli.codigo AND status IN ('ok', 'erro')
       AND em > now() - make_interval(days => crm._param('spc_cache_dias'))
     ORDER BY em DESC LIMIT 1;
    RETURN CASE WHEN FOUND THEN crm._spc_json(c) END;
END $$;

-- p_resultado: {"score", "telefone", "email", "erro", "detalhes": {...}, "resposta": {...} (só teste)}
CREATE OR REPLACE FUNCTION crm.spc_concluir(p_id BIGINT, p_resultado JSONB, p_simulado BOOLEAN, p_custo NUMERIC)
RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    c crm.spc_consultas;
    v_erro TEXT := nullif(btrim(p_resultado->>'erro'), '');
BEGIN
    IF jsonb_typeof(p_resultado) <> 'object' OR octet_length(p_resultado::TEXT) > 400000 THEN
        PERFORM crm._erro('Resposta do SPC inválida ou grande demais.');
    END IF;
    UPDATE crm.spc_consultas SET
        origem = CASE WHEN p_simulado THEN 'simulado' ELSE origem END,
        status = CASE WHEN v_erro IS NULL THEN 'ok' ELSE 'erro' END,
        score = CASE WHEN jsonb_typeof(p_resultado->'score') = 'number' THEN (p_resultado->>'score')::NUMERIC::INTEGER END,
        telefone = left(nullif(btrim(p_resultado->>'telefone'), ''), 40),
        email = left(lower(nullif(btrim(p_resultado->>'email'), '')), 120),
        erro = left(v_erro, 500),
        detalhes = CASE WHEN jsonb_typeof(p_resultado->'detalhes') = 'object' THEN p_resultado->'detalhes' END,
        resposta = CASE WHEN origem = 'teste' AND jsonb_typeof(p_resultado->'resposta') IN ('object', 'array')
                        THEN p_resultado->'resposta' END,
        custo = CASE WHEN v_erro IS NULL THEN coalesce(p_custo, 0) ELSE 0 END,
        concluida_em = now()
     WHERE id = p_id AND status = 'pendente'
    RETURNING * INTO c;
    IF NOT FOUND THEN PERFORM crm._erro('Consulta não encontrada ou já concluída.'); END IF;
    PERFORM crm._auditar(c.usuario_id, NULL, 'spc_consulta',
                         jsonb_build_object('consulta', c.id, 'cliente', c.cliente_codigo,
                                            'origem', c.origem, 'status', c.status));
    RETURN crm._spc_json(c);
END $$;

-- Relatório: CPF mascarado (dado pessoal); CNPJ completo (empresa)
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
                       'cliente_codigo', c.cliente_codigo, 'motivo', c.motivo, 'custo', c.custo,
                       'cliente_nome', (SELECT nome FROM crm.clientes WHERE codigo = c.cliente_codigo),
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
REVOKE ALL ON FUNCTION crm._spc_abrir(crm.usuarios, BIGINT, TEXT, TEXT, TEXT)
    FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm.spc_consultar_cliente(BIGINT, TEXT, TEXT) FROM PUBLIC, crm_app, crm_servico;
-- só a API do site (crm_web); o programa do computador (crm_app) continua sem poder gravar consultas
GRANT EXECUTE ON FUNCTION
    crm.spc_consultar_cliente(BIGINT, TEXT, TEXT),
    crm.spc_concluir(BIGINT, JSONB, BOOLEAN, NUMERIC)
TO crm_web;
