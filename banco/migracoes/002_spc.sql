-- =====================================================================
-- 002 - Consulta SPC (score + contato) para CPF, sob demanda
--
--   * Só consulta quem o gestor autorizar (usuarios.pode_consultar_spc).
--     O gestor sempre pode.
--   * As credenciais do SPC ficam no SERVIÇO (pasta servico/), nunca no app.
--     O serviço usa o papel "crm_servico", o único que pode registrar
--     consultas (spc_iniciar / spc_concluir).
--   * Limite mensal de consultas e cache por CPF (não paga duas vezes).
--   * Toda consulta fica registrada (quem, quando, cliente, motivo, custo).
-- =====================================================================

GRANT USAGE ON SCHEMA crm TO crm_servico;

ALTER TABLE crm.usuarios ADD COLUMN pode_consultar_spc BOOLEAN NOT NULL DEFAULT FALSE;

INSERT INTO crm.parametros VALUES
    ('spc_limite_mensal', '100'),        -- consultas pagas por mês (empresa toda)
    ('spc_cache_dias', '30'),            -- reaproveita consulta do mesmo CPF
    ('spc_score_baixo_risco', '700'),    -- score >= isto: baixo risco
    ('spc_score_alto_risco', '300');     -- score <  isto: alto risco

CREATE TABLE crm.spc_consultas (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    em              TIMESTAMPTZ NOT NULL DEFAULT now(),
    usuario_id      BIGINT      NOT NULL REFERENCES crm.usuarios (id),
    cliente_codigo  BIGINT      NOT NULL,
    cpf             TEXT        NOT NULL CHECK (cpf ~ '^[0-9]{11}$'),
    motivo          TEXT        NOT NULL,
    origem          TEXT        NOT NULL CHECK (origem IN ('spc', 'simulado', 'cache')),
    status          TEXT        NOT NULL DEFAULT 'pendente' CHECK (status IN ('pendente', 'ok', 'erro')),
    score           INTEGER,
    telefone        TEXT,
    email           TEXT,
    erro            TEXT,
    custo           NUMERIC(10, 2) NOT NULL DEFAULT 0,
    concluida_em    TIMESTAMPTZ
);
CREATE INDEX spc_consultas_cpf ON crm.spc_consultas (cpf, em DESC) WHERE status = 'ok';
CREATE INDEX spc_consultas_mes ON crm.spc_consultas (em);

-- ------------------------------------------------------------- internas
CREATE FUNCTION crm._pode_spc(v_u crm.usuarios) RETURNS BOOLEAN
LANGUAGE sql STABLE AS $$
    SELECT v_u.ativo AND (v_u.perfil = 'gestor' OR v_u.pode_consultar_spc)
$$;

CREATE FUNCTION crm._exigir_spc() RETURNS crm.usuarios
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_u crm.usuarios := crm._usuario_atual();
BEGIN
    IF NOT crm._pode_spc(v_u) THEN
        PERFORM crm._erro('Você não tem autorização para consultar o SPC. Fale com o gestor.');
    END IF;
    RETURN v_u;
END $$;

CREATE FUNCTION crm._spc_faixa(p_score INTEGER) RETURNS TEXT
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT CASE
        WHEN p_score IS NULL THEN NULL
        WHEN p_score >= crm._param('spc_score_baixo_risco') THEN 'Baixo risco'
        WHEN p_score <  crm._param('spc_score_alto_risco')  THEN 'Alto risco'
        ELSE 'Médio risco' END
$$;

CREATE FUNCTION crm._spc_uso_mes() RETURNS INTEGER
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT count(*)::INTEGER FROM crm.spc_consultas
     WHERE origem <> 'cache' AND status IN ('ok', 'pendente')
       AND em >= date_trunc('month', now())
$$;

CREATE FUNCTION crm._spc_json(c crm.spc_consultas) RETURNS JSONB
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT jsonb_build_object(
        'consulta_id', c.id, 'em', c.em, 'origem', c.origem, 'status', c.status,
        'score', c.score, 'faixa', crm._spc_faixa(c.score),
        'telefone', c.telefone, 'email', c.email, 'erro', c.erro,
        'simulado', c.origem = 'simulado',
        'por', (SELECT nome FROM crm.usuarios WHERE id = c.usuario_id))
$$;

-- ------------------------------------------------------------- usuários (substitui as da 001)
CREATE OR REPLACE FUNCTION crm._json_usuario(v_u crm.usuarios) RETURNS JSONB
LANGUAGE sql IMMUTABLE AS $$
    SELECT jsonb_build_object('id', v_u.id, 'login', v_u.login, 'nome', v_u.nome,
                              'perfil', v_u.perfil, 'trocar_senha', v_u.trocar_senha,
                              'pode_consultar_spc', v_u.perfil = 'gestor' OR v_u.pode_consultar_spc)
$$;

CREATE OR REPLACE FUNCTION crm.usuarios_listar() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    PERFORM crm._exigir_gestor();
    RETURN coalesce((
        SELECT jsonb_agg(jsonb_build_object(
                   'id', id, 'login', login, 'nome', nome, 'perfil', perfil, 'ativo', ativo,
                   'trocar_senha', trocar_senha,
                   'bloqueado', coalesce(bloqueado_ate > now(), FALSE),
                   'ultimo_acesso', ultimo_acesso,
                   'pode_consultar_spc', perfil = 'gestor' OR pode_consultar_spc)
               ORDER BY perfil, nome)
          FROM crm.usuarios), '[]'::JSONB);
END $$;

CREATE FUNCTION crm.usuario_definir_spc(p_id BIGINT, p_pode BOOLEAN) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_g crm.usuarios := crm._exigir_gestor();
BEGIN
    UPDATE crm.usuarios SET pode_consultar_spc = p_pode WHERE id = p_id AND perfil = 'vendedor';
    IF NOT FOUND THEN PERFORM crm._erro('Só é possível autorizar vendedores.'); END IF;
    PERFORM crm._auditar(v_g.id, v_g.login, CASE WHEN p_pode THEN 'spc_autorizado' ELSE 'spc_desautorizado' END,
                         jsonb_build_object('id', p_id));
END $$;

-- ------------------------------------------------------------- API do app
-- Uso do mês (para mostrar antes de consultar)
CREATE FUNCTION crm.spc_uso_mes() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_u crm.usuarios := crm._usuario_atual();
BEGIN
    RETURN jsonb_build_object('pode', crm._pode_spc(v_u), 'usadas', crm._spc_uso_mes(),
                              'limite', crm._param('spc_limite_mensal'),
                              'cache_dias', crm._param('spc_cache_dias'));
END $$;

-- Última consulta válida do cliente (dentro do prazo do cache)
CREATE FUNCTION crm.spc_ultima(p_codigo BIGINT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE c crm.spc_consultas;
BEGIN
    PERFORM crm._exigir_spc();
    SELECT * INTO c FROM crm.spc_consultas
     WHERE cliente_codigo = p_codigo AND status = 'ok'
       AND em > now() - make_interval(days => crm._param('spc_cache_dias'))
     ORDER BY em DESC LIMIT 1;
    RETURN CASE WHEN FOUND THEN crm._spc_json(c) END;
END $$;

-- Relatório do gestor
CREATE FUNCTION crm.spc_relatorio(p_limite INTEGER DEFAULT 300) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    PERFORM crm._exigir_gestor();
    RETURN jsonb_build_object(
        'usadas_mes', crm._spc_uso_mes(),
        'limite', crm._param('spc_limite_mensal'),
        'custo_mes', (SELECT coalesce(sum(custo), 0) FROM crm.spc_consultas
                       WHERE em >= date_trunc('month', now())),
        'consultas', coalesce((
            SELECT jsonb_agg(crm._spc_json(c) || jsonb_build_object(
                       'cliente_codigo', c.cliente_codigo, 'motivo', c.motivo, 'custo', c.custo,
                       'cpf', substr(c.cpf, 1, 3) || '.***.***-' || substr(c.cpf, 10, 2)) ORDER BY c.em DESC)
              FROM (SELECT * FROM crm.spc_consultas ORDER BY em DESC LIMIT p_limite) c), '[]'::JSONB));
END $$;

-- ------------------------------------------------------------- API do serviço (crm_servico)
-- O serviço define crm.token com o token do usuário que pediu a consulta.
CREATE FUNCTION crm.spc_iniciar(p_codigo BIGINT, p_cpf TEXT, p_motivo TEXT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._exigir_spc();
    v_cpf TEXT := regexp_replace(coalesce(p_cpf, ''), '[^0-9]', '', 'g');
    v_cache crm.spc_consultas;
    v_id BIGINT;
BEGIN
    IF length(v_cpf) <> 11 THEN PERFORM crm._erro('CPF inválido.'); END IF;
    IF coalesce(btrim(p_motivo), '') = '' THEN PERFORM crm._erro('Informe o motivo da consulta.'); END IF;

    -- mesmo CPF consultado há pouco: reaproveita (sem custo)
    SELECT * INTO v_cache FROM crm.spc_consultas
     WHERE cpf = v_cpf AND status = 'ok' AND origem <> 'cache'
       AND em > now() - make_interval(days => crm._param('spc_cache_dias'))
     ORDER BY em DESC LIMIT 1;
    IF FOUND THEN
        INSERT INTO crm.spc_consultas (usuario_id, cliente_codigo, cpf, motivo, origem, status, score,
                                       telefone, email, concluida_em)
        VALUES (v_u.id, p_codigo, v_cpf, p_motivo, 'cache', 'ok', v_cache.score,
                v_cache.telefone, v_cache.email, now())
        RETURNING id INTO v_id;
        PERFORM crm._auditar(v_u.id, v_u.login, 'spc_consulta', jsonb_build_object('consulta', v_id, 'cliente', p_codigo, 'origem', 'cache'));
        RETURN jsonb_build_object('pronto', TRUE, 'resultado',
            crm._spc_json(v_cache) || jsonb_build_object('consulta_id', v_id, 'reaproveitada', TRUE));
    END IF;

    -- limite mensal (trava para duas consultas simultâneas não passarem do limite)
    PERFORM pg_advisory_xact_lock(hashtext('crm.spc_limite'));
    IF crm._spc_uso_mes() >= crm._param('spc_limite_mensal') THEN
        PERFORM crm._erro(format('Limite de %s consultas SPC no mês atingido. Fale com o gestor.',
                                 crm._param('spc_limite_mensal')));
    END IF;
    INSERT INTO crm.spc_consultas (usuario_id, cliente_codigo, cpf, motivo, origem)
    VALUES (v_u.id, p_codigo, v_cpf, p_motivo, 'spc')
    RETURNING id INTO v_id;
    RETURN jsonb_build_object('pronto', FALSE, 'consulta_id', v_id);
END $$;

-- p_resultado: {"score": int|null, "telefone": text|null, "email": text|null, "erro": text|null}
CREATE FUNCTION crm.spc_concluir(p_id BIGINT, p_resultado JSONB, p_simulado BOOLEAN, p_custo NUMERIC)
RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE c crm.spc_consultas;
BEGIN
    UPDATE crm.spc_consultas SET
        origem = CASE WHEN p_simulado THEN 'simulado' ELSE 'spc' END,
        status = CASE WHEN p_resultado ? 'erro' AND p_resultado->>'erro' IS NOT NULL THEN 'erro' ELSE 'ok' END,
        score = (p_resultado->>'score')::INTEGER,
        telefone = nullif(btrim(p_resultado->>'telefone'), ''),
        email = lower(nullif(btrim(p_resultado->>'email'), '')),
        erro = p_resultado->>'erro',
        custo = coalesce(p_custo, 0),
        concluida_em = now()
     WHERE id = p_id AND status = 'pendente'
    RETURNING * INTO c;
    IF NOT FOUND THEN PERFORM crm._erro('Consulta não encontrada ou já concluída.'); END IF;
    PERFORM crm._auditar(c.usuario_id, NULL, 'spc_consulta',
                         jsonb_build_object('consulta', c.id, 'cliente', c.cliente_codigo,
                                            'origem', c.origem, 'status', c.status));
    RETURN crm._spc_json(c);
END $$;

-- ------------------------------------------------------------- permissões
REVOKE ALL ON ALL TABLES IN SCHEMA crm FROM PUBLIC, crm_app, crm_servico;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA crm FROM PUBLIC, crm_app, crm_servico;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA crm FROM PUBLIC, crm_app, crm_servico;
GRANT EXECUTE ON FUNCTION
    crm.login(TEXT, TEXT, TEXT), crm.logout(), crm.eu(), crm.trocar_senha(TEXT, TEXT),
    crm.usuarios_listar(), crm.usuario_criar(TEXT, TEXT, TEXT),
    crm.usuario_redefinir_senha(BIGINT, TEXT), crm.usuario_definir_ativo(BIGINT, BOOLEAN),
    crm.usuario_definir_spc(BIGINT, BOOLEAN),
    crm.spc_uso_mes(), crm.spc_ultima(BIGINT), crm.spc_relatorio(INTEGER)
TO crm_app;
GRANT EXECUTE ON FUNCTION
    crm.spc_iniciar(BIGINT, TEXT, TEXT),
    crm.spc_concluir(BIGINT, JSONB, BOOLEAN, NUMERIC)
TO crm_servico;
