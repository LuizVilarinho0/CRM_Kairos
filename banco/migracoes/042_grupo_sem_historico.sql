-- =====================================================================
-- 042 - Quem entra numa conversa NÃO vê o que foi escrito antes
--
--   Correção: quem era adicionado a um grupo via as mensagens antigas.
--   Agora cada participante tem "desde_id" (a última mensagem da conversa
--   quando entrou) e só vê as mensagens depois dela: no histórico, nas
--   novidades, na prévia da lista, nos arquivos e nas enquetes. Vale também
--   para "Toda a equipe" (quem é cadastrado depois começa do zero) e para
--   quem é tirado e adicionado de novo (começa do zero de novo).
--
--   Quem já participava: o ponto de partida é calculado pela data em que
--   entrou (conversa_membros.entrou_em).
-- =====================================================================

ALTER TABLE crm.conversa_membros ADD COLUMN desde_id BIGINT NOT NULL DEFAULT 0;

UPDATE crm.conversa_membros m
   SET desde_id = coalesce((SELECT max(x.id) FROM crm.mensagens x
                             WHERE x.conversa_id = m.conversa_id AND x.em < m.entrou_em), 0);

-- quem entra (grupo, equipe ou de volta num grupo) começa da última mensagem que já existe
CREATE FUNCTION crm._trg_membro_desde() RETURNS TRIGGER
LANGUAGE plpgsql SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    NEW.desde_id := greatest(NEW.desde_id, coalesce((SELECT ultima_id FROM crm.conversas WHERE id = NEW.conversa_id), 0));
    RETURN NEW;
END $$;
CREATE TRIGGER membro_desde BEFORE INSERT ON crm.conversa_membros
    FOR EACH ROW EXECUTE FUNCTION crm._trg_membro_desde();

-- ------------------------------------------------------------- leituras: só a partir de desde_id
CREATE OR REPLACE FUNCTION crm._chat_conversa_json(v_u crm.usuarios, c crm.conversas, m crm.conversa_membros) RETURNS JSONB
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT jsonb_build_object(
        'id', c.id, 'tipo', c.tipo, 'nome', c.nome, 'criada_por', c.criada_por, 'ultima_em', c.ultima_em,
        'membros', coalesce((SELECT jsonb_agg(x.usuario_id ORDER BY x.usuario_id)
                               FROM crm.conversa_membros x JOIN crm.usuarios u ON u.id = x.usuario_id
                              WHERE x.conversa_id = c.id AND (c.tipo <> 'equipe' OR u.ativo)), '[]'::JSONB),
        'pode_editar', c.tipo = 'grupo' AND (c.criada_por = v_u.id OR v_u.perfil = 'gestor'),
        'silenciada', m.silenciada, 'lida_ate', m.lida_ate,
        'nao_lidas', (SELECT count(*) FROM crm.mensagens x
                       WHERE x.conversa_id = c.id AND x.id > greatest(m.lida_ate, m.desde_id)
                         AND x.autor_id <> v_u.id AND x.apagada_em IS NULL),
        'ultima', (SELECT crm._chat_msg_json(x) || jsonb_build_object('texto', CASE WHEN x.apagada_em IS NULL THEN left(x.texto, 200) END)
                     FROM crm.mensagens x WHERE x.conversa_id = c.id AND x.id > m.desde_id ORDER BY x.id DESC LIMIT 1))
$$;

CREATE OR REPLACE FUNCTION crm.chat_mensagens(p_conversa BIGINT, p_antes BIGINT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._chat_eu();
    v_c crm.conversas;
    v_m crm.conversa_membros;
    v_msgs JSONB;
    v_primeira BIGINT;
BEGIN
    PERFORM crm._chat_entrar_equipe(v_u);
    v_c := crm._chat_conversa(v_u, p_conversa);
    SELECT * INTO v_m FROM crm.conversa_membros WHERE conversa_id = v_c.id AND usuario_id = v_u.id;
    SELECT coalesce(jsonb_agg(crm._chat_msg_json(x) ORDER BY x.id), '[]'::JSONB), min(x.id)
      INTO v_msgs, v_primeira
      FROM (SELECT * FROM crm.mensagens
             WHERE conversa_id = v_c.id AND id > v_m.desde_id AND (p_antes IS NULL OR id < p_antes)
             ORDER BY id DESC LIMIT 50) x;
    RETURN jsonb_build_object(
        'conversa', crm._chat_conversa_json(v_u, v_c, v_m),
        'mensagens', v_msgs,
        'tem_mais', EXISTS (SELECT 1 FROM crm.mensagens WHERE conversa_id = v_c.id AND id > v_m.desde_id AND id < v_primeira),
        'lidas', crm._chat_lidas(v_u, v_c.id),
        'agora', now());
END $$;

CREATE OR REPLACE FUNCTION crm.chat_novidades(p_conversa BIGINT, p_depois BIGINT, p_desde TIMESTAMPTZ) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._chat_eu();
    v_c crm.conversas;
    v_m crm.conversa_membros;
    v_r JSONB;
    v_aberta JSONB;
BEGIN
    PERFORM crm._chat_entrar_equipe(v_u);   -- quem foi cadastrado depois entra na equipe já no primeiro acesso
    SELECT jsonb_build_object(
               'nao_lidas', coalesce(sum(n) FILTER (WHERE NOT silenciada), 0),
               'conversas', count(*) FILTER (WHERE n > 0 AND NOT silenciada),
               'ultima', coalesce(max(ultima_id), 0))
      INTO v_r
      FROM (SELECT m.silenciada, c.ultima_id,
                   (SELECT count(*) FROM crm.mensagens x
                     WHERE x.conversa_id = c.id AND x.id > greatest(m.lida_ate, m.desde_id)
                       AND x.autor_id <> v_u.id AND x.apagada_em IS NULL) AS n
              FROM crm.conversa_membros m JOIN crm.conversas c ON c.id = m.conversa_id
             WHERE m.usuario_id = v_u.id) t;

    v_r := v_r || jsonb_build_object('agora', now(), 'aviso', (
        SELECT jsonb_build_object('id', x.id, 'conversa_id', x.conversa_id, 'autor', a.nome,
                                  'texto', left(crm._chat_resumo(x), 140), 'sistema', x.sistema,
                                  'grupo', CASE WHEN c.tipo <> 'direta' THEN c.nome END)
          FROM crm.conversa_membros m
          JOIN crm.mensagens x ON x.conversa_id = m.conversa_id AND x.id > greatest(m.lida_ate, m.desde_id)
                              AND x.autor_id <> v_u.id AND x.apagada_em IS NULL
          JOIN crm.conversas c ON c.id = m.conversa_id
          JOIN crm.usuarios a ON a.id = x.autor_id
         WHERE m.usuario_id = v_u.id AND NOT m.silenciada
         ORDER BY x.id DESC LIMIT 1));

    IF p_conversa IS NOT NULL THEN
        SELECT c.* INTO v_c FROM crm.conversas c
          JOIN crm.conversa_membros m ON m.conversa_id = c.id AND m.usuario_id = v_u.id
         WHERE c.id = p_conversa;
        IF NOT FOUND THEN
            v_aberta := jsonb_build_object('saiu', TRUE);   -- foi tirada do grupo enquanto olhava
        ELSE
            SELECT * INTO v_m FROM crm.conversa_membros WHERE conversa_id = v_c.id AND usuario_id = v_u.id;
            v_aberta := jsonb_build_object(
                'conversa_id', v_c.id,
                'mensagens', coalesce((SELECT jsonb_agg(crm._chat_msg_json(x) ORDER BY x.id)
                                         FROM (SELECT * FROM crm.mensagens
                                                WHERE conversa_id = v_c.id AND id > greatest(coalesce(p_depois, 0), v_m.desde_id)
                                                ORDER BY id LIMIT 200) x), '[]'::JSONB),
                'alteradas', coalesce((SELECT jsonb_agg(crm._chat_msg_json(x) ORDER BY x.id)
                                         FROM crm.mensagens x
                                        WHERE x.conversa_id = v_c.id AND x.id > v_m.desde_id AND x.id <= coalesce(p_depois, 0)
                                          AND greatest(x.editada_em, x.apagada_em, x.mexida_em)
                                              > coalesce(p_desde, now()) - interval '5 seconds'),
                                      '[]'::JSONB),
                'lidas', crm._chat_lidas(v_u, v_c.id));
        END IF;
        v_r := v_r || jsonb_build_object('aberta', v_aberta);
    END IF;
    RETURN v_r;
END $$;

CREATE OR REPLACE FUNCTION crm.chat_arquivo(p_arquivo BIGINT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._chat_eu();
    v_r JSONB;
BEGIN
    SELECT jsonb_build_object('id', a.id, 'categoria', a.categoria, 'nome', a.nome, 'tipo', a.tipo, 'tamanho', a.tamanho)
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

CREATE OR REPLACE FUNCTION crm.chat_arquivo_pedaco(p_arquivo BIGINT, p_inicio INTEGER, p_tamanho INTEGER) RETURNS BYTEA
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._chat_eu();
    v_b BYTEA;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM crm.chat_arquivos a
                     JOIN crm.mensagens x ON x.id = a.mensagem_id AND x.apagada_em IS NULL
                     JOIN crm.conversa_membros m ON m.conversa_id = x.conversa_id AND m.usuario_id = v_u.id AND x.id > m.desde_id
                    WHERE a.id = p_arquivo) THEN
        PERFORM crm._erro('Arquivo não encontrado.');
    END IF;
    SELECT substring(dados FROM greatest(p_inicio, 0) + 1 FOR least(greatest(p_tamanho, 0), 16777216)) INTO v_b
      FROM crm.chat_arquivo_conteudo WHERE arquivo_id = p_arquivo;
    RETURN v_b;
END $$;

CREATE OR REPLACE FUNCTION crm.chat_votar(p_mensagem BIGINT, p_opcoes INTEGER[]) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_m crm.mensagens;
    v_e crm.chat_enquetes;
    v_o INTEGER[];
BEGIN
    SELECT * INTO v_m FROM crm.mensagens WHERE id = p_mensagem FOR UPDATE;
    IF NOT FOUND OR v_m.tipo <> 'enquete' OR v_m.apagada_em IS NOT NULL THEN
        PERFORM crm._erro('Enquete não encontrada.');
    END IF;
    PERFORM crm._chat_conversa(v_u, v_m.conversa_id);
    IF NOT EXISTS (SELECT 1 FROM crm.conversa_membros
                    WHERE conversa_id = v_m.conversa_id AND usuario_id = v_u.id AND desde_id < v_m.id) THEN
        PERFORM crm._erro('Enquete não encontrada.');   -- é de antes de a pessoa entrar na conversa
    END IF;
    SELECT * INTO v_e FROM crm.chat_enquetes WHERE mensagem_id = v_m.id;
    SELECT coalesce(array_agg(DISTINCT o), '{}') INTO v_o FROM unnest(coalesce(p_opcoes, '{}')) o;
    IF EXISTS (SELECT 1 FROM unnest(v_o) o WHERE o < 0 OR o >= cardinality(v_e.opcoes)) THEN
        PERFORM crm._erro('Opção inválida.');
    END IF;
    IF NOT v_e.multipla AND cardinality(v_o) > 1 THEN
        PERFORM crm._erro('Nesta enquete só dá para escolher uma opção.');
    END IF;
    DELETE FROM crm.chat_votos WHERE mensagem_id = v_m.id AND usuario_id = v_u.id;
    INSERT INTO crm.chat_votos (mensagem_id, usuario_id, opcao) SELECT v_m.id, v_u.id, o FROM unnest(v_o) o;
    UPDATE crm.mensagens SET mexida_em = clock_timestamp() WHERE id = v_m.id RETURNING * INTO v_m;
    RETURN crm._chat_msg_json(v_m);
END $$;

REVOKE ALL ON FUNCTION crm._trg_membro_desde() FROM PUBLIC, crm_app, crm_servico, crm_web;
