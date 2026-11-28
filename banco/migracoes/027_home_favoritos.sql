-- =====================================================================
-- 027 - Home do site: atalhos favoritos de cada pessoa
--
--   A Home (tela de entrada do site) mostra um atalho para cada tela
--   liberada. A pessoa pode marcar alguns com a estrela: eles aparecem
--   primeiro, na ordem em que foram marcados, em qualquer computador ou
--   celular (por isso ficam no banco, e não no navegador).
--
--   crm.usuarios.atalhos_favoritos   chaves das telas (ex.: {dashboard,oportunidades})
--   crm.atalhos_favoritos()          os favoritos de quem está logado (só telas liberadas)
--   crm.atalhos_favoritos_definir()  grava a lista inteira (só telas liberadas, sem repetir)
-- =====================================================================

ALTER TABLE crm.usuarios ADD COLUMN IF NOT EXISTS atalhos_favoritos TEXT[] NOT NULL DEFAULT '{}';

CREATE FUNCTION crm.atalhos_favoritos() RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_telas TEXT[] := crm._telas(v_u);
BEGIN
    -- uma tela que deixou de ser liberada some dos favoritos (sem apagar: volta se for liberada de novo)
    RETURN coalesce((SELECT jsonb_agg(f ORDER BY o)
                       FROM unnest(v_u.atalhos_favoritos) WITH ORDINALITY AS x(f, o)
                      WHERE f = ANY (v_telas)), '[]'::JSONB);
END $$;

CREATE FUNCTION crm.atalhos_favoritos_definir(p_telas TEXT[]) RETURNS JSONB
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = crm, pg_temp AS $$
DECLARE
    v_u crm.usuarios := crm._usuario_atual();
    v_telas TEXT[] := crm._telas(v_u);
    v_lista TEXT[];
BEGIN
    IF coalesce(array_length(p_telas, 1), 0) > 50 THEN
        PERFORM crm._erro('Favoritos demais (máximo 50).');
    END IF;
    IF EXISTS (SELECT 1 FROM unnest(coalesce(p_telas, '{}')) AS f WHERE NOT f = ANY (v_telas)) THEN
        PERFORM crm._erro('Só dá para favoritar telas liberadas para você.');
    END IF;
    -- sem repetidos, mantendo a ordem em que vieram
    SELECT coalesce(array_agg(f ORDER BY o), '{}') INTO v_lista
      FROM (SELECT f, min(o) AS o FROM unnest(coalesce(p_telas, '{}')) WITH ORDINALITY AS x(f, o) GROUP BY f) s;
    UPDATE crm.usuarios SET atalhos_favoritos = v_lista WHERE id = v_u.id;
    RETURN to_jsonb(v_lista);
END $$;

GRANT EXECUTE ON FUNCTION crm.atalhos_favoritos() TO crm_app;
GRANT EXECUTE ON FUNCTION crm.atalhos_favoritos_definir(TEXT[]) TO crm_app;
