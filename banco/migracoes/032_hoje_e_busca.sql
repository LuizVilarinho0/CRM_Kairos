-- =====================================================================
-- 032 - "Minhas tarefas" na Home e busca global (só na web; só acrescenta funções)
--
--   crm.minhas_tarefas(p_dias): o que a pessoa tem para fazer
--     * tarefas da linha do tempo em que ela é a responsável, abertas
--       ('A fazer' / 'Em andamento'), atrasadas, de hoje e dos próximos
--       p_dias (e as sem prazo, no fim);
--     * retornos agendados POR ELA: clientes e leads com "próximo contato"
--       cujo último contato registrado foi dela.
--     Só entra o que ela pode abrir (mesma regra da ficha e da ficha do lead).
--
--   crm.busca_global(p_texto, p_limite): clientes e leads pelo nome, código,
--     CPF/CNPJ, telefone, e-mail, cidade ou responsável. Mesma regra de
--     visibilidade das telas: o vendedor só acha o que pode abrir.
-- =====================================================================

CREATE FUNCTION crm.minhas_tarefas(p_dias INTEGER DEFAULT 7) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_telas TEXT[] := crm._telas(v_u);
    v_hoje DATE := crm._hoje();
    v_ate DATE := crm._hoje() + greatest(0, least(coalesce(p_dias, 7), 60));
    v_clientes BOOLEAN;
    v_leads BOOLEAN;
    v_tarefas JSONB := '[]';
    v_retornos JSONB := '[]';
BEGIN
    v_clientes := v_telas && ARRAY['carteira', 'oportunidades', 'contatos', 'campanhas', 'ultimas', 'dashboard'];
    v_leads := 'oportunidades' = ANY (v_telas);
    IF NOT v_clientes THEN
        RETURN jsonb_build_object('disponivel', FALSE, 'hoje', v_hoje, 'tarefas', '[]'::JSONB, 'retornos', '[]'::JSONB);
    END IF;

    SELECT coalesce(jsonb_agg(jsonb_build_object(
               'id', a.id, 'titulo', a.titulo, 'prazo', a.prazo, 'prioridade', a.prioridade, 'situacao', a.situacao,
               'cliente_codigo', c.codigo, 'cliente_nome', c.nome,
               'atrasada', a.prazo < v_hoje, 'hoje', a.prazo = v_hoje)
             ORDER BY a.prazo NULLS LAST, CASE a.prioridade WHEN 'Alta' THEN 0 WHEN 'Média' THEN 1 ELSE 2 END, a.id), '[]')
      INTO v_tarefas
      FROM (SELECT * FROM crm.atividades
             WHERE tipo = 'tarefa' AND responsavel_id = v_u.id AND situacao IN ('A fazer', 'Em andamento')
               AND (prazo IS NULL OR prazo <= v_ate)
             ORDER BY prazo NULLS LAST LIMIT 100) a
      JOIN crm.clientes c ON c.codigo = a.alvo_id
     WHERE crm._pode_ver(v_u, c);

    SELECT coalesce(jsonb_agg(r ORDER BY (r->>'proximo'), r->>'nome'), '[]')
      INTO v_retornos
      FROM (
        SELECT jsonb_build_object('tipo', 'cliente', 'id', c.codigo, 'nome', c.nome, 'proximo', c.proximo_contato,
                                  'atrasado', c.proximo_contato < v_hoje, 'hoje', c.proximo_contato = v_hoje,
                                  'ultimo_resultado', i.resultado, 'ultimo_canal', i.canal) AS r
          FROM crm.clientes c
          CROSS JOIN LATERAL (SELECT usuario_id, resultado, canal FROM crm.interacoes
                               WHERE cliente_codigo = c.codigo ORDER BY em DESC, id DESC LIMIT 1) i
         WHERE c.proximo_contato IS NOT NULL AND c.proximo_contato <= v_ate
           AND i.usuario_id = v_u.id AND crm._pode_ver(v_u, c)
        UNION ALL
        SELECT jsonb_build_object('tipo', 'lead', 'id', l.id, 'nome', l.nome, 'proximo', l.proximo_contato,
                                  'atrasado', l.proximo_contato < v_hoje, 'hoje', l.proximo_contato = v_hoje,
                                  'ultimo_resultado', k.resultado, 'ultimo_canal', k.canal)
          FROM crm.leads l
          CROSS JOIN LATERAL (SELECT usuario_id, resultado, canal FROM crm.lead_contatos
                               WHERE lead_id = l.id ORDER BY em DESC, id DESC LIMIT 1) k
         WHERE v_leads AND l.descartado_em IS NULL AND l.proximo_contato IS NOT NULL AND l.proximo_contato <= v_ate
           AND k.usuario_id = v_u.id
           AND (v_u.perfil = 'gestor' OR (crm._lead_acesso(v_u, l)->>'pode')::BOOLEAN)
        LIMIT 100) x (r);

    RETURN jsonb_build_object(
        'disponivel', TRUE, 'hoje', v_hoje, 'ate', v_ate, 'tarefas', v_tarefas, 'retornos', v_retornos,
        'atrasados', (SELECT count(*) FROM jsonb_array_elements(v_tarefas) t WHERE (t->>'atrasada')::BOOLEAN)
                   + (SELECT count(*) FROM jsonb_array_elements(v_retornos) t WHERE (t->>'atrasado')::BOOLEAN),
        'de_hoje', (SELECT count(*) FROM jsonb_array_elements(v_tarefas) t WHERE (t->>'hoje')::BOOLEAN)
                 + (SELECT count(*) FROM jsonb_array_elements(v_retornos) t WHERE (t->>'hoje')::BOOLEAN));
END $$;

CREATE FUNCTION crm.busca_global(p_texto TEXT, p_limite INTEGER DEFAULT 8) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_telas TEXT[] := crm._telas(v_u);
    v_txt TEXT := left(btrim(coalesce(p_texto, '')), 100);
    v_q TEXT := crm._norm(left(btrim(coalesce(p_texto, '')), 100));
    v_dig TEXT := crm._digitos(p_texto);
    v_lim INTEGER := greatest(1, least(coalesce(p_limite, 8), 20));
    v_clientes JSONB := '[]';
    v_leads JSONB := '[]';
BEGIN
    IF length(v_q) < 2 AND length(v_dig) < 2 THEN
        RETURN jsonb_build_object('clientes', v_clientes, 'leads', v_leads);
    END IF;

    IF v_telas && ARRAY['carteira', 'oportunidades', 'contatos', 'campanhas', 'ultimas', 'dashboard'] THEN
        SELECT coalesce(jsonb_agg(jsonb_build_object(
                   'codigo', c.codigo, 'nome', c.nome, 'documento', c.documento, 'tipo_doc', c.tipo_doc,
                   'cidade_uf', c.cidade_uf, 'status', c.status, 'telefone', c.telefone,
                   'vendedor', (SELECT nome FROM crm.vendedores WHERE id = c.vendedor_id))
                 ORDER BY x.ordem, c.nome), '[]')
          INTO v_clientes
          FROM (SELECT c.codigo,
                       -- código exato, depois nome começando pelo texto, depois o resto
                       CASE WHEN c.codigo::TEXT = v_txt THEN 0
                            WHEN crm._norm(c.nome) LIKE v_q || '%' THEN 1 ELSE 2 END AS ordem
                  FROM crm.clientes c
                 WHERE crm._busca_casa(c, v_txt) AND crm._pode_ver(v_u, c)
                 ORDER BY 2, c.nome
                 LIMIT v_lim) x
          JOIN crm.clientes c ON c.codigo = x.codigo;
    END IF;

    IF 'oportunidades' = ANY (v_telas) THEN
        SELECT coalesce(jsonb_agg(jsonb_build_object(
                   'id', l.id, 'nome', l.nome, 'cnpj', l.cnpj, 'cidade', l.cidade, 'uf', l.uf, 'status', l.status,
                   'origem', l.origem) ORDER BY y.ordem, l.nome), '[]')
          INTO v_leads
          FROM (SELECT l.id, CASE WHEN crm._norm(l.nome) LIKE v_q || '%' THEN 1 ELSE 2 END AS ordem
                  FROM crm.leads l
                 WHERE l.descartado_em IS NULL
                   AND (crm._norm(concat_ws(' ', l.nome, l.cnpj, l.cidade, l.uf)) LIKE '%' || v_q || '%'
                        OR (length(v_dig) >= 3
                            AND (coalesce(l.cnpj, '') || ' ' || array_to_string(l.telefones, ' ')) LIKE '%' || v_dig || '%'))
                   AND (v_u.perfil = 'gestor' OR (crm._lead_acesso(v_u, l)->>'pode')::BOOLEAN)
                 ORDER BY 2, l.nome
                 LIMIT v_lim) y
          JOIN crm.leads l ON l.id = y.id;
    END IF;

    RETURN jsonb_build_object('clientes', v_clientes, 'leads', v_leads);
END $$;

REVOKE ALL ON FUNCTION crm.minhas_tarefas(INTEGER), crm.busca_global(TEXT, INTEGER) FROM PUBLIC, crm_servico;
GRANT EXECUTE ON FUNCTION crm.minhas_tarefas(INTEGER), crm.busca_global(TEXT, INTEGER) TO crm_app;
