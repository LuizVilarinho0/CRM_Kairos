-- =====================================================================
-- 004 - Acessos por tela e cadastro de usuários com nome livre
--
--   * Cada usuário tem a lista de telas que pode abrir (usuarios.telas).
--     NULL = padrão do perfil. Os vendedores continuam com o padrão.
--   * O nome do usuário é livre. Quem liga o vendedor aos clientes dele é
--     a carteira (usuarios.vendedor_id), não o nome.
--   * Perfis: vendedor (vê só a carteira dele) e gestor (vê a empresa).
--   * A tela "usuarios" (cadastro e acessos) é exclusiva da conta admin:
--     nenhum outro usuário, nem gestor, consegue mudar acessos.
--     A conta admin sempre vê todas as telas e não pode ser restringida.
--   * As telas de gestão (usuarios, spc, metas) também são conferidas aqui
--     no servidor, não só escondidas no app.
-- =====================================================================

ALTER TABLE crm.usuarios ADD COLUMN telas TEXT[];   -- NULL = padrão do perfil

-- o nome deixa de ser a ligação com a carteira: a regra passa a ser 1 usuário por carteira
DROP INDEX IF EXISTS crm.usuarios_um_por_vendedor;
CREATE UNIQUE INDEX usuarios_um_por_carteira ON crm.usuarios (vendedor_id)
    WHERE perfil = 'vendedor' AND vendedor_id IS NOT NULL;

-- ------------------------------------------------------------- telas
-- Telas que cada perfil pode ter (na ordem do menu). Vendedor não tem as telas de gestão;
-- "usuarios" não está em perfil nenhum: só a conta admin tem (ver crm._telas).
CREATE FUNCTION crm._telas_do_perfil(p_perfil TEXT) RETURNS TEXT[]
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE WHEN p_perfil = 'gestor'
        THEN ARRAY['dashboard', 'relatorio', 'ultimas', 'carteira', 'oportunidades', 'campanhas', 'metas', 'spc']
        ELSE ARRAY['dashboard', 'relatorio', 'ultimas', 'carteira', 'oportunidades', 'campanhas'] END
$$;

-- Telas que o usuário vê: as escolhidas pelo admin (ou o padrão do perfil). O admin vê todas.
CREATE FUNCTION crm._telas(v_u crm.usuarios) RETURNS TEXT[]
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE WHEN v_u.login = 'admin'
                THEN ARRAY['dashboard', 'relatorio', 'ultimas', 'carteira', 'oportunidades', 'campanhas',
                           'metas', 'usuarios', 'spc']
                WHEN v_u.telas IS NULL THEN crm._telas_do_perfil(v_u.perfil)
                ELSE ARRAY(SELECT t.tela
                             FROM unnest(crm._telas_do_perfil(v_u.perfil)) WITH ORDINALITY AS t (tela, ordem)
                            WHERE t.tela = ANY (v_u.telas)
                            ORDER BY t.ordem) END
$$;

CREATE FUNCTION crm._exigir_tela(p_tela TEXT) RETURNS crm.usuarios
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_u crm.usuarios := crm._exigir_gestor();
BEGIN
    IF NOT p_tela = ANY (crm._telas(v_u)) THEN
        PERFORM crm._erro('Seu acesso não inclui esta tela. Fale com o administrador.');
    END IF;
    RETURN v_u;
END $$;

-- ------------------------------------------------------------- usuário logado
CREATE OR REPLACE FUNCTION crm._json_usuario(v_u crm.usuarios) RETURNS JSONB
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT jsonb_build_object('id', v_u.id, 'login', v_u.login, 'nome', v_u.nome,
                              'perfil', v_u.perfil, 'trocar_senha', v_u.trocar_senha,
                              'pode_consultar_spc', v_u.perfil = 'gestor' OR v_u.pode_consultar_spc,
                              'vendedor_id', v_u.vendedor_id,
                              'vendedor_ativo', v_u.perfil = 'gestor' OR EXISTS (
                                  SELECT 1 FROM crm.vendedores WHERE id = v_u.vendedor_id AND ativo),
                              'telas', to_jsonb(crm._telas(v_u)),
                              'admin', v_u.login = 'admin')
$$;

-- Nome que aparece no histórico: com mais de um gestor, cada um aparece com o próprio nome
CREATE OR REPLACE FUNCTION crm._autor(v_u crm.usuarios) RETURNS TEXT
LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE WHEN v_u.login = 'admin' THEN 'Gestor' ELSE v_u.nome END
$$;

-- ------------------------------------------------------------- administração de usuários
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
                   'pode_consultar_spc', u.perfil = 'gestor' OR u.pode_consultar_spc,
                   'vendedor_id', u.vendedor_id,
                   'vendedor', v.nome,
                   'vendedor_ativo', u.perfil = 'gestor' OR coalesce(v.ativo, FALSE),
                   'telas', to_jsonb(crm._telas(u)),
                   'telas_personalizadas', u.telas IS NOT NULL AND u.login <> 'admin',
                   'admin', u.login = 'admin')
               ORDER BY u.login <> 'admin', u.perfil, u.nome)
          FROM crm.usuarios u LEFT JOIN crm.vendedores v ON v.id = u.vendedor_id), '[]'::JSONB);
END $$;

-- Cria (p_id NULL) ou altera um usuário.
-- p_dados: {nome, login, perfil, vendedor_id, telas: [..] ou null (= padrão), senha (só ao criar)}
CREATE FUNCTION crm.usuario_salvar(p_id BIGINT, p_dados JSONB) RETURNS BIGINT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_g crm.usuarios := crm._exigir_tela('usuarios');
    v_atual crm.usuarios;
    v_nome TEXT := btrim(coalesce(p_dados->>'nome', ''));
    v_login TEXT := lower(btrim(coalesce(p_dados->>'login', '')));
    v_perfil TEXT := coalesce(p_dados->>'perfil', 'vendedor');
    v_vend BIGINT := nullif(p_dados->>'vendedor_id', '')::BIGINT;
    v_telas TEXT[];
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
            PERFORM crm._auditar(v_g.id, v_g.login, 'usuario_alterado',
                                 jsonb_build_object('id', p_id, 'nome', v_nome));
            RETURN p_id;
        END IF;
    END IF;

    IF v_perfil NOT IN ('gestor', 'vendedor') THEN
        PERFORM crm._erro('Perfil inválido.');
    END IF;
    IF v_login !~ '^[a-z0-9._-]{3,50}$' THEN
        PERFORM crm._erro('Usuário (login) inválido: 3 a 50 caracteres entre letras sem acento, números, ponto, hífen ou _.');
    END IF;
    IF EXISTS (SELECT 1 FROM crm.usuarios WHERE login = v_login AND id IS DISTINCT FROM p_id) THEN
        PERFORM crm._erro(format('O usuário (login) "%s" já existe.', v_login));
    END IF;

    IF jsonb_typeof(p_dados->'telas') = 'array' THEN
        v_telas := ARRAY(SELECT DISTINCT t FROM jsonb_array_elements_text(p_dados->'telas') t
                          WHERE t = ANY (crm._telas_do_perfil(v_perfil)));
        IF cardinality(v_telas) = 0 THEN
            PERFORM crm._erro('Marque pelo menos uma tela.');
        END IF;
        IF v_telas @> crm._telas_do_perfil(v_perfil) THEN
            v_telas := NULL;   -- todas marcadas = padrão do perfil
        END IF;
    END IF;

    IF v_perfil = 'vendedor' THEN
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

    IF p_id IS NULL THEN
        PERFORM crm._validar_senha(p_dados->>'senha');
        INSERT INTO crm.usuarios (login, nome, perfil, senha_hash, criado_por, vendedor_id, telas)
        VALUES (v_login, v_nome, v_perfil, crm._hash_senha(p_dados->>'senha'), v_g.id, v_vend, v_telas)
        RETURNING id INTO v_id;
        PERFORM crm._auditar(v_g.id, v_g.login, 'usuario_criado',
                             jsonb_build_object('id', v_id, 'login', v_login, 'nome', v_nome, 'perfil', v_perfil,
                                                'vendedor_id', v_vend, 'telas', v_telas));
        RETURN v_id;
    END IF;

    UPDATE crm.usuarios SET nome = v_nome, login = v_login, perfil = v_perfil, vendedor_id = v_vend,
           telas = v_telas,
           pode_consultar_spc = pode_consultar_spc AND v_perfil = 'vendedor'
     WHERE id = p_id;
    -- mudou o que a pessoa pode ver: ela entra de novo para o app montar o menu certo
    IF v_login <> v_atual.login OR v_perfil <> v_atual.perfil
       OR v_vend IS DISTINCT FROM v_atual.vendedor_id OR v_telas IS DISTINCT FROM v_atual.telas THEN
        PERFORM crm._encerrar_sessoes(p_id);
    END IF;
    PERFORM crm._auditar(v_g.id, v_g.login, 'usuario_alterado',
                         jsonb_build_object('id', p_id, 'login', v_login, 'nome', v_nome, 'perfil', v_perfil,
                                            'vendedor_id', v_vend, 'telas', v_telas));
    RETURN p_id;
END $$;

CREATE OR REPLACE FUNCTION crm.usuario_redefinir_senha(p_id BIGINT, p_senha TEXT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_g crm.usuarios := crm._exigir_tela('usuarios');
BEGIN
    PERFORM crm._validar_senha(p_senha);
    UPDATE crm.usuarios
       SET senha_hash = crm._hash_senha(p_senha), senha_alterada_em = now(),
           trocar_senha = (id <> v_g.id),  -- o usuário troca no próximo login
           tentativas_falhas = 0, bloqueado_ate = NULL
     WHERE id = p_id;
    IF NOT FOUND THEN PERFORM crm._erro('Usuário não encontrado.'); END IF;
    IF p_id <> v_g.id THEN PERFORM crm._encerrar_sessoes(p_id); END IF;
    PERFORM crm._auditar(v_g.id, v_g.login, 'senha_redefinida', jsonb_build_object('id', p_id));
END $$;

CREATE OR REPLACE FUNCTION crm.usuario_definir_ativo(p_id BIGINT, p_ativo BOOLEAN) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_g crm.usuarios := crm._exigir_tela('usuarios');
BEGIN
    UPDATE crm.usuarios SET ativo = p_ativo, tentativas_falhas = 0, bloqueado_ate = NULL
     WHERE id = p_id AND login <> 'admin' AND id <> v_g.id;
    IF NOT FOUND THEN
        PERFORM crm._erro('Não é possível desativar o administrador nem a sua própria conta.');
    END IF;
    IF NOT p_ativo THEN PERFORM crm._encerrar_sessoes(p_id); END IF;
    PERFORM crm._auditar(v_g.id, v_g.login, CASE WHEN p_ativo THEN 'usuario_reativado' ELSE 'usuario_desativado' END,
                         jsonb_build_object('id', p_id));
END $$;

CREATE OR REPLACE FUNCTION crm.usuario_definir_spc(p_id BIGINT, p_pode BOOLEAN) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_g crm.usuarios := crm._exigir_tela('usuarios');
BEGIN
    UPDATE crm.usuarios SET pode_consultar_spc = p_pode WHERE id = p_id AND perfil = 'vendedor';
    IF NOT FOUND THEN PERFORM crm._erro('Só é possível autorizar vendedores.'); END IF;
    PERFORM crm._auditar(v_g.id, v_g.login, CASE WHEN p_pode THEN 'spc_autorizado' ELSE 'spc_desautorizado' END,
                         jsonb_build_object('id', p_id));
END $$;

-- substituída por usuario_salvar
DROP FUNCTION crm.usuario_criar(TEXT, TEXT, TEXT);

-- ------------------------------------------------------------- outras telas de gestão
CREATE OR REPLACE FUNCTION crm.spc_relatorio(p_limite INTEGER DEFAULT 300) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
BEGIN
    PERFORM crm._exigir_tela('spc');
    RETURN jsonb_build_object(
        'usadas_mes', crm._spc_uso_mes(),
        'limite', crm._param('spc_limite_mensal'),
        'custo_mes', (SELECT coalesce(sum(custo), 0) FROM crm.spc_consultas
                       WHERE em >= date_trunc('month', now())),
        'consultas', coalesce((
            SELECT jsonb_agg(crm._spc_json(c) || jsonb_build_object(
                       'cliente_codigo', c.cliente_codigo, 'motivo', c.motivo, 'custo', c.custo,
                       'cpf', substr(c.cpf, 1, 3) || '.***.***-' || substr(c.cpf, 10, 2)) ORDER BY c.em DESC)
              FROM (SELECT * FROM crm.spc_consultas ORDER BY em DESC LIMIT p_limite) c), '[]'::JSONB));
END $$;

CREATE OR REPLACE FUNCTION crm.metas_listar(p_mes DATE) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_mes DATE := date_trunc('month', p_mes)::DATE;
BEGIN
    PERFORM crm._exigir_tela('metas');
    RETURN coalesce((
        SELECT jsonb_agg(jsonb_build_object(
                   'vendedor_id', v.id, 'nome', v.nome, 'meta', m.valor,
                   'meta_mes_anterior', (SELECT valor FROM crm.metas WHERE vendedor_id = v.id
                                          AND mes = (v_mes - INTERVAL '1 month')::DATE),
                   'realizado_mes', crm._realizado(v.id, FALSE, v_mes, (v_mes + INTERVAL '1 month - 1 day')::DATE),
                   'media_3m', round(crm._realizado(v.id, FALSE, (v_mes - INTERVAL '3 months')::DATE, v_mes - 1) / 3, 2))
               ORDER BY v.nome)
          FROM crm.vendedores v LEFT JOIN crm.metas m ON m.vendedor_id = v.id AND m.mes = v_mes
         WHERE v.ativo), '[]');
END $$;

CREATE OR REPLACE FUNCTION crm.meta_definir(p_vendedor_id BIGINT, p_mes DATE, p_valor NUMERIC) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_g crm.usuarios := crm._exigir_tela('metas');
    v_mes DATE := date_trunc('month', p_mes)::DATE;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM crm.vendedores WHERE id = p_vendedor_id AND ativo) THEN
        PERFORM crm._erro('Vendedor não encontrado.');
    END IF;
    IF p_valor IS NULL THEN
        DELETE FROM crm.metas WHERE vendedor_id = p_vendedor_id AND mes = v_mes;
    ELSIF p_valor < 0 OR p_valor > 999999999 THEN
        PERFORM crm._erro('Meta inválida.');
    ELSE
        INSERT INTO crm.metas (vendedor_id, mes, valor, definida_por) VALUES (p_vendedor_id, v_mes, p_valor, v_g.id)
        ON CONFLICT (vendedor_id, mes) DO UPDATE SET valor = EXCLUDED.valor, definida_por = v_g.id, definida_em = now();
    END IF;
    PERFORM crm._auditar(v_g.id, v_g.login, 'meta_definida',
                         jsonb_build_object('vendedor', p_vendedor_id, 'mes', v_mes, 'valor', p_valor));
END $$;

-- ------------------------------------------------------------- permissões
REVOKE ALL ON FUNCTION crm._telas_do_perfil(TEXT), crm._telas(crm.usuarios), crm._exigir_tela(TEXT)
    FROM PUBLIC, crm_app, crm_servico;
GRANT EXECUTE ON FUNCTION crm.usuario_salvar(BIGINT, JSONB) TO crm_app;
