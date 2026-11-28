-- =====================================================================
-- 038 - Avisos no celular (Web Push) das Conversas
--
--   Cada aparelho (celular ou computador) que autorizou os avisos fica aqui,
--   com o endereço do serviço de push do navegador (Google, Apple, Mozilla,
--   Microsoft) e as chaves para cifrar o conteúdo (só o aparelho lê o texto).
--
--   * A pessoa autoriza no próprio aparelho (Configurações ou Conversas) e
--     pode desligar quando quiser. Se outra pessoa entrar no mesmo aparelho e
--     autorizar, o aparelho passa a ser dela.
--   * Quem recebe: as outras pessoas da conversa, ativas, que não silenciaram
--     a conversa. Quem mandou não recebe.
--   * As chaves dos aparelhos só saem do banco pela API do site (crm_web), e
--     só logo depois de a própria pessoa mandar a mensagem (até 5 minutos).
--   * Aparelho que o serviço de push recusar (desinstalou, tirou a permissão)
--     é apagado. No máximo 10 aparelhos por pessoa (sai o mais antigo).
-- =====================================================================

CREATE TABLE crm.push_aparelhos (
    id          BIGSERIAL   PRIMARY KEY,
    usuario_id  BIGINT      NOT NULL REFERENCES crm.usuarios (id) ON DELETE CASCADE,
    endpoint    TEXT        NOT NULL UNIQUE CHECK (length(endpoint) BETWEEN 20 AND 1000 AND endpoint LIKE 'https://%'),
    p256dh      TEXT        NOT NULL CHECK (p256dh ~ '^[A-Za-z0-9_-]{80,100}$'),
    auth        TEXT        NOT NULL CHECK (auth ~ '^[A-Za-z0-9_-]{16,30}$'),
    aparelho    TEXT        CHECK (length(aparelho) <= 100),   -- "Android", "iPhone"... (só para mostrar)
    criado_em   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX push_aparelhos_usuario ON crm.push_aparelhos (usuario_id);

-- Este aparelho passa a receber os avisos da pessoa (ou continua: atualiza as chaves).
CREATE FUNCTION crm.push_inscrever(p_endpoint TEXT, p_p256dh TEXT, p_auth TEXT, p_aparelho TEXT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_u crm.usuarios := crm._chat_eu();
BEGIN
    INSERT INTO crm.push_aparelhos (usuario_id, endpoint, p256dh, auth, aparelho)
    VALUES (v_u.id, p_endpoint, p_p256dh, p_auth, left(p_aparelho, 100))
    ON CONFLICT (endpoint) DO UPDATE
       SET usuario_id = EXCLUDED.usuario_id, p256dh = EXCLUDED.p256dh, auth = EXCLUDED.auth,
           aparelho = EXCLUDED.aparelho,
           criado_em = CASE WHEN crm.push_aparelhos.usuario_id = EXCLUDED.usuario_id
                            THEN crm.push_aparelhos.criado_em ELSE now() END;
    DELETE FROM crm.push_aparelhos
     WHERE usuario_id = v_u.id
       AND id NOT IN (SELECT id FROM crm.push_aparelhos WHERE usuario_id = v_u.id ORDER BY criado_em DESC, id DESC LIMIT 10);
EXCEPTION WHEN check_violation THEN
    PERFORM crm._erro('Este navegador mandou dados inválidos para os avisos.');
END $$;

-- Este aparelho deixa de receber os avisos da pessoa.
CREATE FUNCTION crm.push_remover(p_endpoint TEXT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_u crm.usuarios := crm._chat_eu();
BEGIN
    DELETE FROM crm.push_aparelhos WHERE endpoint = p_endpoint AND usuario_id = v_u.id;
END $$;

-- Para quem avisar da mensagem p_mensagem (só quem a escreveu pede, logo depois de escrever).
-- Conversa direta: título = quem mandou. Grupo e equipe: título = nome do grupo; texto = "Fulano: mensagem".
CREATE FUNCTION crm.chat_push_destinos(p_mensagem BIGINT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._chat_eu();
    v_m crm.mensagens;
    v_c crm.conversas;
    v_texto TEXT;
BEGIN
    SELECT * INTO v_m FROM crm.mensagens WHERE id = p_mensagem;
    IF NOT FOUND OR v_m.autor_id <> v_u.id OR v_m.sistema OR v_m.apagada_em IS NOT NULL
       OR v_m.em < now() - interval '5 minutes' THEN
        RETURN jsonb_build_object('aparelhos', '[]'::JSONB);
    END IF;
    SELECT * INTO v_c FROM crm.conversas WHERE id = v_m.conversa_id;
    v_texto := CASE WHEN length(v_m.texto) > 300 THEN left(v_m.texto, 299) || '…' ELSE v_m.texto END;
    RETURN jsonb_build_object(
        'conversa_id', v_c.id,
        'titulo', CASE WHEN v_c.tipo = 'direta' THEN v_u.nome ELSE v_c.nome END,
        'texto', CASE WHEN v_c.tipo = 'direta' THEN v_texto ELSE v_u.nome || ': ' || v_texto END,
        'aparelhos', coalesce((
            SELECT jsonb_agg(jsonb_build_object('endpoint', a.endpoint, 'p256dh', a.p256dh, 'auth', a.auth))
              FROM crm.conversa_membros m
              JOIN crm.usuarios u ON u.id = m.usuario_id
              JOIN crm.push_aparelhos a ON a.usuario_id = m.usuario_id
             WHERE m.conversa_id = v_c.id AND m.usuario_id <> v_u.id AND NOT m.silenciada AND u.ativo), '[]'::JSONB));
END $$;

-- O serviço de push recusou o aparelho (desinstalou o app, tirou a permissão): apaga.
CREATE FUNCTION crm.push_recusado(p_endpoint TEXT) RETURNS VOID
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    DELETE FROM crm.push_aparelhos WHERE endpoint = p_endpoint;
$$;

-- ------------------------------------------------------------- permissões
REVOKE ALL ON TABLE crm.push_aparelhos FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON SEQUENCE crm.push_aparelhos_id_seq FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm.push_inscrever(TEXT, TEXT, TEXT, TEXT), crm.push_remover(TEXT),
    crm.chat_push_destinos(BIGINT), crm.push_recusado(TEXT) FROM PUBLIC, crm_app, crm_servico;
GRANT EXECUTE ON FUNCTION crm.push_inscrever(TEXT, TEXT, TEXT, TEXT), crm.push_remover(TEXT) TO crm_app;
-- as chaves dos aparelhos (e apagar aparelho) só pela API do site
GRANT EXECUTE ON FUNCTION crm.chat_push_destinos(BIGINT), crm.push_recusado(TEXT) TO crm_web;
