-- =====================================================================
-- 043 - Presença: online, ausente e offline (como no Teams)
--
--   Calculada pelas sessões do site (canal 'web'):
--   * online  (verde)   sessão valendo e usada nos últimos 5 minutos
--   * ausente (laranja) sessão valendo, mas parada há mais de 5 minutos
--                       (inclusive com o app fechado)
--   * offline (cinza)   nenhuma sessão valendo: saiu, ficou 1 hora parado
--                       ou acabou o horário de acesso
--   "Usada" = o "último uso" da sessão, que o site renova a cada minuto
--   enquanto a pessoa mexe (e ao escrever). As perguntas automáticas do
--   chat não contam (não seguram ninguém "online").
--
--   Vai junto com as novidades do chat (que o site já pergunta a cada
--   poucos segundos): nenhum pedido a mais. Também devolve o "visto por
--   último" (o último uso) de quem está offline.
-- =====================================================================

CREATE INDEX IF NOT EXISTS sessoes_usuario_uso ON crm.sessoes (usuario_id, ultimo_uso DESC);

CREATE FUNCTION crm._chat_presencas() RETURNS JSONB
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    WITH abertas AS (
        SELECT s.usuario_id, max(s.ultimo_uso) AS uso
          FROM crm.sessoes s
         WHERE s.encerrada_em IS NULL AND s.expira_em > now() AND s.canal = 'web' AND NOT s.mfa_pendente
           AND s.ultimo_uso > now() - make_interval(mins => crm._param('sessao_ociosa_minutos'))
         GROUP BY s.usuario_id),
    valendo AS (   -- fora do horário de acesso a sessão não vale (o admin não tem horário)
        SELECT a.* FROM abertas a WHERE crm._fim_acesso(a.usuario_id) > now())
    SELECT jsonb_build_object(
        'estados', coalesce(jsonb_object_agg(u.id::TEXT,
                       CASE WHEN v.uso > now() - interval '5 minutes' THEN 'online'
                            WHEN v.uso IS NOT NULL THEN 'ausente' ELSE 'offline' END), '{}'::JSONB),
        'vistos', coalesce(jsonb_object_agg(u.id::TEXT,
                       (SELECT max(s.ultimo_uso) FROM crm.sessoes s WHERE s.usuario_id = u.id AND s.canal = 'web'))
                       FILTER (WHERE v.uso IS NULL), '{}'::JSONB))
      FROM crm.usuarios u LEFT JOIN valendo v ON v.usuario_id = u.id
     WHERE u.ativo
$$;

-- As novidades do chat (040) + a presença de todo mundo.
CREATE OR REPLACE FUNCTION crm.chat_novidades(p_conversa BIGINT, p_depois BIGINT, p_desde TIMESTAMPTZ, p_olhando BOOLEAN)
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
    RETURN crm.chat_novidades(p_conversa, p_depois, p_desde) || jsonb_build_object('presenca', crm._chat_presencas());
END $$;

REVOKE ALL ON FUNCTION crm._chat_presencas() FROM PUBLIC, crm_app, crm_servico, crm_web;
