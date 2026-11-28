-- =====================================================================
-- 030 - Confirmar a própria senha antes de uma ação sensível (consulta SPC)
--
--   * O site pede a senha de novo ao clicar em "Consultar" no SPC.
--   * Mesma regra do login: senha errada conta nas tentativas; na 5ª
--     (max_tentativas) o usuário fica bloqueado por bloqueio_minutos e TODAS
--     as sessões dele terminam (quem estiver no computador de outra pessoa
--     não consegue ficar chutando a senha por esta janela).
--   * Não levanta erro com a senha errada (o erro desfaria a contagem):
--     devolve {ok, mensagem, saiu}.
-- =====================================================================

CREATE FUNCTION crm.senha_conferir(p_senha TEXT, p_motivo TEXT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_falhas INTEGER;
    v_restam INTEGER;
BEGIN
    SELECT * INTO v_u FROM crm.usuarios WHERE id = v_u.id FOR UPDATE;
    IF v_u.bloqueado_ate > now() THEN
        UPDATE crm.sessoes SET encerrada_em = now() WHERE usuario_id = v_u.id AND encerrada_em IS NULL;
        RETURN jsonb_build_object('ok', FALSE, 'saiu', TRUE, 'mensagem',
            format('Muitas tentativas erradas. Tente de novo em %s min.',
                   ceil(extract(EPOCH FROM v_u.bloqueado_ate - now()) / 60)::INT));
    END IF;

    IF v_u.senha_hash = ext.crypt(coalesce(p_senha, ''), v_u.senha_hash) THEN
        UPDATE crm.usuarios SET tentativas_falhas = 0 WHERE id = v_u.id;
        RETURN jsonb_build_object('ok', TRUE);
    END IF;

    v_falhas := v_u.tentativas_falhas + 1;
    PERFORM crm._auditar(v_u.id, v_u.login, 'senha_confirmacao_falhou',
                         jsonb_build_object('motivo', left(p_motivo, 50)));
    IF v_falhas >= crm._param('max_tentativas') THEN
        UPDATE crm.usuarios SET tentativas_falhas = 0,
               bloqueado_ate = now() + make_interval(mins => crm._param('bloqueio_minutos'))
         WHERE id = v_u.id;
        UPDATE crm.sessoes SET encerrada_em = now() WHERE usuario_id = v_u.id AND encerrada_em IS NULL;
        PERFORM crm._auditar(v_u.id, v_u.login, 'usuario_bloqueado', jsonb_build_object('motivo', left(p_motivo, 50)));
        RETURN jsonb_build_object('ok', FALSE, 'saiu', TRUE, 'mensagem',
            format('Senha errada %s vezes: o acesso ficou bloqueado por %s min.',
                   crm._param('max_tentativas'), crm._param('bloqueio_minutos')));
    END IF;
    UPDATE crm.usuarios SET tentativas_falhas = v_falhas WHERE id = v_u.id;
    v_restam := crm._param('max_tentativas') - v_falhas;
    RETURN jsonb_build_object('ok', FALSE, 'saiu', FALSE, 'mensagem',
        CASE WHEN v_restam = 1 THEN 'Senha incorreta. Mais um erro e o acesso fica bloqueado.'
             ELSE format('Senha incorreta. Restam %s tentativas.', v_restam) END);
END $$;

REVOKE ALL ON FUNCTION crm.senha_conferir(TEXT, TEXT) FROM PUBLIC, crm_app, crm_servico;
GRANT EXECUTE ON FUNCTION crm.senha_conferir(TEXT, TEXT) TO crm_web;
