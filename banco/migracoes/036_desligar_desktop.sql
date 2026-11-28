-- =====================================================================
-- 036 - O programa desktop (Kairos.exe) não é mais usado: só o site.
--
--   * O papel crm_app (o acesso gravado nos computadores, no dados/banco.env)
--     deixa de entrar no banco (NOLOGIN). Ele continua existindo porque é
--     ele quem tem a permissão de executar as funções crm.*: o crm_web (a API
--     do site) herda essas permissões dele (GRANT crm_app TO crm_web) e entra
--     com a própria senha, então o site não é afetado.
--   * As sessões abertas pelo programa (canal 'app') são encerradas.
--   * O crm_servico (serviço de sincronização com o ERP) não muda.
--
--   Desfazer (voltar a usar o programa): ALTER ROLE crm_app LOGIN; e gerar
--   uma senha nova para ele.
-- =====================================================================

ALTER ROLE crm_app NOLOGIN;

UPDATE crm.sessoes SET encerrada_em = now()
 WHERE canal = 'app' AND encerrada_em IS NULL;

SELECT crm._auditar(NULL, 'admin', 'desktop_desligado',
                    jsonb_build_object('motivo', 'programa desktop fora de uso; acesso crm_app sem login'));
