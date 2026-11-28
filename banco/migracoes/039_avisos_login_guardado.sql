-- =====================================================================
-- 039 - Avisos no celular: com o app fechado, só no aparelho "guardado"
--
--   Quem recebe os avisos de mensagem (Web Push), por aparelho:
--   * Aparelho CONFIÁVEL (a pessoa marcou "Confiar neste dispositivo por
--     30 dias" ao entrar): recebe mesmo com o app fechado e a sessão
--     encerrada, enquanto a confiança valer (30 dias; cai se o admin
--     revogar ou a senha for redefinida).
--   * Aparelho NÃO confiável: recebe só enquanto a sessão dele estiver
--     valendo (não saiu, não passou 1 hora sem uso, não acabou o horário).
--   * "Sair" (o botão) tira os avisos daquele aparelho; no próximo login
--     eles voltam sozinhos.
--
--   Os aparelhos autorizados antes desta migração voltam a receber assim que
--   a pessoa abrir o Kairos (o site atualiza o cadastro sozinho).
--
--   Também: chat_push_destinos devolve o id da mensagem (cada mensagem vira
--   um aviso próprio no celular, em vez de substituir o anterior).
-- =====================================================================

ALTER TABLE crm.push_aparelhos
    ADD COLUMN sessao_id      BIGINT REFERENCES crm.sessoes (id) ON DELETE SET NULL,
    ADD COLUMN dispositivo_id BIGINT REFERENCES crm.dispositivos_confiaveis (id) ON DELETE SET NULL;

-- Autoriza (ou atualiza) este aparelho. p_dispositivo: o token do "confiar neste dispositivo" (cookie), se houver.
-- Devolve se o aparelho é confiável (recebe com o app fechado).
CREATE FUNCTION crm.push_inscrever(p_endpoint TEXT, p_p256dh TEXT, p_auth TEXT, p_aparelho TEXT, p_dispositivo TEXT)
RETURNS BOOLEAN
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_s crm.sessoes := crm._sessao_atual(FALSE);   -- não renova o "último uso" (o site faz isso sozinho ao abrir)
    v_u crm.usuarios;
    v_d BIGINT;
BEGIN
    SELECT * INTO v_u FROM crm.usuarios WHERE id = v_s.usuario_id;
    IF NOT FOUND OR NOT v_u.ativo THEN
        RAISE EXCEPTION USING ERRCODE = 'CRM02', MESSAGE = 'Usuário desativado.';
    END IF;
    IF nullif(p_dispositivo, '') IS NOT NULL THEN
        SELECT id INTO v_d FROM crm.dispositivos_confiaveis
         WHERE token_hash = ext.digest(p_dispositivo, 'sha256') AND usuario_id = v_u.id
           AND revogado_em IS NULL AND expira_em > now();
    END IF;
    INSERT INTO crm.push_aparelhos (usuario_id, endpoint, p256dh, auth, aparelho, sessao_id, dispositivo_id)
    VALUES (v_u.id, p_endpoint, p_p256dh, p_auth, left(p_aparelho, 100), v_s.id, v_d)
    ON CONFLICT (endpoint) DO UPDATE
       SET usuario_id = EXCLUDED.usuario_id, p256dh = EXCLUDED.p256dh, auth = EXCLUDED.auth,
           aparelho = EXCLUDED.aparelho, sessao_id = EXCLUDED.sessao_id, dispositivo_id = EXCLUDED.dispositivo_id,
           criado_em = CASE WHEN crm.push_aparelhos.usuario_id = EXCLUDED.usuario_id
                            THEN crm.push_aparelhos.criado_em ELSE now() END;
    DELETE FROM crm.push_aparelhos
     WHERE usuario_id = v_u.id
       AND id NOT IN (SELECT id FROM crm.push_aparelhos WHERE usuario_id = v_u.id ORDER BY criado_em DESC, id DESC LIMIT 10);
    RETURN v_d IS NOT NULL;
EXCEPTION WHEN check_violation THEN
    PERFORM crm._erro('Este navegador mandou dados inválidos para os avisos.');
END $$;

-- a versão antiga (o site de antes desta migração): sem o "confiar neste dispositivo"
CREATE OR REPLACE FUNCTION crm.push_inscrever(p_endpoint TEXT, p_p256dh TEXT, p_auth TEXT, p_aparelho TEXT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    PERFORM crm.push_inscrever(p_endpoint, p_p256dh, p_auth, p_aparelho, NULL);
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
               AND (d.id IS NOT NULL OR s.id IS NOT NULL)), '[]'::JSONB));
END $$;

REVOKE ALL ON FUNCTION crm.push_inscrever(TEXT, TEXT, TEXT, TEXT, TEXT) FROM PUBLIC, crm_app, crm_servico;
-- o token do dispositivo vem do cookie: só a API do site chama
GRANT EXECUTE ON FUNCTION crm.push_inscrever(TEXT, TEXT, TEXT, TEXT, TEXT) TO crm_web;
