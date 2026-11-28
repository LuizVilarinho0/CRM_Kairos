"""Sincronização ERP -> CRM (servidor PostgreSQL).

Roda no SERVIÇO (servico/, de tempos em tempos e no "Sincronizar agora" do gestor)
ou à mão no computador do gestor/TI:

    sincronizar.bat                      sincroniza uma vez
    sincronizar.bat --sem-receita        não consulta a Receita (mais rápido)
    sincronizar.bat --limpar-simulado    apaga as vendas de exemplo (ao ligar a API real)
    sincronizar.bat --loop 30            repete a cada 30 minutos

Usa o papel crm_servico (DATABASE_URL do servico/servico.env), o único que grava
vendas. Configuração do ERP no mesmo arquivo (ERP_MODO, ERP_URL...).
"""
import argparse
import json
import logging
import os
import ssl
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import unquote, urlparse

import pg8000.native as pg

import config
import receita
import regras
import erp

log = logging.getLogger("crm.sincronizacao")
LOTE = 400
RETOMAR_DIAS = 30        # busca de novo os documentos dos últimos N dias (mudança de situação)
HISTORICO_DIAS = 800     # primeira sincronização: ~2 anos


class ErroSync(Exception):
    pass


def ler_env(arq: Path) -> dict:
    cfg = {}
    if arq.exists():
        for linha in arq.read_text(encoding="utf-8").splitlines():
            linha = linha.strip()
            if linha and not linha.startswith("#") and "=" in linha:
                k, v = linha.split("=", 1)
                cfg[k.strip()] = v.strip()
    cfg.update({k: v for k, v in os.environ.items()
                if k.startswith(("SPC_", "ERP_", "SYNC_")) or k in ("DATABASE_URL", "CA_CERT", "CA_CERT_PEM")})
    return cfg


def contexto_tls(cfg: dict):
    """TLS verificado com o certificado do Aiven (CA_CERT_PEM, CA_CERT ou api/certificado/ca.pem).
    Sem TLS só num banco local de desenvolvimento (localhost com sslmode=disable)."""
    u = urlparse(cfg["DATABASE_URL"])
    if "sslmode=disable" in (u.query or ""):
        if u.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise ErroSync("sslmode=disable só é aceito para um banco local (localhost).")
        return None
    if (cfg.get("CA_CERT_PEM") or "").strip():
        return ssl.create_default_context(cadata=cfg["CA_CERT_PEM"].replace("\\n", "\n"))
    ca = Path(cfg.get("CA_CERT") or config.ARQ_SERVICO_ENV.parent / "ca.pem")
    if not ca.exists():
        ca = config.ARQ_CA
    return ssl.create_default_context(cafile=str(ca))


def conectar(cfg: dict) -> pg.Connection:
    if not cfg.get("DATABASE_URL"):
        raise ErroSync("DATABASE_URL (papel crm_servico) não configurado no servico.env.")
    u = urlparse(cfg["DATABASE_URL"])
    ctx = contexto_tls(cfg)
    return pg.Connection(user=unquote(u.username), password=unquote(u.password), host=u.hostname,
                         port=u.port or 5432, database=u.path.lstrip("/") or "defaultdb",
                         ssl_context=ctx, timeout=60, application_name="crm_sincronizacao")


def _chamar(conn, func, dados):
    return conn.run(f"SELECT crm.{func}(CAST(:d AS JSONB))", d=json.dumps(dados, ensure_ascii=False, default=str))[0][0]


def _lotes(itens, n=LOTE):
    lote = []
    for it in itens:
        lote.append(it)
        if len(lote) >= n:
            yield lote
            lote = []
    if lote:
        yield lote


def _preparar_cliente(c: dict) -> dict:
    doc = c.get("documento") or ""
    return c | {"tipo_doc": regras.tipo_documento(doc), "alertas": regras.alertas_cadastro(c["nome"], doc)}


def sincronizar(cfg: dict, com_receita=True, limpar_simulado=False, limite_receita=300, conn=None, fonte=None) -> dict:
    """Uma sincronização completa. `conn`/`fonte` prontas: usadas pelo script da demonstração (banco/popular_demo.py)."""
    fonte = fonte or erp.criar_fonte(cfg)
    propria = conn is None
    conn = conn or conectar(cfg)
    try:
        sid = conn.run("SELECT crm.sync_iniciar(:f)", f=fonte.nome)[0][0]
    except pg.DatabaseError as e:
        if propria:
            conn.close()
        info = e.args[0] if e.args and isinstance(e.args[0], dict) else {}
        raise ErroSync(info.get("M", str(e))) from e
    resumo = {"fonte": fonte.nome}
    t0 = time.time()
    try:
        if limpar_simulado:
            resumo["limpeza"] = conn.run("SELECT crm.sync_limpar_simulado()")[0][0]
            log.info("vendas simuladas apagadas: %s", resumo["limpeza"])
        resumo["vendedores"] = _chamar(conn, "sync_vendedores", fonte.vendedores())
        resumo["produtos"] = _chamar(conn, "sync_produtos", [p | {"origem": fonte.origem} for p in fonte.produtos()])
        clientes = [_preparar_cliente(c) for c in fonte.clientes()]
        novos = 0
        for lote in _lotes(clientes):
            novos += _chamar(conn, "sync_clientes", lote)["novos"]
        resumo["clientes"] = {"total": len(clientes), "novos": novos}
        log.info("clientes: %s (%s novos)", len(clientes), novos)

        ultima = conn.run("SELECT crm.sync_ultima_ok()")[0][0]
        desde = ((ultima.date() - timedelta(days=RETOMAR_DIAS)) if ultima and not limpar_simulado
                 else date.today() - timedelta(days=HISTORICO_DIAS))
        docs = ignorados = 0
        for lote in _lotes(d | {"origem": fonte.origem} for d in fonte.documentos(desde)):
            r = _chamar(conn, "sync_documentos", lote)
            docs += r["documentos"]
            ignorados += r["ignorados_sem_cliente"]
        resumo["documentos"] = {"desde": desde.isoformat(), "gravados": docs, "sem_cliente": ignorados}
        log.info("documentos desde %s: %s (%s sem cliente)", desde, docs, ignorados)

        if com_receita:
            resumo["receita"] = _receita(conn, limite_receita)
            resumo["receita_leads"] = _receita_leads(conn, limite_receita)
        resumo["segundos"] = round(time.time() - t0, 1)
        conn.run("SELECT crm.sync_concluir(:i, CAST(:r AS JSONB), NULL)", i=sid, r=json.dumps(resumo, default=str))
        log.info("sincronização %s concluída em %ss", sid, resumo["segundos"])
        return resumo
    except Exception as e:
        log.exception("sincronização %s falhou", sid)
        try:
            conn.run("SELECT crm.sync_concluir(:i, CAST(:r AS JSONB), :e)", i=sid,
                     r=json.dumps(resumo, default=str), e=str(e)[:500] or e.__class__.__name__)
        except Exception:  # noqa: BLE001
            pass
        raise
    finally:
        if propria:
            conn.close()


def _receita(conn, limite) -> dict:
    """Consulta a Receita para CNPJs nunca consultados ou com consulta vencida."""
    pend = conn.run("SELECT crm.sync_receita_pendentes(:l)", l=limite)[0][0]
    feitos = falhas = 0
    limite_api = False
    for p in pend:
        try:
            dados = receita.consultar(p["documento"])
        except receita.LimiteAPI:
            limite_api = True  # o restante fica para a próxima sincronização
            break
        if dados is None:
            falhas += 1
            if falhas >= 5 and not feitos:
                break  # OpenCNPJ fora do ar: tenta na próxima
            continue
        conn.run("SELECT crm.sync_receita_salvar(:c, CAST(:d AS JSONB))", c=p["codigo"],
                 d=json.dumps(dados, ensure_ascii=False))
        feitos += 1
        time.sleep(0.15)
    log.info("receita: %s consultados de %s pendentes%s", feitos, len(pend), " (limite da API)" if limite_api else "")
    return {"pendentes": len(pend), "consultados": feitos, "falhas": falhas, "limite_api": limite_api}


def _receita_leads(conn, limite) -> dict:
    """Mesma consulta para os leads do OpenBot com CNPJ (migração 024)."""
    try:
        pend = conn.run("SELECT crm.leads_receita_pendentes(:l)", l=limite)[0][0]
    except pg.DatabaseError:
        return {"indisponivel": True}   # banco sem a migração 024
    feitos = falhas = 0
    limite_api = False
    for p in pend:
        try:
            dados = receita.consultar(p["cnpj"])
        except receita.LimiteAPI:
            limite_api = True
            break
        if dados is None:
            falhas += 1
            if falhas >= 5 and not feitos:
                break
            continue
        conn.run("SELECT crm.lead_receita_salvar(:i, CAST(:d AS JSONB))", i=p["id"], d=json.dumps(dados, ensure_ascii=False))
        feitos += 1
        time.sleep(0.15)
    log.info("receita dos leads: %s consultados de %s pendentes", feitos, len(pend))
    return {"pendentes": len(pend), "consultados": feitos, "falhas": falhas, "limite_api": limite_api}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--env", default=str(config.ARQ_SERVICO_ENV), help="arquivo de configuração (servico.env)")
    ap.add_argument("--sem-receita", action="store_true")
    ap.add_argument("--limpar-simulado", action="store_true")
    ap.add_argument("--loop", type=int, metavar="MINUTOS", help="repete a cada N minutos")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = ler_env(Path(a.env))
    while True:
        try:
            r = sincronizar(cfg, com_receita=not a.sem_receita, limpar_simulado=a.limpar_simulado)
            print(json.dumps(r, ensure_ascii=False, indent=2, default=str))
        except ErroSync as e:
            log.error("%s", e)
            if not a.loop:
                sys.exit(1)
        except Exception as e:  # noqa: BLE001
            log.error("falhou: %s", e)
            if not a.loop:
                sys.exit(1)
        if not a.loop:
            break
        a.limpar_simulado = False
        time.sleep(a.loop * 60)


if __name__ == "__main__":
    main()
