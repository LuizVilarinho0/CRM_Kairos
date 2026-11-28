-- =====================================================================
-- 045 - Arquivos no Cloudflare R2 (anexos da ficha e arquivos das Conversas)
--
--   O plano gratuito do Aiven tem pouco disco; o R2 tem 10 GB grátis. Com as variáveis R2_* configuradas,
--   a API grava o CONTEÚDO do arquivo no R2 e o banco guarda só os dados dele (nome, tipo, tamanho, quem
--   enviou) e a chave no R2. As regras continuam no banco: quem pode enviar, abrir e excluir é conferido
--   pelas mesmas funções de antes; a API só busca o arquivo no R2 depois que o banco liberou.
--   Sem R2 configurado, tudo continua como antes (conteúdo dentro do banco).
--
--   Arquivo excluído (anexo, mensagem apagada, cliente/lead apagado): um gatilho põe a chave na lista
--   crm.r2_lixo e a API apaga o objeto do R2 em seguida (crm.r2_lixo_retirar).
--   Espaço: anexos_r2_total_mb e chat_arquivos_r2_mb (4.500 MB cada, abaixo dos 10 GB grátis).
-- =====================================================================

INSERT INTO crm.parametros VALUES ('anexos_r2_total_mb', '4500'), ('chat_arquivos_r2_mb', '4500')
ON CONFLICT DO NOTHING;

-- ------------------------------------------------------------- anexos
ALTER TABLE crm.anexos DROP CONSTRAINT IF EXISTS anexos_armazenamento_check;
ALTER TABLE crm.anexos ADD CONSTRAINT anexos_armazenamento_check CHECK (armazenamento IN ('banco', 'r2'));
ALTER TABLE crm.anexos ADD COLUMN chave_r2 TEXT UNIQUE CHECK (chave_r2 ~ '^[a-z]+/[0-9a-f]{32}$');
ALTER TABLE crm.anexos ADD CONSTRAINT anexos_r2_tem_chave CHECK ((armazenamento = 'r2') = (chave_r2 IS NOT NULL));

-- ------------------------------------------------------------- conversas
ALTER TABLE crm.chat_arquivos
    ADD COLUMN armazenamento TEXT NOT NULL DEFAULT 'banco' CHECK (armazenamento IN ('banco', 'r2')),
    ADD COLUMN chave_r2 TEXT UNIQUE CHECK (chave_r2 ~ '^[a-z]+/[0-9a-f]{32}$'),
    ADD CONSTRAINT chat_arquivos_r2_tem_chave CHECK ((armazenamento = 'r2') = (chave_r2 IS NOT NULL));

-- ------------------------------------------------------------- lixo do R2 (o que a API ainda tem de apagar lá)
CREATE TABLE crm.r2_lixo (
    chave     TEXT        PRIMARY KEY,
    desde     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE FUNCTION crm._r2_para_lixo() RETURNS TRIGGER
LANGUAGE plpgsql SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    IF OLD.chave_r2 IS NOT NULL THEN
        INSERT INTO crm.r2_lixo (chave) VALUES (OLD.chave_r2) ON CONFLICT DO NOTHING;
    END IF;
    RETURN OLD;
END $$;
CREATE TRIGGER anexos_r2_lixo AFTER DELETE ON crm.anexos FOR EACH ROW EXECUTE FUNCTION crm._r2_para_lixo();
CREATE TRIGGER chat_arquivos_r2_lixo AFTER DELETE ON crm.chat_arquivos FOR EACH ROW EXECUTE FUNCTION crm._r2_para_lixo();

-- A API pega até N chaves para apagar no R2. Ficam na lista até ela confirmar (crm.r2_lixo_apagado).
CREATE FUNCTION crm.r2_lixo_retirar(p_limite INTEGER) RETURNS TEXT[]
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT coalesce(array_agg(chave ORDER BY desde), '{}') FROM (
        SELECT chave, desde FROM crm.r2_lixo ORDER BY desde LIMIT least(greatest(p_limite, 1), 500)) x
$$;
CREATE FUNCTION crm.r2_lixo_apagado(p_chaves TEXT[]) RETURNS VOID
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    DELETE FROM crm.r2_lixo WHERE chave = ANY (p_chaves)
$$;

-- ------------------------------------------------------------- anexos: enviar para o R2
-- Mesmas regras do crm.anexo_salvar; o conteúdo já foi gravado no R2 pela API, com a chave p_chave.
CREATE FUNCTION crm.anexo_salvar_r2(p_tipo TEXT, p_alvo BIGINT, p_nome TEXT, p_mime TEXT, p_descricao TEXT,
                                    p_tamanho INTEGER, p_sha256 TEXT, p_chave TEXT)
RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_usado BIGINT;
    a crm.anexos;
BEGIN
    PERFORM crm._alvo_ficha(v_u, p_tipo, p_alvo);
    IF p_tamanho IS NULL OR p_tamanho = 0 THEN PERFORM crm._erro('Arquivo vazio.'); END IF;
    IF p_tamanho > 10485760 THEN PERFORM crm._erro('Arquivo maior que 10 MB.'); END IF;
    IF coalesce(btrim(p_nome), '') = '' OR length(p_nome) > 180 THEN PERFORM crm._erro('Nome de arquivo inválido.'); END IF;
    IF coalesce(p_sha256, '') !~ '^[0-9a-f]{64}$' THEN PERFORM crm._erro('Arquivo inválido.'); END IF;
    PERFORM pg_advisory_xact_lock(hashtext('crm.anexos_espaco'));
    SELECT coalesce(sum(tamanho), 0) INTO v_usado FROM crm.anexos WHERE armazenamento = 'r2';
    IF v_usado + p_tamanho > crm._param('anexos_r2_total_mb')::BIGINT * 1048576 THEN
        PERFORM crm._erro(format('O espaço para anexos acabou (%s MB). Fale com o administrador.', crm._param('anexos_r2_total_mb')));
    END IF;
    INSERT INTO crm.anexos (cliente_codigo, lead_id, nome, tipo, tamanho, sha256, descricao, enviado_por, armazenamento, chave_r2)
    VALUES (CASE WHEN p_tipo = 'cliente' THEN p_alvo END, CASE WHEN p_tipo = 'lead' THEN p_alvo END, btrim(p_nome), p_mime,
            p_tamanho, p_sha256, nullif(btrim(coalesce(p_descricao, '')), ''), v_u.id, 'r2', p_chave)
    RETURNING * INTO a;
    PERFORM crm._auditar(v_u.id, v_u.login, 'anexo_enviado',
                         jsonb_build_object('anexo', a.id, 'cliente', a.cliente_codigo, 'lead', a.lead_id, 'nome', a.nome,
                                            'tamanho', p_tamanho, 'armazenamento', 'r2'));
    RETURN crm._anexo_json(a, v_u);
END $$;

-- abrir: agora diz onde está o conteúdo (banco ou R2)
CREATE OR REPLACE FUNCTION crm.anexo_abrir(p_id BIGINT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    a crm.anexos;
BEGIN
    SELECT * INTO a FROM crm.anexos WHERE id = p_id;
    IF NOT FOUND THEN PERFORM crm._erro('Anexo não encontrado.'); END IF;
    PERFORM crm._alvo_ficha(v_u, CASE WHEN a.cliente_codigo IS NOT NULL THEN 'cliente' ELSE 'lead' END,
                            coalesce(a.cliente_codigo, a.lead_id));
    RETURN crm._anexo_json(a, v_u) || jsonb_build_object('sha256', a.sha256, 'armazenamento', a.armazenamento,
                                                         'chave_r2', a.chave_r2);
END $$;

-- espaço: o do lugar onde os arquivos novos vão (R2 quando já há anexos lá)
CREATE OR REPLACE FUNCTION crm.anexos_espaco() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_u crm.usuarios := crm._usuario_atual();
        v_r2 BOOLEAN := EXISTS (SELECT 1 FROM crm.anexos WHERE armazenamento = 'r2');
BEGIN
    RETURN jsonb_build_object(
        'usado', (SELECT coalesce(sum(tamanho), 0) FROM crm.anexos WHERE armazenamento = CASE WHEN v_r2 THEN 'r2' ELSE 'banco' END),
        'limite', crm._param(CASE WHEN v_r2 THEN 'anexos_r2_total_mb' ELSE 'anexos_total_mb' END)::BIGINT * 1048576);
END $$;

-- ------------------------------------------------------------- conversas: enviar para o R2
CREATE FUNCTION crm.chat_arquivo_enviar_r2(p_conversa BIGINT, p_categoria TEXT, p_nome TEXT, p_tipo TEXT, p_tamanho INTEGER,
                                           p_chave TEXT, p_legenda TEXT, p_largura INTEGER, p_altura INTEGER, p_duracao INTEGER)
RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_c crm.conversas;
    v_max INTEGER := CASE p_categoria WHEN 'imagem' THEN 5 WHEN 'video' THEN 16 ELSE 10 END * 1048576;
    v_legenda TEXT := btrim(coalesce(p_legenda, ''), E' \t\r\n');
    v_m crm.mensagens;
BEGIN
    v_c := crm._chat_pode_escrever(v_u, p_conversa);
    IF p_categoria NOT IN ('imagem', 'video', 'audio', 'voz', 'documento') THEN
        PERFORM crm._erro('Tipo de arquivo não aceito.');
    END IF;
    IF coalesce(p_tamanho, 0) = 0 THEN
        PERFORM crm._erro('Arquivo vazio.');
    END IF;
    IF p_tamanho > v_max THEN
        PERFORM crm._erro(format('Arquivo grande demais (máximo %s MB).', v_max / 1048576));
    END IF;
    IF length(v_legenda) > 4000 THEN
        PERFORM crm._erro('Legenda longa demais (máximo 4.000 caracteres).');
    END IF;
    IF (SELECT coalesce(sum(tamanho), 0) FROM crm.chat_arquivos WHERE armazenamento = 'r2') + p_tamanho
       > crm._param('chat_arquivos_r2_mb')::BIGINT * 1048576 THEN
        PERFORM crm._erro(format('O espaço para arquivos das conversas acabou (%s MB). Fale com o administrador.',
                                 crm._param('chat_arquivos_r2_mb')));
    END IF;
    v_m := crm._chat_postar(v_c.id, v_u.id, v_legenda, FALSE, 'arquivo');
    INSERT INTO crm.chat_arquivos (mensagem_id, categoria, nome, tipo, tamanho, largura, altura, duracao_ms, armazenamento, chave_r2)
    VALUES (v_m.id, p_categoria, left(btrim(p_nome), 180), p_tipo, p_tamanho, p_largura, p_altura, p_duracao, 'r2', p_chave);
    RETURN crm._chat_msg_json(v_m);
END $$;

-- abrir: agora diz onde está o conteúdo (mesma regra de acesso da 042)
CREATE OR REPLACE FUNCTION crm.chat_arquivo(p_arquivo BIGINT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._chat_eu();
    v_r JSONB;
BEGIN
    SELECT jsonb_build_object('id', a.id, 'categoria', a.categoria, 'nome', a.nome, 'tipo', a.tipo, 'tamanho', a.tamanho,
                              'armazenamento', a.armazenamento, 'chave_r2', a.chave_r2)
      INTO v_r
      FROM crm.chat_arquivos a
      JOIN crm.mensagens x ON x.id = a.mensagem_id AND x.apagada_em IS NULL
      JOIN crm.conversa_membros m ON m.conversa_id = x.conversa_id AND m.usuario_id = v_u.id AND x.id > m.desde_id
     WHERE a.id = p_arquivo;
    IF v_r IS NULL THEN
        PERFORM crm._erro('Arquivo não encontrado.');
    END IF;
    RETURN v_r;
END $$;

-- ------------------------------------------------------------- permissões
REVOKE ALL ON TABLE crm.r2_lixo FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm._r2_para_lixo() FROM PUBLIC, crm_app, crm_servico, crm_web;
REVOKE ALL ON FUNCTION crm.r2_lixo_retirar(INTEGER), crm.r2_lixo_apagado(TEXT[]),
    crm.anexo_salvar_r2(TEXT, BIGINT, TEXT, TEXT, TEXT, INTEGER, TEXT, TEXT),
    crm.chat_arquivo_enviar_r2(BIGINT, TEXT, TEXT, TEXT, INTEGER, TEXT, TEXT, INTEGER, INTEGER, INTEGER)
    FROM PUBLIC, crm_app, crm_servico;
-- só a API do site: ela grava/apaga no R2 e confere o tipo do arquivo antes
GRANT EXECUTE ON FUNCTION crm.r2_lixo_retirar(INTEGER), crm.r2_lixo_apagado(TEXT[]),
    crm.anexo_salvar_r2(TEXT, BIGINT, TEXT, TEXT, TEXT, INTEGER, TEXT, TEXT),
    crm.chat_arquivo_enviar_r2(BIGINT, TEXT, TEXT, TEXT, INTEGER, TEXT, TEXT, INTEGER, INTEGER, INTEGER)
TO crm_web;
