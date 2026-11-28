-- =====================================================================
-- 033 - Funil de vendas (negócios em kanban), só na web
--
--   * O negócio NASCE NO KAIROS, sempre ligado a um cliente do ERP ou a
--     um lead (não há cadastro paralelo de empresas/pessoas, como na versão
--     descartada da 015). Quando a API do ERP chegar, o orçamento feito lá
--     se liga ao negócio (coluna orcamento_numero, já reservada).
--   * Um funil ('vendas'), com etapas editáveis pelo gestor (nome, ordem,
--     probabilidade). O banco já aceita outros funis no futuro (coluna funil).
--   * Fechar: Ganho ou Perdido. Perdido exige o motivo (lista fixa; "Outro"
--     exige o texto). Pode reabrir.
--   * Quem vê: o gestor vê todos; o vendedor vê os negócios dele (dono).
--     Criar exige poder abrir o cliente/lead (mesma regra das fichas).
--   * "Dias parado": desde a última mudança de etapa (etapa_desde).
--   * Tudo fica no histórico do negócio (crm.negocio_historico).
--   * Tela nova "funil" (grupo VENDAS). Os perfis que já têm Carteira ou
--     Oportunidades ganham a tela automaticamente.
-- =====================================================================

-- ------------------------------------------------------------- telas
CREATE OR REPLACE FUNCTION crm._telas_do_perfil(p_perfil TEXT) RETURNS TEXT[]
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE WHEN p_perfil = 'gestor'
        THEN ARRAY['dashboard', 'relatorio', 'ultimas', 'funil', 'carteira', 'oportunidades', 'campanhas', 'metas', 'spc',
                   'fiscal_simulador', 'fiscal_classificacao']
        ELSE ARRAY['dashboard', 'relatorio', 'ultimas', 'funil', 'carteira', 'oportunidades', 'contatos', 'campanhas'] END
$$;

CREATE OR REPLACE FUNCTION crm._telas(v_u crm.usuarios) RETURNS TEXT[]
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT CASE
        WHEN v_u.login = 'admin'
            THEN ARRAY['dashboard', 'relatorio', 'ultimas', 'funil', 'carteira', 'oportunidades', 'campanhas',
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

-- quem já trabalha com clientes ganha o funil
UPDATE crm.perfis SET telas = array_append(telas, 'funil')
 WHERE ('carteira' = ANY (telas) OR 'oportunidades' = ANY (telas)) AND NOT 'funil' = ANY (telas);

-- ------------------------------------------------------------- tabelas
CREATE TABLE crm.funil_etapas (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    funil          TEXT     NOT NULL DEFAULT 'vendas',
    nome           TEXT     NOT NULL CHECK (length(btrim(nome)) BETWEEN 1 AND 40),
    ordem          INTEGER  NOT NULL,
    probabilidade  SMALLINT NOT NULL DEFAULT 0 CHECK (probabilidade BETWEEN 0 AND 100),
    tipo           TEXT     NOT NULL DEFAULT 'aberta' CHECK (tipo IN ('aberta', 'ganho', 'perdido')),
    ativa          BOOLEAN  NOT NULL DEFAULT TRUE
);
CREATE UNIQUE INDEX funil_etapas_fim ON crm.funil_etapas (funil, tipo) WHERE tipo <> 'aberta';
INSERT INTO crm.funil_etapas (nome, ordem, probabilidade, tipo) VALUES
    ('Prospecção', 1, 10, 'aberta'), ('Contato feito', 2, 20, 'aberta'), ('Especificação técnica', 3, 40, 'aberta'),
    ('Orçamento', 4, 60, 'aberta'), ('Negociação', 5, 80, 'aberta'),
    ('Ganho', 90, 100, 'ganho'), ('Perdido', 91, 0, 'perdido');

CREATE TABLE crm.negocios (
    id                BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    funil             TEXT          NOT NULL DEFAULT 'vendas',
    titulo            TEXT          NOT NULL CHECK (length(btrim(titulo)) BETWEEN 1 AND 150),
    cliente_codigo    BIGINT        REFERENCES crm.clientes (codigo) ON DELETE SET NULL,
    lead_id           BIGINT        REFERENCES crm.leads (id) ON DELETE SET NULL,
    alvo_nome         TEXT          NOT NULL,   -- nome do cliente/lead quando o negócio foi criado (fica se o cadastro sumir)
    etapa_id          BIGINT        NOT NULL REFERENCES crm.funil_etapas (id),
    situacao          TEXT          NOT NULL DEFAULT 'aberto' CHECK (situacao IN ('aberto', 'ganho', 'perdido')),
    valor             NUMERIC(15, 2) NOT NULL DEFAULT 0 CHECK (valor >= 0),
    probabilidade     SMALLINT      CHECK (probabilidade BETWEEN 0 AND 100),   -- NULL = a da etapa
    previsao          DATE,
    origem            TEXT,
    obs               TEXT          CHECK (length(obs) <= 4000),
    dono_id           BIGINT        NOT NULL REFERENCES crm.usuarios (id),
    motivo_perda      TEXT,
    motivo_perda_obs  TEXT          CHECK (length(motivo_perda_obs) <= 1000),
    fechado_em        TIMESTAMPTZ,
    orcamento_numero  TEXT,         -- ligação com o orçamento do ERP (quando a API chegar)
    etapa_desde       TIMESTAMPTZ   NOT NULL DEFAULT now(),
    criado_por        BIGINT        REFERENCES crm.usuarios (id),
    criado_em         TIMESTAMPTZ   NOT NULL DEFAULT now(),
    atualizado_em     TIMESTAMPTZ   NOT NULL DEFAULT now(),
    CHECK ((situacao = 'perdido') = (motivo_perda IS NOT NULL))
);
CREATE INDEX negocios_abertos ON crm.negocios (funil, situacao, etapa_id);
CREATE INDEX negocios_dono ON crm.negocios (dono_id, situacao);
CREATE INDEX negocios_cliente ON crm.negocios (cliente_codigo) WHERE cliente_codigo IS NOT NULL;
CREATE INDEX negocios_lead ON crm.negocios (lead_id) WHERE lead_id IS NOT NULL;

CREATE TABLE crm.negocio_historico (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    negocio_id  BIGINT      NOT NULL REFERENCES crm.negocios (id) ON DELETE CASCADE,
    em          TIMESTAMPTZ NOT NULL DEFAULT now(),
    usuario_id  BIGINT      REFERENCES crm.usuarios (id),
    autor       TEXT        NOT NULL,
    evento      TEXT        NOT NULL,   -- criado | etapa | ganho | perdido | reaberto | editado | dono
    detalhe     TEXT
);
CREATE INDEX negocio_historico_neg ON crm.negocio_historico (negocio_id, em DESC);

-- ------------------------------------------------------------- internas
CREATE FUNCTION crm._funil_motivos() RETURNS TEXT[]
LANGUAGE sql IMMUTABLE AS $$
    SELECT ARRAY['Preço', 'Prazo de entrega', 'Especificação técnica não atende', 'Comprou do concorrente',
                 'Sem retorno do cliente', 'Projeto adiado ou cancelado', 'Outro']
$$;

CREATE FUNCTION crm._funil_origens() RETURNS TEXT[]
LANGUAGE sql IMMUTABLE AS $$
    SELECT ARRAY['Cliente da carteira', 'Prospecção', 'Indicação', 'Site', 'OpenBot', 'Feira / evento',
                 'Campanha', 'Outro']
$$;

CREATE FUNCTION crm._funil_usuario() RETURNS crm.usuarios
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_u crm.usuarios := crm._usuario_atual();
BEGIN
    IF NOT 'funil' = ANY (crm._telas(v_u)) THEN
        PERFORM crm._erro('Seu acesso não inclui o Funil de vendas. Fale com o administrador.');
    END IF;
    RETURN v_u;
END $$;

-- Negócio que a pessoa pode ver/alterar (gestor: todos; vendedor: os dele)
CREATE FUNCTION crm._negocio(v_u crm.usuarios, p_id BIGINT) RETURNS crm.negocios
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE n crm.negocios;
BEGIN
    SELECT * INTO n FROM crm.negocios WHERE id = p_id FOR UPDATE;
    IF NOT FOUND OR NOT (v_u.perfil = 'gestor' OR n.dono_id = v_u.id) THEN
        PERFORM crm._erro('Negócio não encontrado.');
    END IF;
    RETURN n;
END $$;

CREATE FUNCTION crm._negocio_registrar(p_id BIGINT, v_u crm.usuarios, p_evento TEXT, p_detalhe TEXT) RETURNS VOID
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    INSERT INTO crm.negocio_historico (negocio_id, usuario_id, autor, evento, detalhe)
    VALUES (p_id, v_u.id, v_u.nome, p_evento, left(p_detalhe, 500))
$$;

CREATE FUNCTION crm._negocio_json(n crm.negocios) RETURNS JSONB
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT jsonb_build_object(
        'id', n.id, 'titulo', n.titulo, 'situacao', n.situacao, 'valor', n.valor,
        'cliente_codigo', n.cliente_codigo, 'lead_id', n.lead_id, 'alvo_nome', n.alvo_nome,
        'alvo', CASE WHEN n.cliente_codigo IS NOT NULL THEN 'cliente' WHEN n.lead_id IS NOT NULL THEN 'lead' END,
        'etapa_id', n.etapa_id, 'etapa', e.nome, 'etapa_tipo', e.tipo,
        'probabilidade', coalesce(n.probabilidade, e.probabilidade), 'probabilidade_propria', n.probabilidade IS NOT NULL,
        'previsao', n.previsao, 'origem', n.origem, 'obs', n.obs,
        'dono_id', n.dono_id, 'dono', (SELECT nome FROM crm.usuarios WHERE id = n.dono_id),
        'motivo_perda', n.motivo_perda, 'motivo_perda_obs', n.motivo_perda_obs, 'fechado_em', n.fechado_em,
        'orcamento_numero', n.orcamento_numero, 'etapa_desde', n.etapa_desde,
        'dias_parado', greatest(0, (crm._hoje() - (n.etapa_desde AT TIME ZONE 'America/Sao_Paulo')::DATE)),
        'previsao_vencida', n.situacao = 'aberto' AND n.previsao < crm._hoje(),
        'criado_em', n.criado_em, 'atualizado_em', n.atualizado_em)
      FROM crm.funil_etapas e WHERE e.id = n.etapa_id
$$;

-- ------------------------------------------------------------- funções da web
CREATE FUNCTION crm.funil_opcoes() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_u crm.usuarios := crm._funil_usuario();
BEGIN
    RETURN jsonb_build_object(
        'eu', v_u.id, 'gestor', v_u.perfil = 'gestor',
        'etapas', coalesce((SELECT jsonb_agg(jsonb_build_object('id', id, 'nome', nome, 'ordem', ordem,
                                   'probabilidade', probabilidade, 'tipo', tipo) ORDER BY ordem)
                              FROM crm.funil_etapas WHERE funil = 'vendas' AND ativa), '[]'),
        'motivos_perda', to_jsonb(crm._funil_motivos()),
        'origens', to_jsonb(crm._funil_origens()),
        'usuarios', coalesce((
            SELECT jsonb_agg(jsonb_build_object('id', u.id, 'nome', u.nome) ORDER BY u.nome)
              FROM crm.usuarios u
             WHERE u.ativo AND u.login <> 'admin' AND (v_u.perfil = 'gestor' OR u.id = v_u.id)), '[]'));
END $$;

-- p_filtros: {situacao: 'aberto'|'ganho'|'perdido'|'todos', dono_id, busca, cliente_codigo, lead_id, origem,
--             de, ate (fechado_em, para ganhos/perdidos)}
CREATE FUNCTION crm.negocios_listar(p_filtros JSONB) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._funil_usuario();
    f JSONB := coalesce(p_filtros, '{}');
    v_sit TEXT := coalesce(nullif(f->>'situacao', ''), 'aberto');
    v_dono BIGINT := nullif(f->>'dono_id', '')::BIGINT;
    v_busca TEXT := nullif(crm._norm(btrim(coalesce(f->>'busca', ''))), '');
    v_cli BIGINT := nullif(f->>'cliente_codigo', '')::BIGINT;
    v_lead BIGINT := nullif(f->>'lead_id', '')::BIGINT;
    v_origem TEXT := nullif(f->>'origem', '');
    v_de DATE := nullif(f->>'de', '')::DATE;
    v_ate DATE := nullif(f->>'ate', '')::DATE;
BEGIN
    IF v_sit NOT IN ('aberto', 'ganho', 'perdido', 'todos') THEN PERFORM crm._erro('Situação inválida.'); END IF;
    RETURN coalesce((
        SELECT jsonb_agg(crm._negocio_json(n) ORDER BY n.situacao, n.atualizado_em DESC)
          FROM (SELECT n.id FROM crm.negocios n
                 WHERE n.funil = 'vendas'
                   AND (v_u.perfil = 'gestor' OR n.dono_id = v_u.id)
                   AND (v_sit = 'todos' OR n.situacao = v_sit)
                   AND (v_dono IS NULL OR n.dono_id = v_dono)
                   AND (v_cli IS NULL OR n.cliente_codigo = v_cli)
                   AND (v_lead IS NULL OR n.lead_id = v_lead)
                   AND (v_origem IS NULL OR n.origem = v_origem)
                   AND (v_de IS NULL OR n.fechado_em >= v_de)
                   AND (v_ate IS NULL OR n.fechado_em < v_ate + 1)
                   AND (v_busca IS NULL OR crm._norm(concat_ws(' ', n.titulo, n.alvo_nome, n.orcamento_numero))
                                           LIKE '%' || v_busca || '%')
                 ORDER BY n.atualizado_em DESC
                 LIMIT 500) x
          JOIN crm.negocios n ON n.id = x.id), '[]');
END $$;

CREATE FUNCTION crm.negocio_abrir(p_id BIGINT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._funil_usuario();
    n crm.negocios := crm._negocio(v_u, p_id);
BEGIN
    RETURN crm._negocio_json(n) || jsonb_build_object(
        'historico', coalesce((SELECT jsonb_agg(jsonb_build_object('em', h.em, 'autor', h.autor, 'evento', h.evento,
                                                                    'detalhe', h.detalhe) ORDER BY h.em DESC, h.id DESC)
                                 FROM crm.negocio_historico h WHERE h.negocio_id = n.id), '[]'));
END $$;

-- p_id NULL = novo (p_dados: titulo, cliente_codigo | lead_id, valor, previsao, origem, obs, etapa_id, dono_id,
--                    probabilidade). Senão altera os campos enviados (o cliente/lead não muda).
CREATE FUNCTION crm.negocio_salvar(p_id BIGINT, p_dados JSONB) RETURNS BIGINT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._funil_usuario();
    d JSONB := coalesce(p_dados, '{}');
    n crm.negocios;
    c crm.clientes;
    l crm.leads;
    e crm.funil_etapas;
    v_mud TEXT[] := '{}';
BEGIN
    IF p_id IS NULL THEN
        IF (d->>'cliente_codigo') IS NOT NULL AND (d->>'lead_id') IS NOT NULL THEN
            PERFORM crm._erro('Escolha um cliente OU um lead.');
        ELSIF (d->>'cliente_codigo') IS NOT NULL THEN
            c := crm._cliente(v_u, (d->>'cliente_codigo')::BIGINT);
            n.cliente_codigo := c.codigo; n.alvo_nome := c.nome;
        ELSIF (d->>'lead_id') IS NOT NULL THEN
            l := crm._lead(v_u, (d->>'lead_id')::BIGINT, FALSE);
            n.lead_id := l.id; n.alvo_nome := l.nome;
        ELSE
            PERFORM crm._erro('Escolha o cliente ou o lead do negócio.');
        END IF;
        SELECT * INTO e FROM crm.funil_etapas
         WHERE funil = 'vendas' AND ativa AND tipo = 'aberta'
           AND (id = nullif(d->>'etapa_id', '')::BIGINT OR d->>'etapa_id' IS NULL OR d->>'etapa_id' = '')
         ORDER BY ordem LIMIT 1;
        IF NOT FOUND THEN PERFORM crm._erro('Etapa inválida.'); END IF;
        n.etapa_id := e.id; n.situacao := 'aberto'; n.dono_id := v_u.id; n.valor := 0;
    ELSE
        n := crm._negocio(v_u, p_id);
    END IF;

    IF p_id IS NULL OR d ? 'titulo' THEN
        n.titulo := nullif(btrim(coalesce(d->>'titulo', '')), '');
        IF n.titulo IS NULL THEN PERFORM crm._erro('Informe o título do negócio.'); END IF;
        IF length(n.titulo) > 150 THEN PERFORM crm._erro('Título muito longo (até 150 caracteres).'); END IF;
    END IF;
    IF d ? 'valor' THEN
        n.valor := coalesce(nullif(d->>'valor', '')::NUMERIC, 0);
        IF n.valor < 0 OR n.valor > 9999999999999 THEN PERFORM crm._erro('Valor inválido.'); END IF;
        IF p_id IS NOT NULL THEN v_mud := array_append(v_mud, 'valor'); END IF;
    END IF;
    IF d ? 'previsao' THEN n.previsao := nullif(d->>'previsao', '')::DATE; END IF;
    IF d ? 'origem' THEN
        n.origem := nullif(d->>'origem', '');
        IF n.origem IS NOT NULL AND NOT n.origem = ANY (crm._funil_origens()) THEN PERFORM crm._erro('Origem inválida.'); END IF;
    END IF;
    IF d ? 'obs' THEN n.obs := nullif(btrim(coalesce(d->>'obs', '')), ''); END IF;
    IF d ? 'probabilidade' THEN
        n.probabilidade := nullif(d->>'probabilidade', '')::SMALLINT;
        IF n.probabilidade NOT BETWEEN 0 AND 100 THEN PERFORM crm._erro('Probabilidade entre 0 e 100%.'); END IF;
    END IF;
    IF d ? 'dono_id' AND nullif(d->>'dono_id', '') IS NOT NULL AND (d->>'dono_id')::BIGINT IS DISTINCT FROM n.dono_id THEN
        IF v_u.perfil <> 'gestor' THEN PERFORM crm._erro('Só o gestor passa o negócio para outra pessoa.'); END IF;
        IF NOT EXISTS (SELECT 1 FROM crm.usuarios WHERE id = (d->>'dono_id')::BIGINT AND ativo AND login <> 'admin') THEN
            PERFORM crm._erro('Responsável não encontrado.');
        END IF;
        n.dono_id := (d->>'dono_id')::BIGINT;
        IF p_id IS NOT NULL THEN
            PERFORM crm._negocio_registrar(n.id, v_u, 'dono', (SELECT nome FROM crm.usuarios WHERE id = n.dono_id));
        END IF;
    END IF;

    IF p_id IS NULL THEN
        INSERT INTO crm.negocios (titulo, cliente_codigo, lead_id, alvo_nome, etapa_id, situacao, valor, probabilidade,
                                  previsao, origem, obs, dono_id, criado_por)
        VALUES (n.titulo, n.cliente_codigo, n.lead_id, n.alvo_nome, n.etapa_id, 'aberto', n.valor, n.probabilidade,
                n.previsao, n.origem, n.obs, n.dono_id, v_u.id)
        RETURNING id INTO n.id;
        PERFORM crm._negocio_registrar(n.id, v_u, 'criado', format('em %s', e.nome));
    ELSE
        UPDATE crm.negocios SET titulo = n.titulo, valor = n.valor, previsao = n.previsao, origem = n.origem, obs = n.obs,
               probabilidade = n.probabilidade, dono_id = n.dono_id, atualizado_em = now()
         WHERE id = n.id;
        IF 'valor' = ANY (v_mud) THEN
            PERFORM crm._negocio_registrar(n.id, v_u, 'editado', format('valor R$ %s', to_char(n.valor, 'FM999G999G999G990D00')));
        END IF;
    END IF;
    RETURN n.id;
END $$;

-- Mover para outra etapa aberta (arrastar o cartão)
CREATE FUNCTION crm.negocio_mover(p_id BIGINT, p_etapa BIGINT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._funil_usuario();
    n crm.negocios := crm._negocio(v_u, p_id);
    e crm.funil_etapas;
BEGIN
    IF n.situacao <> 'aberto' THEN PERFORM crm._erro('Negócio fechado: reabra antes de mudar de etapa.'); END IF;
    SELECT * INTO e FROM crm.funil_etapas WHERE id = p_etapa AND funil = n.funil AND ativa AND tipo = 'aberta';
    IF NOT FOUND THEN PERFORM crm._erro('Etapa inválida. Para ganhar ou perder, use os botões do negócio.'); END IF;
    IF e.id <> n.etapa_id THEN
        UPDATE crm.negocios SET etapa_id = e.id, etapa_desde = now(), atualizado_em = now() WHERE id = n.id
        RETURNING * INTO n;
        PERFORM crm._negocio_registrar(n.id, v_u, 'etapa', e.nome);
    END IF;
    RETURN crm._negocio_json(n);
END $$;

-- p_resultado: 'ganho' | 'perdido'. Perdido exige o motivo (e o texto, se for "Outro").
CREATE FUNCTION crm.negocio_fechar(p_id BIGINT, p_resultado TEXT, p_motivo TEXT, p_obs TEXT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._funil_usuario();
    n crm.negocios := crm._negocio(v_u, p_id);
    e crm.funil_etapas;
    v_obs TEXT := nullif(btrim(coalesce(p_obs, '')), '');
BEGIN
    IF n.situacao <> 'aberto' THEN PERFORM crm._erro('Este negócio já está fechado.'); END IF;
    IF p_resultado NOT IN ('ganho', 'perdido') THEN PERFORM crm._erro('Resultado inválido.'); END IF;
    IF p_resultado = 'perdido' THEN
        IF p_motivo IS NULL OR NOT p_motivo = ANY (crm._funil_motivos()) THEN
            PERFORM crm._erro('Escolha o motivo da perda.');
        END IF;
        IF p_motivo = 'Outro' AND v_obs IS NULL THEN PERFORM crm._erro('Explique o motivo da perda.'); END IF;
    END IF;
    IF length(v_obs) > 1000 THEN PERFORM crm._erro('Texto muito longo (até 1000 caracteres).'); END IF;
    SELECT * INTO e FROM crm.funil_etapas WHERE funil = n.funil AND tipo = p_resultado;
    UPDATE crm.negocios SET situacao = p_resultado, etapa_id = e.id, etapa_desde = now(), fechado_em = now(),
           motivo_perda = CASE WHEN p_resultado = 'perdido' THEN p_motivo END,
           motivo_perda_obs = CASE WHEN p_resultado = 'perdido' THEN v_obs END,
           obs = CASE WHEN p_resultado = 'ganho' AND v_obs IS NOT NULL
                      THEN concat_ws(E'\n', obs, v_obs) ELSE obs END,
           atualizado_em = now()
     WHERE id = n.id
    RETURNING * INTO n;
    PERFORM crm._negocio_registrar(n.id, v_u, p_resultado,
                                   CASE WHEN p_resultado = 'perdido' THEN concat_ws(': ', p_motivo, v_obs) ELSE v_obs END);
    PERFORM crm._auditar(v_u.id, v_u.login, 'negocio_' || p_resultado, jsonb_build_object('negocio', n.id, 'valor', n.valor));
    RETURN crm._negocio_json(n);
END $$;

CREATE FUNCTION crm.negocio_reabrir(p_id BIGINT, p_etapa BIGINT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._funil_usuario();
    n crm.negocios := crm._negocio(v_u, p_id);
    e crm.funil_etapas;
BEGIN
    IF n.situacao = 'aberto' THEN PERFORM crm._erro('Este negócio já está aberto.'); END IF;
    SELECT * INTO e FROM crm.funil_etapas
     WHERE funil = n.funil AND ativa AND tipo = 'aberta' AND (id = p_etapa OR p_etapa IS NULL)
     ORDER BY CASE WHEN id = p_etapa THEN 0 ELSE 1 END, ordem DESC LIMIT 1;
    IF NOT FOUND THEN PERFORM crm._erro('Etapa inválida.'); END IF;
    UPDATE crm.negocios SET situacao = 'aberto', etapa_id = e.id, etapa_desde = now(), fechado_em = NULL,
           motivo_perda = NULL, motivo_perda_obs = NULL, atualizado_em = now()
     WHERE id = n.id
    RETURNING * INTO n;
    PERFORM crm._negocio_registrar(n.id, v_u, 'reaberto', e.nome);
    RETURN crm._negocio_json(n);
END $$;

CREATE FUNCTION crm.negocio_excluir(p_id BIGINT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._funil_usuario();
    n crm.negocios := crm._negocio(v_u, p_id);
BEGIN
    IF NOT (v_u.perfil = 'gestor' OR n.criado_por = v_u.id) THEN
        PERFORM crm._erro('Só quem criou ou o gestor pode excluir. Se não vai acontecer, marque como perdido.');
    END IF;
    PERFORM crm._auditar(v_u.id, v_u.login, 'negocio_excluido',
                         jsonb_build_object('negocio', n.id, 'titulo', n.titulo, 'alvo', n.alvo_nome, 'valor', n.valor));
    DELETE FROM crm.negocios WHERE id = n.id;
END $$;

-- Gestor: etapas abertas do funil (nome, probabilidade, ordem = ordem da lista). Etapa que sai da lista
-- fica inativa; se tiver negócio aberto nela, recusa. Os nomes de Ganho/Perdido não mudam.
-- p_etapas: [{id|null, nome, probabilidade}]
CREATE FUNCTION crm.funil_etapas_salvar(p_etapas JSONB) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._funil_usuario();
    x JSONB;
    i INTEGER := 0;
    v_ids BIGINT[] := '{}';
    v_id BIGINT;
    v_nome TEXT;
    v_prob INTEGER;
BEGIN
    IF v_u.perfil <> 'gestor' THEN PERFORM crm._erro('Só o gestor muda as etapas do funil.'); END IF;
    IF jsonb_typeof(p_etapas) <> 'array' OR jsonb_array_length(p_etapas) = 0 THEN
        PERFORM crm._erro('O funil precisa de pelo menos uma etapa.');
    END IF;
    IF jsonb_array_length(p_etapas) > 12 THEN PERFORM crm._erro('No máximo 12 etapas.'); END IF;
    FOR x IN SELECT * FROM jsonb_array_elements(p_etapas) LOOP
        i := i + 1;
        v_nome := nullif(btrim(coalesce(x->>'nome', '')), '');
        v_prob := coalesce(nullif(x->>'probabilidade', '')::INTEGER, 0);
        IF v_nome IS NULL OR length(v_nome) > 40 THEN PERFORM crm._erro('Nome de etapa vazio ou longo demais (até 40).'); END IF;
        IF v_prob NOT BETWEEN 0 AND 100 THEN PERFORM crm._erro('Probabilidade entre 0 e 100%.'); END IF;
        v_id := nullif(x->>'id', '')::BIGINT;
        IF v_id IS NOT NULL THEN
            UPDATE crm.funil_etapas SET nome = v_nome, probabilidade = v_prob, ordem = i, ativa = TRUE
             WHERE id = v_id AND funil = 'vendas' AND tipo = 'aberta';
            IF NOT FOUND THEN PERFORM crm._erro('Etapa não encontrada.'); END IF;
        ELSE
            INSERT INTO crm.funil_etapas (nome, ordem, probabilidade) VALUES (v_nome, i, v_prob) RETURNING id INTO v_id;
        END IF;
        v_ids := v_ids || v_id;
    END LOOP;
    IF EXISTS (SELECT 1 FROM crm.negocios n JOIN crm.funil_etapas e ON e.id = n.etapa_id
                WHERE n.situacao = 'aberto' AND e.tipo = 'aberta' AND e.funil = 'vendas' AND NOT e.id = ANY (v_ids)) THEN
        PERFORM crm._erro('Há negócios abertos na etapa que saiu da lista. Mova-os antes de tirar a etapa.');
    END IF;
    UPDATE crm.funil_etapas SET ativa = FALSE WHERE funil = 'vendas' AND tipo = 'aberta' AND NOT id = ANY (v_ids);
    PERFORM crm._auditar(v_u.id, v_u.login, 'funil_etapas', p_etapas);
    RETURN (crm.funil_opcoes())->'etapas';
END $$;

-- ------------------------------------------------------------- permissões
REVOKE ALL ON TABLE crm.funil_etapas, crm.negocios, crm.negocio_historico FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm._funil_motivos(), crm._funil_origens(), crm._funil_usuario(),
    crm._negocio(crm.usuarios, BIGINT), crm._negocio_registrar(BIGINT, crm.usuarios, TEXT, TEXT),
    crm._negocio_json(crm.negocios)
    FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm.funil_opcoes(), crm.negocios_listar(JSONB), crm.negocio_abrir(BIGINT),
    crm.negocio_salvar(BIGINT, JSONB), crm.negocio_mover(BIGINT, BIGINT), crm.negocio_fechar(BIGINT, TEXT, TEXT, TEXT),
    crm.negocio_reabrir(BIGINT, BIGINT), crm.negocio_excluir(BIGINT), crm.funil_etapas_salvar(JSONB)
    FROM PUBLIC, crm_servico;
GRANT EXECUTE ON FUNCTION crm.funil_opcoes(), crm.negocios_listar(JSONB), crm.negocio_abrir(BIGINT),
    crm.negocio_salvar(BIGINT, JSONB), crm.negocio_mover(BIGINT, BIGINT), crm.negocio_fechar(BIGINT, TEXT, TEXT, TEXT),
    crm.negocio_reabrir(BIGINT, BIGINT), crm.negocio_excluir(BIGINT), crm.funil_etapas_salvar(JSONB)
TO crm_app;
