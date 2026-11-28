-- =====================================================================
-- 012 - Versões do app (atualização automática)
--
--   * O admin publica uma versão nova com publicar_versao.bat: número,
--     endereço https do instalador (no servidor do serviço), impressão
--     digital SHA-256 do arquivo, tamanho, notas e se é obrigatória.
--   * O app consulta crm.app_versao_atual() ao abrir (antes do login
--     também) e, se houver versão mais nova, oferece "Atualizar agora".
--     Antes de instalar, confere tamanho e SHA-256 do arquivo baixado.
-- =====================================================================

CREATE TABLE crm.versoes_app (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    versao         TEXT        NOT NULL UNIQUE CHECK (versao ~ '^[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}$'),
    url            TEXT        NOT NULL CHECK (url ~ '^https://[^\s]+$' AND length(url) <= 500),
    sha256         TEXT        NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    tamanho        BIGINT      NOT NULL CHECK (tamanho BETWEEN 1 AND 1073741824),
    notas          TEXT        CHECK (length(notas) <= 4000),
    obrigatoria    BOOLEAN     NOT NULL DEFAULT FALSE,
    ativa          BOOLEAN     NOT NULL DEFAULT TRUE,   -- FALSE = retirada (ninguém mais recebe)
    publicada_em   TIMESTAMPTZ NOT NULL DEFAULT now(),
    publicada_por  BIGINT      REFERENCES crm.usuarios (id)
);

CREATE FUNCTION crm._versao_num(p TEXT) RETURNS INTEGER[]
LANGUAGE sql IMMUTABLE AS $$
    SELECT string_to_array(p, '.')::INTEGER[]
$$;

-- Versão mais nova publicada (não precisa de login: o app confere já na tela de entrada).
-- 'minima' = a maior versão OBRIGATÓRIA: quem estiver abaixo dela tem que atualizar.
CREATE FUNCTION crm.app_versao_atual() RETURNS JSONB
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
    SELECT jsonb_build_object(
               'versao', v.versao, 'url', v.url, 'sha256', v.sha256, 'tamanho', v.tamanho,
               'notas', v.notas, 'publicada_em', v.publicada_em,
               'minima', (SELECT o.versao FROM crm.versoes_app o WHERE o.ativa AND o.obrigatoria
                           ORDER BY crm._versao_num(o.versao) DESC LIMIT 1))
      FROM crm.versoes_app v
     WHERE v.ativa
     ORDER BY crm._versao_num(v.versao) DESC
     LIMIT 1   -- nenhuma publicada: devolve NULL
$$;

-- Publica (ou corrige, se o número já existe) uma versão. Só o admin.
-- p_dados: {versao, url, sha256, tamanho, notas, obrigatoria}
CREATE FUNCTION crm.app_versao_publicar(p_dados JSONB) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_g crm.usuarios := crm._exigir_tela('usuarios');   -- tela só da conta admin
    v_versao TEXT := btrim(coalesce(p_dados->>'versao', ''));
    v_url TEXT := btrim(coalesce(p_dados->>'url', ''));
    v_sha TEXT := lower(btrim(coalesce(p_dados->>'sha256', '')));
BEGIN
    IF v_versao !~ '^[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}$' THEN
        PERFORM crm._erro('Versão inválida (use MAIOR.MENOR.CORREÇÃO, ex.: 2.1.0).');
    END IF;
    IF v_url !~ '^https://[^\s]+$' THEN PERFORM crm._erro('O endereço do instalador precisa ser https://'); END IF;
    IF v_sha !~ '^[0-9a-f]{64}$' THEN PERFORM crm._erro('Impressão digital (SHA-256) inválida.'); END IF;
    INSERT INTO crm.versoes_app (versao, url, sha256, tamanho, notas, obrigatoria, publicada_por)
    VALUES (v_versao, v_url, v_sha, (p_dados->>'tamanho')::BIGINT, nullif(btrim(coalesce(p_dados->>'notas', '')), ''),
            coalesce((p_dados->>'obrigatoria')::BOOLEAN, FALSE), v_g.id)
    ON CONFLICT (versao) DO UPDATE SET url = EXCLUDED.url, sha256 = EXCLUDED.sha256, tamanho = EXCLUDED.tamanho,
           notas = EXCLUDED.notas, obrigatoria = EXCLUDED.obrigatoria, ativa = TRUE,
           publicada_em = now(), publicada_por = EXCLUDED.publicada_por;
    PERFORM crm._auditar(v_g.id, v_g.login, 'versao_publicada',
                         jsonb_build_object('versao', v_versao, 'url', v_url, 'obrigatoria',
                                            coalesce((p_dados->>'obrigatoria')::BOOLEAN, FALSE)));
    RETURN crm.app_versao_atual();
END $$;

-- Retira uma versão com problema (os PCs voltam a ver a anterior como a mais nova). Só o admin.
CREATE FUNCTION crm.app_versao_retirar(p_versao TEXT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE v_g crm.usuarios := crm._exigir_tela('usuarios');
BEGIN
    UPDATE crm.versoes_app SET ativa = FALSE WHERE versao = btrim(p_versao);
    IF NOT FOUND THEN PERFORM crm._erro('Versão não encontrada.'); END IF;
    PERFORM crm._auditar(v_g.id, v_g.login, 'versao_retirada', jsonb_build_object('versao', p_versao));
END $$;

REVOKE ALL ON TABLE crm.versoes_app FROM PUBLIC, crm_app, crm_servico;
REVOKE ALL ON FUNCTION crm._versao_num(TEXT) FROM PUBLIC, crm_app, crm_servico;
GRANT EXECUTE ON FUNCTION crm.app_versao_atual(), crm.app_versao_publicar(JSONB), crm.app_versao_retirar(TEXT)
TO crm_app;
