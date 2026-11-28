-- =====================================================================
-- 017 - Horário de acesso e dispositivos confiáveis
--
--   Horário de expediente (todos, menos a conta admin):
--     * Só entra de segunda a sexta, das 8h às 18h (feriado em dia útil
--       conta como dia normal). Vale para o site E para o programa: a
--       regra fica aqui no banco (crm.login e crm._sessao_atual).
--     * Quem está dentro no fim do horário sai sozinho; o site e o
--       programa avisam 20 min antes (crm.eu / crm.acesso_horario dizem
--       quando a sessão termina).
--     * O admin libera alguém fora do horário por um período
--       ("liberar João até as 20h hoje"): crm.liberacao_criar.
--
--   Dispositivos confiáveis (verificação em duas etapas na web):
--     * Depois do código, a pessoa pode marcar "confiar neste dispositivo":
--       por 30 dias aquele navegador entra só com usuário e senha.
--     * O navegador guarda um token aleatório (cookie HttpOnly); aqui fica
--       só o SHA-256 dele, como nas sessões.
--     * Perdem a validade sozinhos quando: o admin redefine a senha, zera
--       a verificação em duas etapas ou desativa a pessoa. O admin também
--       pode "esquecer" os dispositivos de alguém (crm.dispositivos_revogar).
-- =====================================================================

INSERT INTO crm.parametros VALUES
    ('expediente_inicio_min', '480'),    -- 08:00 (minutos desde a meia-noite, horário de Brasília)
    ('expediente_fim_min', '1080'),      -- 18:00
    ('expediente_aviso_min', '20'),      -- aviso antes de encerrar a sessão
    ('dispositivo_dias', '30'),
    ('dispositivos_max', '5')            -- dispositivos confiáveis ativos por pessoa
ON CONFLICT (chave) DO NOTHING;

-- ------------------------------------------------------------- horário
CREATE TABLE crm.liberacoes_horario (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    usuario_id    BIGINT      NOT NULL REFERENCES crm.usuarios (id) ON DELETE CASCADE,
    inicio        TIMESTAMPTZ NOT NULL,
    fim           TIMESTAMPTZ NOT NULL,
    motivo        TEXT        CHECK (length(motivo) <= 200),
    criada_em     TIMESTAMPTZ NOT NULL DEFAULT now(),
    criada_por    BIGINT      REFERENCES crm.usuarios (id) ON DELETE SET NULL,
    cancelada_em  TIMESTAMPTZ,
    CHECK (fim > inicio)
);
CREATE INDEX liberacoes_horario_usuario ON crm.liberacoes_horario (usuario_id, fim) WHERE cancelada_em IS NULL;

CREATE FUNCTION crm._hora_txt(p_min INTEGER) RETURNS TEXT
LANGUAGE sql IMMUTABLE AS $$
    SELECT (p_min / 60)::TEXT || 'h' || CASE WHEN p_min % 60 = 0 THEN '' ELSE lpad((p_min % 60)::TEXT, 2, '0') END
$$;

CREATE FUNCTION crm._msg_fora_horario() RETURNS TEXT
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT format('Fora do horário de expediente (seg–sex, %s–%s). Contate o administrador.',
                  crm._hora_txt(crm._param('expediente_inicio_min')), crm._hora_txt(crm._param('expediente_fim_min')))
$$;

-- Até quando a pessoa pode ficar no sistema a partir de agora (horário de Brasília):
--   NULL      = fora do horário agora (não entra / sai);
--   infinity  = sem limite (conta admin);
--   data/hora = fim do período liberado (expediente e liberações que se emendam).
CREATE FUNCTION crm._fim_acesso(p_usuario BIGINT) RETURNS TIMESTAMPTZ
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_ini INTEGER := crm._param('expediente_inicio_min');
    v_fim INTEGER := crm._param('expediente_fim_min');
    v_t TIMESTAMPTZ := now();
    v_local TIMESTAMP;
    v_min INTEGER;
    v_prox TIMESTAMPTZ;
    v_ate TIMESTAMPTZ;
BEGIN
    IF (SELECT login FROM crm.usuarios WHERE id = p_usuario) = 'admin' THEN
        RETURN 'infinity';
    END IF;
    FOR i IN 1..30 LOOP   -- cada volta emenda um período (expediente -> liberação -> ...)
        v_local := v_t AT TIME ZONE 'America/Sao_Paulo';
        v_min := extract(HOUR FROM v_local)::INTEGER * 60 + extract(MINUTE FROM v_local)::INTEGER;
        v_prox := NULL;
        IF extract(ISODOW FROM v_local) BETWEEN 1 AND 5 AND v_min >= v_ini AND v_min < v_fim THEN
            v_prox := (date_trunc('day', v_local) + make_interval(mins => v_fim)) AT TIME ZONE 'America/Sao_Paulo';
        END IF;
        v_prox := greatest(v_prox, (SELECT max(l.fim) FROM crm.liberacoes_horario l
                                     WHERE l.usuario_id = p_usuario AND l.cancelada_em IS NULL
                                       AND l.inicio <= v_t AND l.fim > v_t));
        EXIT WHEN v_prox IS NULL OR v_prox <= v_t;
        v_ate := v_prox;
        v_t := v_prox;
    END LOOP;
    RETURN v_ate;
END $$;

CREATE FUNCTION crm._json_horario(p_usuario BIGINT) RETURNS JSONB
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_fim TIMESTAMPTZ := crm._fim_acesso(p_usuario);
BEGIN
    RETURN jsonb_build_object('agora', now(),
                              'encerra_em', CASE WHEN v_fim = 'infinity' THEN NULL ELSE v_fim END,
                              'aviso_minutos', crm._param('expediente_aviso_min'));
END $$;

-- Login (programa e site): a conferência da senha continua igual (vira crm._login_senha); depois dela,
-- fora do horário a sessão é desfeita na hora. A senha é conferida ANTES: quem não sabe a senha não
-- descobre nada sobre o horário da pessoa.
ALTER FUNCTION crm.login(TEXT, TEXT, TEXT) RENAME TO _login_senha;
REVOKE ALL ON FUNCTION crm._login_senha(TEXT, TEXT, TEXT) FROM PUBLIC, crm_app, crm_servico;

CREATE FUNCTION crm.login(p_login TEXT, p_senha TEXT, p_maquina TEXT DEFAULT NULL) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    r JSONB := crm._login_senha(p_login, p_senha, p_maquina);
    v_id BIGINT;
BEGIN
    IF NOT (r->>'ok')::BOOLEAN THEN
        RETURN r;
    END IF;
    v_id := (r->'usuario'->>'id')::BIGINT;
    IF crm._fim_acesso(v_id) IS NULL THEN
        UPDATE crm.sessoes SET encerrada_em = now() WHERE token_hash = ext.digest(r->>'token', 'sha256');
        PERFORM crm._auditar(v_id, r->'usuario'->>'login', 'login_fora_horario',
                             jsonb_build_object('maquina', p_maquina));
        RETURN jsonb_build_object('ok', FALSE, 'mensagem', crm._msg_fora_horario());
    END IF;
    RETURN r;
END $$;

-- Sessão da conexão atual: mesma da 013 + o horário (quem passou do horário sai no próximo pedido).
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
        RAISE EXCEPTION USING ERRCODE = 'CRM02', MESSAGE = crm._msg_fora_horario();
    END IF;
    IF v_s.mfa_pendente AND NOT p_pendente_ok THEN
        RAISE EXCEPTION USING ERRCODE = 'CRM02', MESSAGE = 'Confirme o código de verificação para entrar.';
    END IF;
    RETURN v_s;
END $$;

-- "Quem sou eu" passa a dizer também até quando a sessão vai (o programa confere a cada minuto).
CREATE OR REPLACE FUNCTION crm.eu() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_u crm.usuarios := crm._usuario_atual();
BEGIN
    RETURN crm._json_usuario(v_u) || crm._json_horario(v_u.id);
END $$;

-- Só o horário, sem contar como "uso" (o site pergunta sozinho a cada minuto; não pode impedir
-- que a sessão parada há 1 hora termine).
CREATE FUNCTION crm.acesso_horario() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_s crm.sessoes := crm._sessao_atual(FALSE);
BEGIN
    RETURN crm._json_horario(v_s.usuario_id);
END $$;

-- ------------------------------------------------------------- liberações (só o admin)
CREATE FUNCTION crm.liberacoes_listar() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_ini INTEGER := crm._param('expediente_inicio_min');
    v_fim INTEGER := crm._param('expediente_fim_min');
BEGIN
    PERFORM crm._exigir_tela('usuarios');
    RETURN jsonb_build_object(
        'agora', now(),
        'expediente', jsonb_build_object('inicio', v_ini, 'fim', v_fim,
                                         'aviso_minutos', crm._param('expediente_aviso_min'),
                                         'texto', format('Segunda a sexta, das %s às %s',
                                                         crm._hora_txt(v_ini), crm._hora_txt(v_fim))),
        'liberacoes', coalesce((
            SELECT jsonb_agg(jsonb_build_object(
                       'id', l.id, 'usuario_id', l.usuario_id, 'nome', u.nome, 'login', u.login,
                       'foto', encode(u.foto, 'base64'), 'cor_perfil', crm._cor_perfil(u),
                       'inicio', l.inicio, 'fim', l.fim, 'motivo', l.motivo,
                       'criada_em', l.criada_em, 'criada_por', g.nome,
                       'situacao', CASE WHEN l.fim <= now() THEN 'encerrada'
                                        WHEN l.inicio <= now() THEN 'ativa' ELSE 'agendada' END)
                   ORDER BY (l.fim <= now()), l.inicio)
              FROM crm.liberacoes_horario l
              JOIN crm.usuarios u ON u.id = l.usuario_id
              LEFT JOIN crm.usuarios g ON g.id = l.criada_por
             WHERE l.cancelada_em IS NULL AND l.fim > now() - INTERVAL '7 days'), '[]'::JSONB));
END $$;

-- p_data + horários em Brasília. Ex.: liberar João hoje das 18:00 às 20:00.
CREATE FUNCTION crm.liberacao_criar(p_usuario BIGINT, p_data DATE, p_de TIME, p_ate TIME, p_motivo TEXT)
RETURNS BIGINT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_g crm.usuarios := crm._exigir_tela('usuarios');
    v_u crm.usuarios;
    v_hoje DATE := (now() AT TIME ZONE 'America/Sao_Paulo')::DATE;
    v_ini TIMESTAMPTZ;
    v_fim TIMESTAMPTZ;
    v_motivo TEXT := nullif(btrim(coalesce(p_motivo, '')), '');
    v_id BIGINT;
BEGIN
    SELECT * INTO v_u FROM crm.usuarios WHERE id = p_usuario;
    IF NOT FOUND THEN PERFORM crm._erro('Usuário não encontrado.'); END IF;
    IF v_u.login = 'admin' THEN PERFORM crm._erro('O administrador não tem limite de horário.'); END IF;
    IF NOT v_u.ativo THEN PERFORM crm._erro('Esse usuário está desativado.'); END IF;
    IF p_data IS NULL OR p_de IS NULL OR p_ate IS NULL THEN PERFORM crm._erro('Informe o dia e os horários.'); END IF;
    IF p_data < v_hoje OR p_data > v_hoje + 60 THEN
        PERFORM crm._erro('Escolha um dia entre hoje e os próximos 60 dias.');
    END IF;
    IF p_ate <= p_de THEN PERFORM crm._erro('O horário final precisa ser depois do inicial.'); END IF;
    IF length(v_motivo) > 200 THEN PERFORM crm._erro('O motivo pode ter até 200 caracteres.'); END IF;
    v_ini := (p_data + p_de) AT TIME ZONE 'America/Sao_Paulo';
    v_fim := (p_data + p_ate) AT TIME ZONE 'America/Sao_Paulo';
    IF v_fim <= now() THEN PERFORM crm._erro('Esse horário já passou.'); END IF;
    INSERT INTO crm.liberacoes_horario (usuario_id, inicio, fim, motivo, criada_por)
    VALUES (p_usuario, v_ini, v_fim, v_motivo, v_g.id) RETURNING id INTO v_id;
    PERFORM crm._auditar(v_g.id, v_g.login, 'horario_liberado',
                         jsonb_build_object('id', v_id, 'usuario', p_usuario, 'inicio', v_ini, 'fim', v_fim));
    RETURN v_id;
END $$;

-- Cancelar: se a pessoa estiver fora do expediente, sai no próximo pedido.
CREATE FUNCTION crm.liberacao_cancelar(p_id BIGINT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_g crm.usuarios := crm._exigir_tela('usuarios');
BEGIN
    UPDATE crm.liberacoes_horario SET cancelada_em = now() WHERE id = p_id AND cancelada_em IS NULL;
    IF NOT FOUND THEN PERFORM crm._erro('Liberação não encontrada.'); END IF;
    PERFORM crm._auditar(v_g.id, v_g.login, 'horario_liberacao_cancelada', jsonb_build_object('id', p_id));
END $$;

-- ------------------------------------------------------------- dispositivos confiáveis
CREATE TABLE crm.dispositivos_confiaveis (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    usuario_id   BIGINT      NOT NULL REFERENCES crm.usuarios (id) ON DELETE CASCADE,
    token_hash   BYTEA       NOT NULL UNIQUE,
    descricao    TEXT,
    criado_em    TIMESTAMPTZ NOT NULL DEFAULT now(),
    expira_em    TIMESTAMPTZ NOT NULL,
    ultimo_uso   TIMESTAMPTZ,
    revogado_em  TIMESTAMPTZ
);
CREATE INDEX dispositivos_confiaveis_usuario ON crm.dispositivos_confiaveis (usuario_id) WHERE revogado_em IS NULL;

-- Depois do código certo: guarda este navegador como confiável e devolve o token (vai para o cookie).
CREATE FUNCTION crm.dispositivo_confiar(p_descricao TEXT) RETURNS TEXT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();   -- sessão já com o código conferido
    v_token TEXT := encode(ext.gen_random_bytes(32), 'hex');
    v_id BIGINT;
BEGIN
    INSERT INTO crm.dispositivos_confiaveis (usuario_id, token_hash, descricao, expira_em)
    VALUES (v_u.id, ext.digest(v_token, 'sha256'), left(p_descricao, 120),
            now() + make_interval(days => crm._param('dispositivo_dias')))
    RETURNING id INTO v_id;
    -- no máximo N ativos por pessoa: os mais antigos saem
    UPDATE crm.dispositivos_confiaveis SET revogado_em = now()
     WHERE usuario_id = v_u.id AND revogado_em IS NULL
       AND id NOT IN (SELECT id FROM crm.dispositivos_confiaveis
                       WHERE usuario_id = v_u.id AND revogado_em IS NULL AND expira_em > now()
                       ORDER BY criado_em DESC, id DESC LIMIT crm._param('dispositivos_max'));
    PERFORM crm._auditar(v_u.id, v_u.login, 'dispositivo_confiado',
                         jsonb_build_object('id', v_id, 'descricao', left(p_descricao, 120)));
    RETURN v_token;
END $$;

-- Login com dispositivo confiável: com a sessão PENDENTE (senha já conferida), libera sem o código.
-- Token inválido, vencido, revogado ou de outra pessoa: devolve NULL e a API pede o código.
CREATE FUNCTION crm.dispositivo_usar(p_token TEXT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_s crm.sessoes := crm._sessao_atual(TRUE);
    v_d crm.dispositivos_confiaveis;
    v_u crm.usuarios;
BEGIN
    IF NOT v_s.mfa_pendente THEN PERFORM crm._erro('Verificação já concluída.'); END IF;
    SELECT * INTO v_d FROM crm.dispositivos_confiaveis
     WHERE token_hash = ext.digest(coalesce(p_token, ''), 'sha256') AND usuario_id = v_s.usuario_id
       AND revogado_em IS NULL AND expira_em > now()
     FOR UPDATE;
    IF NOT FOUND OR NOT EXISTS (SELECT 1 FROM crm.usuarios_mfa WHERE usuario_id = v_s.usuario_id) THEN
        RETURN NULL;
    END IF;
    UPDATE crm.dispositivos_confiaveis SET ultimo_uso = now() WHERE id = v_d.id;
    UPDATE crm.sessoes SET mfa_pendente = FALSE, ultimo_uso = now() WHERE id = v_s.id;
    SELECT * INTO v_u FROM crm.usuarios WHERE id = v_s.usuario_id;
    PERFORM crm._auditar(v_u.id, v_u.login, 'mfa_dispositivo', jsonb_build_object('dispositivo', v_d.id));
    RETURN crm._json_usuario(v_u);
END $$;

-- Admin: quantos dispositivos confiáveis cada pessoa tem (lista de usuários).
CREATE FUNCTION crm.dispositivos_situacao() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    PERFORM crm._exigir_tela('usuarios');
    RETURN coalesce((SELECT jsonb_object_agg(usuario_id::TEXT, n)
                       FROM (SELECT usuario_id, count(*) AS n FROM crm.dispositivos_confiaveis
                              WHERE revogado_em IS NULL AND expira_em > now() GROUP BY usuario_id) x), '{}'::JSONB);
END $$;

-- Admin: esquece os dispositivos de alguém (no próximo login a pessoa digita o código de novo).
CREATE FUNCTION crm.dispositivos_revogar(p_usuario BIGINT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_g crm.usuarios := crm._exigir_tela('usuarios');
BEGIN
    UPDATE crm.dispositivos_confiaveis SET revogado_em = now() WHERE usuario_id = p_usuario AND revogado_em IS NULL;
    PERFORM crm._auditar(v_g.id, v_g.login, 'dispositivos_revogados', jsonb_build_object('usuario', p_usuario));
END $$;

-- Perdem a validade sozinhos: senha redefinida pelo admin, pessoa desativada, 2 etapas zeradas.
CREATE FUNCTION crm._trg_revogar_dispositivos_usuario() RETURNS TRIGGER
LANGUAGE plpgsql SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    UPDATE crm.dispositivos_confiaveis SET revogado_em = now() WHERE usuario_id = NEW.id AND revogado_em IS NULL;
    RETURN NULL;
END $$;

CREATE TRIGGER revogar_dispositivos
AFTER UPDATE OF senha_hash, ativo ON crm.usuarios
FOR EACH ROW
WHEN ((NEW.senha_hash IS DISTINCT FROM OLD.senha_hash AND NEW.trocar_senha) OR (OLD.ativo AND NOT NEW.ativo))
EXECUTE FUNCTION crm._trg_revogar_dispositivos_usuario();

CREATE FUNCTION crm._trg_revogar_dispositivos_mfa() RETURNS TRIGGER
LANGUAGE plpgsql SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    UPDATE crm.dispositivos_confiaveis SET revogado_em = now() WHERE usuario_id = OLD.usuario_id AND revogado_em IS NULL;
    RETURN NULL;
END $$;

CREATE TRIGGER revogar_dispositivos
AFTER DELETE ON crm.usuarios_mfa
FOR EACH ROW EXECUTE FUNCTION crm._trg_revogar_dispositivos_mfa();

-- ------------------------------------------------------------- permissões
REVOKE ALL ON TABLE crm.liberacoes_horario, crm.dispositivos_confiaveis FROM PUBLIC, crm_app, crm_servico;
REVOKE ALL ON FUNCTION crm._fim_acesso(BIGINT), crm._json_horario(BIGINT), crm._msg_fora_horario(),
    crm._trg_revogar_dispositivos_usuario(), crm._trg_revogar_dispositivos_mfa()
FROM PUBLIC, crm_app, crm_servico;
GRANT EXECUTE ON FUNCTION
    crm.login(TEXT, TEXT, TEXT), crm.eu(), crm.acesso_horario(),
    crm.liberacoes_listar(), crm.liberacao_criar(BIGINT, DATE, TIME, TIME, TEXT), crm.liberacao_cancelar(BIGINT),
    crm.dispositivo_confiar(TEXT), crm.dispositivo_usar(TEXT), crm.dispositivos_situacao(), crm.dispositivos_revogar(BIGINT)
TO crm_app;
