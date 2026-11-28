-- =====================================================================
-- 010 - Contatos do vendedor + venda do ERP leva o cliente para a carteira
--
--   Fluxo:
--   1. Em Oportunidades o vendedor registra o contato: o cliente fica
--      marcado no nome dele (regra antiga; se a 009 chegou a ser aplicada,
--      esta migração volta a regra).
--   2. O cliente marcado aparece na tela "Contatos" do vendedor até ser
--      resolvido.
--   3. Quando chega do ERP um PEDIDO ou NOTA desse cliente, no nome do
--      vendedor que marcou, emitido depois do contato, o cliente vai
--      sozinho para a carteira dele (gatilho em crm.documentos).
--      Só vale para documentos reais (origem 'erp'): as vendas de
--      exemplo do modo simulado não mexem em carteira.
--
--   Também desfaz a primeira versão desta migração (comprovantes enviados
--   pelo vendedor e aprovados pelo gestor), caso ela tenha sido aplicada.
-- =====================================================================

-- ------------------------------------------------------------- remove os comprovantes (versão anterior)
DROP TRIGGER IF EXISTS clientes_comprovantes ON crm.clientes;
DROP FUNCTION IF EXISTS crm._comprovantes_cancelar();
DROP FUNCTION IF EXISTS crm.comprovante_enviar(BIGINT, JSONB);
DROP FUNCTION IF EXISTS crm.comprovantes_listar(TEXT, INTEGER);
DROP FUNCTION IF EXISTS crm.comprovantes_pendentes();
DROP FUNCTION IF EXISTS crm.comprovante_arquivo(BIGINT);
DROP FUNCTION IF EXISTS crm.comprovante_decidir(BIGINT, BOOLEAN, TEXT);
DROP FUNCTION IF EXISTS crm.contatos_listar();
DO $$ BEGIN
    IF to_regclass('crm.comprovantes') IS NOT NULL THEN
        DROP FUNCTION IF EXISTS crm._comprovante_json(crm.comprovantes);
        DROP TABLE crm.comprovantes;
        -- perfil criado só para aprovar comprovantes e que ninguém usa
        DELETE FROM crm.perfis p
         WHERE p.sistema IS NULL AND lower(btrim(p.nome)) = 'financeiro' AND p.telas = ARRAY['comprovantes']
           AND NOT EXISTS (SELECT 1 FROM crm.usuarios u WHERE u.perfil_id = p.id);
    END IF;
END $$;
UPDATE crm.perfis SET telas = array_remove(telas, 'comprovantes') WHERE 'comprovantes' = ANY (telas);

-- ------------------------------------------------------------- regra antiga de volta: contato só marca
CREATE OR REPLACE FUNCTION crm.cliente_registrar_contato(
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

-- ------------------------------------------------------------- tela nova: Contatos (só vendedor)
CREATE OR REPLACE FUNCTION crm._telas_do_perfil(p_perfil TEXT) RETURNS TEXT[]
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE WHEN p_perfil = 'gestor'
        THEN ARRAY['dashboard', 'relatorio', 'ultimas', 'carteira', 'oportunidades', 'campanhas', 'metas', 'spc']
        ELSE ARRAY['dashboard', 'relatorio', 'ultimas', 'carteira', 'oportunidades', 'contatos', 'campanhas'] END
$$;

CREATE OR REPLACE FUNCTION crm._telas(v_u crm.usuarios) RETURNS TEXT[]
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT CASE
        WHEN v_u.login = 'admin'
            THEN ARRAY['dashboard', 'relatorio', 'ultimas', 'carteira', 'oportunidades', 'campanhas',
                       'metas', 'usuarios', 'spc']
        ELSE coalesce((
            SELECT ARRAY(SELECT t.tela
                           FROM unnest(crm._telas_do_perfil(v_u.perfil)) WITH ORDINALITY AS t (tela, ordem)
                          WHERE t.tela = ANY (p.telas)
                          ORDER BY t.ordem)
              FROM crm.perfis p WHERE p.id = v_u.perfil_id), crm._telas_do_perfil(v_u.perfil))
    END
$$;

UPDATE crm.perfis SET telas = array_append(telas, 'contatos')
 WHERE sistema = 'vendedor' AND NOT 'contatos' = ANY (telas);
-- vendedores entram de novo para o menu mostrar a tela nova
UPDATE crm.sessoes s SET encerrada_em = now()
  FROM crm.usuarios u
 WHERE s.usuario_id = u.id AND s.encerrada_em IS NULL AND u.perfil = 'vendedor';

-- Tela Contatos: clientes marcados pelo vendedor e ainda sem carteira, com o último contato e o
-- orçamento em aberto mais recente desde a marcação (se o ERP já tiver mandado).
CREATE FUNCTION crm.contatos_listar() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_u crm.usuarios := crm._usuario_atual();
BEGIN
    RETURN coalesce((
        SELECT jsonb_agg(crm._cliente_json(c) - 'socios' || jsonb_build_object(
                   'ultimo_contato', (SELECT jsonb_build_object('em', i.em, 'canal', i.canal,
                                                                'resultado', i.resultado, 'obs', i.obs)
                                        FROM crm.interacoes i WHERE i.cliente_codigo = c.codigo
                                       ORDER BY i.em DESC, i.id DESC LIMIT 1),
                   'orcamento', (SELECT jsonb_build_object('numero', d.numero, 'emitido_em', d.emitido_em,
                                                           'valor_total', d.valor_total)
                                   FROM crm.documentos d
                                  WHERE d.cliente_codigo = c.codigo AND d.tipo = 'orcamento' AND d.situacao = 'aberto'
                                    AND d.emitido_em >= (c.contato_feito_em AT TIME ZONE 'America/Sao_Paulo')::DATE
                                  ORDER BY d.emitido_em DESC, d.id DESC LIMIT 1))
               ORDER BY c.contato_feito_em DESC)
          FROM crm.clientes c
         WHERE c.vendedor_id IS NULL AND c.contato_feito_por IS NOT NULL
           AND (c.contato_feito_por = v_u.id OR v_u.perfil = 'gestor')), '[]');
END $$;

-- ------------------------------------------------------------- venda no ERP -> carteira do vendedor
-- Pedido (não perdido/cancelado) ou nota (não cancelada) de um cliente marcado em Oportunidades,
-- no nome do vendedor que marcou e emitido no dia do contato ou depois: o cliente vai para a carteira dele.
CREATE FUNCTION crm._venda_de_oportunidade() RETURNS TRIGGER
LANGUAGE plpgsql SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    c crm.clientes;
    v_usuario BIGINT;
    v_vend_nome TEXT;
    v_doc TEXT := CASE NEW.tipo WHEN 'pedido' THEN 'pedido' ELSE 'nota' END;
BEGIN
    IF NEW.origem <> 'erp' OR NEW.vendedor_id IS NULL OR NEW.tipo NOT IN ('pedido', 'faturado')
       OR NEW.situacao IN ('perdido', 'cancelado') THEN
        RETURN NULL;
    END IF;
    SELECT * INTO c FROM crm.clientes
     WHERE codigo = NEW.cliente_codigo AND vendedor_id IS NULL AND contato_feito_por IS NOT NULL
     FOR UPDATE;
    IF NOT FOUND OR NEW.emitido_em < (c.contato_feito_em AT TIME ZONE 'America/Sao_Paulo')::DATE THEN
        RETURN NULL;
    END IF;
    SELECT u.id, v.nome INTO v_usuario, v_vend_nome
      FROM crm.usuarios u JOIN crm.vendedores v ON v.id = u.vendedor_id AND v.ativo
     WHERE u.id = c.contato_feito_por AND u.vendedor_id = NEW.vendedor_id;
    IF v_usuario IS NULL THEN
        RETURN NULL;   -- venda no nome de outro vendedor: a marcação continua como está
    END IF;
    UPDATE crm.clientes SET vendedor_id = NEW.vendedor_id,
           motivo_atribuicao = format('Venda no ERP (%s %s)', v_doc, NEW.numero),
           contato_feito_por = NULL, contato_feito_em = NULL, status = 'Cliente ativo', atualizado_em = now()
     WHERE codigo = c.codigo;
    PERFORM crm._log_carteira(c.codigo, 'Oportunidades', v_vend_nome,
                              format('Venda no ERP (%s %s)', v_doc, NEW.numero), v_usuario);
    INSERT INTO crm.interacoes (cliente_codigo, usuario_id, autor, canal, resultado, obs)
    VALUES (c.codigo, NULL, 'ERP', 'CRM', 'Venda registrada',
            format('%s %s de %s: o cliente passou para a carteira de %s.',
                   initcap(v_doc), NEW.numero,
                   'R$ ' || translate(to_char(NEW.valor_total, 'FM999,999,999,990.00'), ',.', '.,'), v_vend_nome));
    RETURN NULL;
END $$;
CREATE TRIGGER documentos_venda_oportunidade AFTER INSERT OR UPDATE OF situacao, vendedor_id, cliente_codigo
    ON crm.documentos FOR EACH ROW EXECUTE FUNCTION crm._venda_de_oportunidade();

-- ------------------------------------------------------------- permissões
REVOKE ALL ON FUNCTION crm._venda_de_oportunidade() FROM PUBLIC, crm_app, crm_servico;
GRANT EXECUTE ON FUNCTION crm.contatos_listar() TO crm_app;
