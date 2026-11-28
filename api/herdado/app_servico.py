"""Serviço do CRM: consultas SPC e sincronização com o ERP.

Fica no servidor da empresa — é o ÚNICO lugar com as credenciais do SPC e do ERP.
O app dos vendedores envia o token da sessão; o serviço confere no banco
(papel crm_servico) quem é a pessoa e o que ela pode fazer.

  POST /spc/consulta   consulta SPC (vendedor autorizado ou gestor)
  POST /sync           "Sincronizar agora" (só gestor)
  Sincronização automática a cada SYNC_INTERVALO_MIN minutos (padrão 30; 0 = desliga).

Rodar:  uvicorn app_servico:app --host 0.0.0.0 --port 8000
        (sempre atrás de HTTPS — ver LEIA-ME.md desta pasta)
"""
import json
import logging
import os
import re
import ssl
import sys
import threading
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

import pg8000.native as pg
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

PASTA = Path(__file__).parent
if not (PASTA / "sincronizador.py").exists():  # rodando da pasta do projeto (fora do Docker)
    sys.path.insert(0, str(PASTA.parent))
import sincronizador  # noqa: E402
import spc_cliente  # noqa: E402

log = logging.getLogger("crm.servico")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


# ---------------------------------------------------------------- configuração
def carregar_config() -> dict:
    cfg = sincronizador.ler_env(Path(os.getenv("SERVICO_ENV", PASTA / "servico.env")))
    cfg.setdefault("CA_CERT", str(PASTA / "ca.pem"))
    return cfg


CFG = carregar_config()
SPC = spc_cliente.criar(CFG)
CA = Path(CFG["CA_CERT"])
TOKEN_RE = re.compile(r"^[0-9a-f]{64}$")


def conectar():
    u = urlparse(CFG["DATABASE_URL"])
    ctx = ssl.create_default_context(cafile=str(CA))
    return pg.Connection(user=unquote(u.username), password=unquote(u.password), host=u.hostname,
                         port=u.port or 5432, database=u.path.lstrip("/") or "defaultdb",
                         ssl_context=ctx, timeout=20, application_name="crm_servico")


# ---------------------------------------------------------------- API
app = FastAPI(title="CRM - Serviço de consultas", docs_url=None, redoc_url=None, openapi_url=None)


class Pedido(BaseModel):
    cliente_codigo: int
    cpf: str = Field(max_length=20)
    motivo: str = Field(min_length=3, max_length=200)


def _erro_banco(e: pg.DatabaseError):
    info = e.args[0] if e.args and isinstance(e.args[0], dict) else {}
    if info.get("C") == "CRM01":
        return HTTPException(400, info.get("M"))
    if info.get("C") == "CRM02":
        return HTTPException(401, info.get("M"))
    log.error("erro de banco: %s", info.get("M", e))
    return HTTPException(500, "Erro interno do serviço.")


def _token(authorization):
    token = (authorization or "").removeprefix("Bearer ").strip()
    if not TOKEN_RE.match(token):
        raise HTTPException(401, "Sessão não iniciada. Entre novamente.")
    return token


# ---------------------------------------------------------------- sincronização
_sync_trava = threading.Lock()


def _sincronizar(origem):
    if not _sync_trava.acquire(blocking=False):
        log.info("sincronização (%s) ignorada: já existe uma rodando", origem)
        return
    try:
        log.info("sincronização (%s) começando", origem)
        sincronizador.sincronizar(CFG)
    except Exception as e:  # noqa: BLE001 — fica registrado em crm.sincronizacoes
        log.error("sincronização (%s) falhou: %s", origem, e)
    finally:
        _sync_trava.release()


def _sync_automatico():
    minutos = int(CFG.get("SYNC_INTERVALO_MIN") or 30)
    if minutos <= 0:
        log.info("sincronização automática desligada (SYNC_INTERVALO_MIN=0)")
        return
    time.sleep(20)
    while True:
        _sincronizar("automática")
        time.sleep(minutos * 60)


if os.getenv("CRM_SEM_SYNC_AUTOMATICO") != "1":
    threading.Thread(target=_sync_automatico, daemon=True, name="sync-automatico").start()


@app.post("/sync")
def sincronizar_agora(authorization: str | None = Header(default=None)):
    token = _token(authorization)
    try:
        conn = conectar()
    except Exception as e:  # noqa: BLE001
        log.error("sem conexão com o banco: %s", e)
        raise HTTPException(503, "Serviço sem acesso ao banco. Tente de novo em instantes.")
    try:
        conn.run("SELECT set_config('crm.token', :t, false)", t=token)
        conn.run("SELECT crm.sync_autorizar()")  # só o gestor
    except pg.DatabaseError as e:
        raise _erro_banco(e) from e
    finally:
        conn.close()
    if _sync_trava.locked():
        return {"iniciada": False, "mensagem": "Já existe uma sincronização em andamento."}
    threading.Thread(target=_sincronizar, args=("gestor",), daemon=True).start()
    return {"iniciada": True}


@app.get("/saude")
def saude():
    try:
        conn = conectar()
        conn.run("SELECT 1")
        conn.close()
        banco = "ok"
    except Exception as e:  # noqa: BLE001
        log.error("saude: banco indisponível: %s", e)
        banco = "indisponível"
    return {"servico": "ok", "banco": banco, "spc": "simulado" if SPC.simulado else "real",
            "erp": (CFG.get("ERP_MODO") or "simulado"), "sincronizando": _sync_trava.locked()}


@app.post("/spc/consulta")
def consultar_spc(pedido: Pedido, authorization: str | None = Header(default=None)):
    token = _token(authorization)
    cpf = re.sub(r"\D", "", pedido.cpf)
    try:
        conn = conectar()
    except Exception as e:  # noqa: BLE001
        log.error("sem conexão com o banco: %s", e)
        raise HTTPException(503, "Serviço sem acesso ao banco. Tente de novo em instantes.")
    try:
        conn.run("SELECT set_config('crm.token', :t, false)", t=token)
        ini = conn.run("SELECT crm.spc_iniciar(:c, :cpf, :m)", c=pedido.cliente_codigo, cpf=cpf,
                       m=pedido.motivo)[0][0]
        if ini["pronto"]:
            log.info("consulta %s: reaproveitada (cache)", ini["resultado"]["consulta_id"])
            return ini["resultado"]
        cid = ini["consulta_id"]
        try:
            res = SPC.consultar(cpf)
        except spc_cliente.ErroSPC as e:
            res = {"erro": str(e)}
        except Exception as e:  # noqa: BLE001 — SPC fora do ar, timeout...
            log.error("consulta %s: falha no SPC: %s", cid, e)
            res = {"erro": "SPC indisponível no momento. Tente mais tarde."}
        custo = 0 if "erro" in res else getattr(SPC, "custo", 0)
        out = conn.run("SELECT crm.spc_concluir(:i, CAST(:r AS JSONB), :s, :c)", i=cid,
                       r=json.dumps(res), s=SPC.simulado, c=custo)[0][0]
        log.info("consulta %s: %s (%s)", cid, out["status"], out["origem"])
        if out["status"] == "erro":
            raise HTTPException(502, out["erro"])
        return out
    except pg.DatabaseError as e:
        raise _erro_banco(e) from e
    finally:
        conn.close()
