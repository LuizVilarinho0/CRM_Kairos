"""Módulo fiscal (migração 031) com o banco simulado e a calculadora falsa.  Rodar: testar.bat

Com a calculadora DE VERDADE rodando (ex.: java -jar api-regime-geral.jar), confira também contra ela:
    set CALCULADORA_REAL=http://127.0.0.1:8080/api   e rode este arquivo.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fastapi.testclient import TestClient  # noqa: E402

import banco_falso  # noqa: E402
import banco_falso_admin  # noqa: E402,F401  (o usuário admin)
import banco_falso_clientes  # noqa: E402
import banco_falso_fiscal as bff  # noqa: E402
from kairos.config import CFG  # noqa: E402
from kairos.fiscal import calculadora as calc  # noqa: E402
from kairos.principal import app  # noqa: E402

banco_falso_clientes.instalar()
bff.instalar(banco_falso_clientes.chamar)
URL = "http://localhost:8080"
H = {"Origin": URL, "X-Kairos": "1"}
falhas = 0


def ok(cond, msg):
    global falhas
    print(("OK    " if cond else "FALHA ") + msg)
    falhas += 0 if cond else 1


def cliente(login):
    token = {"fiscal": "a1" * 32, "financeiro": "b2" * 32, "beatriz": "c3" * 32, "admin": "d4" * 32}[login]
    banco_falso.SESSOES[token] = {"login": login, "pendente": False}
    c = TestClient(app, base_url=URL)
    c.cookies.set("kairos_sessao", token)
    return c


def ligar(url="http://calculadora:8080/api", falsa=True):
    object.__setattr__(CFG, "calculadora_url", url)
    calc.requests.request = bff.requisicao_falsa if falsa else REQUEST_REAL
    calc.limpar_cache()


REQUEST_REAL = calc.requests.request
fiscal, financeiro, vendedor = cliente("fiscal"), cliente("financeiro"), cliente("beatriz")

# ---------------------------------------------------------------- sem calculadora configurada
ligar("")
r = fiscal.get("/api/fiscal/status").json()
ok(not r["configurada"] and not r["online"] and "ainda não foi ligada" in r["erro"], "não configurada: status avisa")
r = fiscal.get("/api/fiscal/tabelas/cst")
ok(r.status_code == 503 and "ainda não foi ligada" in r.json()["detail"], "não configurada: tabelas -> 503")
ok(vendedor.get("/api/fiscal/status").status_code == 403, "sem tela fiscal -> 403")

# ---------------------------------------------------------------- calculadora (falsa)
ligar()
r = fiscal.get("/api/fiscal/status").json()
ok(r["online"] and "versao_app" not in r, "status: no ar (versão em detalhe só para o admin)")
r = cliente("admin").get("/api/fiscal/status").json()
ok(r["online"] and r["versao_app"] == "1.6.1" and "V0059" in r["versao"], "status do admin: versão da calculadora e da base")
cst = fiscal.get("/api/fiscal/tabelas/cst").json()
ok(cst[0]["codigo"] == "000" and cst[0]["classificacoes"][0]["codigo"] == "000001", "tabela de CST e cClassTrib")
r = fiscal.get("/api/fiscal/tabelas/classificacao/000001").json()
ok(r["tratamento"] == "Tributação integral" and r["base_legal"]["curto"] == "LC 214/2025", "classificação com base legal")
r = fiscal.get("/api/fiscal/tabelas/ncm/85168090?cclass=000001").json()
ok(r["ncm"] == "85168090" and r["combina_com_classificacao"] is True, "NCM + confere com a classificação")
ok(fiscal.get("/api/fiscal/tabelas/ncm/11111111").status_code == 404, "NCM inexistente -> 404")
ok(fiscal.get("/api/fiscal/tabelas/ncm/123").status_code == 422, "NCM com formato errado -> 422")
ok(fiscal.get("/api/fiscal/tabelas/municipios?uf=SP").json()[0]["codigo"] == 3509502, "municípios da UF")
antes = len(bff.PEDIDOS)
fiscal.get("/api/fiscal/tabelas/cst")
ok(len(bff.PEDIDOS) == antes, "pedido repetido sai do cache (não chama a calculadora de novo)")

# ---------------------------------------------------------------- classificação
r = fiscal.get("/api/fiscal/produtos").json()
ok(r["contagem"]["todos"] == 5 and r["contagem"]["validado"] == 0 and r["produtos"][0]["status"] == "sem_classificacao",
   "lista de produtos: tudo sem classificação")
CLASS = {"ncm": "85168090", "cst": "000", "cclass_trib": "000001", "regime": "padrao"}
r = fiscal.post("/api/fiscal/produtos/RC-100", headers=H, json=CLASS).json()
ok(r["produto"]["status"] == "pendente" and r["aviso"] is None, "salvar classificação: fica pendente")
r = fiscal.post("/api/fiscal/produtos/RC-150", headers=H, json=CLASS | {"cst": "200", "cclass_trib": "200035"}).json()
ok("não se aplica" in (r["aviso"] or ""), "NCM que não combina com a classificação: aviso (sem bloquear)")
ok(fiscal.post("/api/fiscal/produtos/RC-100", headers=H, json=CLASS | {"ncm": "8516"}).status_code == 422, "NCM curto -> 422")
ok(fiscal.post("/api/fiscal/produtos/CT-01/validar", headers=H).status_code == 400, "validar sem classificação -> 400")
r = fiscal.post("/api/fiscal/produtos/RC-100/validar", headers=H).json()
ok(r["status"] == "validado" and r["validado_por"] == "Fábio Fiscal", "validar")
r = fiscal.post("/api/fiscal/produtos/RC-100", headers=H, json=CLASS | {"obs": "conferido com o contador"}).json()
ok(r["produto"]["status"] == "validado", "mudar só a observação: continua validado")
r = fiscal.post("/api/fiscal/produtos/RC-100", headers=H, json=CLASS | {"cst": "200", "cclass_trib": "200035"}).json()
ok(r["produto"]["status"] == "pendente", "mudar a classificação: volta a pendente")
fiscal.post("/api/fiscal/produtos/RC-100", headers=H, json=CLASS)
fiscal.post("/api/fiscal/produtos/RC-100/validar", headers=H)
ok(financeiro.get("/api/fiscal/produtos").status_code == 200, "financeiro vê a classificação")
ok(financeiro.post("/api/fiscal/produtos/RC-100", headers=H, json=CLASS).status_code == 403, "financeiro não edita -> 403")
ok(financeiro.post("/api/fiscal/produtos/RC-100/validar", headers=H).status_code == 403, "financeiro não valida -> 403")
r = fiscal.get("/api/fiscal/produtos?status=validado").json()
ok([p["codigo"] for p in r["produtos"]] == ["RC-100"], "filtro: validados")

# ---------------------------------------------------------------- simulador
SIM = {"titulo": "Teste coleira", "data": "2026-11-18", "uf": "SP", "municipio": 3550308, "tipo_cliente": "PJ",
       "modo": "valor", "itens": [{"produto_codigo": "RC-100", "descricao": "Coleira mica", "ncm": "85168090",
                                   "cst": "000", "cclass_trib": "000001", "quantidade": 10, "unidade": "UN",
                                   "valor_unitario": 100}]}
ok(vendedor.post("/api/fiscal/simular", headers=H, json=SIM).status_code == 403, "vendedor sem a tela do simulador -> 403")
r = financeiro.post("/api/fiscal/simular", headers=H, json=SIM)
j = r.json()
t = j.get("totais", {})
ok(r.status_code == 200 and t["base"] == "1000.00" and t["cbs"] == "9.00" and t["ibs"] == "1.00"
   and t["tributos"] == "10.00" and t["preco_final"] == "1010.00", "2026: CBS 0,9% + IBS 0,1% sobre R$ 1.000")
ok(t["custo_liquido_cliente"] == "1000.00", "cliente PJ: custo líquido após crédito de CBS/IBS")
i = j["itens"][0]
ok(i["estado"] == "CALCULADO" and "LC 214/2025" in i["cbs"]["memoria"] and i["base_legal"]["curto"] == "LC 214/2025",
   "memória de cálculo e base legal por item")
ok(not j["simulado"] and j["versao_calculadora"].startswith("app 1.6.1"), "oficial (2026) e com a versão da calculadora")
op = bff.PEDIDOS[-1]["json"] if bff.PEDIDOS[-1]["caminho"] == "observabilidade/regime-geral" else \
    next(p["json"] for p in reversed(bff.PEDIDOS) if p["caminho"] == "observabilidade/regime-geral")
ok(op["dhFatoGerador"].startswith("2026-11-18") and op["itens"][0]["baseCalculo"] == 1000.0
   and "aliquotasNominais" not in op["itens"][0], "operação enviada: data, base e sem alíquotas em 2026")
c = bff.CALCULOS[-1]
ok(c["versao_calculadora"] and c["valor_total_tributos"] == "10.00" and c["resposta"]["calculadora"]["objetos"],
   "cálculo guardado com a resposta completa e a versão")

# margem
r = financeiro.post("/api/fiscal/simular", headers=H, json=SIM | {"modo": "margem", "margem": 20, "tipo_cliente": "PF",
                    "itens": [SIM["itens"][0] | {"valor_unitario": None, "custo_unitario": 80}]}).json()
ok(r["itens"][0]["preco_unitario"] == "100.0000" and r["totais"]["base"] == "1000.00"
   and r["totais"]["custo_liquido_cliente"] is None, "margem 20% sobre custo 80 -> preço sem tributos 100 (PF sem crédito)")

# 2027: alíquotas obrigatórias e cálculo simulado
r = financeiro.post("/api/fiscal/simular", headers=H, json=SIM | {"data": "2027-03-10"})
ok(r.status_code == 422, "2027 sem alíquotas -> 422")
r = financeiro.post("/api/fiscal/simular", headers=H, json=SIM | {"data": "2027-03-10",
                    "aliquotas": {"cbs": 8.8, "ibs_uf": 0.05, "ibs_mun": 0.05}}).json()
ok(r["simulado"] and r["itens"][0]["estado"] == "CALCULO_SIMULADO" and r["totais"]["cbs"] == "88.00",
   "2027 com alíquotas: CALCULO_SIMULADO e marcado como simulado")

# item com erro não derruba os outros
r = financeiro.post("/api/fiscal/simular", headers=H, json=SIM | {"itens": SIM["itens"] + [
    SIM["itens"][0] | {"descricao": "Errado", "cst": "200", "cclass_trib": "200035"}]}).json()
ok(r["itens_com_erro"] == 1 and r["itens"][1]["erros"][0]["codigo"] == "REG-011" and r["totais"]["base"] == "1000.00",
   "item inconsistente: erro no item, totais só dos calculados")

# validações
ok(financeiro.post("/api/fiscal/simular", headers=H, json=SIM | {"itens": [SIM["itens"][0] | {"ncm": None}]}).status_code == 422,
   "sem NCM nem NBS -> 422")
ok(financeiro.post("/api/fiscal/simular", headers=H, json=SIM | {"data": "2025-12-31"}).status_code == 422, "antes de 2026 -> 422")
ok(financeiro.post("/api/fiscal/simular", headers=H, json=SIM | {"itens": []}).status_code == 422, "sem itens -> 422")
ok(financeiro.post("/api/fiscal/simular", json=SIM).status_code == 403, "sem cabeçalho anti-CSRF -> 403")

# fora do ar: erro claro, nada guardado
n = len(bff.CALCULOS)
bff.FALHAR["rede"] = True
calc.limpar_cache()
r = financeiro.post("/api/fiscal/simular", headers=H, json=SIM | {"titulo": "fora do ar"})
ok(r.status_code == 503 and "fora do ar" in r.json()["detail"] and len(bff.CALCULOS) == n,
   "calculadora fora do ar: 503, nenhum valor e nada guardado")
bff.FALHAR["rede"] = False

# histórico e CSV
lst = financeiro.get("/api/fiscal/calculos").json()
ok(lst[0]["titulo"] == "Teste coleira" and lst[0]["itens"] == 2, "histórico")
cid = next(x["id"] for x in lst if x["valor_total_tributos"] == "10.00")
d = financeiro.get(f"/api/fiscal/calculos/{cid}").json()
ok(d["totais"]["preco_final"] == "1010.00" and d["itens"][0]["cbs"]["valor"] == "9.00", "abrir cálculo guardado")
r = financeiro.get(f"/api/fiscal/calculos/{cid}/csv")
ok(r.status_code == 200 and "text/csv" in r.headers["content-type"] and "1010,00" in r.text and "Versão da calculadora" in r.text,
   "exportar CSV (vírgula decimal, versão da calculadora)")
ok(vendedor.get("/api/fiscal/calculos").status_code == 403, "vendedor sem acesso ao histórico -> 403")

# ---------------------------------------------------------------- contra a calculadora DE VERDADE (opcional)
real = os.environ.get("CALCULADORA_REAL")
if real:
    ligar(real, falsa=False)
    s = cliente("admin").get("/api/fiscal/status").json()
    ok(s["online"] and s["versao_app"], f"[real] calculadora no ar: {s.get('versao')}")
    r = financeiro.post("/api/fiscal/simular", headers=H, json=SIM).json()
    ok(r["totais"]["cbs"] == "9.00" and r["totais"]["ibs"] == "1.00" and r["itens"][0]["estado"] == "CALCULADO",
       "[real] 2026: R$ 1.000 -> CBS 9,00 e IBS 1,00")
    r = financeiro.post("/api/fiscal/simular", headers=H, json=SIM | {"itens": SIM["itens"] + [
        SIM["itens"][0] | {"descricao": "Errado", "cst": "200", "cclass_trib": "200035"}]}).json()
    ok(r["itens"][1]["erros"] and r["itens"][1]["erros"][0]["codigo"] == "REG-011", "[real] NCM × classificação: REG-011")
    r = financeiro.post("/api/fiscal/simular", headers=H, json=SIM | {"data": "2027-03-10",
                        "aliquotas": {"cbs": 8.8, "ibs_uf": 0.05, "ibs_mun": 0.05}}).json()
    ok(r["simulado"] and r["totais"]["cbs"] == "88.00", "[real] 2027 com alíquotas informadas: simulado")
    r = fiscal.get("/api/fiscal/tabelas/ncm/85168090?cclass=000001").json()
    ok(r["combina_com_classificacao"] is True and r["posicao"], "[real] NCM 85168090 combina com 000001")
    ok(len(fiscal.get("/api/fiscal/tabelas/cst").json()) > 10, "[real] tabela de CST")

print("\nTUDO CERTO" if not falhas else f"\n{falhas} FALHA(S)")
sys.exit(1 if falhas else 0)
