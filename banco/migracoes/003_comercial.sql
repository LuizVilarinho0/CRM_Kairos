-- =====================================================================
-- 003 - Comercial: clientes e vendas no servidor, oportunidades, metas
--       e campanhas
--
--   * Clientes, contatos e vendas saem do SQLite de cada computador e
--     passam a ficar aqui: todos veem a mesma informação na hora.
--   * Os dados do ERP (vendedores, produtos, clientes, orçamentos,
--     pedidos e notas) chegam pela SINCRONIZAÇÃO, que roda no serviço
--     (papel crm_servico). O app (crm_app) nunca grava venda.
--   * Oportunidade = cliente sem vendedor ativo. O primeiro vendedor que
--     registrar contato fica marcado ("Contato feito por ..."); os outros
--     não podem registrar. Só o gestor desmarca ou passa o cliente para
--     a carteira de alguém.
--   * Vendedor vê só os próprios clientes, as oportunidades e as próprias
--     vendas; no ranking vê só o % da meta dos colegas.
-- =====================================================================

INSERT INTO crm.parametros VALUES
    ('receita_cache_dias', '30'),           -- reconsulta a Receita depois disso
    ('novo_cadastro_dias', '90'),           -- "novo cadastro" em Últimas vendas
    ('dominios_internos', 'auroratermica.exemplo')  -- e-mails da própria empresa (separados por vírgula)
ON CONFLICT (chave) DO NOTHING;

-- ------------------------------------------------------------- vendedores
CREATE TABLE crm.vendedores (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nome           TEXT        NOT NULL UNIQUE CHECK (length(btrim(nome)) BETWEEN 1 AND 100),
    codigo_erp  TEXT        UNIQUE,
    ativo          BOOLEAN     NOT NULL DEFAULT TRUE,
    atualizado_em  TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- os vendedores que já têm acesso viram vendedores (a sincronização completa o código do ERP)
INSERT INTO crm.vendedores (nome)
SELECT nome FROM crm.usuarios WHERE perfil = 'vendedor' ON CONFLICT (nome) DO NOTHING;

ALTER TABLE crm.usuarios ADD COLUMN vendedor_id BIGINT REFERENCES crm.vendedores (id);
UPDATE crm.usuarios u SET vendedor_id = v.id FROM crm.vendedores v
 WHERE u.perfil = 'vendedor' AND v.nome = u.nome;

-- feriados nacionais (dias úteis da projeção de vendas)
CREATE TABLE crm.feriados (data DATE PRIMARY KEY, nome TEXT NOT NULL);
INSERT INTO crm.feriados VALUES
    ('2025-01-01', 'Confraternização Universal'), ('2025-03-03', 'Carnaval'), ('2025-03-04', 'Carnaval'),
    ('2025-04-18', 'Sexta-feira Santa'), ('2025-04-21', 'Tiradentes'), ('2025-05-01', 'Dia do Trabalho'),
    ('2025-06-19', 'Corpus Christi'), ('2025-09-07', 'Independência'), ('2025-10-12', 'Nossa Senhora Aparecida'),
    ('2025-11-02', 'Finados'), ('2025-11-15', 'Proclamação da República'), ('2025-11-20', 'Consciência Negra'),
    ('2025-12-25', 'Natal'),
    ('2026-01-01', 'Confraternização Universal'), ('2026-02-16', 'Carnaval'), ('2026-02-17', 'Carnaval'),
    ('2026-04-03', 'Sexta-feira Santa'), ('2026-04-21', 'Tiradentes'), ('2026-05-01', 'Dia do Trabalho'),
    ('2026-06-04', 'Corpus Christi'), ('2026-09-07', 'Independência'), ('2026-10-12', 'Nossa Senhora Aparecida'),
    ('2026-11-02', 'Finados'), ('2026-11-15', 'Proclamação da República'), ('2026-11-20', 'Consciência Negra'),
    ('2026-12-25', 'Natal'),
    ('2027-01-01', 'Confraternização Universal'), ('2027-02-08', 'Carnaval'), ('2027-02-09', 'Carnaval'),
    ('2027-03-26', 'Sexta-feira Santa'), ('2027-04-21', 'Tiradentes'), ('2027-05-01', 'Dia do Trabalho'),
    ('2027-05-27', 'Corpus Christi'), ('2027-09-07', 'Independência'), ('2027-10-12', 'Nossa Senhora Aparecida'),
    ('2027-11-02', 'Finados'), ('2027-11-15', 'Proclamação da República'), ('2027-11-20', 'Consciência Negra'),
    ('2027-12-25', 'Natal');

-- ------------------------------------------------------------- clientes
CREATE TABLE crm.clientes (
    codigo                BIGINT      PRIMARY KEY,           -- código do cliente no ERP
    nome                  TEXT        NOT NULL,
    documento             TEXT,
    doc_digitos           TEXT        GENERATED ALWAYS AS (regexp_replace(coalesce(documento, ''), '[^0-9]', '', 'g')) STORED,
    tipo_doc              TEXT        NOT NULL CHECK (tipo_doc IN ('CNPJ', 'CPF', 'INVÁLIDO')),
    telefone              TEXT,
    email                 TEXT,
    cadastrado_em         DATE,                              -- data de cadastro no ERP
    problemas             JSONB       NOT NULL DEFAULT '[]',
    alertas               JSONB       NOT NULL DEFAULT '[]',
    -- carteira
    vendedor_id           BIGINT      REFERENCES crm.vendedores (id),   -- NULL = oportunidade
    vendedor_erp       TEXT,
    vendedor_anterior     TEXT,
    motivo_atribuicao     TEXT,
    status                TEXT        NOT NULL DEFAULT 'Novo',
    proximo_contato       DATE,
    contato_origem        TEXT,       -- NULL = ERP; 'Vendedor'/'Receita'/'SPC' = alterado no CRM (a sincronização preserva)
    -- oportunidade
    contato_feito_por     BIGINT      REFERENCES crm.usuarios (id),
    contato_feito_em      TIMESTAMPTZ,
    -- Receita (OpenCNPJ)
    telefone_receita      TEXT,
    email_receita         TEXT,
    situacao_receita      TEXT,
    cnae                  TEXT,
    cnae_codigo           TEXT,
    cidade_uf             TEXT,
    responsavel           TEXT,
    socios                JSONB       NOT NULL DEFAULT '[]',
    status_enriquecimento TEXT,
    receita_em            TIMESTAMPTZ,
    categoria_auto        TEXT        CHECK (categoria_auto IN ('geral', 'plastico', 'borracha', 'alimenticio')),
    categoria_manual      TEXT        CHECK (categoria_manual IN ('geral', 'plastico', 'borracha', 'alimenticio')),
    categoria             TEXT        GENERATED ALWAYS AS (coalesce(categoria_manual, categoria_auto, 'geral')) STORED,
    -- resumo das compras (recalculado a cada sincronização)
    primeira_compra       DATE,
    ultima_compra         DATE,
    valor_ultima_compra   NUMERIC(14, 2),
    compras_12m           INTEGER     NOT NULL DEFAULT 0,
    valor_12m             NUMERIC(14, 2) NOT NULL DEFAULT 0,
    valor_24m             NUMERIC(14, 2) NOT NULL DEFAULT 0,
    sincronizado_em       TIMESTAMPTZ,
    atualizado_em         TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (vendedor_id IS NULL OR contato_feito_por IS NULL)
);
CREATE INDEX clientes_vendedor ON crm.clientes (vendedor_id);
CREATE INDEX clientes_oportunidades ON crm.clientes (categoria) WHERE vendedor_id IS NULL;
CREATE INDEX clientes_receita ON crm.clientes (receita_em NULLS FIRST) WHERE tipo_doc = 'CNPJ';

CREATE TABLE crm.log_carteira (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    cliente_codigo  BIGINT      NOT NULL REFERENCES crm.clientes (codigo) ON DELETE CASCADE,
    de              TEXT,
    para            TEXT,
    motivo          TEXT        NOT NULL,
    usuario_id      BIGINT      REFERENCES crm.usuarios (id),
    em              TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX log_carteira_cliente ON crm.log_carteira (cliente_codigo, em DESC);

-- ------------------------------------------------------------- vendas (ERP)
CREATE TABLE crm.produtos (
    codigo         TEXT PRIMARY KEY,
    descricao      TEXT        NOT NULL,
    grupo          TEXT,
    unidade        TEXT,
    origem         TEXT        NOT NULL DEFAULT 'erp' CHECK (origem IN ('erp', 'simulado')),
    atualizado_em  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- orçamento: aberto | aprovado | perdido | cancelado
-- pedido:    aberto | faturado | cancelado
-- faturado (nota): emitido | cancelado          -> VENDA = faturado não cancelado
CREATE TABLE crm.documentos (
    id                BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tipo              TEXT        NOT NULL CHECK (tipo IN ('orcamento', 'pedido', 'faturado')),
    numero            TEXT        NOT NULL,
    cliente_codigo    BIGINT      NOT NULL REFERENCES crm.clientes (codigo),
    vendedor_id       BIGINT      REFERENCES crm.vendedores (id),
    emitido_em        DATE        NOT NULL,
    situacao          TEXT        NOT NULL CHECK (situacao IN ('aberto', 'aprovado', 'perdido', 'faturado', 'emitido', 'cancelado')),
    valor_total       NUMERIC(14, 2) NOT NULL,
    documento_origem  TEXT,
    origem            TEXT        NOT NULL DEFAULT 'erp' CHECK (origem IN ('erp', 'simulado')),
    atualizado_em     TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tipo, numero)
);
CREATE INDEX documentos_cliente ON crm.documentos (cliente_codigo, tipo, emitido_em DESC);
CREATE INDEX documentos_periodo ON crm.documentos (tipo, emitido_em);
CREATE INDEX documentos_vendedor ON crm.documentos (vendedor_id, tipo, emitido_em);

CREATE TABLE crm.documento_itens (
    documento_id    BIGINT  NOT NULL REFERENCES crm.documentos (id) ON DELETE CASCADE,
    seq             INTEGER NOT NULL,
    produto_codigo  TEXT,
    descricao       TEXT    NOT NULL,
    quantidade      NUMERIC(14, 3) NOT NULL DEFAULT 0,
    valor_unitario  NUMERIC(14, 4),
    valor_total     NUMERIC(14, 2) NOT NULL DEFAULT 0,
    PRIMARY KEY (documento_id, seq)
);
CREATE INDEX documento_itens_produto ON crm.documento_itens (produto_codigo);

CREATE TABLE crm.sincronizacoes (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    fonte         TEXT        NOT NULL,
    iniciada_em   TIMESTAMPTZ NOT NULL DEFAULT now(),
    concluida_em  TIMESTAMPTZ,
    status        TEXT        NOT NULL DEFAULT 'rodando' CHECK (status IN ('rodando', 'ok', 'erro')),
    resumo        JSONB,
    erro          TEXT
);

-- ------------------------------------------------------------- metas e campanhas
CREATE TABLE crm.metas (
    vendedor_id    BIGINT      NOT NULL REFERENCES crm.vendedores (id),
    mes            DATE        NOT NULL CHECK (extract(DAY FROM mes) = 1),
    valor          NUMERIC(14, 2) NOT NULL CHECK (valor >= 0),
    definida_por   BIGINT      REFERENCES crm.usuarios (id),
    definida_em    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (vendedor_id, mes)
);

CREATE TABLE crm.campanhas (
    id                     BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nome                   TEXT        NOT NULL CHECK (length(btrim(nome)) BETWEEN 3 AND 120),
    descricao              TEXT,
    inicio                 DATE        NOT NULL,
    fim                    DATE        NOT NULL,
    meta_valor             NUMERIC(14, 2) CHECK (meta_valor >= 0),
    produtos               TEXT[]      NOT NULL DEFAULT '{}',   -- códigos de produto
    grupos                 TEXT[]      NOT NULL DEFAULT '{}',   -- ou grupos (linhas) de produto
    categorias             TEXT[]      NOT NULL DEFAULT '{}',   -- público: vazio = todas
    sem_compra_dias        INTEGER     CHECK (sem_compra_dias > 0),  -- público: sem comprar há N dias (antes do início)
    incluir_oportunidades  BOOLEAN     NOT NULL DEFAULT FALSE,
    ativa                  BOOLEAN     NOT NULL DEFAULT TRUE,
    criada_por             BIGINT      REFERENCES crm.usuarios (id),
    criada_em              TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (fim >= inicio),
    CHECK (cardinality(produtos) + cardinality(grupos) > 0)
);

CREATE TABLE crm.interacoes (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    cliente_codigo  BIGINT      NOT NULL REFERENCES crm.clientes (codigo) ON DELETE CASCADE,
    usuario_id      BIGINT      REFERENCES crm.usuarios (id),
    autor           TEXT        NOT NULL,
    em              TIMESTAMPTZ NOT NULL DEFAULT now(),
    canal           TEXT        NOT NULL,
    resultado       TEXT        NOT NULL,
    obs             TEXT,
    campanha_id     BIGINT      REFERENCES crm.campanhas (id)
);
CREATE INDEX interacoes_cliente ON crm.interacoes (cliente_codigo, em DESC);
CREATE INDEX interacoes_campanha ON crm.interacoes (campanha_id, cliente_codigo) WHERE campanha_id IS NOT NULL;

-- ------------------------------------------------------------- internas
CREATE FUNCTION crm._param_txt(p_chave TEXT) RETURNS TEXT
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT valor FROM crm.parametros WHERE chave = p_chave
$$;

-- "hoje" no horário de Brasília (o servidor roda em UTC)
CREATE FUNCTION crm._hoje() RETURNS DATE
LANGUAGE sql STABLE AS $$
    SELECT (now() AT TIME ZONE 'America/Sao_Paulo')::DATE
$$;

CREATE FUNCTION crm._dias_uteis(p_de DATE, p_ate DATE) RETURNS INTEGER
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT count(*)::INTEGER
      FROM generate_series(p_de, p_ate, INTERVAL '1 day') g(d)
     WHERE extract(ISODOW FROM g.d) < 6
       AND NOT EXISTS (SELECT 1 FROM crm.feriados f WHERE f.data = g.d::DATE)
$$;

-- texto para busca: minúsculo e sem acento
CREATE FUNCTION crm._norm(p TEXT) RETURNS TEXT
LANGUAGE sql IMMUTABLE AS $$
    SELECT translate(lower(coalesce(p, '')), 'áàâãäéèêëíìîïóòôõöúùûüçñ', 'aaaaaeeeeiiiiooooouuuucn')
$$;

CREATE FUNCTION crm._digitos(p TEXT) RETURNS TEXT
LANGUAGE sql IMMUTABLE AS $$
    SELECT regexp_replace(coalesce(p, ''), '[^0-9]', '', 'g')
$$;

CREATE FUNCTION crm._busca_casa(c crm.clientes, p_termo TEXT) RETURNS BOOLEAN
LANGUAGE sql IMMUTABLE AS $$
    SELECT coalesce(btrim(p_termo), '') = ''
        OR crm._norm(concat_ws(' ', c.nome, c.codigo, c.documento, c.responsavel, c.cidade_uf, c.email,
                               c.telefone, c.cnae)) LIKE '%' || crm._norm(btrim(p_termo)) || '%'
        OR (length(crm._digitos(p_termo)) >= 3
            AND (c.doc_digitos || ' ' || crm._digitos(c.telefone)) LIKE '%' || crm._digitos(p_termo) || '%')
$$;

-- Problemas do contato (sem e-mail, e-mail interno, fiscal, telefone estranho...)
CREATE FUNCTION crm._avaliar_contato(p_email TEXT, p_tel TEXT) RETURNS JSONB
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    r TEXT[] := '{}';
    e TEXT := lower(btrim(coalesce(p_email, '')));
    d TEXT := crm._digitos(p_tel);
    dom TEXT;
BEGIN
    IF e = '' THEN
        r := r || 'Sem e-mail'::TEXT;
    ELSE
        IF e !~ '^[[:alnum:]_.+-]+@[[:alnum:]-]+(\.[[:alnum:]-]+)+$' THEN
            r := r || 'E-mail com formato inválido'::TEXT;
        END IF;
        FOREACH dom IN ARRAY string_to_array(coalesce(crm._param_txt('dominios_internos'), ''), ',') LOOP
            IF btrim(dom) <> '' AND e LIKE '%@' || lower(btrim(dom)) THEN
                r := r || 'E-mail é da própria empresa (interno), não do cliente'::TEXT;
            END IF;
        END LOOP;
        IF split_part(e, '@', 1) = ANY (ARRAY['fiscal', 'nfe', 'nf-e', 'nfe.xml', 'contabil', 'contabilidade',
                                              'financeiro', 'xml']) THEN
            r := r || 'E-mail parece ser do setor fiscal/contábil'::TEXT;
        END IF;
    END IF;
    IF d = '' THEN
        r := r || 'Sem telefone'::TEXT;
    ELSIF length(d) NOT IN (10, 11) THEN
        r := r || 'Telefone com quantidade de dígitos estranha'::TEXT;
    END IF;
    RETURN to_jsonb(r);
END $$;

-- Categoria pelo CNAE principal: 22.2 plástico, 22.1 borracha, 10/11 alimentícia
CREATE FUNCTION crm._categoria_cnae(p_cnae TEXT) RETURNS TEXT
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE
        WHEN d = '' THEN NULL
        WHEN d LIKE '222%' OR d LIKE '2031%' THEN 'plastico'
        WHEN d LIKE '221%' OR d LIKE '2033%' THEN 'borracha'
        WHEN d LIKE '10%' OR d LIKE '11%' THEN 'alimenticio'
        ELSE 'geral' END
      FROM (SELECT crm._digitos(p_cnae) AS d) x
$$;

-- Vendedor do usuário logado (NULL para o gestor). Vendedor que saiu não opera.
CREATE FUNCTION crm._vendedor_do(v_u crm.usuarios) RETURNS BIGINT
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_id BIGINT;
BEGIN
    IF v_u.perfil = 'gestor' THEN RETURN NULL; END IF;
    SELECT id INTO v_id FROM crm.vendedores WHERE id = v_u.vendedor_id AND ativo;
    IF v_id IS NULL THEN
        PERFORM crm._erro('Seu acesso não está ligado a um vendedor ativo. Fale com o gestor.');
    END IF;
    RETURN v_id;
END $$;

-- Vendedor a filtrar: o vendedor só vê o dele; o gestor escolhe (NULL = todos)
CREATE FUNCTION crm._escopo(v_u crm.usuarios, p_vendedor_id BIGINT) RETURNS BIGINT
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT CASE WHEN v_u.perfil = 'gestor' THEN p_vendedor_id ELSE crm._vendedor_do(v_u) END
$$;

CREATE FUNCTION crm._pode_ver(v_u crm.usuarios, c crm.clientes) RETURNS BOOLEAN
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT v_u.perfil = 'gestor' OR c.vendedor_id IS NULL OR c.vendedor_id = crm._vendedor_do(v_u)
$$;

-- O que o usuário pode fazer com o cliente
--   pode: registrar contato  ·  marca: registrar vai marcar a oportunidade como dele
CREATE FUNCTION crm._acesso(v_u crm.usuarios, c crm.clientes) RETURNS JSONB
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_vend BIGINT;
BEGIN
    IF v_u.perfil = 'gestor' THEN
        RETURN jsonb_build_object('pode', TRUE, 'marca', FALSE, 'motivo', NULL);
    END IF;
    v_vend := crm._vendedor_do(v_u);
    IF c.vendedor_id = v_vend THEN
        RETURN jsonb_build_object('pode', TRUE, 'marca', FALSE, 'motivo', NULL);
    ELSIF c.vendedor_id IS NOT NULL THEN
        RETURN jsonb_build_object('pode', FALSE, 'marca', FALSE,
                                  'motivo', 'Este cliente é da carteira de outro vendedor.');
    ELSIF c.contato_feito_por IS NULL THEN
        RETURN jsonb_build_object('pode', TRUE, 'marca', TRUE, 'motivo', NULL);
    ELSIF c.contato_feito_por = v_u.id THEN
        RETURN jsonb_build_object('pode', TRUE, 'marca', FALSE, 'motivo', NULL);
    END IF;
    RETURN jsonb_build_object('pode', FALSE, 'marca', FALSE, 'motivo',
        format('%s já fez contato com este cliente em %s. Só o gestor pode liberar.',
               (SELECT nome FROM crm.usuarios WHERE id = c.contato_feito_por),
               to_char(c.contato_feito_em AT TIME ZONE 'America/Sao_Paulo', 'DD/MM/YYYY')));
END $$;

CREATE FUNCTION crm._cliente(v_u crm.usuarios, p_codigo BIGINT, p_travar BOOLEAN DEFAULT FALSE)
RETURNS crm.clientes
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE c crm.clientes;
BEGIN
    IF p_travar THEN
        SELECT * INTO c FROM crm.clientes WHERE codigo = p_codigo FOR UPDATE;
    ELSE
        SELECT * INTO c FROM crm.clientes WHERE codigo = p_codigo;
    END IF;
    IF NOT FOUND OR NOT crm._pode_ver(v_u, c) THEN
        PERFORM crm._erro('Cliente não encontrado ou fora da sua carteira.');
    END IF;
    RETURN c;
END $$;

CREATE FUNCTION crm._exigir_registro(v_u crm.usuarios, c crm.clientes) RETURNS JSONB
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE a JSONB := crm._acesso(v_u, c);
BEGIN
    IF NOT (a->>'pode')::BOOLEAN THEN PERFORM crm._erro(a->>'motivo'); END IF;
    RETURN a;
END $$;

CREATE FUNCTION crm._cliente_json(c crm.clientes) RETURNS JSONB
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT to_jsonb(c) - 'doc_digitos' || jsonb_build_object(
        'vendedor', (SELECT nome FROM crm.vendedores WHERE id = c.vendedor_id),
        'contato_feito_por_nome', (SELECT nome FROM crm.usuarios WHERE id = c.contato_feito_por),
        'dias_sem_comprar', crm._hoje() - c.ultima_compra,
        'oportunidade', c.vendedor_id IS NULL)
$$;

CREATE FUNCTION crm._autor(v_u crm.usuarios) RETURNS TEXT
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE WHEN v_u.perfil = 'gestor' THEN 'Gestor' ELSE v_u.nome END
$$;

CREATE FUNCTION crm._compras(p_codigo BIGINT, p_limite INTEGER) RETURNS JSONB
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT coalesce(jsonb_agg(x.j ORDER BY x.emitido_em DESC, x.id DESC), '[]')
      FROM (SELECT d.id, d.emitido_em, jsonb_build_object(
                'id', d.id, 'numero', d.numero, 'emitido_em', d.emitido_em, 'valor_total', d.valor_total,
                'vendedor', v.nome,
                'itens', (SELECT coalesce(jsonb_agg(jsonb_build_object(
                                 'produto', i.produto_codigo, 'descricao', i.descricao,
                                 'quantidade', i.quantidade, 'valor_total', i.valor_total) ORDER BY i.seq), '[]')
                            FROM crm.documento_itens i WHERE i.documento_id = d.id)) AS j
              FROM crm.documentos d LEFT JOIN crm.vendedores v ON v.id = d.vendedor_id
             WHERE d.cliente_codigo = p_codigo AND d.tipo = 'faturado' AND d.situacao <> 'cancelado'
             ORDER BY d.emitido_em DESC, d.id DESC
             LIMIT p_limite) x
$$;

-- Grava o resultado da Receita (OpenCNPJ). O contato vira SUGESTÃO: só vai para
-- o cadastro quando alguém clicar em "Usar este contato".
--   p_dados: {"erro": ...} ou {email, telefone, situacao, cnae, cnae_codigo, cidade_uf, socios, responsavel}
--   p_forcar: consulta pedida na ficha (sugere tudo que for diferente do cadastro)
CREATE FUNCTION crm._aplicar_receita(p_codigo BIGINT, p_dados JSONB, p_forcar BOOLEAN) RETURNS crm.clientes
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    c crm.clientes;
    v_precisa_email BOOLEAN;
    v_precisa_tel BOOLEAN;
    v_email TEXT := lower(nullif(btrim(p_dados->>'email'), ''));
    v_tel TEXT := nullif(btrim(p_dados->>'telefone'), '');
    v_achou TEXT[] := '{}';
    v_data TEXT := to_char(crm._hoje(), 'DD/MM/YYYY');
BEGIN
    SELECT * INTO c FROM crm.clientes WHERE codigo = p_codigo FOR UPDATE;
    IF NOT FOUND THEN PERFORM crm._erro('Cliente não encontrado.'); END IF;
    IF p_dados ? 'erro' THEN
        UPDATE crm.clientes SET status_enriquecimento = 'Receita: ' || (p_dados->>'erro'), receita_em = now()
         WHERE codigo = p_codigo RETURNING * INTO c;
        RETURN c;
    END IF;
    SELECT bool_or(lower(p) LIKE '%e-mail%'), bool_or(lower(p) LIKE '%telefone%')
      INTO v_precisa_email, v_precisa_tel
      FROM jsonb_array_elements_text(c.problemas) p;
    v_precisa_email := coalesce(v_precisa_email, FALSE);
    v_precisa_tel := coalesce(v_precisa_tel, FALSE);
    IF v_email = lower(coalesce(c.email, '')) THEN v_email := NULL; END IF;
    IF crm._digitos(v_tel) = crm._digitos(c.telefone) THEN v_tel := NULL; END IF;
    IF NOT (v_precisa_email OR p_forcar) THEN v_email := NULL; END IF;
    IF NOT (v_precisa_tel OR p_forcar) THEN v_tel := NULL; END IF;
    IF v_email IS NOT NULL THEN v_achou := v_achou || 'e-mail'::TEXT; END IF;
    IF v_tel IS NOT NULL THEN v_achou := v_achou || 'telefone'::TEXT; END IF;
    UPDATE crm.clientes SET
        email_receita = v_email, telefone_receita = v_tel,
        situacao_receita = p_dados->>'situacao',
        cnae = p_dados->>'cnae', cnae_codigo = p_dados->>'cnae_codigo',
        cidade_uf = p_dados->>'cidade_uf',
        socios = coalesce(p_dados->'socios', '[]'),
        responsavel = nullif(p_dados->>'responsavel', ''),
        categoria_auto = crm._categoria_cnae(p_dados->>'cnae_codigo'),
        receita_em = now(),
        status_enriquecimento = CASE
            WHEN cardinality(v_achou) > 0 THEN format('Receita (%s): sugestão de %s', v_data, array_to_string(v_achou, ' e '))
            WHEN v_precisa_email OR v_precisa_tel THEN format('Receita (%s): nenhum contato novo', v_data)
            ELSE format('Receita (%s): dados atualizados', v_data) END
     WHERE codigo = p_codigo RETURNING * INTO c;
    RETURN c;
END $$;

CREATE FUNCTION crm._log_carteira(p_codigo BIGINT, p_de TEXT, p_para TEXT, p_motivo TEXT, p_usuario BIGINT)
RETURNS VOID
LANGUAGE sql SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    INSERT INTO crm.log_carteira (cliente_codigo, de, para, motivo, usuario_id)
    VALUES (p_codigo, p_de, p_para, p_motivo, p_usuario)
$$;

-- ------------------------------------------------------------- usuários (substitui as anteriores)
CREATE OR REPLACE FUNCTION crm._json_usuario(v_u crm.usuarios) RETURNS JSONB
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT jsonb_build_object('id', v_u.id, 'login', v_u.login, 'nome', v_u.nome,
                              'perfil', v_u.perfil, 'trocar_senha', v_u.trocar_senha,
                              'pode_consultar_spc', v_u.perfil = 'gestor' OR v_u.pode_consultar_spc,
                              'vendedor_id', v_u.vendedor_id,
                              'vendedor_ativo', v_u.perfil = 'gestor' OR EXISTS (
                                  SELECT 1 FROM crm.vendedores WHERE id = v_u.vendedor_id AND ativo))
$$;

CREATE OR REPLACE FUNCTION crm.usuarios_listar() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    PERFORM crm._exigir_gestor();
    RETURN coalesce((
        SELECT jsonb_agg(jsonb_build_object(
                   'id', u.id, 'login', u.login, 'nome', u.nome, 'perfil', u.perfil, 'ativo', u.ativo,
                   'trocar_senha', u.trocar_senha,
                   'bloqueado', coalesce(u.bloqueado_ate > now(), FALSE),
                   'ultimo_acesso', u.ultimo_acesso,
                   'pode_consultar_spc', u.perfil = 'gestor' OR u.pode_consultar_spc,
                   'vendedor_id', u.vendedor_id,
                   'vendedor_ativo', u.perfil = 'gestor' OR coalesce(v.ativo, FALSE))
               ORDER BY u.perfil, u.nome)
          FROM crm.usuarios u LEFT JOIN crm.vendedores v ON v.id = u.vendedor_id), '[]'::JSONB);
END $$;

-- O acesso do vendedor fica ligado ao cadastro de vendedores (vindo do ERP)
CREATE OR REPLACE FUNCTION crm.usuario_criar(p_nome TEXT, p_login TEXT, p_senha TEXT) RETURNS BIGINT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_g crm.usuarios := crm._exigir_gestor();
    v_login TEXT := lower(btrim(coalesce(p_login, '')));
    v_vend crm.vendedores;
    v_id BIGINT;
BEGIN
    SELECT * INTO v_vend FROM crm.vendedores WHERE nome = btrim(coalesce(p_nome, '')) AND ativo;
    IF NOT FOUND THEN
        PERFORM crm._erro('Escolha um vendedor ativo da lista.');
    END IF;
    IF v_login !~ '^[a-z0-9._-]{3,50}$' THEN
        PERFORM crm._erro('Login inválido: 3 a 50 caracteres entre letras, números, ponto, hífen ou _.');
    END IF;
    IF EXISTS (SELECT 1 FROM crm.usuarios WHERE login = v_login) THEN
        PERFORM crm._erro(format('O login "%s" já existe.', v_login));
    END IF;
    IF EXISTS (SELECT 1 FROM crm.usuarios WHERE perfil = 'vendedor' AND (nome = v_vend.nome OR vendedor_id = v_vend.id)) THEN
        PERFORM crm._erro(format('%s já tem acesso cadastrado. Use "Redefinir senha".', v_vend.nome));
    END IF;
    PERFORM crm._validar_senha(p_senha);
    INSERT INTO crm.usuarios (login, nome, perfil, senha_hash, criado_por, vendedor_id)
    VALUES (v_login, v_vend.nome, 'vendedor', crm._hash_senha(p_senha), v_g.id, v_vend.id)
    RETURNING id INTO v_id;
    PERFORM crm._auditar(v_g.id, v_g.login, 'usuario_criado',
                         jsonb_build_object('id', v_id, 'login', v_login, 'nome', v_vend.nome));
    RETURN v_id;
END $$;

-- ------------------------------------------------------------- API do app: vendedores e clientes
CREATE FUNCTION crm.vendedores_listar() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    PERFORM crm._usuario_atual();
    RETURN coalesce((
        SELECT jsonb_agg(jsonb_build_object(
                   'id', v.id, 'nome', v.nome, 'ativo', v.ativo, 'codigo_erp', v.codigo_erp,
                   'tem_acesso', EXISTS (SELECT 1 FROM crm.usuarios u WHERE u.vendedor_id = v.id))
               ORDER BY v.ativo DESC, v.nome)
          FROM crm.vendedores v), '[]');
END $$;

-- Carteira: vendedor -> os clientes dele; gestor -> do vendedor escolhido (NULL = todos os clientes)
CREATE FUNCTION crm.carteira(p_vendedor_id BIGINT DEFAULT NULL) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_vend BIGINT := crm._escopo(v_u, p_vendedor_id);
BEGIN
    RETURN coalesce((
        SELECT jsonb_agg(crm._cliente_json(c) - 'socios' ORDER BY c.nome)
          FROM crm.clientes c
         WHERE (v_vend IS NULL AND v_u.perfil = 'gestor') OR c.vendedor_id = v_vend), '[]');
END $$;

-- Tudo que a ficha do cliente mostra, numa só chamada
CREATE FUNCTION crm.cliente_abrir(p_codigo BIGINT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    c crm.clientes := crm._cliente(v_u, p_codigo);
BEGIN
    RETURN jsonb_build_object(
        'cliente', crm._cliente_json(c),
        'acesso', crm._acesso(v_u, c),
        'historico', coalesce((
            SELECT jsonb_agg(jsonb_build_object(
                       'id', i.id, 'em', i.em, 'autor', i.autor, 'canal', i.canal, 'resultado', i.resultado,
                       'obs', i.obs, 'campanha', cp.nome) ORDER BY i.em DESC, i.id DESC)
              FROM crm.interacoes i LEFT JOIN crm.campanhas cp ON cp.id = i.campanha_id
             WHERE i.cliente_codigo = c.codigo), '[]'),
        'compras', crm._compras(c.codigo, 5),
        'em_aberto', coalesce((
            SELECT jsonb_agg(jsonb_build_object(
                       'id', d.id, 'tipo', d.tipo, 'numero', d.numero, 'emitido_em', d.emitido_em,
                       'valor_total', d.valor_total) ORDER BY d.emitido_em DESC)
              FROM crm.documentos d
             WHERE d.cliente_codigo = c.codigo AND d.tipo IN ('orcamento', 'pedido') AND d.situacao = 'aberto'), '[]'),
        'campanhas', coalesce((
            SELECT jsonb_agg(jsonb_build_object('id', cp.id, 'nome', cp.nome) ORDER BY cp.fim)
              FROM crm.campanhas cp
             WHERE cp.ativa AND crm._hoje() BETWEEN cp.inicio AND cp.fim), '[]'));
END $$;

CREATE FUNCTION crm.cliente_registrar_contato(
    p_codigo BIGINT, p_canal TEXT, p_resultado TEXT, p_obs TEXT,
    p_telefone TEXT, p_email TEXT, p_proximo DATE, p_campanha BIGINT DEFAULT NULL) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    c crm.clientes := crm._cliente(v_u, p_codigo, TRUE);
    a JSONB := crm._exigir_registro(v_u, c);
    v_marca BOOLEAN := (a->>'marca')::BOOLEAN;
    -- NULL = mantém o contato atual; texto vazio = apaga
    v_tel TEXT := CASE WHEN p_telefone IS NULL THEN c.telefone ELSE nullif(btrim(p_telefone), '') END;
    v_email TEXT := CASE WHEN p_email IS NULL THEN lower(c.email) ELSE lower(nullif(btrim(p_email), '')) END;
    v_mudou BOOLEAN;
BEGIN
    IF p_canal IS NULL OR p_canal NOT IN ('Telefone', 'WhatsApp', 'E-mail', 'Visita') THEN
        PERFORM crm._erro('Escolha o canal do contato.');
    END IF;
    IF p_resultado IS NULL OR p_resultado NOT IN ('Não atendeu', 'Contato errado', 'Sem interesse agora',
                                                  'Interessado', 'Pedido fechado') THEN
        PERFORM crm._erro('Informe o resultado do contato.');
    END IF;
    IF p_proximo IS NOT NULL AND p_proximo < crm._hoje() THEN
        PERFORM crm._erro('A data do próximo contato já passou.');
    END IF;
    IF length(coalesce(p_obs, '')) > 4000 THEN PERFORM crm._erro('Observação muito longa.'); END IF;
    IF p_campanha IS NOT NULL AND NOT EXISTS (SELECT 1 FROM crm.campanhas WHERE id = p_campanha AND ativa) THEN
        PERFORM crm._erro('Campanha não encontrada.');
    END IF;
    v_mudou := coalesce(v_tel, '') <> coalesce(c.telefone, '') OR coalesce(v_email, '') <> lower(coalesce(c.email, ''));
    INSERT INTO crm.interacoes (cliente_codigo, usuario_id, autor, canal, resultado, obs, campanha_id)
    VALUES (c.codigo, v_u.id, crm._autor(v_u), p_canal, p_resultado, nullif(btrim(coalesce(p_obs, '')), ''), p_campanha);
    UPDATE crm.clientes SET
        status = CASE p_resultado WHEN 'Pedido fechado' THEN 'Cliente ativo' WHEN 'Interessado' THEN 'Em negociação'
                                  WHEN 'Contato errado' THEN 'Contato a revisar' ELSE 'Em contato' END,
        proximo_contato = p_proximo,
        telefone = v_tel, email = v_email,
        problemas = crm._avaliar_contato(v_email, v_tel),
        contato_origem = CASE WHEN v_mudou THEN 'Vendedor' ELSE contato_origem END,
        contato_feito_por = CASE WHEN v_marca THEN v_u.id ELSE contato_feito_por END,
        contato_feito_em = CASE WHEN v_marca THEN now() ELSE contato_feito_em END,
        atualizado_em = now()
     WHERE codigo = c.codigo;
    IF v_marca THEN
        PERFORM crm._auditar(v_u.id, v_u.login, 'oportunidade_marcada', jsonb_build_object('cliente', c.codigo));
    END IF;
    RETURN jsonb_build_object('marcou_oportunidade', v_marca);
END $$;

-- Gestor: passa o cliente para um vendedor (NULL = devolve para Oportunidades)
CREATE FUNCTION crm.cliente_atribuir(p_codigo BIGINT, p_vendedor_id BIGINT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_g crm.usuarios := crm._exigir_gestor();
    c crm.clientes := crm._cliente(v_g, p_codigo, TRUE);
    v_de TEXT := coalesce((SELECT nome FROM crm.vendedores WHERE id = c.vendedor_id), 'Oportunidades');
    v_para TEXT;
BEGIN
    IF c.vendedor_id IS NOT DISTINCT FROM p_vendedor_id THEN RETURN; END IF;
    IF p_vendedor_id IS NOT NULL THEN
        SELECT nome INTO v_para FROM crm.vendedores WHERE id = p_vendedor_id AND ativo;
        IF v_para IS NULL THEN PERFORM crm._erro('Escolha um vendedor ativo.'); END IF;
    END IF;
    UPDATE crm.clientes SET
        vendedor_id = p_vendedor_id,
        vendedor_anterior = CASE WHEN c.vendedor_id IS NOT NULL THEN v_de ELSE vendedor_anterior END,
        motivo_atribuicao = CASE WHEN p_vendedor_id IS NULL THEN 'Devolvido para Oportunidades pelo gestor'
                                 ELSE format('Atribuído pelo gestor (antes: %s)', v_de) END,
        contato_feito_por = NULL, contato_feito_em = NULL, atualizado_em = now()
     WHERE codigo = c.codigo;
    PERFORM crm._log_carteira(c.codigo, v_de, coalesce(v_para, 'Oportunidades'), 'Transferência pelo gestor', v_g.id);
    PERFORM crm._auditar(v_g.id, v_g.login, 'cliente_atribuido',
                         jsonb_build_object('cliente', c.codigo, 'de', v_de, 'para', coalesce(v_para, 'Oportunidades')));
END $$;

CREATE FUNCTION crm.oportunidade_desmarcar(p_codigo BIGINT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_g crm.usuarios := crm._exigir_gestor();
    c crm.clientes := crm._cliente(v_g, p_codigo, TRUE);
    v_quem TEXT := (SELECT nome FROM crm.usuarios WHERE id = c.contato_feito_por);
BEGIN
    IF c.contato_feito_por IS NULL THEN RETURN; END IF;
    UPDATE crm.clientes SET contato_feito_por = NULL, contato_feito_em = NULL, atualizado_em = now()
     WHERE codigo = c.codigo;
    INSERT INTO crm.interacoes (cliente_codigo, usuario_id, autor, canal, resultado, obs)
    VALUES (c.codigo, v_g.id, 'Gestor', 'CRM', 'Oportunidade liberada',
            format('Marcação de contato de %s removida pelo gestor.', v_quem));
    PERFORM crm._auditar(v_g.id, v_g.login, 'oportunidade_desmarcada',
                         jsonb_build_object('cliente', c.codigo, 'de', v_quem));
END $$;

CREATE FUNCTION crm.cliente_definir_categoria(p_codigo BIGINT, p_categoria TEXT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_g crm.usuarios := crm._exigir_gestor();
BEGIN
    IF p_categoria IS NOT NULL AND p_categoria NOT IN ('geral', 'plastico', 'borracha', 'alimenticio') THEN
        PERFORM crm._erro('Categoria inválida.');
    END IF;
    UPDATE crm.clientes SET categoria_manual = p_categoria, atualizado_em = now() WHERE codigo = p_codigo;
    IF NOT FOUND THEN PERFORM crm._erro('Cliente não encontrado.'); END IF;
    PERFORM crm._auditar(v_g.id, v_g.login, 'categoria_definida',
                         jsonb_build_object('cliente', p_codigo, 'categoria', p_categoria));
END $$;

-- "Usar este contato" da sugestão da Receita
CREATE FUNCTION crm.cliente_usar_receita(p_codigo BIGINT, p_usar_email BOOLEAN, p_usar_tel BOOLEAN) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    c crm.clientes := crm._cliente(v_u, p_codigo, TRUE);
    v_email TEXT;
    v_tel TEXT;
    v_usados TEXT[] := '{}';
BEGIN
    PERFORM crm._exigir_registro(v_u, c);
    v_email := CASE WHEN p_usar_email AND c.email_receita IS NOT NULL THEN c.email_receita ELSE c.email END;
    v_tel := CASE WHEN p_usar_tel AND c.telefone_receita IS NOT NULL THEN c.telefone_receita ELSE c.telefone END;
    IF p_usar_email AND c.email_receita IS NOT NULL THEN v_usados := v_usados || 'e-mail'::TEXT; END IF;
    IF p_usar_tel AND c.telefone_receita IS NOT NULL THEN v_usados := v_usados || 'telefone'::TEXT; END IF;
    IF cardinality(v_usados) = 0 THEN PERFORM crm._erro('Marque o e-mail e/ou o telefone que quer usar.'); END IF;
    UPDATE crm.clientes SET email = v_email, telefone = v_tel, problemas = crm._avaliar_contato(v_email, v_tel),
           contato_origem = 'Receita',
           email_receita = CASE WHEN p_usar_email THEN NULL ELSE email_receita END,
           telefone_receita = CASE WHEN p_usar_tel THEN NULL ELSE telefone_receita END,
           atualizado_em = now()
     WHERE codigo = c.codigo;
    INSERT INTO crm.interacoes (cliente_codigo, usuario_id, autor, canal, resultado, obs)
    VALUES (c.codigo, v_u.id, crm._autor(v_u), 'Receita (OpenCNPJ)', 'Contato atualizado',
            format('Usado o %s da Receita — %s', array_to_string(v_usados, ' e '),
                   concat_ws('; ', CASE WHEN p_usar_email AND c.email_receita IS NOT NULL THEN 'e-mail: ' || v_email END,
                                   CASE WHEN p_usar_tel AND c.telefone_receita IS NOT NULL THEN 'telefone: ' || v_tel END)));
END $$;

-- "Usar este contato" de outra fonte (SPC)
CREATE FUNCTION crm.cliente_usar_contato(p_codigo BIGINT, p_email TEXT, p_telefone TEXT, p_fonte TEXT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    c crm.clientes := crm._cliente(v_u, p_codigo, TRUE);
    v_email TEXT := coalesce(lower(nullif(btrim(p_email), '')), c.email);
    v_tel TEXT := coalesce(nullif(btrim(p_telefone), ''), c.telefone);
BEGIN
    PERFORM crm._exigir_registro(v_u, c);
    IF p_fonte NOT IN ('SPC') THEN PERFORM crm._erro('Fonte inválida.'); END IF;
    UPDATE crm.clientes SET email = v_email, telefone = v_tel, problemas = crm._avaliar_contato(v_email, v_tel),
           contato_origem = p_fonte, atualizado_em = now()
     WHERE codigo = c.codigo;
    INSERT INTO crm.interacoes (cliente_codigo, usuario_id, autor, canal, resultado, obs)
    VALUES (c.codigo, v_u.id, crm._autor(v_u), p_fonte, 'Contato atualizado',
            format('Contato do %s — %s', p_fonte, concat_ws('; ', 'e-mail: ' || nullif(btrim(p_email), ''),
                                                                 'telefone: ' || nullif(btrim(p_telefone), ''))));
END $$;

-- "Consultar de novo" na ficha: o app consulta a OpenCNPJ (pública) e grava aqui
CREATE FUNCTION crm.cliente_receita_salvar(p_codigo BIGINT, p_dados JSONB) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    c crm.clientes := crm._cliente(v_u, p_codigo);
BEGIN
    IF c.tipo_doc <> 'CNPJ' THEN PERFORM crm._erro('Só clientes com CNPJ têm consulta na Receita.'); END IF;
    IF jsonb_typeof(p_dados) <> 'object' OR octet_length(p_dados::TEXT) > 50000 THEN
        PERFORM crm._erro('Resposta da Receita inválida.');
    END IF;
    c := crm._aplicar_receita(p_codigo, p_dados, TRUE);
    RETURN jsonb_build_object('status_enriquecimento', c.status_enriquecimento);
END $$;

-- ------------------------------------------------------------- oportunidades
-- p_categoria: NULL/'todas' | 'industrias' (as 3) | 'plastico' | 'borracha' | 'alimenticio' | 'geral'
-- p_situacao: 'todas' | 'livres' | 'minhas' | 'com_contato'
CREATE FUNCTION crm.oportunidades(p_categoria TEXT, p_busca TEXT, p_situacao TEXT, p_limite INTEGER DEFAULT 300)
RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_u crm.usuarios := crm._usuario_atual();
BEGIN
    PERFORM crm._vendedor_do(v_u);
    RETURN jsonb_build_object(
        'contagem', (SELECT jsonb_build_object(
                         'todas', count(*),
                         'industrias', count(*) FILTER (WHERE categoria IN ('plastico', 'borracha', 'alimenticio')),
                         'plastico', count(*) FILTER (WHERE categoria = 'plastico'),
                         'borracha', count(*) FILTER (WHERE categoria = 'borracha'),
                         'alimenticio', count(*) FILTER (WHERE categoria = 'alimenticio'),
                         'livres', count(*) FILTER (WHERE contato_feito_por IS NULL),
                         'com_contato', count(*) FILTER (WHERE contato_feito_por IS NOT NULL),
                         'minhas', count(*) FILTER (WHERE contato_feito_por = v_u.id))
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
                       AND crm._busca_casa(c, p_busca)
                     ORDER BY 2
                     LIMIT least(coalesce(p_limite, 300), 1000)) s
              JOIN crm.clientes c ON c.codigo = s.codigo), '[]'));
END $$;

-- ------------------------------------------------------------- últimas vendas
-- p_filtro: 'todos' | '60' | '90' | '180' | '365' (sem comprar há N+ dias) | 'nunca' | 'novos'
-- p_ordem:  'recentes' | 'parados' | 'valor' | 'cadastro'
CREATE FUNCTION crm.ultimas_vendas(p_vendedor_id BIGINT, p_filtro TEXT, p_busca TEXT, p_ordem TEXT,
                                   p_limite INTEGER DEFAULT 300) RETURNS JSONB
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
            'itens', coalesce((
                SELECT jsonb_agg(x.j ORDER BY x.n)
                  FROM (SELECT row_number() OVER (ORDER BY
                                   CASE WHEN p_ordem = 'parados' THEN c.ultima_compra END ASC NULLS LAST,
                                   CASE WHEN p_ordem = 'valor' THEN c.valor_24m END DESC,
                                   CASE WHEN p_ordem = 'cadastro' THEN c.cadastrado_em END DESC NULLS LAST,
                                   c.ultima_compra DESC NULLS LAST, c.nome) AS n,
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
                         LIMIT least(coalesce(p_limite, 300), 2000)) x), '[]'))
    );
END $$;

-- ------------------------------------------------------------- relatório de vendas
-- Vendas = notas (faturado) não canceladas. Vendedor vê só as próprias vendas.
-- p_agrupar: 'cliente' | 'produto' | 'grupo' | 'vendedor' (só gestor) | 'mes' | 'notas'
CREATE FUNCTION crm.relatorio_vendas(p_de DATE, p_ate DATE, p_vendedor_id BIGINT, p_agrupar TEXT,
                                     p_busca TEXT DEFAULT NULL) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_vend BIGINT := crm._escopo(v_u, p_vendedor_id);
    v_linhas JSONB;
BEGIN
    IF p_de IS NULL OR p_ate IS NULL OR p_ate < p_de THEN PERFORM crm._erro('Período inválido.'); END IF;
    IF p_ate - p_de > 3700 THEN PERFORM crm._erro('Escolha um período de até 10 anos.'); END IF;
    IF p_agrupar = 'vendedor' AND v_u.perfil <> 'gestor' THEN p_agrupar := 'cliente'; END IF;

    CREATE TEMP TABLE IF NOT EXISTS _rv (id BIGINT, cliente_codigo BIGINT, cliente TEXT, vendedor TEXT,
                                         emitido_em DATE, numero TEXT, valor_total NUMERIC) ON COMMIT DROP;
    TRUNCATE _rv;
    INSERT INTO _rv
    SELECT d.id, d.cliente_codigo, c.nome, v.nome, d.emitido_em, d.numero, d.valor_total
      FROM crm.documentos d
      JOIN crm.clientes c ON c.codigo = d.cliente_codigo
      LEFT JOIN crm.vendedores v ON v.id = d.vendedor_id
     WHERE d.tipo = 'faturado' AND d.situacao <> 'cancelado' AND d.emitido_em BETWEEN p_de AND p_ate
       AND (v_vend IS NULL AND v_u.perfil = 'gestor' OR d.vendedor_id = v_vend);

    IF p_agrupar IN ('produto', 'grupo') THEN
        SELECT coalesce(jsonb_agg(x ORDER BY x.valor DESC), '[]') INTO v_linhas FROM (
            SELECT z.chave, max(z.nome) AS nome, count(DISTINCT z.doc) AS docs, count(DISTINCT z.cli) AS clientes,
                   sum(z.qtd) AS quantidade, sum(z.valor) AS valor
              FROM (SELECT CASE WHEN p_agrupar = 'produto' THEN coalesce(i.produto_codigo, '—')
                                ELSE coalesce(p.grupo, 'Sem grupo') END AS chave,
                           CASE WHEN p_agrupar = 'produto' THEN i.descricao ELSE coalesce(p.grupo, 'Sem grupo') END AS nome,
                           r.id AS doc, r.cliente_codigo AS cli, i.quantidade AS qtd, i.valor_total AS valor
                      FROM _rv r JOIN crm.documento_itens i ON i.documento_id = r.id
                      LEFT JOIN crm.produtos p ON p.codigo = i.produto_codigo
                     WHERE coalesce(btrim(p_busca), '') = ''
                        OR crm._norm(concat_ws(' ', i.produto_codigo, i.descricao, p.grupo)) LIKE '%' || crm._norm(btrim(p_busca)) || '%') z
             GROUP BY z.chave
             ORDER BY sum(z.valor) DESC
             LIMIT 2000) x;
    ELSIF p_agrupar = 'notas' THEN
        SELECT coalesce(jsonb_agg(jsonb_build_object(
                   'chave', r.id, 'nome', r.cliente, 'numero', r.numero, 'emitido_em', r.emitido_em,
                   'vendedor', r.vendedor, 'cliente_codigo', r.cliente_codigo, 'docs', 1, 'valor', r.valor_total)
                   ORDER BY r.emitido_em DESC, r.id DESC), '[]') INTO v_linhas
          FROM (SELECT * FROM _rv r
                 WHERE coalesce(btrim(p_busca), '') = ''
                    OR crm._norm(concat_ws(' ', r.cliente, r.numero, r.cliente_codigo)) LIKE '%' || crm._norm(btrim(p_busca)) || '%'
                 ORDER BY r.emitido_em DESC, r.id DESC LIMIT 2000) r;
    ELSE
        SELECT coalesce(jsonb_agg(x ORDER BY CASE WHEN p_agrupar = 'mes' THEN x.chave END DESC, x.valor DESC), '[]')
          INTO v_linhas FROM (
            SELECT z.chave, max(z.nome) AS nome,
                   CASE WHEN p_agrupar = 'cliente' THEN max(z.cliente_codigo) END AS cliente_codigo,
                   count(*) AS docs, count(DISTINCT z.cliente_codigo) AS clientes,
                   max(z.emitido_em) AS ultima, sum(z.valor_total) AS valor
              FROM (SELECT CASE p_agrupar WHEN 'mes' THEN to_char(r.emitido_em, 'YYYY-MM')
                                          WHEN 'vendedor' THEN coalesce(r.vendedor, 'Sem vendedor')
                                          ELSE r.cliente_codigo::TEXT END AS chave,
                           CASE p_agrupar WHEN 'mes' THEN to_char(r.emitido_em, 'YYYY-MM')
                                          WHEN 'vendedor' THEN coalesce(r.vendedor, 'Sem vendedor')
                                          ELSE r.cliente END AS nome,
                           r.cliente_codigo, r.emitido_em, r.valor_total
                      FROM _rv r
                     WHERE coalesce(btrim(p_busca), '') = ''
                        OR crm._norm(concat_ws(' ', r.cliente, r.cliente_codigo, r.vendedor)) LIKE '%' || crm._norm(btrim(p_busca)) || '%') z
             GROUP BY z.chave
             LIMIT 5000) x;
    END IF;

    RETURN jsonb_build_object(
        'linhas', v_linhas,
        'total_valor', (SELECT coalesce(sum(valor_total), 0) FROM _rv),
        'total_docs', (SELECT count(*) FROM _rv),
        'total_clientes', (SELECT count(DISTINCT cliente_codigo) FROM _rv),
        'agrupar', p_agrupar);
END $$;

-- ------------------------------------------------------------- dashboard
CREATE FUNCTION crm._realizado(p_vend BIGINT, p_todos BOOLEAN, p_de DATE, p_ate DATE) RETURNS NUMERIC
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT coalesce(sum(valor_total), 0) FROM crm.documentos
     WHERE tipo = 'faturado' AND situacao <> 'cancelado' AND emitido_em BETWEEN p_de AND p_ate
       AND (p_todos OR vendedor_id = p_vend)
$$;

CREATE FUNCTION crm._meta(p_vend BIGINT, p_todos BOOLEAN, p_mes DATE) RETURNS NUMERIC
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT CASE WHEN count(*) = 0 THEN NULL ELSE sum(valor) END FROM crm.metas
     WHERE mes = p_mes AND (p_todos OR vendedor_id = p_vend)
$$;

CREATE FUNCTION crm.dashboard(p_mes DATE, p_vendedor_id BIGINT DEFAULT NULL) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_vend BIGINT := crm._escopo(v_u, p_vendedor_id);
    v_todos BOOLEAN := v_vend IS NULL;
    v_ini DATE := date_trunc('month', coalesce(p_mes, crm._hoje()))::DATE;
    v_fim DATE := (v_ini + INTERVAL '1 month - 1 day')::DATE;
    v_hoje DATE := crm._hoje();
    v_uteis INTEGER := crm._dias_uteis(v_ini, v_fim);
    v_passados INTEGER;
    v_meta NUMERIC := crm._meta(v_vend, v_todos, v_ini);
    v_real NUMERIC := crm._realizado(v_vend, v_todos, v_ini, v_fim);
    v_proj NUMERIC;
BEGIN
    v_passados := CASE WHEN v_hoje < v_ini THEN 0 WHEN v_hoje > v_fim THEN v_uteis
                       ELSE crm._dias_uteis(v_ini, v_hoje) END;
    v_proj := CASE WHEN v_hoje > v_fim THEN v_real
                   WHEN v_passados = 0 THEN NULL
                   ELSE round(v_real / v_passados * v_uteis, 2) END;
    RETURN jsonb_build_object(
        'mes', v_ini, 'hoje', v_hoje, 'vendedor_id', v_vend,
        'meta', v_meta, 'realizado', v_real, 'projecao', v_proj,
        'dias_uteis', v_uteis, 'dias_passados', v_passados,
        'por_dia_necessario', CASE WHEN v_meta IS NOT NULL AND v_uteis > v_passados AND v_hoje <= v_fim
                                   THEN round(greatest(v_meta - v_real, 0) / (v_uteis - v_passados), 2) END,
        'mes_anterior', crm._realizado(v_vend, v_todos, (v_ini - INTERVAL '1 month')::DATE, v_ini - 1),
        'mesmo_mes_ano_passado', crm._realizado(v_vend, v_todos, (v_ini - INTERVAL '1 year')::DATE,
                                                (v_fim - INTERVAL '1 year')::DATE),
        'diario', coalesce((
            SELECT jsonb_agg(jsonb_build_object('dia', d.emitido_em, 'valor', d.v) ORDER BY d.emitido_em)
              FROM (SELECT emitido_em, sum(valor_total) v FROM crm.documentos
                     WHERE tipo = 'faturado' AND situacao <> 'cancelado' AND emitido_em BETWEEN v_ini AND v_fim
                       AND (v_todos OR vendedor_id = v_vend)
                     GROUP BY emitido_em) d), '[]'),
        'meses', (SELECT jsonb_agg(jsonb_build_object(
                         'mes', m.mes, 'valor', crm._realizado(v_vend, v_todos, m.mes, (m.mes + INTERVAL '1 month - 1 day')::DATE),
                         'meta', crm._meta(v_vend, v_todos, m.mes)) ORDER BY m.mes)
                    FROM (SELECT (v_ini - make_interval(months => g))::DATE AS mes FROM generate_series(0, 11) g) m),
        'documentos', (SELECT jsonb_object_agg(t.tipo, t.j) FROM (
                         SELECT tp.tipo, jsonb_build_object(
                                    'qtd', count(d.id), 'valor', coalesce(sum(d.valor_total), 0),
                                    'por_situacao', coalesce((
                                        SELECT jsonb_object_agg(s.situacao, jsonb_build_object('qtd', s.n, 'valor', s.v))
                                          FROM (SELECT situacao, count(*) n, sum(valor_total) v FROM crm.documentos
                                                 WHERE tipo = tp.tipo AND emitido_em BETWEEN v_ini AND v_fim
                                                   AND (v_todos OR vendedor_id = v_vend)
                                                 GROUP BY situacao) s), '{}')) AS j
                           FROM (VALUES ('orcamento'), ('pedido'), ('faturado')) tp(tipo)
                           LEFT JOIN crm.documentos d ON d.tipo = tp.tipo AND d.situacao <> 'cancelado'
                                AND d.emitido_em BETWEEN v_ini AND v_fim AND (v_todos OR d.vendedor_id = v_vend)
                          GROUP BY tp.tipo) t),
        'pedidos_em_aberto', (SELECT jsonb_build_object('qtd', count(*), 'valor', coalesce(sum(valor_total), 0))
                                FROM crm.documentos WHERE tipo = 'pedido' AND situacao = 'aberto'
                                 AND (v_todos OR vendedor_id = v_vend)),
        -- ranking: o vendedor vê os valores só dele; dos colegas, só o % da meta
        'ranking', coalesce((
            SELECT jsonb_agg(CASE WHEN v_u.perfil = 'gestor' OR r.id = crm._vendedor_do(v_u) THEN r.j
                                  ELSE r.j - 'meta' - 'realizado' - 'projecao' END
                             ORDER BY r.pct DESC NULLS LAST, r.nome)
              FROM (SELECT v.id, v.nome, (crm._realizado(v.id, FALSE, v_ini, v_fim) / nullif(m.valor, 0) * 100) AS pct,
                           jsonb_build_object(
                               'id', v.id, 'nome', v.nome, 'meta', m.valor,
                               'realizado', crm._realizado(v.id, FALSE, v_ini, v_fim),
                               'projecao', CASE WHEN v_hoje > v_fim THEN crm._realizado(v.id, FALSE, v_ini, v_fim)
                                                WHEN v_passados = 0 THEN NULL
                                                ELSE round(crm._realizado(v.id, FALSE, v_ini, v_fim) / v_passados * v_uteis, 2) END,
                               'pct', round(crm._realizado(v.id, FALSE, v_ini, v_fim) / nullif(m.valor, 0) * 100, 1),
                               'pct_projecao', CASE WHEN v_passados = 0 OR m.valor IS NULL OR m.valor = 0 THEN NULL
                                                    WHEN v_hoje > v_fim THEN round(crm._realizado(v.id, FALSE, v_ini, v_fim) / m.valor * 100, 1)
                                                    ELSE round(crm._realizado(v.id, FALSE, v_ini, v_fim) / v_passados * v_uteis / m.valor * 100, 1) END) AS j
                      FROM crm.vendedores v LEFT JOIN crm.metas m ON m.vendedor_id = v.id AND m.mes = v_ini
                     WHERE v.ativo) r), '[]'));
END $$;

-- p_tipo: 'orcamento' | 'pedido' | 'faturado';  p_situacao NULL = todas
CREATE FUNCTION crm.documentos_listar(p_tipo TEXT, p_de DATE, p_ate DATE, p_vendedor_id BIGINT,
                                      p_situacao TEXT, p_busca TEXT, p_limite INTEGER DEFAULT 500) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_vend BIGINT := crm._escopo(v_u, p_vendedor_id);
BEGIN
    IF p_tipo NOT IN ('orcamento', 'pedido', 'faturado') THEN PERFORM crm._erro('Tipo de documento inválido.'); END IF;
    RETURN (
        WITH base AS (
            SELECT d.*, c.nome AS cliente, v.nome AS vendedor
              FROM crm.documentos d
              JOIN crm.clientes c ON c.codigo = d.cliente_codigo
              LEFT JOIN crm.vendedores v ON v.id = d.vendedor_id
             WHERE d.tipo = p_tipo AND d.emitido_em BETWEEN p_de AND p_ate
               AND (v_vend IS NULL AND v_u.perfil = 'gestor' OR d.vendedor_id = v_vend)
               AND (coalesce(btrim(p_busca), '') = ''
                    OR crm._norm(concat_ws(' ', d.numero, c.nome, c.codigo, v.nome)) LIKE '%' || crm._norm(btrim(p_busca)) || '%'))
        SELECT jsonb_build_object(
            'por_situacao', coalesce((SELECT jsonb_object_agg(s.situacao, jsonb_build_object('qtd', s.n, 'valor', s.v))
                                        FROM (SELECT situacao, count(*) n, sum(valor_total) v FROM base GROUP BY situacao) s), '{}'),
            'total', (SELECT jsonb_build_object('qtd', count(*), 'valor', coalesce(sum(valor_total), 0)) FROM base
                       WHERE situacao <> 'cancelado'),
            'itens', coalesce((
                SELECT jsonb_agg(jsonb_build_object(
                           'id', b.id, 'tipo', b.tipo, 'numero', b.numero, 'emitido_em', b.emitido_em,
                           'cliente_codigo', b.cliente_codigo, 'cliente', b.cliente, 'vendedor', b.vendedor,
                           'situacao', b.situacao, 'valor_total', b.valor_total,
                           'documento_origem', b.documento_origem) ORDER BY b.emitido_em DESC, b.id DESC)
                  FROM (SELECT * FROM base WHERE p_situacao IS NULL OR situacao = p_situacao
                         ORDER BY emitido_em DESC, id DESC LIMIT least(coalesce(p_limite, 500), 2000)) b), '[]'))
    );
END $$;

CREATE FUNCTION crm.documento_abrir(p_id BIGINT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    d crm.documentos;
    c crm.clientes;
BEGIN
    SELECT * INTO d FROM crm.documentos WHERE id = p_id;
    IF NOT FOUND THEN PERFORM crm._erro('Documento não encontrado.'); END IF;
    SELECT * INTO c FROM crm.clientes WHERE codigo = d.cliente_codigo;
    IF NOT (v_u.perfil = 'gestor' OR d.vendedor_id = crm._vendedor_do(v_u) OR crm._pode_ver(v_u, c)) THEN
        PERFORM crm._erro('Documento fora da sua carteira.');
    END IF;
    RETURN to_jsonb(d) || jsonb_build_object(
        'cliente', c.nome,
        'vendedor', (SELECT nome FROM crm.vendedores WHERE id = d.vendedor_id),
        'itens', coalesce((SELECT jsonb_agg(to_jsonb(i) - 'documento_id' ORDER BY i.seq)
                             FROM crm.documento_itens i WHERE i.documento_id = d.id), '[]'));
END $$;

-- ------------------------------------------------------------- metas (gestor)
CREATE FUNCTION crm.metas_listar(p_mes DATE) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_mes DATE := date_trunc('month', p_mes)::DATE;
BEGIN
    PERFORM crm._exigir_gestor();
    RETURN coalesce((
        SELECT jsonb_agg(jsonb_build_object(
                   'vendedor_id', v.id, 'nome', v.nome, 'meta', m.valor,
                   'meta_mes_anterior', (SELECT valor FROM crm.metas WHERE vendedor_id = v.id
                                          AND mes = (v_mes - INTERVAL '1 month')::DATE),
                   'realizado_mes', crm._realizado(v.id, FALSE, v_mes, (v_mes + INTERVAL '1 month - 1 day')::DATE),
                   'media_3m', round(crm._realizado(v.id, FALSE, (v_mes - INTERVAL '3 months')::DATE, v_mes - 1) / 3, 2))
               ORDER BY v.nome)
          FROM crm.vendedores v LEFT JOIN crm.metas m ON m.vendedor_id = v.id AND m.mes = v_mes
         WHERE v.ativo), '[]');
END $$;

-- p_valor NULL = apaga a meta do mês
CREATE FUNCTION crm.meta_definir(p_vendedor_id BIGINT, p_mes DATE, p_valor NUMERIC) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_g crm.usuarios := crm._exigir_gestor();
    v_mes DATE := date_trunc('month', p_mes)::DATE;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM crm.vendedores WHERE id = p_vendedor_id AND ativo) THEN
        PERFORM crm._erro('Vendedor não encontrado.');
    END IF;
    IF p_valor IS NULL THEN
        DELETE FROM crm.metas WHERE vendedor_id = p_vendedor_id AND mes = v_mes;
    ELSIF p_valor < 0 OR p_valor > 999999999 THEN
        PERFORM crm._erro('Meta inválida.');
    ELSE
        INSERT INTO crm.metas (vendedor_id, mes, valor, definida_por) VALUES (p_vendedor_id, v_mes, p_valor, v_g.id)
        ON CONFLICT (vendedor_id, mes) DO UPDATE SET valor = EXCLUDED.valor, definida_por = v_g.id, definida_em = now();
    END IF;
    PERFORM crm._auditar(v_g.id, v_g.login, 'meta_definida',
                         jsonb_build_object('vendedor', p_vendedor_id, 'mes', v_mes, 'valor', p_valor));
END $$;

-- ------------------------------------------------------------- campanhas
CREATE FUNCTION crm._campanha_vendas(cp crm.campanhas) RETURNS TABLE (vendedor_id BIGINT, cliente_codigo BIGINT,
                                                                     produto TEXT, descricao TEXT, valor NUMERIC,
                                                                     quantidade NUMERIC)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT d.vendedor_id, d.cliente_codigo, i.produto_codigo, i.descricao, i.valor_total, i.quantidade
      FROM crm.documentos d
      JOIN crm.documento_itens i ON i.documento_id = d.id
      LEFT JOIN crm.produtos p ON p.codigo = i.produto_codigo
     WHERE d.tipo = 'faturado' AND d.situacao <> 'cancelado' AND d.emitido_em BETWEEN cp.inicio AND cp.fim
       AND (i.produto_codigo = ANY (cp.produtos) OR p.grupo = ANY (cp.grupos))
$$;

CREATE FUNCTION crm._campanha_situacao(cp crm.campanhas) RETURNS TEXT
LANGUAGE sql STABLE AS $$
    SELECT CASE WHEN NOT cp.ativa THEN 'cancelada' WHEN crm._hoje() < cp.inicio THEN 'futura'
                WHEN crm._hoje() > cp.fim THEN 'encerrada' ELSE 'vigente' END
$$;

CREATE FUNCTION crm.campanhas_listar() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_vend BIGINT := crm._vendedor_do(v_u);
BEGIN
    RETURN coalesce((
        SELECT jsonb_agg(to_jsonb(cp) || jsonb_build_object(
                   'situacao', crm._campanha_situacao(cp),
                   'realizado', (SELECT coalesce(sum(s.valor), 0) FROM crm._campanha_vendas(cp) s),
                   'meu_realizado', CASE WHEN v_vend IS NOT NULL THEN
                       (SELECT coalesce(sum(s.valor), 0) FROM crm._campanha_vendas(cp) s WHERE s.vendedor_id = v_vend) END,
                   'dias_restantes', greatest(cp.fim - crm._hoje(), 0))
               ORDER BY (crm._campanha_situacao(cp) = 'vigente') DESC, cp.fim DESC)
          FROM crm.campanhas cp
         WHERE cp.ativa OR v_u.perfil = 'gestor'), '[]');
END $$;

CREATE FUNCTION crm.campanha_abrir(p_id BIGINT, p_vendedor_id BIGINT DEFAULT NULL) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_vend BIGINT := crm._escopo(v_u, p_vendedor_id);
    v_meu BIGINT := crm._vendedor_do(v_u);
    cp crm.campanhas;
BEGIN
    SELECT * INTO cp FROM crm.campanhas WHERE id = p_id AND (ativa OR v_u.perfil = 'gestor');
    IF NOT FOUND THEN PERFORM crm._erro('Campanha não encontrada.'); END IF;
    CREATE TEMP TABLE IF NOT EXISTS _cv (vendedor_id BIGINT, cliente_codigo BIGINT, produto TEXT, descricao TEXT,
                                         valor NUMERIC, quantidade NUMERIC) ON COMMIT DROP;
    TRUNCATE _cv;
    INSERT INTO _cv SELECT * FROM crm._campanha_vendas(cp);
    RETURN to_jsonb(cp) || jsonb_build_object(
        'situacao', crm._campanha_situacao(cp),
        'dias_restantes', greatest(cp.fim - crm._hoje(), 0),
        'realizado', (SELECT coalesce(sum(valor), 0) FROM _cv),
        'meu_realizado', CASE WHEN v_meu IS NOT NULL THEN (SELECT coalesce(sum(valor), 0) FROM _cv WHERE vendedor_id = v_meu) END,
        'produtos_nomes', coalesce((SELECT jsonb_agg(jsonb_build_object('codigo', p.codigo, 'descricao', p.descricao) ORDER BY p.descricao)
                                      FROM crm.produtos p WHERE p.codigo = ANY (cp.produtos)), '[]'),
        -- o vendedor vê os valores dele; dos colegas, só a posição
        'por_vendedor', coalesce((
            SELECT jsonb_agg(CASE WHEN v_u.perfil = 'gestor' OR x.id = v_meu THEN to_jsonb(x)
                                  ELSE to_jsonb(x) - 'valor' - 'clientes' END ORDER BY x.valor DESC)
              FROM (SELECT v.id, v.nome, coalesce(sum(s.valor), 0) AS valor, count(DISTINCT s.cliente_codigo) AS clientes
                      FROM crm.vendedores v LEFT JOIN _cv s ON s.vendedor_id = v.id
                     WHERE v.ativo GROUP BY v.id, v.nome) x), '[]'),
        'por_produto', coalesce((
            SELECT jsonb_agg(to_jsonb(x) ORDER BY x.valor DESC)
              FROM (SELECT produto, max(descricao) AS descricao, sum(quantidade) AS quantidade, sum(valor) AS valor
                      FROM _cv WHERE v_vend IS NULL OR vendedor_id = v_vend
                     GROUP BY produto) x), '[]'),
        -- público da campanha (clientes da carteira que se encaixam)
        'publico', coalesce((
            SELECT jsonb_agg(to_jsonb(x) ORDER BY x.comprou DESC NULLS LAST, x.valor_24m DESC, x.nome)
              FROM (SELECT c.codigo, c.nome, c.categoria, c.ultima_compra, c.valor_24m,
                           (SELECT nome FROM crm.vendedores WHERE id = c.vendedor_id) AS vendedor,
                           c.vendedor_id IS NULL AS oportunidade,
                           (SELECT sum(valor) FROM _cv WHERE cliente_codigo = c.codigo) AS comprou,
                           (SELECT max(em) FROM crm.interacoes i WHERE i.campanha_id = cp.id AND i.cliente_codigo = c.codigo) AS contatado_em
                      FROM crm.clientes c
                     WHERE ((v_vend IS NULL AND v_u.perfil = 'gestor' AND c.vendedor_id IS NOT NULL) OR c.vendedor_id = v_vend
                            OR (cp.incluir_oportunidades AND c.vendedor_id IS NULL))
                       AND (cardinality(cp.categorias) = 0 OR c.categoria = ANY (cp.categorias))
                       AND (cp.sem_compra_dias IS NULL OR NOT EXISTS (
                               SELECT 1 FROM crm.documentos d
                                WHERE d.cliente_codigo = c.codigo AND d.tipo = 'faturado' AND d.situacao <> 'cancelado'
                                  AND d.emitido_em >= cp.inicio - cp.sem_compra_dias AND d.emitido_em < cp.inicio))
                     LIMIT 1000) x), '[]'));
END $$;

-- p_dados: {nome, descricao, inicio, fim, meta_valor, produtos[], grupos[], categorias[], sem_compra_dias, incluir_oportunidades}
CREATE FUNCTION crm.campanha_salvar(p_id BIGINT, p_dados JSONB) RETURNS BIGINT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_g crm.usuarios := crm._exigir_gestor();
    v_id BIGINT;
    v_prod TEXT[] := ARRAY(SELECT jsonb_array_elements_text(coalesce(p_dados->'produtos', '[]')));
    v_grup TEXT[] := ARRAY(SELECT jsonb_array_elements_text(coalesce(p_dados->'grupos', '[]')));
    v_cat TEXT[] := ARRAY(SELECT jsonb_array_elements_text(coalesce(p_dados->'categorias', '[]')));
BEGIN
    IF length(btrim(coalesce(p_dados->>'nome', ''))) < 3 THEN PERFORM crm._erro('Dê um nome à campanha.'); END IF;
    IF (p_dados->>'inicio') IS NULL OR (p_dados->>'fim') IS NULL OR (p_dados->>'fim')::DATE < (p_dados->>'inicio')::DATE THEN
        PERFORM crm._erro('Período inválido: o fim deve ser depois do início.');
    END IF;
    IF cardinality(v_prod) + cardinality(v_grup) = 0 THEN
        PERFORM crm._erro('Escolha pelo menos um produto ou grupo de produtos.');
    END IF;
    IF EXISTS (SELECT 1 FROM unnest(v_cat) x WHERE x NOT IN ('geral', 'plastico', 'borracha', 'alimenticio')) THEN
        PERFORM crm._erro('Categoria inválida.');
    END IF;
    IF p_id IS NULL THEN
        INSERT INTO crm.campanhas (nome, descricao, inicio, fim, meta_valor, produtos, grupos, categorias,
                                   sem_compra_dias, incluir_oportunidades, criada_por)
        VALUES (btrim(p_dados->>'nome'), nullif(btrim(p_dados->>'descricao'), ''), (p_dados->>'inicio')::DATE,
                (p_dados->>'fim')::DATE, nullif(p_dados->>'meta_valor', '')::NUMERIC, v_prod, v_grup, v_cat,
                nullif(p_dados->>'sem_compra_dias', '')::INTEGER,
                coalesce((p_dados->>'incluir_oportunidades')::BOOLEAN, FALSE), v_g.id)
        RETURNING id INTO v_id;
    ELSE
        UPDATE crm.campanhas SET nome = btrim(p_dados->>'nome'), descricao = nullif(btrim(p_dados->>'descricao'), ''),
               inicio = (p_dados->>'inicio')::DATE, fim = (p_dados->>'fim')::DATE,
               meta_valor = nullif(p_dados->>'meta_valor', '')::NUMERIC, produtos = v_prod, grupos = v_grup,
               categorias = v_cat, sem_compra_dias = nullif(p_dados->>'sem_compra_dias', '')::INTEGER,
               incluir_oportunidades = coalesce((p_dados->>'incluir_oportunidades')::BOOLEAN, FALSE)
         WHERE id = p_id RETURNING id INTO v_id;
        IF v_id IS NULL THEN PERFORM crm._erro('Campanha não encontrada.'); END IF;
    END IF;
    PERFORM crm._auditar(v_g.id, v_g.login, 'campanha_salva', jsonb_build_object('id', v_id));
    RETURN v_id;
END $$;

CREATE FUNCTION crm.campanha_cancelar(p_id BIGINT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_g crm.usuarios := crm._exigir_gestor();
BEGIN
    UPDATE crm.campanhas SET ativa = FALSE WHERE id = p_id;
    IF NOT FOUND THEN PERFORM crm._erro('Campanha não encontrada.'); END IF;
    PERFORM crm._auditar(v_g.id, v_g.login, 'campanha_cancelada', jsonb_build_object('id', p_id));
END $$;

CREATE FUNCTION crm.produtos_buscar(p_busca TEXT, p_limite INTEGER DEFAULT 100) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    PERFORM crm._usuario_atual();
    RETURN coalesce((
        SELECT jsonb_agg(to_jsonb(p) - 'atualizado_em' - 'origem' ORDER BY p.descricao)
          FROM (SELECT * FROM crm.produtos p
                 WHERE coalesce(btrim(p_busca), '') = ''
                    OR crm._norm(concat_ws(' ', p.codigo, p.descricao, p.grupo)) LIKE '%' || crm._norm(btrim(p_busca)) || '%'
                 ORDER BY p.descricao LIMIT least(coalesce(p_limite, 100), 500)) p), '[]');
END $$;

CREATE FUNCTION crm.produto_grupos() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    PERFORM crm._usuario_atual();
    RETURN coalesce((SELECT jsonb_agg(g ORDER BY g) FROM (SELECT DISTINCT grupo g FROM crm.produtos
                                                          WHERE grupo IS NOT NULL) x), '[]');
END $$;

-- ------------------------------------------------------------- painel do gestor e sincronização
CREATE FUNCTION crm._sync_info() RETURNS JSONB
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT jsonb_build_object(
        'ultima', (SELECT to_jsonb(s) FROM crm.sincronizacoes s ORDER BY id DESC LIMIT 1),
        'ultima_ok', (SELECT to_jsonb(s) FROM crm.sincronizacoes s WHERE status = 'ok' ORDER BY id DESC LIMIT 1),
        'dados_simulados', EXISTS (SELECT 1 FROM crm.documentos WHERE origem = 'simulado'))
$$;

CREATE FUNCTION crm.sync_info() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    PERFORM crm._usuario_atual();
    RETURN crm._sync_info();
END $$;

CREATE FUNCTION crm.painel_gestor() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_hoje DATE := crm._hoje();
BEGIN
    PERFORM crm._exigir_gestor();
    RETURN jsonb_build_object(
        'total', (SELECT count(*) FROM crm.clientes),
        'com_vendedor', (SELECT count(*) FROM crm.clientes WHERE vendedor_id IS NOT NULL),
        'oportunidades', (SELECT jsonb_build_object('total', count(*),
                                                    'livres', count(*) FILTER (WHERE contato_feito_por IS NULL),
                                                    'com_contato', count(*) FILTER (WHERE contato_feito_por IS NOT NULL))
                            FROM crm.clientes WHERE vendedor_id IS NULL),
        'receita', (SELECT jsonb_build_object(
                        'sugestoes', count(*) FILTER (WHERE tipo_doc = 'CNPJ' AND (email_receita IS NOT NULL OR telefone_receita IS NOT NULL)),
                        'atualizados', count(*) FILTER (WHERE contato_origem = 'Receita'),
                        'sem_contato', count(*) FILTER (WHERE email IS NULL AND telefone IS NULL
                                                          AND email_receita IS NULL AND telefone_receita IS NULL),
                        'irregulares', count(*) FILTER (WHERE situacao_receita IS NOT NULL AND lower(situacao_receita) <> 'ativa'))
                      FROM crm.clientes),
        'por_vendedor', coalesce((
            SELECT jsonb_agg(jsonb_build_object(
                       'id', v.id, 'nome', v.nome,
                       'clientes', (SELECT count(*) FROM crm.clientes c WHERE c.vendedor_id = v.id),
                       'revisar', (SELECT count(*) FROM crm.clientes c WHERE c.vendedor_id = v.id AND c.problemas <> '[]'),
                       'sem_comprar_90', (SELECT count(*) FROM crm.clientes c WHERE c.vendedor_id = v.id
                                            AND c.ultima_compra < v_hoje - 90),
                       'retorno_atrasado', (SELECT count(*) FROM crm.clientes c WHERE c.vendedor_id = v.id
                                              AND c.proximo_contato < v_hoje),
                       'oportunidades_marcadas', (SELECT count(*) FROM crm.clientes c JOIN crm.usuarios u ON u.id = c.contato_feito_por
                                                    WHERE c.vendedor_id IS NULL AND u.vendedor_id = v.id))
                   ORDER BY v.nome)
              FROM crm.vendedores v WHERE v.ativo), '[]'),
        'sync', crm._sync_info());
END $$;

-- ------------------------------------------------------------- API do serviço: sincronização
-- O serviço confere se quem pediu "Sincronizar agora" é o gestor (token do usuário em crm.token)
CREATE FUNCTION crm.sync_autorizar() RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    PERFORM crm._exigir_gestor();
END $$;

CREATE FUNCTION crm.sync_iniciar(p_fonte TEXT) RETURNS BIGINT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_id BIGINT;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtext('crm.sync'));
    -- execução que travou há mais de 2 h é considerada perdida
    UPDATE crm.sincronizacoes SET status = 'erro', erro = 'Interrompida', concluida_em = now()
     WHERE status = 'rodando' AND iniciada_em < now() - INTERVAL '2 hours';
    IF EXISTS (SELECT 1 FROM crm.sincronizacoes WHERE status = 'rodando') THEN
        PERFORM crm._erro('Já existe uma sincronização em andamento.');
    END IF;
    INSERT INTO crm.sincronizacoes (fonte) VALUES (p_fonte) RETURNING id INTO v_id;
    RETURN v_id;
END $$;

-- Quando foi a última sincronização completa (para buscar só o que mudou)
CREATE FUNCTION crm.sync_ultima_ok() RETURNS TIMESTAMPTZ
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT max(iniciada_em) FROM crm.sincronizacoes WHERE status = 'ok'
$$;

-- [{codigo, nome, ativo}]
CREATE FUNCTION crm.sync_vendedores(p_lista JSONB) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_liberados INTEGER;
BEGIN
    -- vendedor já cadastrado pelo nome (antes da integração) ganha o código do ERP
    UPDATE crm.vendedores v SET codigo_erp = x.codigo
      FROM jsonb_to_recordset(p_lista) AS x(codigo TEXT, nome TEXT, ativo BOOLEAN)
     WHERE v.codigo_erp IS NULL AND crm._norm(v.nome) = crm._norm(x.nome)
       AND NOT EXISTS (SELECT 1 FROM crm.vendedores o WHERE o.codigo_erp = x.codigo);
    INSERT INTO crm.vendedores (nome, codigo_erp, ativo)
    SELECT btrim(x.nome), x.codigo, coalesce(x.ativo, TRUE)
      FROM jsonb_to_recordset(p_lista) AS x(codigo TEXT, nome TEXT, ativo BOOLEAN)
    ON CONFLICT (codigo_erp) DO UPDATE SET nome = EXCLUDED.nome, ativo = EXCLUDED.ativo, atualizado_em = now();
    -- clientes de quem saiu viram oportunidade
    WITH lib AS (
        UPDATE crm.clientes c SET vendedor_anterior = v.nome, vendedor_id = NULL,
               motivo_atribuicao = format('%s não está mais na empresa', v.nome),
               contato_feito_por = NULL, contato_feito_em = NULL, atualizado_em = now()
          FROM crm.vendedores v
         WHERE c.vendedor_id = v.id AND NOT v.ativo
        RETURNING c.codigo, v.nome)
    INSERT INTO crm.log_carteira (cliente_codigo, de, para, motivo)
    SELECT codigo, nome, 'Oportunidades', 'Vendedor saiu da empresa' FROM lib;
    GET DIAGNOSTICS v_liberados = ROW_COUNT;
    RETURN jsonb_build_object('vendedores', jsonb_array_length(p_lista), 'clientes_liberados', v_liberados);
END $$;

-- [{codigo, descricao, grupo, unidade, origem}]
CREATE FUNCTION crm.sync_produtos(p_lista JSONB) RETURNS INTEGER
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE n INTEGER;
BEGIN
    INSERT INTO crm.produtos (codigo, descricao, grupo, unidade, origem)
    SELECT x.codigo, x.descricao, nullif(btrim(x.grupo), ''), x.unidade, coalesce(x.origem, 'erp')
      FROM jsonb_to_recordset(p_lista) AS x(codigo TEXT, descricao TEXT, grupo TEXT, unidade TEXT, origem TEXT)
    ON CONFLICT (codigo) DO UPDATE SET descricao = EXCLUDED.descricao, grupo = EXCLUDED.grupo,
           unidade = EXCLUDED.unidade, origem = EXCLUDED.origem, atualizado_em = now();
    GET DIAGNOSTICS n = ROW_COUNT;
    RETURN n;
END $$;

-- [{codigo, nome, documento, tipo_doc, telefone, email, cadastrado_em, vendedor_codigo, vendedor_nome, alertas}]
CREATE FUNCTION crm.sync_clientes(p_lista JSONB) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_novos INTEGER; v_total INTEGER;
BEGIN
    CREATE TEMP TABLE _sc ON COMMIT DROP AS
    SELECT x.*, v.id AS vendedor_id
      FROM jsonb_to_recordset(p_lista) AS x(codigo BIGINT, nome TEXT, documento TEXT, tipo_doc TEXT, telefone TEXT,
                                            email TEXT, cadastrado_em DATE, vendedor_codigo TEXT, vendedor_nome TEXT,
                                            alertas JSONB)
      LEFT JOIN crm.vendedores v ON v.codigo_erp = x.vendedor_codigo AND v.ativo;

    SELECT count(*) INTO v_novos FROM _sc s WHERE NOT EXISTS (SELECT 1 FROM crm.clientes c WHERE c.codigo = s.codigo);

    -- oportunidade que ganhou vendedor no ERP: registra a mudança
    INSERT INTO crm.log_carteira (cliente_codigo, de, para, motivo)
    SELECT c.codigo, 'Oportunidades', v.nome, 'Vendedor cadastrado no ERP'
      FROM _sc s JOIN crm.clientes c ON c.codigo = s.codigo AND c.vendedor_id IS NULL
      JOIN crm.vendedores v ON v.id = s.vendedor_id;

    INSERT INTO crm.clientes AS c (codigo, nome, documento, tipo_doc, telefone, email, problemas, alertas,
                                   cadastrado_em, vendedor_erp, vendedor_anterior, vendedor_id, motivo_atribuicao,
                                   sincronizado_em)
    SELECT s.codigo, btrim(s.nome), s.documento, s.tipo_doc, nullif(btrim(s.telefone), ''), nullif(btrim(s.email), ''),
           crm._avaliar_contato(s.email, s.telefone), coalesce(s.alertas, '[]'), s.cadastrado_em, s.vendedor_nome,
           CASE WHEN s.vendedor_id IS NULL THEN s.vendedor_nome END, s.vendedor_id,
           CASE WHEN s.vendedor_id IS NOT NULL THEN 'Vendedor do cadastro no ERP'
                WHEN s.vendedor_nome IS NOT NULL THEN format('%s não está mais na empresa', s.vendedor_nome)
                ELSE 'Sem vendedor no ERP' END,
           now()
      FROM _sc s
    ON CONFLICT (codigo) DO UPDATE SET
        nome = EXCLUDED.nome, documento = EXCLUDED.documento, tipo_doc = EXCLUDED.tipo_doc,
        cadastrado_em = EXCLUDED.cadastrado_em, alertas = EXCLUDED.alertas, vendedor_erp = EXCLUDED.vendedor_erp,
        -- contato corrigido no CRM (vendedor, Receita, SPC) não é sobrescrito pelo ERP
        telefone = CASE WHEN c.contato_origem IS NULL THEN EXCLUDED.telefone ELSE c.telefone END,
        email = CASE WHEN c.contato_origem IS NULL THEN EXCLUDED.email ELSE c.email END,
        problemas = CASE WHEN c.contato_origem IS NULL THEN EXCLUDED.problemas ELSE c.problemas END,
        vendedor_id = coalesce(c.vendedor_id, EXCLUDED.vendedor_id),
        motivo_atribuicao = CASE WHEN c.vendedor_id IS NULL AND EXCLUDED.vendedor_id IS NOT NULL
                                 THEN 'Vendedor cadastrado no ERP' ELSE c.motivo_atribuicao END,
        contato_feito_por = CASE WHEN c.vendedor_id IS NULL AND EXCLUDED.vendedor_id IS NOT NULL
                                 THEN NULL ELSE c.contato_feito_por END,
        contato_feito_em = CASE WHEN c.vendedor_id IS NULL AND EXCLUDED.vendedor_id IS NOT NULL
                                THEN NULL ELSE c.contato_feito_em END,
        sincronizado_em = now();
    GET DIAGNOSTICS v_total = ROW_COUNT;
    DROP TABLE _sc;
    RETURN jsonb_build_object('clientes', v_total, 'novos', v_novos);
END $$;

-- [{tipo, numero, cliente_codigo, vendedor_codigo, emitido_em, situacao, valor_total, documento_origem, origem,
--   itens: [{produto_codigo, descricao, quantidade, valor_unitario, valor_total}]}]
CREATE FUNCTION crm.sync_documentos(p_lista JSONB) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_ok INTEGER; v_total INTEGER := jsonb_array_length(p_lista);
BEGIN
    CREATE TEMP TABLE _sd ON COMMIT DROP AS
    SELECT x.*, v.id AS vendedor_id
      FROM jsonb_to_recordset(p_lista) AS x(tipo TEXT, numero TEXT, cliente_codigo BIGINT, vendedor_codigo TEXT,
                                            emitido_em DATE, situacao TEXT, valor_total NUMERIC,
                                            documento_origem TEXT, origem TEXT, itens JSONB)
      LEFT JOIN crm.vendedores v ON v.codigo_erp = x.vendedor_codigo
     WHERE EXISTS (SELECT 1 FROM crm.clientes c WHERE c.codigo = x.cliente_codigo);
    GET DIAGNOSTICS v_ok = ROW_COUNT;

    INSERT INTO crm.documentos AS d (tipo, numero, cliente_codigo, vendedor_id, emitido_em, situacao, valor_total,
                                     documento_origem, origem)
    SELECT tipo, numero, cliente_codigo, vendedor_id, emitido_em, situacao, valor_total, documento_origem,
           coalesce(origem, 'erp')
      FROM _sd
    ON CONFLICT (tipo, numero) DO UPDATE SET
        cliente_codigo = EXCLUDED.cliente_codigo, vendedor_id = EXCLUDED.vendedor_id, emitido_em = EXCLUDED.emitido_em,
        situacao = EXCLUDED.situacao, valor_total = EXCLUDED.valor_total, documento_origem = EXCLUDED.documento_origem,
        origem = EXCLUDED.origem, atualizado_em = now();

    DELETE FROM crm.documento_itens i USING crm.documentos d, _sd s
     WHERE d.tipo = s.tipo AND d.numero = s.numero AND i.documento_id = d.id;
    INSERT INTO crm.documento_itens (documento_id, seq, produto_codigo, descricao, quantidade, valor_unitario, valor_total)
    SELECT d.id, it.ord, it.j->>'produto_codigo', coalesce(it.j->>'descricao', 'Item'),
           coalesce((it.j->>'quantidade')::NUMERIC, 0), (it.j->>'valor_unitario')::NUMERIC,
           coalesce((it.j->>'valor_total')::NUMERIC, 0)
      FROM _sd s
      JOIN crm.documentos d ON d.tipo = s.tipo AND d.numero = s.numero,
           jsonb_array_elements(coalesce(s.itens, '[]')) WITH ORDINALITY AS it(j, ord);
    DROP TABLE _sd;
    RETURN jsonb_build_object('documentos', v_ok, 'ignorados_sem_cliente', v_total - v_ok);
END $$;

-- Recalcula o resumo de compras de cada cliente e fecha a execução
CREATE FUNCTION crm.sync_concluir(p_id BIGINT, p_resumo JSONB, p_erro TEXT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_hoje DATE := crm._hoje();
BEGIN
    IF p_erro IS NULL THEN
        UPDATE crm.clientes c SET primeira_compra = s.primeira, ultima_compra = s.ultima,
               valor_ultima_compra = s.valor_ultima, compras_12m = s.n12, valor_12m = s.v12, valor_24m = s.v24
          FROM (SELECT cliente_codigo, min(emitido_em) primeira, max(emitido_em) ultima,
                       (array_agg(valor_total ORDER BY emitido_em DESC, id DESC))[1] valor_ultima,
                       count(*) FILTER (WHERE emitido_em > v_hoje - 365) n12,
                       coalesce(sum(valor_total) FILTER (WHERE emitido_em > v_hoje - 365), 0) v12,
                       coalesce(sum(valor_total) FILTER (WHERE emitido_em > v_hoje - 730), 0) v24
                  FROM crm.documentos WHERE tipo = 'faturado' AND situacao <> 'cancelado'
                 GROUP BY cliente_codigo) s
         WHERE s.cliente_codigo = c.codigo;
        UPDATE crm.clientes c SET primeira_compra = NULL, ultima_compra = NULL, valor_ultima_compra = NULL,
               compras_12m = 0, valor_12m = 0, valor_24m = 0
         WHERE c.ultima_compra IS NOT NULL
           AND NOT EXISTS (SELECT 1 FROM crm.documentos d WHERE d.cliente_codigo = c.codigo
                              AND d.tipo = 'faturado' AND d.situacao <> 'cancelado');
    END IF;
    UPDATE crm.sincronizacoes SET concluida_em = now(), resumo = p_resumo, erro = p_erro,
           status = CASE WHEN p_erro IS NULL THEN 'ok' ELSE 'erro' END
     WHERE id = p_id;
END $$;

-- CNPJs para consultar na Receita (nunca consultados ou consulta vencida)
CREATE FUNCTION crm.sync_receita_pendentes(p_limite INTEGER) RETURNS JSONB
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT coalesce(jsonb_agg(jsonb_build_object('codigo', codigo, 'documento', documento)), '[]')
      FROM (SELECT codigo, documento FROM crm.clientes
             WHERE tipo_doc = 'CNPJ'
               AND (receita_em IS NULL OR receita_em < now() - make_interval(days => crm._param('receita_cache_dias')))
             ORDER BY receita_em NULLS FIRST, codigo
             LIMIT least(coalesce(p_limite, 200), 2000)) x
$$;

CREATE FUNCTION crm.sync_receita_salvar(p_codigo BIGINT, p_dados JSONB) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    PERFORM crm._aplicar_receita(p_codigo, p_dados, FALSE);
END $$;

-- Ao ligar a API real do ERP: apaga as vendas de exemplo
CREATE FUNCTION crm.sync_limpar_simulado() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_docs INTEGER; v_prod INTEGER;
BEGIN
    DELETE FROM crm.documentos WHERE origem = 'simulado';
    GET DIAGNOSTICS v_docs = ROW_COUNT;
    DELETE FROM crm.produtos WHERE origem = 'simulado';
    GET DIAGNOSTICS v_prod = ROW_COUNT;
    RETURN jsonb_build_object('documentos', v_docs, 'produtos', v_prod);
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
    crm.spc_uso_mes(), crm.spc_ultima(BIGINT), crm.spc_relatorio(INTEGER),
    crm.vendedores_listar(), crm.carteira(BIGINT), crm.cliente_abrir(BIGINT),
    crm.cliente_registrar_contato(BIGINT, TEXT, TEXT, TEXT, TEXT, TEXT, DATE, BIGINT),
    crm.cliente_atribuir(BIGINT, BIGINT), crm.oportunidade_desmarcar(BIGINT),
    crm.cliente_definir_categoria(BIGINT, TEXT), crm.cliente_usar_receita(BIGINT, BOOLEAN, BOOLEAN),
    crm.cliente_usar_contato(BIGINT, TEXT, TEXT, TEXT), crm.cliente_receita_salvar(BIGINT, JSONB),
    crm.oportunidades(TEXT, TEXT, TEXT, INTEGER),
    crm.ultimas_vendas(BIGINT, TEXT, TEXT, TEXT, INTEGER),
    crm.relatorio_vendas(DATE, DATE, BIGINT, TEXT, TEXT),
    crm.dashboard(DATE, BIGINT),
    crm.documentos_listar(TEXT, DATE, DATE, BIGINT, TEXT, TEXT, INTEGER), crm.documento_abrir(BIGINT),
    crm.metas_listar(DATE), crm.meta_definir(BIGINT, DATE, NUMERIC),
    crm.campanhas_listar(), crm.campanha_abrir(BIGINT, BIGINT), crm.campanha_salvar(BIGINT, JSONB),
    crm.campanha_cancelar(BIGINT), crm.produtos_buscar(TEXT, INTEGER), crm.produto_grupos(),
    crm.sync_info(), crm.painel_gestor()
TO crm_app;
GRANT EXECUTE ON FUNCTION
    crm.spc_iniciar(BIGINT, TEXT, TEXT),
    crm.spc_concluir(BIGINT, JSONB, BOOLEAN, NUMERIC),
    crm.sync_autorizar(), crm.sync_iniciar(TEXT), crm.sync_ultima_ok(),
    crm.sync_vendedores(JSONB), crm.sync_produtos(JSONB),
    crm.sync_clientes(JSONB), crm.sync_documentos(JSONB), crm.sync_concluir(BIGINT, JSONB, TEXT),
    crm.sync_receita_pendentes(INTEGER), crm.sync_receita_salvar(BIGINT, JSONB), crm.sync_limpar_simulado()
TO crm_servico;
