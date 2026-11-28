-- =====================================================================
-- 022 - Leads na tela Oportunidades
--
--   Mesma regra das Oportunidades:
--     * lead LIVRE: o primeiro vendedor que registra contato fica com ele;
--     * lead que já é cliente da carteira de alguém: só esse vendedor;
--     * o gestor registra contato sem marcar, libera a marcação, passa o lead
--       para um vendedor (ou devolve) e descarta (com motivo; dá para voltar).
--   Cada contato fica no histórico do lead (crm.lead_contatos).
--
--   Importação manual (gestor): a mesma entrada da integração, para colar o
--   resultado do Qualificador enquanto o OpenBot não chama a API.
-- =====================================================================

ALTER TABLE crm.leads
    ADD COLUMN status          TEXT NOT NULL DEFAULT 'Novo'
               CHECK (status IN ('Novo', 'Em contato', 'Em negociação', 'Sem interesse', 'Contato a revisar', 'Convertido')),
    ADD COLUMN proximo_contato DATE,
    ADD COLUMN criado_por      BIGINT REFERENCES crm.usuarios (id) ON DELETE SET NULL,
    ADD COLUMN descarte_motivo TEXT;

CREATE TABLE crm.lead_contatos (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    lead_id     BIGINT      NOT NULL REFERENCES crm.leads (id) ON DELETE CASCADE,
    usuario_id  BIGINT      REFERENCES crm.usuarios (id) ON DELETE SET NULL,
    autor       TEXT        NOT NULL,
    canal       TEXT        NOT NULL,
    resultado   TEXT        NOT NULL,
    obs         TEXT,
    em          TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX lead_contatos_lead ON crm.lead_contatos (lead_id, em DESC);

-- ------------------------------------------------------------- com quem está o lead
-- {pode, marca, motivo, dono}: dono = vendedor do lead (passado pelo gestor), senão o da carteira do
-- cliente achado no ERP, senão quem fez o primeiro contato; nenhum = livre.
CREATE FUNCTION crm._lead_acesso(v_u crm.usuarios, l crm.leads) RETURNS JSONB
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_cart BIGINT := (SELECT c.vendedor_id FROM crm.clientes c JOIN crm.vendedores v ON v.id = c.vendedor_id AND v.ativo
                       WHERE c.codigo = l.cliente_codigo);
    v_dono TEXT;
BEGIN
    IF l.descartado_em IS NOT NULL THEN
        RETURN jsonb_build_object('pode', FALSE, 'marca', FALSE, 'motivo', 'Lead descartado.', 'dono', NULL);
    END IF;
    IF v_u.perfil = 'gestor' THEN
        RETURN jsonb_build_object('pode', TRUE, 'marca', FALSE, 'motivo', NULL, 'dono', NULL);
    END IF;
    IF l.vendedor_id IS NOT NULL THEN
        v_dono := (SELECT nome FROM crm.vendedores WHERE id = l.vendedor_id);
        RETURN jsonb_build_object('pode', l.vendedor_id = v_u.vendedor_id, 'marca', FALSE, 'dono', v_dono,
                                  'motivo', format('Este lead foi passado para %s.', v_dono));
    END IF;
    IF v_cart IS NOT NULL THEN
        v_dono := (SELECT nome FROM crm.vendedores WHERE id = v_cart);
        RETURN jsonb_build_object('pode', v_cart = v_u.vendedor_id, 'marca', FALSE, 'dono', v_dono,
                                  'motivo', format('Esta empresa já é cliente da carteira de %s.', v_dono));
    END IF;
    IF l.contato_feito_por IS NOT NULL THEN
        v_dono := (SELECT nome FROM crm.usuarios WHERE id = l.contato_feito_por);
        RETURN jsonb_build_object('pode', l.contato_feito_por = v_u.id, 'marca', FALSE, 'dono', v_dono,
                                  'motivo', format('%s já fez contato com este lead.', v_dono));
    END IF;
    RETURN jsonb_build_object('pode', TRUE, 'marca', TRUE, 'motivo', NULL, 'dono', NULL);
END $$;

-- Lead que a pessoa pode ver (gestor: todos; vendedor: livres e os dele). Senão, "não encontrado".
CREATE FUNCTION crm._lead(v_u crm.usuarios, p_id BIGINT, p_trancar BOOLEAN) RETURNS crm.leads
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    l crm.leads;
    a JSONB;
BEGIN
    IF NOT 'oportunidades' = ANY (crm._telas(v_u)) THEN
        PERFORM crm._erro('Seu acesso não inclui esta tela. Fale com o administrador.');
    END IF;
    IF p_trancar THEN
        SELECT * INTO l FROM crm.leads WHERE id = p_id FOR UPDATE;
    ELSE
        SELECT * INTO l FROM crm.leads WHERE id = p_id;
    END IF;
    IF NOT FOUND THEN PERFORM crm._erro('Lead não encontrado.'); END IF;
    IF v_u.perfil <> 'gestor' THEN
        a := crm._lead_acesso(v_u, l);
        IF l.descartado_em IS NOT NULL OR NOT ((a->>'pode')::BOOLEAN) THEN
            PERFORM crm._erro('Lead não encontrado.');
        END IF;
    END IF;
    RETURN l;
END $$;

-- ------------------------------------------------------------- JSON do lead (021 + andamento)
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
        'recebimentos', l.recebimentos, 'recebido_em', l.recebido_em, 'atualizado_em', l.atualizado_em);
END $$;

-- ------------------------------------------------------------- gravar leads (integração e importação)
-- Igual ao corpo da leads_receber da 021, agora compartilhado.
CREATE FUNCTION crm._leads_gravar(p_origem TEXT, p_chave_id BIGINT, p_criado_por BIGINT, p_dados JSONB) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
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
            INSERT INTO crm.leads (origem, chave_id, criado_por, rodada, nome, nome_norm, cnpj, telefones, cidade,
                                   cidade_norm, uf, nota, oferta, observacao)
            VALUES (p_origem, p_chave_id, p_criado_por, v_rodada, v_nome, v_norm, v_cnpj, v_fones, v_cidade, v_cid_norm,
                    v_uf, v_nota, left(nullif(btrim(v_item->>'oferta'), ''), 500),
                    left(nullif(btrim(v_item->>'observacao'), ''), 2000))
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

    RETURN jsonb_build_object('recebidos', jsonb_array_length(p_dados->'leads'), 'criados', v_criados,
                              'atualizados', v_atualizados, 'erros', v_erros, 'leads', v_saida);
END $$;

CREATE OR REPLACE FUNCTION crm.leads_receber(p_chave TEXT, p_dados JSONB) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    k crm.integracao_chaves := crm._integracao_chave(p_chave, 'leads');
    r JSONB := crm._leads_gravar(k.nome, k.id, NULL, p_dados);
BEGIN
    PERFORM crm._auditar(k.criada_por, 'integracao:' || left(k.nome, 38), 'leads_recebidos',
                         jsonb_build_object('chave', k.id, 'criados', r->'criados', 'atualizados', r->'atualizados',
                                            'erros', jsonb_array_length(r->'erros')));
    RETURN r;
END $$;

-- Gestor cola o resultado do Qualificador (mesmo formato da integração).
CREATE FUNCTION crm.leads_importar(p_dados JSONB) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_g crm.usuarios := crm._exigir_tela('oportunidades');
    r JSONB := crm._leads_gravar('Importação', NULL, v_g.id, p_dados);
BEGIN
    PERFORM crm._auditar(v_g.id, v_g.login, 'leads_importados',
                         jsonb_build_object('criados', r->'criados', 'atualizados', r->'atualizados',
                                            'erros', jsonb_array_length(r->'erros')));
    RETURN r;
END $$;

-- ------------------------------------------------------------- leitura
DROP FUNCTION crm.leads_listar(TEXT, INTEGER);

-- p_situacao: todas | novo | cliente_ativo | cliente_inativo | provavel_cliente | descartados (só gestor)
CREATE FUNCTION crm.leads_listar(p_situacao TEXT, p_busca TEXT, p_limite INTEGER DEFAULT 300) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_gestor BOOLEAN := v_u.perfil = 'gestor';
    v_sit TEXT := coalesce(p_situacao, 'todas');
    v_busca TEXT := nullif(crm._lead_norm(p_busca), '');
    v_fone TEXT := CASE WHEN length(crm._digitos(p_busca)) >= 4 THEN crm._digitos(p_busca) END;
    v_todos JSONB;
BEGIN
    IF NOT 'oportunidades' = ANY (crm._telas(v_u)) THEN
        PERFORM crm._erro('Seu acesso não inclui esta tela. Fale com o administrador.');
    END IF;
    IF v_sit NOT IN ('todas', 'novo', 'cliente_ativo', 'cliente_inativo', 'provavel_cliente', 'descartados')
       OR (v_sit = 'descartados' AND NOT v_gestor) THEN
        PERFORM crm._erro('Situação inválida.');
    END IF;
    -- visíveis para a pessoa (com a busca), já com a situação calculada
    SELECT coalesce(jsonb_agg(crm._lead_json(l) || jsonb_build_object('acesso', crm._lead_acesso(v_u, l))), '[]')
      INTO v_todos
      FROM crm.leads l
     WHERE (l.descartado_em IS NULL) = (v_sit <> 'descartados')
       AND (v_gestor OR (crm._lead_acesso(v_u, l)->>'pode')::BOOLEAN)
       AND (v_busca IS NULL OR ' ' || l.nome_norm || ' ' || coalesce(l.cidade_norm, '') || ' ' LIKE '%' || v_busca || '%'
            OR (v_fone IS NOT NULL AND (coalesce(l.cnpj, '') LIKE '%' || v_fone || '%'
                                        OR array_to_string(l.telefones, ' ') LIKE '%' || v_fone || '%')));
    RETURN jsonb_build_object(
        'inativo_dias', crm._param('lead_inativo_dias'),
        'contagem', (SELECT jsonb_build_object(
                         'todas', count(*),
                         'novo', count(*) FILTER (WHERE j->>'situacao' = 'novo'),
                         'cliente_ativo', count(*) FILTER (WHERE j->>'situacao' = 'cliente_ativo'),
                         'cliente_inativo', count(*) FILTER (WHERE j->>'situacao' = 'cliente_inativo'),
                         'provavel_cliente', count(*) FILTER (WHERE j->>'situacao' = 'provavel_cliente'))
                       FROM jsonb_array_elements(v_todos) AS j),
        'itens', coalesce((SELECT jsonb_agg(j ORDER BY (j->>'nota')::INTEGER DESC NULLS LAST, j->>'recebido_em' DESC,
                                                (j->>'id')::BIGINT DESC)
                             FROM (SELECT j FROM jsonb_array_elements(v_todos) AS j
                                    WHERE v_sit IN ('todas', 'descartados') OR j->>'situacao' = v_sit
                                    ORDER BY (j->>'nota')::INTEGER DESC NULLS LAST, j->>'recebido_em' DESC
                                    LIMIT least(greatest(coalesce(p_limite, 300), 1), 1000)) x), '[]'));
END $$;

CREATE FUNCTION crm.lead_abrir(p_id BIGINT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    l crm.leads := crm._lead(v_u, p_id, FALSE);
BEGIN
    RETURN crm._lead_json(l) || jsonb_build_object(
        'acesso', crm._lead_acesso(v_u, l),
        'contatos', coalesce((SELECT jsonb_agg(jsonb_build_object('id', id, 'em', em, 'autor', autor, 'canal', canal,
                                                                  'resultado', resultado, 'obs', obs)
                                               ORDER BY em DESC, id DESC)
                                FROM crm.lead_contatos WHERE lead_id = l.id), '[]'));
END $$;

-- ------------------------------------------------------------- ações
CREATE FUNCTION crm.lead_registrar_contato(p_id BIGINT, p_canal TEXT, p_resultado TEXT, p_obs TEXT, p_proximo DATE)
RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    l crm.leads := crm._lead(v_u, p_id, TRUE);
    a JSONB := crm._lead_acesso(v_u, l);
    v_marca BOOLEAN := (a->>'marca')::BOOLEAN;
BEGIN
    IF NOT (a->>'pode')::BOOLEAN THEN PERFORM crm._erro(a->>'motivo'); END IF;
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
    INSERT INTO crm.lead_contatos (lead_id, usuario_id, autor, canal, resultado, obs)
    VALUES (l.id, v_u.id, crm._autor(v_u), p_canal, p_resultado, nullif(btrim(coalesce(p_obs, '')), ''));
    UPDATE crm.leads SET
        status = CASE p_resultado WHEN 'Pedido fechado' THEN 'Convertido' WHEN 'Interessado' THEN 'Em negociação'
                                  WHEN 'Contato errado' THEN 'Contato a revisar' WHEN 'Sem interesse agora' THEN 'Sem interesse'
                                  ELSE 'Em contato' END,
        proximo_contato = p_proximo,
        contato_feito_por = CASE WHEN v_marca THEN v_u.id ELSE contato_feito_por END,
        contato_feito_em = CASE WHEN v_marca THEN now() ELSE contato_feito_em END,
        atualizado_em = now()
     WHERE id = l.id;
    IF v_marca THEN
        PERFORM crm._auditar(v_u.id, v_u.login, 'lead_marcado', jsonb_build_object('lead', l.id));
    END IF;
    RETURN jsonb_build_object('marcou', v_marca);
END $$;

-- Gestor: tira a marcação (o lead volta a ficar livre).
CREATE FUNCTION crm.lead_liberar(p_id BIGINT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_g crm.usuarios := crm._exigir_tela('oportunidades');
    l crm.leads := crm._lead(v_g, p_id, TRUE);
    v_quem TEXT := (SELECT nome FROM crm.usuarios WHERE id = l.contato_feito_por);
BEGIN
    IF l.contato_feito_por IS NULL THEN RETURN; END IF;
    UPDATE crm.leads SET contato_feito_por = NULL, contato_feito_em = NULL, atualizado_em = now() WHERE id = l.id;
    INSERT INTO crm.lead_contatos (lead_id, usuario_id, autor, canal, resultado, obs)
    VALUES (l.id, v_g.id, 'Gestor', 'CRM', 'Lead liberado', format('Marcação de contato de %s removida pelo gestor.', v_quem));
    PERFORM crm._auditar(v_g.id, v_g.login, 'lead_liberado', jsonb_build_object('lead', l.id, 'de', v_quem));
END $$;

-- Gestor: passa o lead para um vendedor (NULL = devolve: fica livre de novo).
CREATE FUNCTION crm.lead_passar(p_id BIGINT, p_vendedor_id BIGINT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_g crm.usuarios := crm._exigir_tela('oportunidades');
    l crm.leads := crm._lead(v_g, p_id, TRUE);
    v_para TEXT;
BEGIN
    IF l.descartado_em IS NOT NULL THEN PERFORM crm._erro('Lead descartado: restaure antes.'); END IF;
    IF p_vendedor_id IS NOT NULL THEN
        SELECT nome INTO v_para FROM crm.vendedores WHERE id = p_vendedor_id AND ativo;
        IF v_para IS NULL THEN PERFORM crm._erro('Escolha um vendedor ativo.'); END IF;
    END IF;
    UPDATE crm.leads SET vendedor_id = p_vendedor_id, contato_feito_por = NULL, contato_feito_em = NULL,
                         atualizado_em = now()
     WHERE id = l.id;
    INSERT INTO crm.lead_contatos (lead_id, usuario_id, autor, canal, resultado, obs)
    VALUES (l.id, v_g.id, 'Gestor', 'CRM', CASE WHEN v_para IS NULL THEN 'Lead devolvido' ELSE 'Lead passado' END,
            CASE WHEN v_para IS NULL THEN 'Voltou a ficar livre para todos.' ELSE format('Passado para %s.', v_para) END);
    PERFORM crm._auditar(v_g.id, v_g.login, 'lead_passado',
                         jsonb_build_object('lead', l.id, 'para', coalesce(v_para, 'livre')));
END $$;

CREATE FUNCTION crm.lead_descartar(p_id BIGINT, p_motivo TEXT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_g crm.usuarios := crm._exigir_tela('oportunidades');
    l crm.leads := crm._lead(v_g, p_id, TRUE);
    v_motivo TEXT := nullif(btrim(coalesce(p_motivo, '')), '');
BEGIN
    IF l.descartado_em IS NOT NULL THEN PERFORM crm._erro('Este lead já foi descartado.'); END IF;
    IF v_motivo IS NULL OR length(v_motivo) > 300 THEN PERFORM crm._erro('Diga o motivo do descarte (até 300 letras).'); END IF;
    UPDATE crm.leads SET descartado_em = now(), descarte_motivo = v_motivo, atualizado_em = now() WHERE id = l.id;
    INSERT INTO crm.lead_contatos (lead_id, usuario_id, autor, canal, resultado, obs)
    VALUES (l.id, v_g.id, 'Gestor', 'CRM', 'Lead descartado', v_motivo);
    PERFORM crm._auditar(v_g.id, v_g.login, 'lead_descartado', jsonb_build_object('lead', l.id));
END $$;

CREATE FUNCTION crm.lead_restaurar(p_id BIGINT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_g crm.usuarios := crm._exigir_tela('oportunidades');
    l crm.leads := crm._lead(v_g, p_id, TRUE);
BEGIN
    IF l.descartado_em IS NULL THEN RETURN; END IF;
    UPDATE crm.leads SET descartado_em = NULL, descarte_motivo = NULL, atualizado_em = now() WHERE id = l.id;
    INSERT INTO crm.lead_contatos (lead_id, usuario_id, autor, canal, resultado, obs)
    VALUES (l.id, v_g.id, 'Gestor', 'CRM', 'Lead restaurado', NULL);
    PERFORM crm._auditar(v_g.id, v_g.login, 'lead_restaurado', jsonb_build_object('lead', l.id));
END $$;

-- ------------------------------------------------------------- permissões
REVOKE ALL ON TABLE crm.lead_contatos FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm._lead_acesso(crm.usuarios, crm.leads), crm._lead(crm.usuarios, BIGINT, BOOLEAN),
    crm._leads_gravar(TEXT, BIGINT, BIGINT, JSONB)
FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm.leads_listar(TEXT, TEXT, INTEGER), crm.lead_abrir(BIGINT), crm.leads_importar(JSONB),
    crm.lead_registrar_contato(BIGINT, TEXT, TEXT, TEXT, DATE), crm.lead_liberar(BIGINT), crm.lead_passar(BIGINT, BIGINT),
    crm.lead_descartar(BIGINT, TEXT), crm.lead_restaurar(BIGINT)
FROM PUBLIC;
GRANT EXECUTE ON FUNCTION crm.leads_listar(TEXT, TEXT, INTEGER), crm.lead_abrir(BIGINT), crm.leads_importar(JSONB),
    crm.lead_registrar_contato(BIGINT, TEXT, TEXT, TEXT, DATE), crm.lead_liberar(BIGINT), crm.lead_passar(BIGINT, BIGINT),
    crm.lead_descartar(BIGINT, TEXT), crm.lead_restaurar(BIGINT)
TO crm_app;
