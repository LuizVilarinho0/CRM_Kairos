-- =====================================================================
-- 040 - Sem aviso no celular para quem já está olhando a conversa
--
--   Com uma conversa aberta e na tela (app na frente), o site pergunta por
--   mensagens novas a cada 3 segundos e diz "estou olhando a conversa X".
--   O servidor guarda isso por 12 segundos (por sessão). Ao mandar os avisos
--   de uma mensagem, pula a pessoa que está olhando aquela conversa, em
--   qualquer aparelho dela (como o WhatsApp com o app aberto na conversa).
--
--   Saiu da conversa, minimizou o app ou bloqueou o celular: o site para de
--   dizer (ou para de perguntar) e, em até 12 segundos, os avisos voltam.
-- =====================================================================

CREATE TABLE crm.chat_presenca (
    sessao_id   BIGINT      PRIMARY KEY REFERENCES crm.sessoes (id) ON DELETE CASCADE,
    usuario_id  BIGINT      NOT NULL REFERENCES crm.usuarios (id) ON DELETE CASCADE,
    conversa_id BIGINT      NOT NULL REFERENCES crm.conversas (id) ON DELETE CASCADE,
    ate         TIMESTAMPTZ NOT NULL
);
CREATE INDEX chat_presenca_usuario ON crm.chat_presenca (usuario_id, conversa_id);

-- As novidades de sempre (037) + "estou olhando a conversa p_conversa" (p_olhando).
CREATE FUNCTION crm.chat_novidades(p_conversa BIGINT, p_depois BIGINT, p_desde TIMESTAMPTZ, p_olhando BOOLEAN)
RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_s crm.sessoes := crm._sessao_atual(FALSE);   -- não renova o "último uso"
BEGIN
    IF coalesce(p_olhando, FALSE) AND p_conversa IS NOT NULL AND EXISTS (
        SELECT 1 FROM crm.conversa_membros WHERE conversa_id = p_conversa AND usuario_id = v_s.usuario_id) THEN
        INSERT INTO crm.chat_presenca (sessao_id, usuario_id, conversa_id, ate)
        VALUES (v_s.id, v_s.usuario_id, p_conversa, now() + interval '12 seconds')
        ON CONFLICT (sessao_id) DO UPDATE SET conversa_id = EXCLUDED.conversa_id, ate = EXCLUDED.ate;
    ELSE
        DELETE FROM crm.chat_presenca WHERE sessao_id = v_s.id;
    END IF;
    RETURN crm.chat_novidades(p_conversa, p_depois, p_desde);
END $$;

CREATE OR REPLACE FUNCTION crm.chat_push_destinos(p_mensagem BIGINT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._chat_eu();
    v_m crm.mensagens;
    v_c crm.conversas;
    v_texto TEXT;
    v_ociosa INTEGER := crm._param('sessao_ociosa_minutos');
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
        'mensagem_id', v_m.id,
        'titulo', CASE WHEN v_c.tipo = 'direta' THEN v_u.nome ELSE v_c.nome END,
        'texto', CASE WHEN v_c.tipo = 'direta' THEN v_texto ELSE v_u.nome || ': ' || v_texto END,
        'aparelhos', coalesce((
            SELECT jsonb_agg(jsonb_build_object('endpoint', a.endpoint, 'p256dh', a.p256dh, 'auth', a.auth))
              FROM crm.conversa_membros m
              JOIN crm.usuarios u ON u.id = m.usuario_id
              JOIN crm.push_aparelhos a ON a.usuario_id = m.usuario_id
              LEFT JOIN crm.dispositivos_confiaveis d
                     ON d.id = a.dispositivo_id AND d.usuario_id = a.usuario_id
                    AND d.revogado_em IS NULL AND d.expira_em > now()
              LEFT JOIN crm.sessoes s
                     ON s.id = a.sessao_id AND s.usuario_id = a.usuario_id AND s.encerrada_em IS NULL
                    AND s.expira_em > now() AND s.ultimo_uso > now() - make_interval(mins => v_ociosa)
             WHERE m.conversa_id = v_c.id AND m.usuario_id <> v_u.id AND NOT m.silenciada AND u.ativo
               AND (d.id IS NOT NULL OR s.id IS NOT NULL)
               -- já está olhando esta conversa (em qualquer aparelho): não precisa de aviso
               AND NOT EXISTS (SELECT 1 FROM crm.chat_presenca p
                                WHERE p.usuario_id = m.usuario_id AND p.conversa_id = v_c.id AND p.ate > now())
        ), '[]'::JSONB));
END $$;

REVOKE ALL ON TABLE crm.chat_presenca FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm.chat_novidades(BIGINT, BIGINT, TIMESTAMPTZ, BOOLEAN) FROM PUBLIC, crm_servico;
GRANT EXECUTE ON FUNCTION crm.chat_novidades(BIGINT, BIGINT, TIMESTAMPTZ, BOOLEAN) TO crm_app;
