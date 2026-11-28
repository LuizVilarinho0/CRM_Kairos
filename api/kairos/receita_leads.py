"""Receita Federal (OpenCNPJ, gratuita) para os leads com CNPJ: a mesma consulta dos clientes.

- Depois de receber leads (OpenBot ou importação), a API consulta em segundo plano os que ainda não têm
  Receita (no máximo MAX_POR_VEZ; o resto fica para a próxima vez ou para a sincronização).
- O gestor pode consultar de novo pela ficha do lead (rota /leads/{id}/receita).
O banco grava e calcula o ramo pelo CNAE (crm._lead_receita_gravar).
"""
import json
import logging
import sys
import threading
import time

from herdado import regras

sys.modules.setdefault("regras", regras)   # herdado/receita.py faz "import regras" (como no programa desktop)
from herdado import receita  # noqa: E402

from .banco import ErroCRM, chamar  # noqa: E402

log = logging.getLogger("kairos.receita_leads")
MAX_POR_VEZ = 30
_rodando = threading.Lock()
LimiteAPI = receita.LimiteAPI


def consultar(cnpj: str) -> dict | None:
    """Dados normalizados; {'erro': ...} se a Receita não conhece o CNPJ; None se a OpenCNPJ estiver fora."""
    return receita.consultar(cnpj)


def consultar_pendentes(limite: int = MAX_POR_VEZ) -> dict:
    """Consulta os leads pendentes (roda em segundo plano depois de um envio). Uma rodada por vez."""
    if not _rodando.acquire(blocking=False):
        return {"ocupado": True}
    feitos = falhas = 0
    try:
        pend = chamar("leads_receita_pendentes", None, l=("INTEGER", limite)) or []
        for p in pend:
            try:
                dados = consultar(p["cnpj"])
            except LimiteAPI:
                break   # a OpenCNPJ pediu para esperar: o resto fica para depois
            if dados is None:
                falhas += 1
                if falhas >= 3:
                    break   # fora do ar
                continue
            chamar("lead_receita_salvar", None, i=("BIGINT", p["id"]), d=("JSONB", json.dumps(dados, ensure_ascii=False)))
            feitos += 1
            time.sleep(0.15)
        if pend:
            log.info("receita dos leads: %s de %s consultados", feitos, len(pend))
        return {"pendentes": len(pend), "consultados": feitos}
    except ErroCRM as e:   # banco sem a migração 024, por exemplo
        log.warning("receita dos leads não consultada: %s", e)
        return {"erro": str(e)}
    except Exception:  # noqa: BLE001 - em segundo plano: nunca derruba nada
        log.exception("receita dos leads: falha inesperada")
        return {"erro": "falha inesperada"}
    finally:
        _rodando.release()
