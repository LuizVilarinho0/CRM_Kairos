"""Últimas vendas, Relatório e exportação para Excel com o banco simulado.  Rodar: testar.bat"""
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import load_workbook  # noqa: E402

import banco_falso  # noqa: E402
import banco_falso_clientes  # noqa: E402
from kairos.principal import app  # noqa: E402

banco_falso_clientes.instalar()
URL = "http://localhost:8080"
falhas = 0


def ok(cond, msg):
    global falhas
    print(("OK    " if cond else "FALHA ") + msg)
    falhas += 0 if cond else 1


banco_falso.SESSOES["c" * 64] = {"login": "beatriz", "pendente": False}
c = TestClient(app, base_url=URL)
c.cookies.set("kairos_sessao", "c" * 64)

r = c.get("/api/ultimas")
ok(r.status_code == 200 and len(r.json()["itens"]) == 4, "últimas vendas")
ok(len(c.get("/api/ultimas?filtro=nunca").json()["itens"]) == 1, "filtro nunca compraram")
ok(c.get("/api/ultimas?filtro=999").status_code == 422, "filtro inválido -> 422")
ok(c.get("/api/ultimas?ordem=drop").status_code == 422, "ordem inválida -> 422")
r = c.get("/api/relatorio?de=2026-01-01&ate=2026-11-30&agrupar=cliente")
ok(r.status_code == 200 and r.json()["total_docs"] == 5, "relatório por cliente")
ok(c.get("/api/relatorio?de=2026-11-30&ate=2026-01-01").status_code == 400, "período invertido -> 400")
ok(c.get("/api/relatorio?de=ontem&ate=2026-01-01").status_code == 422, "data inválida -> 422")
ok(c.get("/api/relatorio?de=2026-01-01&ate=2026-11-30&agrupar=vendedor").json()["agrupar"] == "cliente",
   "vendedor não agrupa por vendedor (o banco troca para cliente)")
x = c.get("/api/relatorio/excel?de=2026-01-01&ate=2026-11-30&agrupar=cliente")
ok(x.status_code == 200 and x.headers["content-type"].startswith("application/vnd.openxml"), "Excel do relatório")
ok("attachment" in x.headers.get("content-disposition", ""), "Excel vem como download")
ws = load_workbook(io.BytesIO(x.content)).active
nomes = [ws.cell(row=i, column=2).value for i in range(5, 7)]
ok(nomes[0].startswith("'=") and ws.cell(row=5, column=2).data_type == "s",
   "nome começando com '=' NÃO vira fórmula no Excel")
ok(ws.cell(row=5, column=5).number_format.startswith("R$"), "valores em formato de moeda")
x = c.get("/api/ultimas/excel")
ok(x.status_code == 200 and load_workbook(io.BytesIO(x.content)).active.max_row >= 8, "Excel das últimas vendas")
sem = TestClient(app, base_url=URL)
ok(sem.get("/api/relatorio/excel?de=2026-01-01&ate=2026-11-30").status_code == 401, "Excel sem login -> 401")
print("\nTUDO CERTO" if not falhas else f"\n{falhas} FALHA(S)")
sys.exit(1 if falhas else 0)
