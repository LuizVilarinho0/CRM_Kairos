-- =====================================================================
-- 048 - Interruptor da demonstração (homologação x clientes)
--
--   A mesma versão do Kairos roda na homologação (demonstração pública)
--   e no CRM de cada cliente. O que liga a demonstração é o parâmetro
--   'demonstracao' DESTE banco (1 = ligada):
--     * ligada: botão "Experimentar a demonstração" e o perfil
--       Demonstração (sem 2 etapas e sem horário), migrações 046 e 047;
--     * desligada (padrão de todo banco novo): o botão some, a entrada
--       de visitante é recusada e o perfil Demonstração vira um perfil
--       comum (com verificação em 2 etapas e horário de expediente).
--   Liga sozinho onde a demonstração foi populada (popular_demo.bat).
--   Mudar à mão: configurar_banco.bat --demonstracao sim | nao
-- =====================================================================

INSERT INTO crm.parametros (chave, valor)
SELECT 'demonstracao',
       CASE WHEN EXISTS (SELECT 1 FROM crm.parametros WHERE chave = 'demo_populado') THEN '1' ELSE '0' END
ON CONFLICT (chave) DO NOTHING;

CREATE FUNCTION crm._demonstracao_ligada() RETURNS BOOLEAN
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT coalesce((SELECT valor = '1' FROM crm.parametros WHERE chave = 'demonstracao'), FALSE)
$$;

-- perfil Demonstração só dispensa 2 etapas e horário com a demonstração ligada
CREATE OR REPLACE FUNCTION crm._demonstracao(p_usuario BIGINT) RETURNS BOOLEAN
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT crm._demonstracao_ligada()
       AND coalesce((SELECT p.demonstracao FROM crm.usuarios u JOIN crm.perfis p ON p.id = u.perfil_id
                       WHERE u.id = p_usuario AND u.login <> 'admin'), FALSE)
$$;

-- entrada de visitante: só com a demonstração ligada
ALTER FUNCTION crm.demo_entrar(TEXT, TEXT) RENAME TO _demo_entrar;
REVOKE ALL ON FUNCTION crm._demo_entrar(TEXT, TEXT) FROM PUBLIC, crm_app, crm_servico;

CREATE FUNCTION crm.demo_entrar(p_ip TEXT, p_origem TEXT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    IF NOT crm._demonstracao_ligada() THEN
        RETURN jsonb_build_object('ok', FALSE, 'motivo', 'indisponivel',
                                  'mensagem', 'A demonstração não está disponível neste endereço.');
    END IF;
    RETURN crm._demo_entrar(p_ip, p_origem);
END $$;

-- o que a tela de entrada precisa saber antes de alguém entrar (sem sessão)
CREATE FUNCTION crm.publico() RETURNS JSONB
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT jsonb_build_object('demonstracao', crm._demonstracao_ligada()
                                              AND (SELECT foto_em IS NOT NULL FROM crm.demo_estado))
$$;

REVOKE ALL ON FUNCTION crm._demonstracao_ligada(), crm.demo_entrar(TEXT, TEXT), crm.publico()
    FROM PUBLIC, crm_app, crm_servico;
GRANT EXECUTE ON FUNCTION crm.demo_entrar(TEXT, TEXT), crm.publico() TO crm_app;
