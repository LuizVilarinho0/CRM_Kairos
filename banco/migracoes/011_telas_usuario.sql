-- =====================================================================
-- 011 - Telas por usuário (ajuste em cima do perfil) e SPC por usuário
--
--   * O perfil continua sendo o padrão. Em cada usuário o admin pode
--     LIBERAR telas que o perfil não tem (telas_mais) ou TIRAR telas que
--     o perfil tem (telas_menos). O resto acompanha o perfil: mudou o
--     perfil, muda para todos, menos nas telas ajustadas no usuário.
--   * "Consulta SPC" (consultar CPF na ficha) passa a ser por usuário
--     também nos perfis de gestão (antes era sempre liberado). Quem já
--     consultava continua liberado; o admin sempre pode.
-- =====================================================================

ALTER TABLE crm.usuarios
    ADD COLUMN telas_mais  TEXT[] NOT NULL DEFAULT '{}',
    ADD COLUMN telas_menos TEXT[] NOT NULL DEFAULT '{}';

-- ------------------------------------------------------------- telas efetivas = perfil + liberadas - tiradas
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

-- ------------------------------------------------------------- SPC por usuário
UPDATE crm.usuarios SET pode_consultar_spc = TRUE WHERE perfil = 'gestor' AND login <> 'admin';

CREATE OR REPLACE FUNCTION crm._pode_spc(v_u crm.usuarios) RETURNS BOOLEAN
LANGUAGE sql STABLE AS $$
    SELECT v_u.ativo AND (v_u.login = 'admin' OR v_u.pode_consultar_spc)
$$;

CREATE OR REPLACE FUNCTION crm.usuario_definir_spc(p_id BIGINT, p_pode BOOLEAN) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_g crm.usuarios := crm._exigir_tela('usuarios');
BEGIN
    UPDATE crm.usuarios SET pode_consultar_spc = p_pode WHERE id = p_id AND login <> 'admin';
    IF NOT FOUND THEN PERFORM crm._erro('O administrador sempre pode consultar o SPC.'); END IF;
    PERFORM crm._auditar(v_g.id, v_g.login, CASE WHEN p_pode THEN 'spc_autorizado' ELSE 'spc_desautorizado' END,
                         jsonb_build_object('id', p_id));
END $$;

-- ------------------------------------------------------------- JSON do usuário (com os ajustes)
CREATE OR REPLACE FUNCTION crm._json_usuario(v_u crm.usuarios) RETURNS JSONB
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT jsonb_build_object('id', v_u.id, 'login', v_u.login, 'nome', v_u.nome,
                              'perfil', v_u.perfil, 'trocar_senha', v_u.trocar_senha,
                              'pode_consultar_spc', crm._pode_spc(v_u),
                              'vendedor_id', v_u.vendedor_id,
                              'vendedor_ativo', v_u.perfil = 'gestor' OR EXISTS (
                                  SELECT 1 FROM crm.vendedores WHERE id = v_u.vendedor_id AND ativo),
                              'telas', to_jsonb(crm._telas(v_u)),
                              'telas_mais', to_jsonb(v_u.telas_mais),
                              'telas_menos', to_jsonb(v_u.telas_menos),
                              'admin', v_u.login = 'admin',
                              'perfil_id', v_u.perfil_id,
                              'nome_perfil', crm._nome_perfil(v_u),
                              'cor_perfil', crm._cor_perfil(v_u),
                              'foto', encode(v_u.foto, 'base64'))
$$;

CREATE OR REPLACE FUNCTION crm.usuarios_listar() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    PERFORM crm._exigir_tela('usuarios');
    RETURN coalesce((
        SELECT jsonb_agg(jsonb_build_object(
                   'id', u.id, 'login', u.login, 'nome', u.nome, 'perfil', u.perfil, 'ativo', u.ativo,
                   'trocar_senha', u.trocar_senha,
                   'bloqueado', coalesce(u.bloqueado_ate > now(), FALSE),
                   'ultimo_acesso', u.ultimo_acesso,
                   'pode_consultar_spc', u.login = 'admin' OR u.pode_consultar_spc,
                   'vendedor_id', u.vendedor_id,
                   'vendedor', v.nome,
                   'vendedor_ativo', u.perfil = 'gestor' OR coalesce(v.ativo, FALSE),
                   'telas', to_jsonb(crm._telas(u)),
                   'telas_mais', to_jsonb(u.telas_mais),
                   'telas_menos', to_jsonb(u.telas_menos),
                   'admin', u.login = 'admin',
                   'perfil_id', u.perfil_id,
                   'nome_perfil', crm._nome_perfil(u),
                   'cor_perfil', crm._cor_perfil(u),
                   'foto', encode(u.foto, 'base64'))
               ORDER BY u.login <> 'admin', u.perfil, u.nome)
          FROM crm.usuarios u LEFT JOIN crm.vendedores v ON v.id = u.vendedor_id), '[]'::JSONB);
END $$;

-- ------------------------------------------------------------- cadastro: telas e SPC no mesmo salvar
-- p_dados: {nome, login, perfil_id, vendedor_id, senha (novo),
--           telas: [telas marcadas no usuário] (opcional; sem a chave, mantém os ajustes),
--           pode_consultar_spc: bool (opcional; sem a chave, mantém)}
CREATE OR REPLACE FUNCTION crm.usuario_salvar(p_id BIGINT, p_dados JSONB) RETURNS BIGINT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_g crm.usuarios := crm._exigir_tela('usuarios');
    v_atual crm.usuarios;
    v_p crm.perfis;
    v_nome TEXT := btrim(coalesce(p_dados->>'nome', ''));
    v_login TEXT := lower(btrim(coalesce(p_dados->>'login', '')));
    v_vend BIGINT := nullif(p_dados->>'vendedor_id', '')::BIGINT;
    v_permitidas TEXT[];
    v_base TEXT[];
    v_marcadas TEXT[];
    v_mais TEXT[];
    v_menos TEXT[];
    v_spc BOOLEAN;
    v_id BIGINT;
BEGIN
    IF v_nome = '' OR length(v_nome) > 100 THEN
        PERFORM crm._erro('Informe o nome (até 100 caracteres).');
    END IF;

    IF p_id IS NOT NULL THEN
        SELECT * INTO v_atual FROM crm.usuarios WHERE id = p_id FOR UPDATE;
        IF NOT FOUND THEN PERFORM crm._erro('Usuário não encontrado.'); END IF;
        -- o admin e a própria conta: só o nome muda (ninguém tira o próprio acesso sem querer)
        IF v_atual.login = 'admin' OR v_atual.id = v_g.id THEN
            UPDATE crm.usuarios SET nome = v_nome WHERE id = p_id;
            PERFORM crm._auditar(v_g.id, v_g.login, 'usuario_alterado', jsonb_build_object('id', p_id, 'nome', v_nome));
            RETURN p_id;
        END IF;
    END IF;

    SELECT * INTO v_p FROM crm.perfis WHERE id = nullif(p_dados->>'perfil_id', '')::BIGINT;
    IF NOT FOUND THEN
        PERFORM crm._erro('Escolha o perfil do usuário.');
    END IF;
    IF v_p.sistema = 'admin' THEN
        PERFORM crm._erro('O perfil Administrador é só da conta admin.');
    END IF;
    IF v_login !~ '^[a-z0-9._-]{3,50}$' THEN
        PERFORM crm._erro('Usuário (login) inválido: 3 a 50 caracteres entre letras sem acento, números, ponto, hífen ou _.');
    END IF;
    IF EXISTS (SELECT 1 FROM crm.usuarios WHERE login = v_login AND id IS DISTINCT FROM p_id) THEN
        PERFORM crm._erro(format('O usuário (login) "%s" já existe.', v_login));
    END IF;

    IF v_p.tipo = 'vendedor' THEN
        IF v_vend IS NULL OR NOT EXISTS (SELECT 1 FROM crm.vendedores
                                          WHERE id = v_vend AND (ativo OR v_vend = v_atual.vendedor_id)) THEN
            PERFORM crm._erro('Escolha a carteira (vendedor do ERP) deste usuário.');
        END IF;
        IF EXISTS (SELECT 1 FROM crm.usuarios WHERE perfil = 'vendedor' AND vendedor_id = v_vend
                                                  AND id IS DISTINCT FROM p_id) THEN
            PERFORM crm._erro(format('A carteira de %s já está ligada a outro usuário.',
                                     (SELECT nome FROM crm.vendedores WHERE id = v_vend)));
        END IF;
    ELSE
        v_vend := NULL;
    END IF;

    -- telas: guarda só a diferença para o perfil (o resto continua acompanhando o perfil)
    IF jsonb_typeof(p_dados->'telas') = 'array' THEN
        v_permitidas := crm._telas_do_perfil(v_p.tipo);
        v_marcadas := ARRAY(SELECT DISTINCT x FROM jsonb_array_elements_text(p_dados->'telas') AS x
                             WHERE x = ANY (v_permitidas));
        IF cardinality(v_marcadas) = 0 THEN
            PERFORM crm._erro('Marque pelo menos uma tela para o usuário.');
        END IF;
        v_base := ARRAY(SELECT t FROM unnest(v_permitidas) AS t WHERE t = ANY (v_p.telas));
        v_mais := ARRAY(SELECT t FROM unnest(v_permitidas) AS t WHERE t = ANY (v_marcadas) AND NOT t = ANY (v_base));
        v_menos := ARRAY(SELECT t FROM unnest(v_base) AS t WHERE NOT t = ANY (v_marcadas));
    ELSE
        v_mais := coalesce(v_atual.telas_mais, '{}');
        v_menos := coalesce(v_atual.telas_menos, '{}');
    END IF;
    v_spc := CASE WHEN jsonb_typeof(p_dados->'pode_consultar_spc') = 'boolean'
                  THEN (p_dados->>'pode_consultar_spc')::BOOLEAN
                  ELSE coalesce(v_atual.pode_consultar_spc, FALSE) END;

    IF p_id IS NULL THEN
        PERFORM crm._validar_senha(p_dados->>'senha');
        INSERT INTO crm.usuarios (login, nome, perfil, perfil_id, senha_hash, criado_por, vendedor_id,
                                  telas_mais, telas_menos, pode_consultar_spc)
        VALUES (v_login, v_nome, v_p.tipo, v_p.id, crm._hash_senha(p_dados->>'senha'), v_g.id, v_vend,
                v_mais, v_menos, v_spc)
        RETURNING id INTO v_id;
        PERFORM crm._auditar(v_g.id, v_g.login, 'usuario_criado',
                             jsonb_build_object('id', v_id, 'login', v_login, 'nome', v_nome, 'perfil', v_p.nome,
                                                'vendedor_id', v_vend, 'telas_mais', v_mais,
                                                'telas_menos', v_menos, 'spc', v_spc));
        RETURN v_id;
    END IF;

    UPDATE crm.usuarios SET nome = v_nome, login = v_login, perfil = v_p.tipo, perfil_id = v_p.id,
           vendedor_id = v_vend, telas_mais = v_mais, telas_menos = v_menos, pode_consultar_spc = v_spc
     WHERE id = p_id;
    -- mudou login, perfil ou carteira: a pessoa entra de novo. Só telas/SPC: o app dela se atualiza sozinho.
    IF v_login <> v_atual.login OR v_p.id IS DISTINCT FROM v_atual.perfil_id
       OR v_vend IS DISTINCT FROM v_atual.vendedor_id THEN
        PERFORM crm._encerrar_sessoes(p_id);
    END IF;
    PERFORM crm._auditar(v_g.id, v_g.login, 'usuario_alterado',
                         jsonb_build_object('id', p_id, 'login', v_login, 'nome', v_nome, 'perfil', v_p.nome,
                                            'vendedor_id', v_vend, 'telas_mais', v_mais,
                                            'telas_menos', v_menos, 'spc', v_spc));
    RETURN p_id;
END $$;
