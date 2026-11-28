-- =====================================================================
-- 020 - Remove o Envios Full (a empresa decidiu não usar)
--
--   Desfaz a 019: tira a tela "full" das listas de telas, dos perfis e dos
--   ajustes por usuário, e apaga as funções e as tabelas do Envios Full
--   (os Fulls cadastrados se perdem). O arquivo da 019 saiu da pasta; num
--   banco que nunca recebeu a 019, esta migração só regrava as duas funções
--   de telas como já eram (todos os DROP usam IF EXISTS).
-- =====================================================================

-- ------------------------------------------------------------- telas: iguais às da 010/011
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
        ELSE ARRAY(
            SELECT t.tela
              FROM unnest(crm._telas_do_perfil(v_u.perfil)) WITH ORDINALITY AS t (tela, ordem)
             WHERE (t.tela = ANY (coalesce((SELECT p.telas FROM crm.perfis p WHERE p.id = v_u.perfil_id),
                                           crm._telas_do_perfil(v_u.perfil)))
                    OR t.tela = ANY (v_u.telas_mais))
               AND NOT t.tela = ANY (v_u.telas_menos)
             ORDER BY t.ordem)
    END
$$;

UPDATE crm.perfis SET telas = array_remove(telas, 'full') WHERE 'full' = ANY (telas);
UPDATE crm.usuarios SET telas_mais = array_remove(telas_mais, 'full'), telas_menos = array_remove(telas_menos, 'full')
 WHERE 'full' = ANY (telas_mais) OR 'full' = ANY (telas_menos);

-- ------------------------------------------------------------- funções (antes das tabelas: algumas usam o tipo crm.fulls)
DROP FUNCTION IF EXISTS crm.full_listar(TEXT, DATE, DATE, INTEGER);
DROP FUNCTION IF EXISTS crm.full_abrir(BIGINT);
DROP FUNCTION IF EXISTS crm.full_criar(JSONB);
DROP FUNCTION IF EXISTS crm.full_acao(BIGINT, TEXT, JSONB);
DROP FUNCTION IF EXISTS crm.full_departamentos_listar();
DROP FUNCTION IF EXISTS crm.full_departamentos_definir(BIGINT, TEXT[]);
DROP FUNCTION IF EXISTS crm._full_registrar(BIGINT, crm.usuarios, TEXT, BOOLEAN, TEXT, TEXT, TEXT);
DROP FUNCTION IF EXISTS crm._full_json(crm.fulls, BOOLEAN);
DROP FUNCTION IF EXISTS crm._full_departamentos(BIGINT);
DROP FUNCTION IF EXISTS crm._full_usuario();
DROP FUNCTION IF EXISTS crm._full_un(BIGINT);
DROP FUNCTION IF EXISTS crm._full_data(TIMESTAMPTZ);
DROP FUNCTION IF EXISTS crm._full_nome_departamento(TEXT);
DROP FUNCTION IF EXISTS crm._full_nome_status(TEXT);
DROP FUNCTION IF EXISTS crm._full_responsavel(TEXT);

-- ------------------------------------------------------------- tabelas
DROP TABLE IF EXISTS crm.full_historico;
DROP TABLE IF EXISTS crm.full_itens;
DROP TABLE IF EXISTS crm.fulls;
DROP SEQUENCE IF EXISTS crm.fulls_numero_seq;
DROP TABLE IF EXISTS crm.full_departamentos;
