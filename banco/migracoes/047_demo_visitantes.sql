-- =====================================================================
-- 047 - Demonstração para visitantes (site público)
--
--   "Experimentar a demonstração" na tela de entrada:
--     * cria um usuário descartável ("Visitante 12") no perfil
--       Demonstração e já entra, sem senha nem verificação em 2 etapas;
--     * a visita dura 10 minutos (demo_minutos). Quem manda é o banco:
--       passou do fim, toda função recusa a sessão (crm._fim_acesso);
--     * uma visita por vez. Quem chega com a vaga ocupada vê quando libera;
--     * cada endereço de internet (IP) entra no máximo 1 vez por hora
--       (demo_intervalo_ip_min); o IP fica guardado só como hash;
--     * antes de cada visita, os dados de negócio voltam à "foto" da
--       demonstração (schema crm_foto): cada visitante pega o CRM zerado.
--
--   O visitante NÃO pode (travas no banco, valem para qualquer caminho):
--     enviar/apagar arquivos, trocar a foto, conectar sistemas (chaves de
--     integração, Claude), consultar o SPC, sincronizar o ERP, nem mexer em
--     acessos (dispositivos, avisos no celular, liberações de horário).
--
--   Foto: tirada aqui se o banco já tem a demonstração, e pelo
--   popular_demo.bat. Mudou os dados da demonstração e quer que fiquem?
--   configurar_banco.bat --salvar-demo (senão o próximo visitante desfaz).
--   As tabelas de acesso, auditoria, vendas do ERP e configurações não
--   entram na foto e nunca voltam atrás.
-- =====================================================================

INSERT INTO crm.parametros VALUES
    ('demo_minutos', '10'),
    ('demo_intervalo_ip_min', '60'),
    ('demo_visitas_hora', '30')          -- teto geral de visitas por hora (todas as pessoas)
ON CONFLICT (chave) DO NOTHING;

CREATE TABLE crm.demo_estado (
    unico    BOOLEAN     PRIMARY KEY DEFAULT TRUE CHECK (unico),
    sal      BYTEA       NOT NULL DEFAULT ext.gen_random_bytes(32),
    foto_em  TIMESTAMPTZ
);
INSERT INTO crm.demo_estado DEFAULT VALUES;

CREATE TABLE crm.demo_visitas (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    usuario_id    BIGINT      REFERENCES crm.usuarios (id) ON DELETE SET NULL,
    ip_hash       BYTEA       NOT NULL,
    inicio        TIMESTAMPTZ NOT NULL DEFAULT now(),
    fim           TIMESTAMPTZ NOT NULL,
    encerrada_em  TIMESTAMPTZ
);
CREATE INDEX demo_visitas_usuario ON crm.demo_visitas (usuario_id);
CREATE INDEX demo_visitas_ip ON crm.demo_visitas (ip_hash, inicio);
REVOKE ALL ON TABLE crm.demo_estado, crm.demo_visitas FROM PUBLIC, crm_app, crm_servico;

-- Tabelas que NÃO voltam à foto (acesso, auditoria, ERP, configuração). O resto do schema crm volta.
CREATE FUNCTION crm._demo_fora_da_foto() RETURNS TEXT[]
LANGUAGE sql IMMUTABLE AS $$
    SELECT ARRAY['auditoria', 'chat_presenca', 'claude_clientes', 'claude_codigos', 'claude_conexoes',
                 'demo_estado', 'demo_visitas', 'dispositivos_confiaveis', 'documento_itens', 'documentos',
                 'feriados', 'integracao_chaves', 'liberacoes_horario', 'migracoes', 'parametros', 'perfis',
                 'produtos', 'push_aparelhos', 'r2_lixo', 'recuperacoes_senha', 'sessoes', 'sincronizacoes',
                 'spc_consultas', 'usuarios', 'usuarios_mfa', 'vendedores', 'versoes_app']
$$;

-- Tabelas da foto, de quem é referenciado para quem referencia (pais primeiro).
CREATE FUNCTION crm._demo_tabelas() RETURNS TABLE (tabela TEXT, nivel INTEGER)
LANGUAGE sql STABLE SET search_path = crm, pg_temp AS $$
    WITH RECURSIVE t AS (
        SELECT c.oid, c.relname::TEXT AS nome FROM pg_class c
         WHERE c.relnamespace = 'crm'::regnamespace AND c.relkind = 'r'
           AND NOT c.relname = ANY (crm._demo_fora_da_foto())),
    fk AS (
        SELECT DISTINCT k.conrelid AS filho, k.confrelid AS pai FROM pg_constraint k
         WHERE k.contype = 'f' AND k.conrelid <> k.confrelid
           AND k.conrelid IN (SELECT oid FROM t) AND k.confrelid IN (SELECT oid FROM t)),
    n (oid, nivel) AS (
        SELECT oid, 0 FROM t
        UNION ALL
        SELECT fk.filho, n.nivel + 1 FROM n JOIN fk ON fk.pai = n.oid WHERE n.nivel < 50)
    SELECT t.nome, max(n.nivel)::INTEGER FROM t JOIN n USING (oid) GROUP BY t.nome
$$;

CREATE FUNCTION crm._demo_colunas(p_tabela TEXT, p_so_chave BOOLEAN) RETURNS TEXT[]
LANGUAGE sql STABLE SET search_path = crm, pg_temp AS $$
    SELECT coalesce(array_agg(quote_ident(a.attname) ORDER BY a.attnum), '{}')
      FROM pg_attribute a
     WHERE a.attrelid = ('crm.' || quote_ident(p_tabela))::regclass AND a.attnum > 0 AND NOT a.attisdropped
       AND a.attgenerated = ''
       AND (NOT p_so_chave OR EXISTS (SELECT 1 FROM pg_constraint k
                                       WHERE k.conrelid = a.attrelid AND k.contype = 'p' AND a.attnum = ANY (k.conkey)))
$$;

-- ------------------------------------------------------------- foto
CREATE SCHEMA IF NOT EXISTS crm_foto;
REVOKE ALL ON SCHEMA crm_foto FROM PUBLIC;

CREATE FUNCTION crm._demo_foto_salvar() RETURNS INTEGER
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    r RECORD;
    v_n INTEGER := 0;
    v_pk TEXT[];
BEGIN
    PERFORM 1 FROM crm.demo_estado FOR UPDATE;
    FOR r IN SELECT tabela FROM crm._demo_tabelas() LOOP
        EXECUTE format('DROP TABLE IF EXISTS crm_foto.%I', r.tabela);
        EXECUTE format('CREATE TABLE crm_foto.%I AS SELECT * FROM crm.%I', r.tabela, r.tabela);
        v_pk := crm._demo_colunas(r.tabela, TRUE);
        IF cardinality(v_pk) > 0 THEN
            EXECUTE format('ALTER TABLE crm_foto.%I ADD PRIMARY KEY (%s)', r.tabela, array_to_string(v_pk, ', '));
        END IF;
        v_n := v_n + 1;
    END LOOP;
    -- tabelas que saíram da foto (ou deixaram de existir)
    FOR r IN SELECT c.relname FROM pg_class c WHERE c.relnamespace = 'crm_foto'::regnamespace AND c.relkind = 'r'
               AND c.relname NOT IN (SELECT tabela FROM crm._demo_tabelas()) LOOP
        EXECUTE format('DROP TABLE crm_foto.%I', r.relname);
    END LOOP;
    UPDATE crm.demo_estado SET foto_em = now();
    RETURN v_n;
END $$;

-- Volta os dados de negócio à foto: apaga o que surgiu, desfaz o que mudou, recria o que sumiu.
CREATE FUNCTION crm._demo_restaurar() RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    r RECORD;
    v_pk TEXT[];
    v_cols TEXT[];
    v_resto TEXT[];
    v_igual TEXT;
BEGIN
    IF (SELECT foto_em FROM crm.demo_estado) IS NULL THEN
        PERFORM crm._erro('A demonstração ainda não foi preparada (falta a foto dos dados).');
    END IF;
    FOR r IN SELECT tabela FROM crm._demo_tabelas() LOOP
        IF to_regclass('crm_foto.' || quote_ident(r.tabela)) IS NULL THEN
            PERFORM crm._erro(format('A foto da demonstração está desatualizada (falta %s). '
                                     'Rode configurar_banco.bat --salvar-demo.', r.tabela));
        END IF;
        -- sem gatilhos (data de entrada no grupo, lixeira do R2, cálculo imutável...): é só voltar os dados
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

    -- 2) desfaz mudanças e recria o que foi apagado (pais primeiro)
    FOR r IN SELECT tabela FROM crm._demo_tabelas() ORDER BY nivel, tabela LOOP
        v_pk := crm._demo_colunas(r.tabela, TRUE);
        v_cols := crm._demo_colunas(r.tabela, FALSE);
        IF cardinality(v_pk) = 0 THEN
            EXECUTE format('INSERT INTO crm.%I (%s) OVERRIDING SYSTEM VALUE SELECT %s FROM crm_foto.%I',
                           r.tabela, array_to_string(v_cols, ', '), array_to_string(v_cols, ', '), r.tabela);
            CONTINUE;
        END IF;
        SELECT string_agg(format('s.%s = x.%s', c, c), ' AND ') INTO v_igual FROM unnest(v_pk) c;
        v_resto := ARRAY(SELECT c FROM unnest(v_cols) c WHERE NOT c = ANY (v_pk));
        IF cardinality(v_resto) > 0 THEN
            EXECUTE format('UPDATE crm.%I x SET %s FROM crm_foto.%I s WHERE %s AND (%s) IS DISTINCT FROM (%s)',
                           r.tabela,
                           (SELECT string_agg(format('%s = s.%s', c, c), ', ') FROM unnest(v_resto) c),
                           r.tabela, v_igual,
                           (SELECT string_agg('x.' || c || '::TEXT', ', ') FROM unnest(v_resto) c),
                           (SELECT string_agg('s.' || c || '::TEXT', ', ') FROM unnest(v_resto) c));
        END IF;
        EXECUTE format('INSERT INTO crm.%I (%s) OVERRIDING SYSTEM VALUE SELECT %s FROM crm_foto.%I s '
                       'WHERE NOT EXISTS (SELECT 1 FROM crm.%I x WHERE %s)',
                       r.tabela, array_to_string(v_cols, ', '),
                       (SELECT string_agg('s.' || c, ', ') FROM unnest(v_cols) c), r.tabela, r.tabela, v_igual);
    END LOOP;

    FOR r IN SELECT tabela FROM crm._demo_tabelas() LOOP
        EXECUTE format('ALTER TABLE crm.%I ENABLE TRIGGER USER', r.tabela);
    END LOOP;
END $$;

-- ------------------------------------------------------------- quem é visitante
CREATE FUNCTION crm._visitante(p_usuario BIGINT) RETURNS BOOLEAN
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT EXISTS (SELECT 1 FROM crm.demo_visitas WHERE usuario_id = p_usuario)
$$;

-- A sessão desta conexão é de um visitante? (lê o token direto: vale até dentro dos gatilhos)
CREATE FUNCTION crm._visitante_atual() RETURNS BOOLEAN
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT EXISTS (SELECT 1 FROM crm.sessoes s JOIN crm.demo_visitas v ON v.usuario_id = s.usuario_id
                    WHERE s.token_hash = ext.digest(nullif(current_setting('crm.token', TRUE), ''), 'sha256'))
$$;

-- Horário: visitante = só até o fim da visita (depois disso, NULL: nenhuma função aceita a sessão)
ALTER FUNCTION crm._fim_acesso(BIGINT) RENAME TO _fim_acesso_sem_visita;
REVOKE ALL ON FUNCTION crm._fim_acesso_sem_visita(BIGINT) FROM PUBLIC, crm_app;

CREATE FUNCTION crm._fim_acesso(p_usuario BIGINT) RETURNS TIMESTAMPTZ
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT CASE WHEN crm._visitante(p_usuario)
                THEN (SELECT max(v.fim) FROM crm.demo_visitas v
                       WHERE v.usuario_id = p_usuario AND v.encerrada_em IS NULL AND v.fim > now())
                ELSE crm._fim_acesso_sem_visita(p_usuario) END
$$;

-- mensagem certa para quem acabou o tempo (o resto igual à 017)
CREATE OR REPLACE FUNCTION crm._sessao_atual(p_pendente_ok BOOLEAN) RETURNS crm.sessoes
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_token TEXT := nullif(current_setting('crm.token', TRUE), '');
    v_s crm.sessoes;
BEGIN
    IF v_token IS NULL THEN
        RAISE EXCEPTION USING ERRCODE = 'CRM02', MESSAGE = 'Sessão não iniciada. Entre novamente.';
    END IF;
    SELECT * INTO v_s FROM crm.sessoes
     WHERE token_hash = ext.digest(v_token, 'sha256') AND encerrada_em IS NULL AND expira_em > now()
     FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION USING ERRCODE = 'CRM02', MESSAGE = 'Sua sessão expirou. Entre novamente.';
    END IF;
    IF v_s.ultimo_uso < now() - make_interval(mins => crm._param('sessao_ociosa_minutos')) THEN
        RAISE EXCEPTION USING ERRCODE = 'CRM02',
            MESSAGE = 'Sua sessão terminou depois de 1 hora sem uso. Entre novamente.';
    END IF;
    IF crm._fim_acesso(v_s.usuario_id) IS NULL THEN
        IF crm._visitante(v_s.usuario_id) THEN
            UPDATE crm.sessoes SET encerrada_em = now() WHERE id = v_s.id;
            RAISE EXCEPTION USING ERRCODE = 'CRM02',
                MESSAGE = 'Seu tempo na demonstração acabou. Obrigado pela visita!';
        END IF;
        RAISE EXCEPTION USING ERRCODE = 'CRM02', MESSAGE = crm._msg_fora_horario();
    END IF;
    IF v_s.mfa_pendente AND NOT p_pendente_ok THEN
        RAISE EXCEPTION USING ERRCODE = 'CRM02', MESSAGE = 'Confirme o código de verificação para entrar.';
    END IF;
    RETURN v_s;
END $$;

-- "quem sou eu" diz se é visitante (o site mostra o cronômetro)
CREATE OR REPLACE FUNCTION crm.eu() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_u crm.usuarios := crm._usuario_atual();
BEGIN
    RETURN crm._json_usuario(v_u) || crm._json_horario(v_u.id) || jsonb_build_object('visitante', crm._visitante(v_u.id));
END $$;

-- ------------------------------------------------------------- entrar / sair
CREATE FUNCTION crm.demo_entrar(p_ip TEXT, p_origem TEXT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_e crm.demo_estado;
    v_ip BYTEA;
    v_ocupada TIMESTAMPTZ;
    v_ultima TIMESTAMPTZ;
    v_perfil BIGINT;
    v_visita BIGINT;
    v_fim TIMESTAMPTZ := now() + make_interval(mins => crm._param('demo_minutos'));
    v_login TEXT;
    v_senha TEXT := encode(ext.gen_random_bytes(24), 'hex');
    v_uid BIGINT;
    r JSONB;
    v_velho BIGINT;
BEGIN
    SELECT * INTO v_e FROM crm.demo_estado FOR UPDATE;   -- uma entrada de cada vez
    IF v_e.foto_em IS NULL THEN
        RETURN jsonb_build_object('ok', FALSE, 'motivo', 'indisponivel',
                                  'mensagem', 'A demonstração não está disponível agora.');
    END IF;
    SELECT id INTO v_perfil FROM crm.perfis WHERE demonstracao AND sistema IS NULL ORDER BY id LIMIT 1;
    IF v_perfil IS NULL THEN
        RETURN jsonb_build_object('ok', FALSE, 'motivo', 'indisponivel',
                                  'mensagem', 'A demonstração não está disponível agora.');
    END IF;

    SELECT max(fim) INTO v_ocupada FROM crm.demo_visitas WHERE encerrada_em IS NULL AND fim > now();
    IF v_ocupada IS NOT NULL THEN
        RETURN jsonb_build_object('ok', FALSE, 'motivo', 'ocupada', 'livre_em', v_ocupada,
                                  'mensagem', 'Outra pessoa está usando a demonstração agora.');
    END IF;

    v_ip := ext.digest(v_e.sal || convert_to(coalesce(p_ip, ''), 'UTF8'), 'sha256');
    SELECT max(inicio) INTO v_ultima FROM crm.demo_visitas
     WHERE ip_hash = v_ip AND inicio > now() - make_interval(mins => crm._param('demo_intervalo_ip_min'));
    IF v_ultima IS NOT NULL THEN
        RETURN jsonb_build_object('ok', FALSE, 'motivo', 'repetida',
                                  'livre_em', v_ultima + make_interval(mins => crm._param('demo_intervalo_ip_min')),
                                  'mensagem', 'Você já usou a demonstração há pouco.');
    END IF;
    IF (SELECT count(*) FROM crm.demo_visitas WHERE inicio > now() - interval '1 hour')
       >= crm._param('demo_visitas_hora') THEN
        RETURN jsonb_build_object('ok', FALSE, 'motivo', 'limite', 'livre_em', now() + interval '15 minutes',
                                  'mensagem', 'A demonstração teve muitos acessos na última hora.');
    END IF;

    -- CRM zerado para quem chega
    PERFORM crm._demo_restaurar();
    -- visitantes que já saíram somem (o que fizeram já foi desfeito acima)
    FOR v_velho IN SELECT DISTINCT usuario_id FROM crm.demo_visitas WHERE usuario_id IS NOT NULL LOOP
        BEGIN
            DELETE FROM crm.usuarios WHERE id = v_velho;
        EXCEPTION WHEN foreign_key_violation THEN
            UPDATE crm.usuarios SET ativo = FALSE WHERE id = v_velho;
        END;
    END LOOP;
    DELETE FROM crm.demo_visitas WHERE inicio < now() - interval '30 days';

    INSERT INTO crm.demo_visitas (ip_hash, fim) VALUES (v_ip, v_fim) RETURNING id INTO v_visita;
    v_login := 'visitante-' || v_visita;
    INSERT INTO crm.usuarios (login, nome, perfil, perfil_id, senha_hash, trocar_senha)
    VALUES (v_login, 'Visitante ' || v_visita, 'gestor', v_perfil, crm._hash_senha(v_senha), FALSE)
    RETURNING id INTO v_uid;
    UPDATE crm.demo_visitas SET usuario_id = v_uid WHERE id = v_visita;

    r := crm.login_web(v_login, v_senha, left('demo ' || coalesce(p_origem, ''), 100));
    IF NOT (r->>'ok')::BOOLEAN THEN
        PERFORM crm._erro(coalesce(r->>'mensagem', 'Não foi possível abrir a demonstração.'));
    END IF;
    UPDATE crm.sessoes SET expira_em = v_fim, mfa_pendente = FALSE WHERE token_hash = ext.digest(r->>'token', 'sha256');
    PERFORM crm._auditar(v_uid, v_login, 'demo_entrou', jsonb_build_object('visita', v_visita, 'fim', v_fim));
    RETURN jsonb_build_object('ok', TRUE, 'token', r->>'token', 'fim', v_fim);
END $$;

-- Saiu antes do fim: a vaga fica livre para o próximo.
CREATE FUNCTION crm.demo_encerrar() RETURNS VOID
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    UPDATE crm.demo_visitas v SET encerrada_em = now()
      FROM crm.sessoes s
     WHERE s.token_hash = ext.digest(nullif(current_setting('crm.token', TRUE), ''), 'sha256')
       AND v.usuario_id = s.usuario_id AND v.encerrada_em IS NULL
$$;

-- Para o admin (configurar_banco --salvar-demo): guarda os dados atuais como a nova foto.
CREATE FUNCTION crm.demo_salvar_foto() RETURNS INTEGER
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT crm._demo_foto_salvar()
$$;

-- ------------------------------------------------------------- portas fechadas para o visitante
CREATE FUNCTION crm._bloquear_visitante() RETURNS TRIGGER
LANGUAGE plpgsql SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    IF crm._visitante_atual() THEN
        PERFORM crm._erro('Na demonstração não é possível ' || TG_ARGV[0] || '.');
    END IF;
    RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END $$;

DO $$
DECLARE
    r RECORD;
BEGIN
    FOR r IN SELECT * FROM (VALUES
            ('anexos', 'enviar ou apagar arquivos'), ('anexo_conteudo', 'enviar ou apagar arquivos'),
            ('chat_arquivos', 'enviar ou apagar arquivos'), ('chat_arquivo_conteudo', 'enviar ou apagar arquivos'),
            ('integracao_chaves', 'conectar outros sistemas'), ('claude_clientes', 'conectar outros sistemas'),
            ('claude_codigos', 'conectar outros sistemas'), ('claude_conexoes', 'conectar outros sistemas'),
            ('spc_consultas', 'consultar o SPC'), ('sincronizacoes', 'sincronizar com o ERP'),
            ('push_aparelhos', 'ativar avisos no celular'), ('dispositivos_confiaveis', 'alterar o acesso'),
            ('usuarios_mfa', 'alterar o acesso'), ('liberacoes_horario', 'alterar o acesso'),
            ('recuperacoes_senha', 'alterar o acesso'), ('perfis', 'alterar perfis'),
            ('parametros', 'alterar configurações'), ('feriados', 'alterar configurações'),
            ('vendedores', 'alterar a equipe'), ('produtos', 'alterar o catálogo'),
            ('documentos', 'alterar vendas'), ('documento_itens', 'alterar vendas')) AS t (tabela, acao)
    LOOP
        EXECUTE format('CREATE TRIGGER visitante_bloqueado BEFORE INSERT OR UPDATE OR DELETE ON crm.%I '
                       'FOR EACH ROW EXECUTE FUNCTION crm._bloquear_visitante(%L)', r.tabela, r.acao);
    END LOOP;
END $$;
-- usuários: o visitante só não troca a foto (o resto já exige a tela de admin)
CREATE TRIGGER visitante_bloqueado BEFORE UPDATE OF foto ON crm.usuarios
    FOR EACH ROW EXECUTE FUNCTION crm._bloquear_visitante('trocar a foto');

-- foto já pronta se o banco tem a demonstração
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM crm.parametros WHERE chave = 'demo_populado') THEN
        PERFORM crm._demo_foto_salvar();
    END IF;
END $$;

REVOKE ALL ON FUNCTION crm._demo_fora_da_foto(), crm._demo_tabelas(), crm._demo_colunas(TEXT, BOOLEAN),
    crm._demo_foto_salvar(), crm._demo_restaurar(), crm._visitante(BIGINT), crm._visitante_atual(),
    crm._fim_acesso(BIGINT), crm._bloquear_visitante(), crm.demo_salvar_foto(),
    crm.demo_entrar(TEXT, TEXT), crm.demo_encerrar() FROM PUBLIC, crm_app, crm_servico;
GRANT EXECUTE ON FUNCTION crm.demo_entrar(TEXT, TEXT), crm.demo_encerrar() TO crm_app;
