-- =====================================================================
-- 034 - Vários contatos por empresa e anexos na ficha (só na web)
--
--   CONTATOS (pessoas): nome, cargo, telefone, e-mail, se o telefone é
--   WhatsApp, observação e um "principal". Ligados a um cliente do ERP OU
--   a um lead. O telefone/e-mail que vem do ERP continua no cadastro do
--   cliente, como sempre. Duplicado (mesmo telefone ou e-mail no mesmo
--   cliente/lead) é recusado.
--
--   ANEXOS: arquivos de até 10 MB (propostas, desenhos, fotos, contratos),
--   guardados no próprio banco. A lista (crm.anexos) fica separada do
--   conteúdo (crm.anexo_conteudo): a lista abre rápido e dá para mudar o
--   armazenamento depois (coluna armazenamento/chave). Limite total de
--   espaço em crm.parametros (anexos_total_mb).
--
--   Quem vê e cadastra: quem pode abrir o cliente/lead (mesma regra das
--   fichas). Quem exclui: quem cadastrou/enviou ou o gestor.
--   Tudo que é excluído fica registrado na auditoria.
-- =====================================================================

INSERT INTO crm.parametros VALUES ('anexos_total_mb', '800') ON CONFLICT DO NOTHING;

-- ------------------------------------------------------------- tabelas
CREATE TABLE crm.contatos_pessoas (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    cliente_codigo  BIGINT      REFERENCES crm.clientes (codigo) ON DELETE CASCADE,
    lead_id         BIGINT      REFERENCES crm.leads (id) ON DELETE CASCADE,
    nome            TEXT        NOT NULL CHECK (length(btrim(nome)) BETWEEN 1 AND 100),
    cargo           TEXT        CHECK (length(cargo) <= 80),
    telefone        TEXT        CHECK (length(telefone) <= 30),
    whatsapp        BOOLEAN     NOT NULL DEFAULT FALSE,
    email           TEXT        CHECK (length(email) <= 120),
    obs             TEXT        CHECK (length(obs) <= 500),
    principal       BOOLEAN     NOT NULL DEFAULT FALSE,
    criado_por      BIGINT      REFERENCES crm.usuarios (id),
    criado_em       TIMESTAMPTZ NOT NULL DEFAULT now(),
    atualizado_em   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK ((cliente_codigo IS NULL) <> (lead_id IS NULL))
);
CREATE INDEX contatos_pessoas_cliente ON crm.contatos_pessoas (cliente_codigo) WHERE cliente_codigo IS NOT NULL;
CREATE INDEX contatos_pessoas_lead ON crm.contatos_pessoas (lead_id) WHERE lead_id IS NOT NULL;
CREATE UNIQUE INDEX contatos_pessoas_principal_cli ON crm.contatos_pessoas (cliente_codigo) WHERE principal AND cliente_codigo IS NOT NULL;
CREATE UNIQUE INDEX contatos_pessoas_principal_lead ON crm.contatos_pessoas (lead_id) WHERE principal AND lead_id IS NOT NULL;

CREATE TABLE crm.anexos (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    cliente_codigo  BIGINT      REFERENCES crm.clientes (codigo) ON DELETE CASCADE,
    lead_id         BIGINT      REFERENCES crm.leads (id) ON DELETE CASCADE,
    nome            TEXT        NOT NULL CHECK (length(nome) BETWEEN 1 AND 180),
    tipo            TEXT        NOT NULL,                 -- tipo do arquivo (MIME), da lista aceita pela API
    tamanho         INTEGER     NOT NULL CHECK (tamanho BETWEEN 1 AND 10485760),
    sha256          TEXT        NOT NULL,
    descricao       TEXT        CHECK (length(descricao) <= 200),
    armazenamento   TEXT        NOT NULL DEFAULT 'banco' CHECK (armazenamento IN ('banco')),
    enviado_por     BIGINT      REFERENCES crm.usuarios (id),
    enviado_em      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK ((cliente_codigo IS NULL) <> (lead_id IS NULL))
);
CREATE INDEX anexos_cliente ON crm.anexos (cliente_codigo, enviado_em DESC) WHERE cliente_codigo IS NOT NULL;
CREATE INDEX anexos_lead ON crm.anexos (lead_id, enviado_em DESC) WHERE lead_id IS NOT NULL;

CREATE TABLE crm.anexo_conteudo (
    anexo_id  BIGINT PRIMARY KEY REFERENCES crm.anexos (id) ON DELETE CASCADE,
    dados     BYTEA  NOT NULL
);

-- ------------------------------------------------------------- internas
-- Confere o acesso ao cliente OU ao lead (mesma regra das fichas). p_tipo: 'cliente' | 'lead'
CREATE FUNCTION crm._alvo_ficha(v_u crm.usuarios, p_tipo TEXT, p_id BIGINT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    IF p_tipo = 'cliente' THEN
        PERFORM crm._cliente(v_u, p_id);
    ELSIF p_tipo = 'lead' THEN
        PERFORM crm._lead(v_u, p_id, FALSE);
    ELSE
        PERFORM crm._erro('Ficha inválida.');
    END IF;
END $$;

CREATE FUNCTION crm._contato_pessoa_json(p crm.contatos_pessoas, v_u crm.usuarios) RETURNS JSONB
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT jsonb_build_object('id', p.id, 'nome', p.nome, 'cargo', p.cargo, 'telefone', p.telefone, 'whatsapp', p.whatsapp,
                              'email', p.email, 'obs', p.obs, 'principal', p.principal,
                              'criado_por', (SELECT nome FROM crm.usuarios WHERE id = p.criado_por), 'criado_em', p.criado_em,
                              'pode_excluir', v_u.perfil = 'gestor' OR p.criado_por = v_u.id)
$$;

CREATE FUNCTION crm._anexo_json(a crm.anexos, v_u crm.usuarios) RETURNS JSONB
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT jsonb_build_object('id', a.id, 'nome', a.nome, 'tipo', a.tipo, 'tamanho', a.tamanho, 'descricao', a.descricao,
                              'enviado_por', (SELECT nome FROM crm.usuarios WHERE id = a.enviado_por), 'enviado_em', a.enviado_em,
                              'pode_excluir', v_u.perfil = 'gestor' OR a.enviado_por = v_u.id)
$$;

-- ------------------------------------------------------------- contatos
CREATE FUNCTION crm.contatos_pessoas_listar(p_tipo TEXT, p_id BIGINT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_u crm.usuarios := crm._usuario_atual();
BEGIN
    PERFORM crm._alvo_ficha(v_u, p_tipo, p_id);
    RETURN coalesce((
        SELECT jsonb_agg(crm._contato_pessoa_json(p, v_u) ORDER BY p.principal DESC, p.nome)
          FROM crm.contatos_pessoas p
         WHERE (p_tipo = 'cliente' AND p.cliente_codigo = p_id) OR (p_tipo = 'lead' AND p.lead_id = p_id)), '[]');
END $$;

-- p_id NULL = novo. p_dados: {nome, cargo, telefone, whatsapp, email, obs, principal}
CREATE FUNCTION crm.contato_pessoa_salvar(p_tipo TEXT, p_alvo BIGINT, p_id BIGINT, p_dados JSONB) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    d JSONB := coalesce(p_dados, '{}');
    p crm.contatos_pessoas;
    v_nome TEXT := nullif(btrim(coalesce(d->>'nome', '')), '');
    v_tel TEXT := nullif(btrim(coalesce(d->>'telefone', '')), '');
    v_email TEXT := lower(nullif(btrim(coalesce(d->>'email', '')), ''));
    v_dup TEXT;
BEGIN
    PERFORM crm._alvo_ficha(v_u, p_tipo, p_alvo);
    IF v_nome IS NULL THEN PERFORM crm._erro('Informe o nome do contato.'); END IF;
    IF length(v_nome) > 100 THEN PERFORM crm._erro('Nome muito longo (até 100).'); END IF;
    IF v_tel IS NULL AND v_email IS NULL THEN PERFORM crm._erro('Informe o telefone ou o e-mail do contato.'); END IF;
    IF v_tel IS NOT NULL AND length(crm._digitos(v_tel)) NOT BETWEEN 8 AND 13 THEN
        PERFORM crm._erro('Telefone inválido (com DDD).');
    END IF;
    IF v_email IS NOT NULL AND v_email !~ '^[^@\s]+@[^@\s]+\.[^@\s]+$' THEN PERFORM crm._erro('E-mail inválido.'); END IF;
    IF length(d->>'cargo') > 80 OR length(d->>'obs') > 500 THEN PERFORM crm._erro('Texto longo demais.'); END IF;

    IF p_id IS NOT NULL THEN
        SELECT * INTO p FROM crm.contatos_pessoas
         WHERE id = p_id AND ((p_tipo = 'cliente' AND cliente_codigo = p_alvo) OR (p_tipo = 'lead' AND lead_id = p_alvo))
           FOR UPDATE;
        IF NOT FOUND THEN PERFORM crm._erro('Contato não encontrado.'); END IF;
    END IF;

    -- duplicado no mesmo cliente/lead: mesmo telefone (só os dígitos) ou mesmo e-mail
    SELECT x.nome INTO v_dup FROM crm.contatos_pessoas x
     WHERE ((p_tipo = 'cliente' AND x.cliente_codigo = p_alvo) OR (p_tipo = 'lead' AND x.lead_id = p_alvo))
       AND x.id IS DISTINCT FROM p_id
       AND ((v_tel IS NOT NULL AND crm._digitos(x.telefone) = crm._digitos(v_tel))
            OR (v_email IS NOT NULL AND lower(x.email) = v_email))
     LIMIT 1;
    IF v_dup IS NOT NULL THEN
        PERFORM crm._erro(format('Já existe um contato com este telefone ou e-mail (%s).', v_dup));
    END IF;

    -- só um principal por cliente/lead
    IF coalesce((d->>'principal')::BOOLEAN, FALSE) THEN
        UPDATE crm.contatos_pessoas SET principal = FALSE
         WHERE principal AND id IS DISTINCT FROM p_id
           AND ((p_tipo = 'cliente' AND cliente_codigo = p_alvo) OR (p_tipo = 'lead' AND lead_id = p_alvo));
    END IF;

    IF p_id IS NULL THEN
        INSERT INTO crm.contatos_pessoas (cliente_codigo, lead_id, nome, cargo, telefone, whatsapp, email, obs, principal, criado_por)
        VALUES (CASE WHEN p_tipo = 'cliente' THEN p_alvo END, CASE WHEN p_tipo = 'lead' THEN p_alvo END, v_nome,
                nullif(btrim(coalesce(d->>'cargo', '')), ''), v_tel, coalesce((d->>'whatsapp')::BOOLEAN, FALSE), v_email,
                nullif(btrim(coalesce(d->>'obs', '')), ''), coalesce((d->>'principal')::BOOLEAN, FALSE), v_u.id)
        RETURNING * INTO p;
    ELSE
        UPDATE crm.contatos_pessoas SET nome = v_nome, cargo = nullif(btrim(coalesce(d->>'cargo', '')), ''), telefone = v_tel,
               whatsapp = coalesce((d->>'whatsapp')::BOOLEAN, FALSE), email = v_email,
               obs = nullif(btrim(coalesce(d->>'obs', '')), ''), principal = coalesce((d->>'principal')::BOOLEAN, FALSE),
               atualizado_em = now()
         WHERE id = p.id
        RETURNING * INTO p;
    END IF;
    RETURN crm._contato_pessoa_json(p, v_u);
END $$;

CREATE FUNCTION crm.contato_pessoa_excluir(p_id BIGINT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    p crm.contatos_pessoas;
BEGIN
    SELECT * INTO p FROM crm.contatos_pessoas WHERE id = p_id FOR UPDATE;
    IF NOT FOUND THEN PERFORM crm._erro('Contato não encontrado.'); END IF;
    PERFORM crm._alvo_ficha(v_u, CASE WHEN p.cliente_codigo IS NOT NULL THEN 'cliente' ELSE 'lead' END,
                            coalesce(p.cliente_codigo, p.lead_id));
    IF NOT (v_u.perfil = 'gestor' OR p.criado_por = v_u.id) THEN
        PERFORM crm._erro('Só quem cadastrou ou o gestor pode excluir o contato.');
    END IF;
    PERFORM crm._auditar(v_u.id, v_u.login, 'contato_pessoa_excluido',
                         jsonb_build_object('cliente', p.cliente_codigo, 'lead', p.lead_id, 'nome', p.nome));
    DELETE FROM crm.contatos_pessoas WHERE id = p.id;
END $$;

-- ------------------------------------------------------------- anexos
CREATE FUNCTION crm.anexos_listar(p_tipo TEXT, p_id BIGINT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_u crm.usuarios := crm._usuario_atual();
BEGIN
    PERFORM crm._alvo_ficha(v_u, p_tipo, p_id);
    RETURN coalesce((
        SELECT jsonb_agg(crm._anexo_json(a, v_u) ORDER BY a.enviado_em DESC)
          FROM crm.anexos a
         WHERE (p_tipo = 'cliente' AND a.cliente_codigo = p_id) OR (p_tipo = 'lead' AND a.lead_id = p_id)), '[]');
END $$;

-- A API confere tipo e tamanho antes; o banco confere de novo o tamanho e o espaço total.
CREATE FUNCTION crm.anexo_salvar(p_tipo TEXT, p_alvo BIGINT, p_nome TEXT, p_mime TEXT, p_descricao TEXT, p_dados BYTEA)
RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_tam INTEGER := octet_length(p_dados);
    v_usado BIGINT;
    a crm.anexos;
BEGIN
    PERFORM crm._alvo_ficha(v_u, p_tipo, p_alvo);
    IF v_tam IS NULL OR v_tam = 0 THEN PERFORM crm._erro('Arquivo vazio.'); END IF;
    IF v_tam > 10485760 THEN PERFORM crm._erro('Arquivo maior que 10 MB.'); END IF;
    IF coalesce(btrim(p_nome), '') = '' OR length(p_nome) > 180 THEN PERFORM crm._erro('Nome de arquivo inválido.'); END IF;
    PERFORM pg_advisory_xact_lock(hashtext('crm.anexos_espaco'));
    SELECT coalesce(sum(tamanho), 0) INTO v_usado FROM crm.anexos;
    IF v_usado + v_tam > crm._param('anexos_total_mb')::BIGINT * 1048576 THEN
        PERFORM crm._erro(format('O espaço para anexos acabou (%s MB). Fale com o administrador.', crm._param('anexos_total_mb')));
    END IF;
    INSERT INTO crm.anexos (cliente_codigo, lead_id, nome, tipo, tamanho, sha256, descricao, enviado_por)
    VALUES (CASE WHEN p_tipo = 'cliente' THEN p_alvo END, CASE WHEN p_tipo = 'lead' THEN p_alvo END, btrim(p_nome), p_mime,
            v_tam, encode(ext.digest(p_dados, 'sha256'), 'hex'), nullif(btrim(coalesce(p_descricao, '')), ''), v_u.id)
    RETURNING * INTO a;
    INSERT INTO crm.anexo_conteudo (anexo_id, dados) VALUES (a.id, p_dados);
    PERFORM crm._auditar(v_u.id, v_u.login, 'anexo_enviado',
                         jsonb_build_object('anexo', a.id, 'cliente', a.cliente_codigo, 'lead', a.lead_id, 'nome', a.nome, 'tamanho', v_tam));
    RETURN crm._anexo_json(a, v_u);
END $$;

-- Dados do arquivo (só para quem pode abrir o cliente/lead): metadados em JSON; o conteúdo vem em anexo_dados
CREATE FUNCTION crm.anexo_abrir(p_id BIGINT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    a crm.anexos;
BEGIN
    SELECT * INTO a FROM crm.anexos WHERE id = p_id;
    IF NOT FOUND THEN PERFORM crm._erro('Anexo não encontrado.'); END IF;
    PERFORM crm._alvo_ficha(v_u, CASE WHEN a.cliente_codigo IS NOT NULL THEN 'cliente' ELSE 'lead' END,
                            coalesce(a.cliente_codigo, a.lead_id));
    RETURN crm._anexo_json(a, v_u) || jsonb_build_object('sha256', a.sha256);
END $$;

CREATE FUNCTION crm.anexo_dados(p_id BIGINT) RETURNS BYTEA
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    a crm.anexos;
BEGIN
    SELECT * INTO a FROM crm.anexos WHERE id = p_id;
    IF NOT FOUND THEN PERFORM crm._erro('Anexo não encontrado.'); END IF;
    PERFORM crm._alvo_ficha(v_u, CASE WHEN a.cliente_codigo IS NOT NULL THEN 'cliente' ELSE 'lead' END,
                            coalesce(a.cliente_codigo, a.lead_id));
    RETURN (SELECT dados FROM crm.anexo_conteudo WHERE anexo_id = a.id);
END $$;

CREATE FUNCTION crm.anexo_excluir(p_id BIGINT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    a crm.anexos;
BEGIN
    SELECT * INTO a FROM crm.anexos WHERE id = p_id FOR UPDATE;
    IF NOT FOUND THEN PERFORM crm._erro('Anexo não encontrado.'); END IF;
    PERFORM crm._alvo_ficha(v_u, CASE WHEN a.cliente_codigo IS NOT NULL THEN 'cliente' ELSE 'lead' END,
                            coalesce(a.cliente_codigo, a.lead_id));
    IF NOT (v_u.perfil = 'gestor' OR a.enviado_por = v_u.id) THEN
        PERFORM crm._erro('Só quem enviou ou o gestor pode excluir o anexo.');
    END IF;
    PERFORM crm._auditar(v_u.id, v_u.login, 'anexo_excluido',
                         jsonb_build_object('anexo', a.id, 'cliente', a.cliente_codigo, 'lead', a.lead_id, 'nome', a.nome,
                                            'sha256', a.sha256));
    DELETE FROM crm.anexos WHERE id = a.id;
END $$;

-- Espaço usado (para o aviso na ficha)
CREATE FUNCTION crm.anexos_espaco() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_u crm.usuarios := crm._usuario_atual();
BEGIN
    RETURN jsonb_build_object('usado', (SELECT coalesce(sum(tamanho), 0) FROM crm.anexos),
                              'limite', crm._param('anexos_total_mb')::BIGINT * 1048576);
END $$;

-- ------------------------------------------------------------- permissões
REVOKE ALL ON TABLE crm.contatos_pessoas, crm.anexos, crm.anexo_conteudo FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm._alvo_ficha(crm.usuarios, TEXT, BIGINT),
    crm._contato_pessoa_json(crm.contatos_pessoas, crm.usuarios), crm._anexo_json(crm.anexos, crm.usuarios)
    FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm.contatos_pessoas_listar(TEXT, BIGINT), crm.contato_pessoa_salvar(TEXT, BIGINT, BIGINT, JSONB),
    crm.contato_pessoa_excluir(BIGINT), crm.anexos_listar(TEXT, BIGINT),
    crm.anexo_salvar(TEXT, BIGINT, TEXT, TEXT, TEXT, BYTEA), crm.anexo_abrir(BIGINT), crm.anexo_dados(BIGINT),
    crm.anexo_excluir(BIGINT), crm.anexos_espaco()
    FROM PUBLIC, crm_servico;
GRANT EXECUTE ON FUNCTION crm.contatos_pessoas_listar(TEXT, BIGINT), crm.contato_pessoa_salvar(TEXT, BIGINT, BIGINT, JSONB),
    crm.contato_pessoa_excluir(BIGINT), crm.anexos_listar(TEXT, BIGINT), crm.anexo_abrir(BIGINT), crm.anexo_dados(BIGINT),
    crm.anexo_excluir(BIGINT), crm.anexos_espaco()
TO crm_app;
-- enviar arquivo: só pela API do site (ela confere o tipo do arquivo antes)
GRANT EXECUTE ON FUNCTION crm.anexo_salvar(TEXT, BIGINT, TEXT, TEXT, TEXT, BYTEA) TO crm_web;
