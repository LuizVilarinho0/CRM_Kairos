-- =====================================================================
-- 021 - Leads de prospecção vindos de outros sistemas (OpenBot)
--
--   CHAVES DE INTEGRAÇÃO: o admin gera uma chave por sistema (ex.: "OpenBot").
--     A chave aparece UMA vez; aqui fica só o hash. Ela só serve para enviar
--     leads (escopo "leads"): não abre nenhuma tela nem lê a carteira. Dá para
--     cancelar a qualquer momento; cada envio conta o uso e vai para a auditoria.
--
--   LEADS: empresa pesquisada fora do CRM (nome, CNPJ, telefones, cidade, nota).
--     Ao chegar, o banco cruza com os clientes do ERP (já sincronizados):
--       1. CNPJ igual                         -> cadastro certo
--       2. mesmo telefone                     -> provável cliente
--       3. mesmo nome na mesma cidade         -> provável cliente
--     Situação (calculada na leitura, porque a última compra muda):
--       novo             sem cadastro no ERP
--       cliente_ativo    CNPJ cadastrado e comprou nos últimos 180 dias (parâmetro lead_inativo_dias)
--       cliente_inativo  CNPJ cadastrado, sem compra há mais de 180 dias (ou nunca comprou)
--       provavel_cliente achado só por telefone ou nome: alguém confere
--     O mesmo lead enviado de novo (mesmo CNPJ, ou mesmo nome e cidade) é
--     atualizado, nunca duplicado.
--
--   Os leads seguem a regra das Oportunidades (contato_feito_por / vendedor_id
--   ficam prontos aqui; a tela e o "registrar contato" vêm na próxima etapa).
--
--   crm_web (a API do site) é o único papel que chama leads_receber e
--   integracao_conferir: elas não têm sessão, a chave é a autenticação.
-- =====================================================================

INSERT INTO crm.parametros VALUES ('lead_inativo_dias', '180') ON CONFLICT (chave) DO NOTHING;

-- ------------------------------------------------------------- tabelas
CREATE TABLE crm.integracao_chaves (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nome         TEXT        NOT NULL CHECK (length(btrim(nome)) BETWEEN 2 AND 60),
    prefixo      TEXT        NOT NULL,                  -- começo da chave, para reconhecer (kai_1a2b3c4d)
    chave_hash   BYTEA       NOT NULL UNIQUE,
    escopos      TEXT[]      NOT NULL DEFAULT '{leads}',
    criada_por   BIGINT      REFERENCES crm.usuarios (id) ON DELETE SET NULL,
    criada_em    TIMESTAMPTZ NOT NULL DEFAULT now(),
    ultimo_uso   TIMESTAMPTZ,
    usos         BIGINT      NOT NULL DEFAULT 0,
    revogada_em  TIMESTAMPTZ
);

CREATE TABLE crm.leads (
    id                 BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    origem             TEXT        NOT NULL,             -- nome da chave que enviou (ex.: OpenBot)
    chave_id           BIGINT      REFERENCES crm.integracao_chaves (id) ON DELETE SET NULL,
    rodada             TEXT,
    nome               TEXT        NOT NULL CHECK (length(btrim(nome)) BETWEEN 2 AND 150),
    nome_norm          TEXT        NOT NULL,
    cnpj               TEXT        UNIQUE CHECK (cnpj ~ '^[0-9]{14}$'),
    telefones          TEXT[]      NOT NULL DEFAULT '{}', -- só dígitos, com DDD
    cidade             TEXT,
    cidade_norm        TEXT,
    uf                 TEXT        CHECK (uf ~ '^[A-Z]{2}$'),
    nota               SMALLINT    CHECK (nota BETWEEN 1 AND 5),
    oferta             TEXT,                              -- linha para oferecer primeiro
    observacao         TEXT,
    -- cruzamento com o ERP
    cliente_codigo     BIGINT      REFERENCES crm.clientes (codigo) ON DELETE SET NULL,
    correspondencia    TEXT        CHECK (correspondencia IN ('cnpj', 'telefone', 'nome')),
    cruzado_em         TIMESTAMPTZ,
    -- mesma regra das Oportunidades (usado pela tela, próxima etapa)
    contato_feito_por  BIGINT      REFERENCES crm.usuarios (id),
    contato_feito_em   TIMESTAMPTZ,
    vendedor_id        BIGINT      REFERENCES crm.vendedores (id),
    descartado_em      TIMESTAMPTZ,
    recebimentos       INTEGER     NOT NULL DEFAULT 1,
    recebido_em        TIMESTAMPTZ NOT NULL DEFAULT now(),
    atualizado_em      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK ((cliente_codigo IS NULL) = (correspondencia IS NULL))
);
CREATE INDEX leads_nome ON crm.leads (nome_norm, cidade_norm);
CREATE INDEX leads_cliente ON crm.leads (cliente_codigo) WHERE cliente_codigo IS NOT NULL;
CREATE INDEX leads_recebido ON crm.leads (recebido_em DESC) WHERE descartado_em IS NULL;

-- ------------------------------------------------------------- normalização
-- Nome para comparar: sem acento, só letras/números, sem "ltda", "s/a", "me", "epp", "eireli".
CREATE FUNCTION crm._lead_norm(p TEXT) RETURNS TEXT
LANGUAGE sql IMMUTABLE AS $$
    SELECT nullif(btrim(regexp_replace(
               ' ' || regexp_replace(crm._norm(p), '[^a-z0-9]+', ' ', 'g') || ' ',
               ' (ltda|s a|sa|me|epp|eireli|cia)(?= )', ' ', 'g'), ' '), '')
$$;

-- Telefone: só dígitos, sem +55 nem 0 na frente; vale com DDD (10 ou 11 dígitos).
CREATE FUNCTION crm._lead_fone(p TEXT) RETURNS TEXT
LANGUAGE sql IMMUTABLE AS $$
    WITH d AS (SELECT crm._digitos(p) AS x),
         s AS (SELECT CASE WHEN length(x) IN (12, 13) AND x LIKE '55%' THEN substr(x, 3)
                           WHEN length(x) IN (11, 12) AND x LIKE '0%' THEN substr(x, 2)
                           ELSE x END AS x FROM d)
    SELECT CASE WHEN length(x) IN (10, 11) AND x !~ '^0' THEN x END FROM s
$$;

CREATE FUNCTION crm._cnpj_valido(p TEXT) RETURNS BOOLEAN
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE
    v_d INTEGER[];
    v_s INTEGER;
    v_r INTEGER;
    v_p1 INTEGER[] := ARRAY[5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2];
    v_p2 INTEGER[] := ARRAY[6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2];
BEGIN
    IF p IS NULL OR p !~ '^[0-9]{14}$' OR p = repeat(left(p, 1), 14) THEN
        RETURN FALSE;
    END IF;
    v_d := ARRAY(SELECT substr(p, i, 1)::INTEGER FROM generate_series(1, 14) AS i);
    v_s := 0;
    FOR i IN 1..12 LOOP v_s := v_s + v_d[i] * v_p1[i]; END LOOP;
    v_r := v_s % 11;
    IF (CASE WHEN v_r < 2 THEN 0 ELSE 11 - v_r END) <> v_d[13] THEN
        RETURN FALSE;
    END IF;
    v_s := 0;
    FOR i IN 1..13 LOOP v_s := v_s + v_d[i] * v_p2[i]; END LOOP;
    v_r := v_s % 11;
    RETURN (CASE WHEN v_r < 2 THEN 0 ELSE 11 - v_r END) = v_d[14];
END $$;

-- ------------------------------------------------------------- cruzamento com o ERP
-- Telefone do lead dentro do campo de telefone do cliente (o ERP às vezes guarda dois números);
-- número sem DDD no ERP só vale se a cidade também bater.
CREATE FUNCTION crm._lead_fone_casa(p_fone TEXT, p_campo TEXT, p_cidade_ok BOOLEAN) RETURNS BOOLEAN
LANGUAGE sql IMMUTABLE AS $$
    SELECT p_fone IS NOT NULL AND p_campo IS NOT NULL AND (
        EXISTS (SELECT 1 FROM regexp_split_to_table(p_campo, '[/;,|]|\s{2,}| e | ou ') AS parte
                 WHERE crm._lead_fone(parte) = p_fone
                    OR (p_cidade_ok AND length(crm._digitos(parte)) IN (8, 9)
                        AND right(p_fone, length(crm._digitos(parte))) = crm._digitos(parte)))
        OR position(p_fone IN crm._digitos(p_campo)) > 0)
$$;

CREATE FUNCTION crm._lead_cruzar(p_lead BIGINT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    l crm.leads;
    v_cod BIGINT;
    v_tipo TEXT;
    v_n INTEGER;
BEGIN
    SELECT * INTO l FROM crm.leads WHERE id = p_lead FOR UPDATE;
    -- 1. CNPJ
    IF l.cnpj IS NOT NULL THEN
        SELECT codigo INTO v_cod FROM crm.clientes WHERE doc_digitos = l.cnpj ORDER BY ultima_compra DESC NULLS LAST LIMIT 1;
        IF FOUND THEN v_tipo := 'cnpj'; END IF;
    END IF;
    -- 2. telefone (cliente com algum dos telefones do lead)
    IF v_tipo IS NULL AND cardinality(l.telefones) > 0 THEN
        SELECT c.codigo INTO v_cod
          FROM crm.clientes c, unnest(l.telefones) AS f
         WHERE crm._lead_fone_casa(f, c.telefone, l.cidade_norm IS NOT NULL
                                   AND crm._lead_norm(split_part(c.cidade_uf, '/', 1)) = l.cidade_norm)
            OR crm._lead_fone_casa(f, c.telefone_receita, FALSE)
         ORDER BY c.ultima_compra DESC NULLS LAST
         LIMIT 1;
        IF FOUND THEN v_tipo := 'telefone'; END IF;
    END IF;
    -- 3. nome (palavras inteiras) na mesma cidade; sem cidade no cadastro, só se for o único com esse nome
    IF v_tipo IS NULL AND length(l.nome_norm) >= 4 THEN
        SELECT c.codigo INTO v_cod
          FROM crm.clientes c
         WHERE ' ' || crm._lead_norm(c.nome) || ' ' LIKE '% ' || l.nome_norm || ' %'
           AND l.cidade_norm IS NOT NULL AND crm._lead_norm(split_part(c.cidade_uf, '/', 1)) = l.cidade_norm
         ORDER BY c.ultima_compra DESC NULLS LAST
         LIMIT 1;
        IF FOUND THEN
            v_tipo := 'nome';
        ELSE
            SELECT count(*), min(c.codigo) INTO v_n, v_cod
              FROM crm.clientes c
             WHERE ' ' || crm._lead_norm(c.nome) || ' ' LIKE '% ' || l.nome_norm || ' %';
            IF v_n = 1 AND (SELECT cidade_uf IS NULL FROM crm.clientes WHERE codigo = v_cod) THEN
                v_tipo := 'nome';
            ELSE
                v_cod := NULL;
            END IF;
        END IF;
    END IF;
    UPDATE crm.leads SET cliente_codigo = CASE WHEN v_tipo IS NULL THEN NULL ELSE v_cod END,
                         correspondencia = v_tipo, cruzado_em = now()
     WHERE id = l.id;
END $$;

-- ------------------------------------------------------------- JSON do lead (situação calculada agora)
CREATE FUNCTION crm._lead_json(l crm.leads) RETURNS JSONB
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    c crm.clientes;
    v_dias INTEGER;
    v_ativo BOOLEAN;
    v_sit TEXT;
    v_rotulo TEXT;
    v_vend TEXT;
    v_cli JSONB;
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
    RETURN jsonb_build_object(
        'id', l.id, 'origem', l.origem, 'rodada', l.rodada, 'nome', l.nome, 'cnpj', l.cnpj,
        'telefones', to_jsonb(l.telefones), 'cidade', l.cidade, 'uf', l.uf, 'nota', l.nota,
        'oferta', l.oferta, 'observacao', l.observacao,
        'situacao', v_sit, 'rotulo', v_rotulo, 'correspondencia', l.correspondencia, 'cliente', v_cli,
        'contato_feito_por', l.contato_feito_por, 'vendedor_id', l.vendedor_id,
        'recebimentos', l.recebimentos, 'recebido_em', l.recebido_em, 'atualizado_em', l.atualizado_em);
END $$;

-- ------------------------------------------------------------- chave (sem sessão: a chave é a autenticação)
CREATE FUNCTION crm._integracao_chave(p_chave TEXT, p_escopo TEXT) RETURNS crm.integracao_chaves
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE k crm.integracao_chaves;
BEGIN
    SELECT * INTO k FROM crm.integracao_chaves
     WHERE chave_hash = ext.digest(coalesce(p_chave, ''), 'sha256') AND revogada_em IS NULL;
    IF NOT FOUND OR NOT p_escopo = ANY (k.escopos) THEN
        RAISE EXCEPTION USING ERRCODE = 'CRM02', MESSAGE = 'Chave de acesso inválida ou cancelada.';
    END IF;
    UPDATE crm.integracao_chaves SET ultimo_uso = now(), usos = usos + 1 WHERE id = k.id;
    RETURN k;
END $$;

-- Teste de conexão do outro sistema: a chave vale?
CREATE FUNCTION crm.integracao_conferir(p_chave TEXT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE k crm.integracao_chaves := crm._integracao_chave(p_chave, 'leads');
BEGIN
    RETURN jsonb_build_object('ok', TRUE, 'nome', k.nome, 'escopos', to_jsonb(k.escopos));
END $$;

-- p_dados: {rodada?, leads: [{nome, cnpj?, telefones?[], cidade?, uf?, nota?, oferta?, observacao?}]} (1 a 100)
-- Um lead com problema não derruba os outros: volta em "erros" com o índice (0 = primeiro).
CREATE FUNCTION crm.leads_receber(p_chave TEXT, p_dados JSONB) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    k crm.integracao_chaves := crm._integracao_chave(p_chave, 'leads');
    v_rodada TEXT := left(nullif(btrim(p_dados->>'rodada'), ''), 80);
    v_item JSONB;
    v_i BIGINT;
    v_nome TEXT;
    v_norm TEXT;
    v_cnpj TEXT;
    v_cidade TEXT;
    v_cid_norm TEXT;
    v_uf TEXT;
    v_nota INTEGER;
    v_fones TEXT[];
    v_avisos TEXT[];
    v_id BIGINT;
    v_acao TEXT;
    v_saida JSONB := '[]';
    v_erros JSONB := '[]';
    v_criados INTEGER := 0;
    v_atualizados INTEGER := 0;
BEGIN
    IF jsonb_typeof(p_dados->'leads') IS DISTINCT FROM 'array' OR jsonb_array_length(p_dados->'leads') = 0 THEN
        PERFORM crm._erro('Envie a lista "leads" com pelo menos um lead.');
    END IF;
    IF jsonb_array_length(p_dados->'leads') > 100 THEN
        PERFORM crm._erro('No máximo 100 leads por envio.');
    END IF;

    FOR v_item, v_i IN SELECT e, o - 1 FROM jsonb_array_elements(p_dados->'leads') WITH ORDINALITY AS t (e, o) LOOP
        v_avisos := '{}';
        IF jsonb_typeof(v_item) IS DISTINCT FROM 'object' THEN
            v_erros := v_erros || jsonb_build_object('indice', v_i, 'erro', 'O lead precisa ser um objeto.');
            CONTINUE;
        END IF;
        v_nome := btrim(regexp_replace(coalesce(v_item->>'nome', ''), '\s+', ' ', 'g'));
        v_norm := crm._lead_norm(v_nome);
        IF length(v_nome) NOT BETWEEN 2 AND 150 OR v_norm IS NULL THEN
            v_erros := v_erros || jsonb_build_object('indice', v_i, 'erro', 'Informe o nome da empresa (2 a 150 letras).');
            CONTINUE;
        END IF;
        v_cnpj := nullif(crm._digitos(v_item->>'cnpj'), '');
        IF v_cnpj IS NOT NULL AND NOT crm._cnpj_valido(v_cnpj) THEN
            v_avisos := v_avisos || format('CNPJ %s inválido: ignorado.', v_item->>'cnpj');
            v_cnpj := NULL;
        END IF;
        v_fones := ARRAY(SELECT DISTINCT crm._lead_fone(f)
                           FROM jsonb_array_elements_text(CASE WHEN jsonb_typeof(v_item->'telefones') = 'array'
                                                               THEN v_item->'telefones' ELSE '[]' END) AS f
                          WHERE crm._lead_fone(f) IS NOT NULL);
        IF jsonb_typeof(v_item->'telefones') = 'array'
           AND EXISTS (SELECT 1 FROM jsonb_array_elements_text(v_item->'telefones') AS f WHERE crm._lead_fone(f) IS NULL) THEN
            v_avisos := v_avisos || 'Telefone sem DDD ou inválido: ignorado.'::TEXT;
        END IF;
        v_fones := v_fones[1:5];
        v_cidade := left(nullif(btrim(v_item->>'cidade'), ''), 80);
        v_cid_norm := crm._lead_norm(v_cidade);
        v_uf := upper(nullif(btrim(v_item->>'uf'), ''));
        IF v_uf IS NOT NULL AND v_uf !~ '^[A-Z]{2}$' THEN
            v_avisos := v_avisos || 'UF inválida: ignorada.'::TEXT;
            v_uf := NULL;
        END IF;
        v_nota := CASE WHEN jsonb_typeof(v_item->'nota') = 'number' AND (v_item->>'nota')::NUMERIC BETWEEN 1 AND 5
                       THEN round((v_item->>'nota')::NUMERIC)::INTEGER END;

        -- mesmo lead já recebido: mesmo CNPJ; ou mesmo nome e cidade
        v_id := NULL;
        IF v_cnpj IS NOT NULL THEN
            SELECT id INTO v_id FROM crm.leads WHERE cnpj = v_cnpj;
        END IF;
        IF v_id IS NULL THEN
            SELECT id INTO v_id FROM crm.leads
             WHERE nome_norm = v_norm AND cidade_norm IS NOT DISTINCT FROM v_cid_norm
               AND (cnpj IS NULL OR v_cnpj IS NULL)
             ORDER BY id LIMIT 1;
        END IF;

        IF v_id IS NULL THEN
            INSERT INTO crm.leads (origem, chave_id, rodada, nome, nome_norm, cnpj, telefones, cidade, cidade_norm, uf,
                                   nota, oferta, observacao)
            VALUES (k.nome, k.id, v_rodada, v_nome, v_norm, v_cnpj, v_fones, v_cidade, v_cid_norm, v_uf, v_nota,
                    left(nullif(btrim(v_item->>'oferta'), ''), 500), left(nullif(btrim(v_item->>'observacao'), ''), 2000))
            RETURNING id INTO v_id;
            v_acao := 'criado';
            v_criados := v_criados + 1;
        ELSE
            UPDATE crm.leads SET
                   rodada = coalesce(v_rodada, rodada), nome = v_nome, nome_norm = v_norm,
                   cnpj = coalesce(v_cnpj, cnpj),
                   telefones = (ARRAY(SELECT DISTINCT x FROM unnest(telefones || v_fones) AS x))[1:5],
                   cidade = coalesce(v_cidade, cidade), cidade_norm = coalesce(v_cid_norm, cidade_norm),
                   uf = coalesce(v_uf, uf), nota = coalesce(v_nota, nota),
                   oferta = coalesce(left(nullif(btrim(v_item->>'oferta'), ''), 500), oferta),
                   observacao = coalesce(left(nullif(btrim(v_item->>'observacao'), ''), 2000), observacao),
                   recebimentos = recebimentos + 1, atualizado_em = now()
             WHERE id = v_id;
            v_acao := 'atualizado';
            v_atualizados := v_atualizados + 1;
        END IF;
        PERFORM crm._lead_cruzar(v_id);
        v_saida := v_saida || (crm._lead_json((SELECT l FROM crm.leads l WHERE l.id = v_id))
                               || jsonb_build_object('indice', v_i, 'acao', v_acao, 'avisos', to_jsonb(v_avisos)));
    END LOOP;

    PERFORM crm._auditar(k.criada_por, 'integracao:' || left(k.nome, 38), 'leads_recebidos',
                         jsonb_build_object('chave', k.id, 'criados', v_criados, 'atualizados', v_atualizados,
                                            'erros', jsonb_array_length(v_erros)));
    RETURN jsonb_build_object('recebidos', jsonb_array_length(p_dados->'leads'), 'criados', v_criados,
                              'atualizados', v_atualizados, 'erros', v_erros, 'leads', v_saida);
END $$;

-- ------------------------------------------------------------- leitura no CRM (tela Oportunidades)
-- Gestor vê todos. Vendedor vê os livres, os em que ele fez contato e os que já são da carteira dele.
CREATE FUNCTION crm.leads_listar(p_situacao TEXT, p_limite INTEGER DEFAULT 300) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_gestor BOOLEAN := v_u.perfil = 'gestor';
    v_itens JSONB;
BEGIN
    IF NOT 'oportunidades' = ANY (crm._telas(v_u)) THEN
        PERFORM crm._erro('Seu acesso não inclui esta tela. Fale com o administrador.');
    END IF;
    IF coalesce(p_situacao, 'todas') NOT IN ('todas', 'novo', 'cliente_ativo', 'cliente_inativo', 'provavel_cliente') THEN
        PERFORM crm._erro('Situação inválida.');
    END IF;
    SELECT coalesce(jsonb_agg(j ORDER BY (j->>'nota')::INTEGER DESC NULLS LAST, j->>'recebido_em' DESC), '[]')
      INTO v_itens
      FROM (SELECT j
              FROM (SELECT crm._lead_json(l) AS j, l.recebido_em
                      FROM crm.leads l
                      LEFT JOIN crm.clientes c ON c.codigo = l.cliente_codigo
                     WHERE l.descartado_em IS NULL
                       AND (v_gestor
                            OR l.contato_feito_por = v_u.id
                            OR (l.vendedor_id IS NOT NULL AND l.vendedor_id = v_u.vendedor_id)
                            OR (c.vendedor_id IS NOT NULL AND c.vendedor_id = v_u.vendedor_id)
                            OR (l.contato_feito_por IS NULL AND l.vendedor_id IS NULL AND c.vendedor_id IS NULL))) y
             WHERE coalesce(p_situacao, 'todas') = 'todas' OR j->>'situacao' = p_situacao
             ORDER BY recebido_em DESC
             LIMIT least(greatest(coalesce(p_limite, 300), 1), 1000)) x;
    RETURN jsonb_build_object('itens', v_itens, 'inativo_dias', crm._param('lead_inativo_dias'));
END $$;

-- ------------------------------------------------------------- chaves (só o admin, tela Usuários)
CREATE FUNCTION crm.integracao_chaves_listar() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    PERFORM crm._exigir_tela('usuarios');
    RETURN coalesce((SELECT jsonb_agg(jsonb_build_object(
                         'id', k.id, 'nome', k.nome, 'prefixo', k.prefixo, 'escopos', to_jsonb(k.escopos),
                         'criada_por', (SELECT nome FROM crm.usuarios WHERE id = k.criada_por),
                         'criada_em', k.criada_em, 'ultimo_uso', k.ultimo_uso, 'usos', k.usos,
                         'revogada_em', k.revogada_em) ORDER BY k.revogada_em IS NOT NULL, k.criada_em DESC)
                       FROM crm.integracao_chaves k), '[]');
END $$;

-- Devolve a chave completa UMA vez (aqui só fica o hash).
CREATE FUNCTION crm.integracao_chave_criar(p_nome TEXT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_g crm.usuarios := crm._exigir_tela('usuarios');
    v_chave TEXT := 'kai_' || encode(ext.gen_random_bytes(24), 'hex');
    v_nome TEXT := btrim(coalesce(p_nome, ''));
    v_id BIGINT;
BEGIN
    IF length(v_nome) NOT BETWEEN 2 AND 60 THEN
        PERFORM crm._erro('Dê um nome para a chave (ex.: OpenBot).');
    END IF;
    IF (SELECT count(*) FROM crm.integracao_chaves WHERE revogada_em IS NULL) >= 10 THEN
        PERFORM crm._erro('Já existem 10 chaves ativas. Cancele alguma antes de criar outra.');
    END IF;
    INSERT INTO crm.integracao_chaves (nome, prefixo, chave_hash, criada_por)
    VALUES (v_nome, left(v_chave, 12), ext.digest(v_chave, 'sha256'), v_g.id)
    RETURNING id INTO v_id;
    PERFORM crm._auditar(v_g.id, v_g.login, 'integracao_chave_criada', jsonb_build_object('id', v_id, 'nome', v_nome));
    RETURN jsonb_build_object('id', v_id, 'nome', v_nome, 'prefixo', left(v_chave, 12), 'chave', v_chave);
END $$;

CREATE FUNCTION crm.integracao_chave_revogar(p_id BIGINT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_g crm.usuarios := crm._exigir_tela('usuarios');
BEGIN
    UPDATE crm.integracao_chaves SET revogada_em = now() WHERE id = p_id AND revogada_em IS NULL;
    IF NOT FOUND THEN PERFORM crm._erro('Chave não encontrada ou já cancelada.'); END IF;
    PERFORM crm._auditar(v_g.id, v_g.login, 'integracao_chave_revogada', jsonb_build_object('id', p_id));
END $$;

-- ------------------------------------------------------------- permissões
REVOKE ALL ON TABLE crm.integracao_chaves, crm.leads FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm._lead_norm(TEXT), crm._lead_fone(TEXT), crm._cnpj_valido(TEXT),
    crm._lead_fone_casa(TEXT, TEXT, BOOLEAN), crm._lead_cruzar(BIGINT), crm._lead_json(crm.leads),
    crm._integracao_chave(TEXT, TEXT)
FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm.integracao_conferir(TEXT), crm.leads_receber(TEXT, JSONB), crm.leads_listar(TEXT, INTEGER),
    crm.integracao_chaves_listar(), crm.integracao_chave_criar(TEXT), crm.integracao_chave_revogar(BIGINT)
FROM PUBLIC;
GRANT EXECUTE ON FUNCTION crm.integracao_conferir(TEXT), crm.leads_receber(TEXT, JSONB) TO crm_web;
GRANT EXECUTE ON FUNCTION crm.leads_listar(TEXT, INTEGER), crm.integracao_chaves_listar(),
    crm.integracao_chave_criar(TEXT), crm.integracao_chave_revogar(BIGINT)
TO crm_app;
