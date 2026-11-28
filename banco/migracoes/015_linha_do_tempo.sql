-- =====================================================================
-- 015 - Linha do tempo do cliente (só na web): comentários, notas e tarefas
--
--   Só ACRESCENTA uma tabela e funções. Nada do que o Kairos desktop usa
--   é alterado. Os contatos registrados (crm.interacoes) continuam como estão;
--   a ficha mostra os dois juntos, em ordem de data.
--
--   Quem vê: quem pode abrir o cliente (a mesma regra da ficha, crm._cliente).
--   Quem altera: quem escreveu, o responsável pela tarefa ou o gestor.
--
--   Uma versão anterior desta migração (015_funil.sql: leads, negócios,
--   organizações e pessoas) foi descartada. Se ela chegou a ser aplicada,
--   o começo deste arquivo remove o que ela criou.
-- =====================================================================

-- ------------------------------------------------------------- remove o funil (015_funil.sql), se existir
DROP FUNCTION IF EXISTS crm.funil_opcoes();
DROP FUNCTION IF EXISTS crm.clientes_buscar(TEXT);
DROP FUNCTION IF EXISTS crm.organizacoes_listar(TEXT);
DROP FUNCTION IF EXISTS crm.organizacao_abrir(BIGINT);
DROP FUNCTION IF EXISTS crm.organizacao_salvar(BIGINT, JSONB);
DROP FUNCTION IF EXISTS crm.organizacao_excluir(BIGINT);
DROP FUNCTION IF EXISTS crm.pessoas_listar(TEXT);
DROP FUNCTION IF EXISTS crm.pessoa_salvar(BIGINT, JSONB);
DROP FUNCTION IF EXISTS crm.pessoa_excluir(BIGINT);
DROP FUNCTION IF EXISTS crm.leads_listar(TEXT, BIGINT);
DROP FUNCTION IF EXISTS crm.lead_abrir(BIGINT);
DROP FUNCTION IF EXISTS crm.lead_salvar(BIGINT, JSONB);
DROP FUNCTION IF EXISTS crm.lead_excluir(BIGINT);
DROP FUNCTION IF EXISTS crm.lead_converter(BIGINT, JSONB);
DROP FUNCTION IF EXISTS crm.negocios_listar(TEXT, BIGINT);
DROP FUNCTION IF EXISTS crm.negocio_abrir(BIGINT);
DROP FUNCTION IF EXISTS crm.negocio_salvar(BIGINT, JSONB);
DROP FUNCTION IF EXISTS crm.negocio_excluir(BIGINT);
DROP FUNCTION IF EXISTS crm.atividades_listar(TEXT, BIGINT);
DROP FUNCTION IF EXISTS crm.atividade_salvar(TEXT, BIGINT, BIGINT, JSONB);
DROP FUNCTION IF EXISTS crm.atividade_excluir(BIGINT);
DO $$ BEGIN
    IF to_regclass('crm.leads') IS NOT NULL THEN
        DROP FUNCTION IF EXISTS crm._funil_alvo(crm.usuarios, TEXT, BIGINT);
        DROP FUNCTION IF EXISTS crm._lead(crm.usuarios, BIGINT, BOOLEAN);
        DROP FUNCTION IF EXISTS crm._negocio(crm.usuarios, BIGINT, BOOLEAN);
        DROP FUNCTION IF EXISTS crm._pessoa(crm.usuarios, BIGINT, BOOLEAN);
        DROP FUNCTION IF EXISTS crm._organizacao(crm.usuarios, BIGINT, BOOLEAN);
        DROP FUNCTION IF EXISTS crm._lead_json(crm.leads);
        DROP FUNCTION IF EXISTS crm._negocio_json(crm.negocios);
        DROP FUNCTION IF EXISTS crm._pessoa_json(crm.pessoas);
        DROP FUNCTION IF EXISTS crm._organizacao_json(crm.organizacoes);
        DROP TABLE crm.negocios;
        DROP TABLE crm.leads;
        DROP TABLE crm.pessoas;
        DROP TABLE crm.organizacoes;
    END IF;
END $$;
DROP FUNCTION IF EXISTS crm._funil_usuario();
DROP FUNCTION IF EXISTS crm._funil_status_lead();
DROP FUNCTION IF EXISTS crm._funil_etapas();
DROP FUNCTION IF EXISTS crm._funil_origens();
DROP FUNCTION IF EXISTS crm._funil_motivos_perda();
DROP FUNCTION IF EXISTS crm._f_id(JSONB, TEXT, BIGINT);
DROP FUNCTION IF EXISTS crm._f_email(TEXT);
DROP FUNCTION IF EXISTS crm._f_dono(crm.usuarios, JSONB, BIGINT);
DROP FUNCTION IF EXISTS crm._registrar(TEXT, BIGINT, crm.usuarios, TEXT, TEXT, JSONB);
DROP FUNCTION IF EXISTS crm._registrar_mudanca(TEXT, BIGINT, crm.usuarios, TEXT, TEXT, TEXT);
DROP FUNCTION IF EXISTS crm._atividades_contagem(TEXT, BIGINT);
DROP FUNCTION IF EXISTS crm._atividade_json(crm.atividades);

-- ------------------------------------------------------------- tabela
-- (se a versão do funil foi aplicada, a tabela já existe: fica só o que é de cliente)
CREATE TABLE IF NOT EXISTS crm.atividades (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    alvo_tipo       TEXT        NOT NULL DEFAULT 'cliente',
    alvo_id         BIGINT      NOT NULL,                       -- código do cliente
    tipo            TEXT        NOT NULL,
    titulo          TEXT,
    texto           TEXT,
    dados           JSONB,
    prazo           DATE,
    prioridade      TEXT        CHECK (prioridade IN ('Baixa', 'Média', 'Alta')),
    situacao        TEXT        CHECK (situacao IN ('A fazer', 'Em andamento', 'Concluída', 'Cancelada')),
    responsavel_id  BIGINT      REFERENCES crm.usuarios (id),
    usuario_id      BIGINT      REFERENCES crm.usuarios (id),
    autor           TEXT        NOT NULL,
    em              TIMESTAMPTZ NOT NULL DEFAULT now(),
    editado_em      TIMESTAMPTZ
);
DELETE FROM crm.atividades WHERE alvo_tipo <> 'cliente' OR tipo NOT IN ('comentario', 'nota', 'tarefa');
DELETE FROM crm.atividades a WHERE NOT EXISTS (SELECT 1 FROM crm.clientes c WHERE c.codigo = a.alvo_id);
ALTER TABLE crm.atividades DROP CONSTRAINT IF EXISTS atividades_alvo_tipo_check;
ALTER TABLE crm.atividades DROP CONSTRAINT IF EXISTS atividades_tipo_check;
ALTER TABLE crm.atividades ADD CONSTRAINT atividades_alvo_tipo_check CHECK (alvo_tipo = 'cliente');
ALTER TABLE crm.atividades ADD CONSTRAINT atividades_tipo_check CHECK (tipo IN ('comentario', 'nota', 'tarefa'));
ALTER TABLE crm.atividades DROP CONSTRAINT IF EXISTS atividades_cliente_fk;
ALTER TABLE crm.atividades ADD CONSTRAINT atividades_cliente_fk
    FOREIGN KEY (alvo_id) REFERENCES crm.clientes (codigo) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS atividades_alvo ON crm.atividades (alvo_tipo, alvo_id, em DESC);
CREATE INDEX IF NOT EXISTS atividades_tarefas ON crm.atividades (responsavel_id, prazo) WHERE tipo = 'tarefa';

-- ------------------------------------------------------------- internas
-- Campo de texto vindo do formulário: chave ausente = mantém o valor atual; vazio = apaga
CREATE OR REPLACE FUNCTION crm._f_txt(p JSONB, p_campo TEXT, p_max INTEGER, p_atual TEXT) RETURNS TEXT
LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE v TEXT;
BEGIN
    IF NOT p ? p_campo THEN RETURN p_atual; END IF;
    v := nullif(btrim(p->>p_campo), '');
    IF length(v) > p_max THEN
        PERFORM crm._erro(format('O campo "%s" passou do tamanho permitido.', p_campo));
    END IF;
    RETURN v;
END $$;

-- Usuário logado que pode abrir clientes (as mesmas telas da ficha)
CREATE FUNCTION crm._atividades_usuario() RETURNS crm.usuarios
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_u crm.usuarios := crm._usuario_atual();
BEGIN
    IF NOT (crm._telas(v_u) && ARRAY['carteira', 'oportunidades', 'contatos', 'campanhas', 'ultimas', 'dashboard']) THEN
        PERFORM crm._erro('Você não tem acesso a clientes.');
    END IF;
    RETURN v_u;
END $$;

-- ------------------------------------------------------------- funções da web
-- Quem pode ser responsável por uma tarefa: o gestor escolhe qualquer pessoa ativa; o vendedor, só ele mesmo
CREATE FUNCTION crm.atividades_opcoes() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_u crm.usuarios := crm._atividades_usuario();
BEGIN
    RETURN jsonb_build_object(
        'eu', v_u.id,
        'gestor', v_u.perfil = 'gestor',
        'usuarios', coalesce((
            SELECT jsonb_agg(jsonb_build_object('id', u.id, 'nome', u.nome) ORDER BY u.nome)
              FROM crm.usuarios u
             WHERE u.ativo AND u.login <> 'admin' AND (v_u.perfil = 'gestor' OR u.id = v_u.id)), '[]'));
END $$;

-- Comentários, notas e tarefas do cliente, do mais novo para o mais antigo
CREATE FUNCTION crm.atividades_listar(p_codigo BIGINT) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._atividades_usuario();
    c crm.clientes := crm._cliente(v_u, p_codigo);
BEGIN
    RETURN coalesce((
        SELECT jsonb_agg(to_jsonb(a) || jsonb_build_object(
                   'responsavel', (SELECT nome FROM crm.usuarios WHERE id = a.responsavel_id),
                   'pode_editar', v_u.perfil = 'gestor' OR a.usuario_id = v_u.id OR a.responsavel_id = v_u.id,
                   'pode_excluir', v_u.perfil = 'gestor' OR a.usuario_id = v_u.id)
               ORDER BY a.em DESC, a.id DESC)
          FROM crm.atividades a
         WHERE a.alvo_tipo = 'cliente' AND a.alvo_id = c.codigo), '[]');
END $$;

-- p_id NULL = novo (p_dados.tipo: 'comentario' | 'nota' | 'tarefa'); senão altera
CREATE FUNCTION crm.atividade_salvar(p_codigo BIGINT, p_id BIGINT, p_dados JSONB) RETURNS BIGINT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._atividades_usuario();
    c crm.clientes := crm._cliente(v_u, p_codigo);
    a crm.atividades;
BEGIN
    IF p_id IS NULL THEN
        a.tipo := p_dados->>'tipo';
        IF a.tipo IS NULL OR a.tipo NOT IN ('comentario', 'nota', 'tarefa') THEN
            PERFORM crm._erro('Tipo de registro inválido.');
        END IF;
        IF a.tipo = 'tarefa' THEN
            a.situacao := 'A fazer';
            a.prioridade := 'Média';
            a.responsavel_id := v_u.id;
        END IF;
    ELSE
        SELECT * INTO a FROM crm.atividades
         WHERE id = p_id AND alvo_tipo = 'cliente' AND alvo_id = c.codigo FOR UPDATE;
        IF NOT FOUND THEN PERFORM crm._erro('Registro não encontrado.'); END IF;
        IF NOT (v_u.perfil = 'gestor' OR a.usuario_id = v_u.id OR a.responsavel_id = v_u.id) THEN
            PERFORM crm._erro('Só quem escreveu ou o gestor pode alterar.');
        END IF;
    END IF;
    a.titulo := crm._f_txt(p_dados, 'titulo', 200, a.titulo);
    a.texto := crm._f_txt(p_dados, 'texto', 8000, a.texto);
    IF a.tipo = 'comentario' AND a.texto IS NULL THEN PERFORM crm._erro('Escreva o comentário.'); END IF;
    IF a.tipo IN ('nota', 'tarefa') AND a.titulo IS NULL THEN PERFORM crm._erro('Informe o título.'); END IF;
    IF a.tipo = 'tarefa' THEN
        IF p_dados ? 'prazo' THEN a.prazo := nullif(p_dados->>'prazo', '')::DATE; END IF;
        a.prioridade := coalesce(crm._f_txt(p_dados, 'prioridade', 10, a.prioridade), 'Média');
        a.situacao := coalesce(crm._f_txt(p_dados, 'situacao', 20, a.situacao), 'A fazer');
        IF a.prioridade NOT IN ('Baixa', 'Média', 'Alta') THEN PERFORM crm._erro('Prioridade inválida.'); END IF;
        IF a.situacao NOT IN ('A fazer', 'Em andamento', 'Concluída', 'Cancelada') THEN
            PERFORM crm._erro('Situação inválida.');
        END IF;
        IF p_dados ? 'responsavel_id' THEN
            a.responsavel_id := coalesce(nullif(p_dados->>'responsavel_id', '')::BIGINT, v_u.id);
            IF a.responsavel_id <> v_u.id AND v_u.perfil <> 'gestor' THEN
                PERFORM crm._erro('Só o gestor pode dar tarefa para outra pessoa.');
            END IF;
            IF NOT EXISTS (SELECT 1 FROM crm.usuarios WHERE id = a.responsavel_id AND ativo AND login <> 'admin') THEN
                PERFORM crm._erro('Responsável não encontrado.');
            END IF;
        END IF;
    END IF;
    IF p_id IS NULL THEN
        INSERT INTO crm.atividades (alvo_tipo, alvo_id, tipo, titulo, texto, prazo, prioridade, situacao,
                                    responsavel_id, usuario_id, autor)
        VALUES ('cliente', c.codigo, a.tipo, a.titulo, a.texto, a.prazo, a.prioridade, a.situacao, a.responsavel_id,
                v_u.id, crm._autor(v_u))
        RETURNING id INTO a.id;
    ELSE
        UPDATE crm.atividades SET titulo = a.titulo, texto = a.texto, prazo = a.prazo, prioridade = a.prioridade,
               situacao = a.situacao, responsavel_id = a.responsavel_id, editado_em = now()
         WHERE id = a.id;
    END IF;
    RETURN a.id;
END $$;

CREATE FUNCTION crm.atividade_excluir(p_id BIGINT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._atividades_usuario();
    a crm.atividades;
BEGIN
    SELECT * INTO a FROM crm.atividades WHERE id = p_id FOR UPDATE;
    IF NOT FOUND THEN PERFORM crm._erro('Registro não encontrado.'); END IF;
    PERFORM crm._cliente(v_u, a.alvo_id);
    IF NOT (v_u.perfil = 'gestor' OR a.usuario_id = v_u.id) THEN
        PERFORM crm._erro('Só quem escreveu ou o gestor pode excluir.');
    END IF;
    DELETE FROM crm.atividades WHERE id = a.id;
END $$;

-- ------------------------------------------------------------- permissões
REVOKE ALL ON TABLE crm.atividades FROM PUBLIC, crm_app, crm_servico;
REVOKE ALL ON FUNCTION crm._f_txt(JSONB, TEXT, INTEGER, TEXT), crm._atividades_usuario()
    FROM PUBLIC, crm_app, crm_servico;
GRANT EXECUTE ON FUNCTION crm.atividades_opcoes(), crm.atividades_listar(BIGINT),
    crm.atividade_salvar(BIGINT, BIGINT, JSONB), crm.atividade_excluir(BIGINT)
    TO crm_app;
