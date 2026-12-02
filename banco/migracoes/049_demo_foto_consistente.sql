-- =====================================================================
-- 049 - Foto da demonstração sempre consistente
--
--   * Salvar a foto (configurar_banco --salvar-demo) com um visitante
--     dentro agora é recusado, e a foto sai SEM nada de visitante
--     (mensagens, participação em grupos, notas...) e sem linhas que
--     apontem para algo que não existe.
--   * Ao voltar à foto, uma linha que apontaria para algo que não existe
--     mais (ex.: um usuário apagado depois da foto) é pulada, em vez de
--     travar a entrada do visitante.
-- =====================================================================

-- Condição SQL "as referências desta linha existem" para a tabela p_tabela (apelido s):
--   p_na_foto = TRUE: confere os pais dentro da foto (crm_foto); FALSE: no banco de verdade (crm).
--   Usuário de visitante conta como inexistente.
CREATE FUNCTION crm._demo_referencias_ok(p_tabela TEXT, p_na_foto BOOLEAN) RETURNS TEXT
LANGUAGE plpgsql STABLE SET search_path = crm, pg_temp AS $$
DECLARE
    k RECORD;
    v_partes TEXT[] := '{}';
    v_alvo TEXT;
    v_nulo TEXT;
    v_igual TEXT;
BEGIN
    FOR k IN SELECT c.oid, c.conkey, c.confkey, t.relname AS pai
               FROM pg_constraint c JOIN pg_class t ON t.oid = c.confrelid
              WHERE c.conrelid = ('crm.' || quote_ident(p_tabela))::regclass AND c.contype = 'f'
                AND t.relnamespace = 'crm'::regnamespace LOOP
        v_alvo := CASE WHEN p_na_foto AND k.pai IN (SELECT tabela FROM crm._demo_tabelas())
                       THEN 'crm_foto.' ELSE 'crm.' END || quote_ident(k.pai);
        SELECT string_agg(format('s.%I IS NULL', a.attname), ' OR '),
               string_agg(format('p.%I = s.%I', b.attname, a.attname), ' AND ')
          INTO v_nulo, v_igual
          FROM unnest(k.conkey, k.confkey) AS par (filho, pai)
          JOIN pg_attribute a ON a.attrelid = ('crm.' || quote_ident(p_tabela))::regclass AND a.attnum = par.filho
          JOIN pg_attribute b ON b.attrelid = ('crm.' || quote_ident(k.pai))::regclass AND b.attnum = par.pai;
        v_partes := v_partes || format('(%s OR EXISTS (SELECT 1 FROM %s p WHERE %s%s))', v_nulo, v_alvo, v_igual,
            CASE WHEN k.pai = 'usuarios'
                 THEN ' AND NOT EXISTS (SELECT 1 FROM crm.demo_visitas dv WHERE dv.usuario_id = p.id)' ELSE '' END);
    END LOOP;
    RETURN CASE WHEN cardinality(v_partes) = 0 THEN 'TRUE' ELSE array_to_string(v_partes, ' AND ') END;
END $$;

CREATE OR REPLACE FUNCTION crm._demo_foto_salvar() RETURNS INTEGER
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    r RECORD;
    v_n INTEGER := 0;
    v_pk TEXT[];
BEGIN
    PERFORM 1 FROM crm.demo_estado FOR UPDATE;
    IF EXISTS (SELECT 1 FROM crm.demo_visitas WHERE encerrada_em IS NULL AND fim > now()) THEN
        PERFORM crm._erro('Há um visitante na demonstração agora. Espere a visita terminar (até 10 min) e tente de novo.');
    END IF;
    FOR r IN SELECT tabela FROM crm._demo_tabelas() LOOP
        EXECUTE format('DROP TABLE IF EXISTS crm_foto.%I', r.tabela);
        EXECUTE format('CREATE TABLE crm_foto.%I AS SELECT * FROM crm.%I', r.tabela, r.tabela);
        v_pk := crm._demo_colunas(r.tabela, TRUE);
        IF cardinality(v_pk) > 0 THEN
            EXECUTE format('ALTER TABLE crm_foto.%I ADD PRIMARY KEY (%s)', r.tabela, array_to_string(v_pk, ', '));
        END IF;
        v_n := v_n + 1;
    END LOOP;
    -- tira o que é de visitante (e o que dependia disso): pais primeiro, os filhos conferem na foto já limpa
    FOR r IN SELECT tabela FROM crm._demo_tabelas() ORDER BY nivel, tabela LOOP
        EXECUTE format('DELETE FROM crm_foto.%I s WHERE NOT (%s)', r.tabela, crm._demo_referencias_ok(r.tabela, TRUE));
    END LOOP;
    FOR r IN SELECT c.relname FROM pg_class c WHERE c.relnamespace = 'crm_foto'::regnamespace AND c.relkind = 'r'
               AND c.relname NOT IN (SELECT tabela FROM crm._demo_tabelas()) LOOP
        EXECUTE format('DROP TABLE crm_foto.%I', r.relname);
    END LOOP;
    UPDATE crm.demo_estado SET foto_em = now();
    RETURN v_n;
END $$;

-- Igual à 047, mas só volta linhas cujas referências existem.
CREATE OR REPLACE FUNCTION crm._demo_restaurar() RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    r RECORD;
    v_pk TEXT[];
    v_cols TEXT[];
    v_resto TEXT[];
    v_igual TEXT;
    v_ok TEXT;
BEGIN
    IF (SELECT foto_em FROM crm.demo_estado) IS NULL THEN
        PERFORM crm._erro('A demonstração ainda não foi preparada (falta a foto dos dados).');
    END IF;
    FOR r IN SELECT tabela FROM crm._demo_tabelas() LOOP
        IF to_regclass('crm_foto.' || quote_ident(r.tabela)) IS NULL THEN
            PERFORM crm._erro(format('A foto da demonstração está desatualizada (falta %s). '
                                     'Rode configurar_banco.bat --salvar-demo.', r.tabela));
        END IF;
        EXECUTE format('ALTER TABLE crm.%I DISABLE TRIGGER USER', r.tabela);
    END LOOP;

    -- 1) apaga o que não existia na foto (filhos primeiro)
    FOR r IN SELECT tabela FROM crm._demo_tabelas() ORDER BY nivel DESC, tabela LOOP
        v_pk := crm._demo_colunas(r.tabela, TRUE);
        IF cardinality(v_pk) = 0 THEN
            EXECUTE format('DELETE FROM crm.%I', r.tabela);
        ELSE
            SELECT string_agg(format('s.%s = x.%s', c, c), ' AND ') INTO v_igual FROM unnest(v_pk) c;
            EXECUTE format('DELETE FROM crm.%I x WHERE NOT EXISTS (SELECT 1 FROM crm_foto.%I s WHERE %s)',
                           r.tabela, r.tabela, v_igual);
        END IF;
    END LOOP;

    -- 2) desfaz mudanças e recria o que foi apagado (pais primeiro), só com referências que existem
    FOR r IN SELECT tabela FROM crm._demo_tabelas() ORDER BY nivel, tabela LOOP
        v_pk := crm._demo_colunas(r.tabela, TRUE);
        v_cols := crm._demo_colunas(r.tabela, FALSE);
        v_ok := crm._demo_referencias_ok(r.tabela, FALSE);
        IF cardinality(v_pk) = 0 THEN
            EXECUTE format('INSERT INTO crm.%I (%s) OVERRIDING SYSTEM VALUE SELECT %s FROM crm_foto.%I s WHERE %s',
                           r.tabela, array_to_string(v_cols, ', '),
                           (SELECT string_agg('s.' || c, ', ') FROM unnest(v_cols) c), r.tabela, v_ok);
            CONTINUE;
        END IF;
        SELECT string_agg(format('s.%s = x.%s', c, c), ' AND ') INTO v_igual FROM unnest(v_pk) c;
        v_resto := ARRAY(SELECT c FROM unnest(v_cols) c WHERE NOT c = ANY (v_pk));
        IF cardinality(v_resto) > 0 THEN
            EXECUTE format('UPDATE crm.%I x SET %s FROM crm_foto.%I s WHERE %s AND (%s) IS DISTINCT FROM (%s) AND %s',
                           r.tabela,
                           (SELECT string_agg(format('%s = s.%s', c, c), ', ') FROM unnest(v_resto) c),
                           r.tabela, v_igual,
                           (SELECT string_agg('x.' || c || '::TEXT', ', ') FROM unnest(v_resto) c),
                           (SELECT string_agg('s.' || c || '::TEXT', ', ') FROM unnest(v_resto) c), v_ok);
        END IF;
        EXECUTE format('INSERT INTO crm.%I (%s) OVERRIDING SYSTEM VALUE SELECT %s FROM crm_foto.%I s '
                       'WHERE NOT EXISTS (SELECT 1 FROM crm.%I x WHERE %s) AND %s',
                       r.tabela, array_to_string(v_cols, ', '),
                       (SELECT string_agg('s.' || c, ', ') FROM unnest(v_cols) c), r.tabela, r.tabela, v_igual, v_ok);
    END LOOP;

    FOR r IN SELECT tabela FROM crm._demo_tabelas() LOOP
        EXECUTE format('ALTER TABLE crm.%I ENABLE TRIGGER USER', r.tabela);
    END LOOP;
END $$;

REVOKE ALL ON FUNCTION crm._demo_referencias_ok(TEXT, BOOLEAN) FROM PUBLIC, crm_app, crm_servico;
