"""Consulta SPC na ficha (só consulta) com o banco simulado e o SPC simulado/falso.  Rodar: testar.bat"""
import base64
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import requests  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import banco_falso  # noqa: E402
import banco_falso_clientes as bfc  # noqa: E402
from kairos import spc  # noqa: E402
from kairos.config import CFG  # noqa: E402
from kairos.principal import app  # noqa: E402

bfc.instalar()
TOKEN = "d" * 64
banco_falso.SESSOES[TOKEN] = {"login": "beatriz", "pendente": False}
URL = "http://localhost:8080"
H = {"Origin": URL, "X-Kairos": "1"}
MOTIVO = {"motivos": ["Análise de crédito para venda"], "senha": "Cafe-com-leite-9h"}   # senha da Beatriz
falhas = 0


def ok(cond, msg):
    global falhas
    print(("OK    " if cond else "FALHA ") + msg)
    falhas += 0 if cond else 1


def configurar(**x):
    CFG.spc.clear()
    CFG.spc.update(x)


def limpar():
    bfc.SPC_CONSULTAS.clear()


c = TestClient(app, base_url=URL)
c.cookies.set("kairos_sessao", TOKEN)

# ---------------------------------------------------------------- desligado (padrão)
configurar()
r = c.get("/api/clientes/625871/spc").json()
ok(r["pode"] and not r["ligado"] and r["modo"] == "desligado" and "não foi ligada" in r["aviso"], "desligado: ficha avisa")
ok(c.post("/api/clientes/625871/spc", headers=H, json=MOTIVO).status_code == 400, "desligado: consultar -> 400")
configurar(SPC_MODO="producao", SPC_OPERADOR="op")
r = c.get("/api/clientes/625871/spc").json()
ok(not r["ligado"] and "incompleta" in r["aviso"], "produção sem senha/produto: configuração incompleta")

# ---------------------------------------------------------------- simulado
configurar(SPC_MODO="simulado")
r = c.get("/api/clientes/625871/spc").json()
ok(r["ligado"] and r["ultima"] is None and r["custo"] == 0 and r["motivos"][0] == MOTIVO["motivos"][0], "simulado: situação")
ok(c.post("/api/clientes/625871/spc", headers=H, json={"motivos": ["curiosidade"], "senha": "x"}).status_code == 422, "motivo fora da lista -> 422")
ok(c.post("/api/clientes/625871/spc", headers=H, json={"motivos": MOTIVO["motivos"]}).status_code == 422, "sem a senha -> 422")
ok(c.post("/api/clientes/625871/spc", headers=H, json=MOTIVO | {"motivos": []}).status_code == 422, "nenhum motivo -> 422")
r = c.post("/api/clientes/625871/spc", headers=H, json=MOTIVO | {"senha": "errada"})
ok(r.status_code == 400 and "Restam 4" in r.json()["detail"] and not bfc.SPC_CONSULTAS, "senha errada -> 400, nada consultado")
ok("senha" not in r.text.lower().replace("senha incorreta", ""), "a senha não volta na resposta")
ok(c.post("/api/clientes/625871/spc", json=MOTIVO).status_code == 403, "sem cabeçalho anti-CSRF -> 403")
r = c.post("/api/clientes/625871/spc", headers=H, json=MOTIVO)
j = r.json()
ok(r.status_code == 200 and j["status"] == "ok" and j["origem"] == "simulado" and j["tipo"] == "CPF"
   and "restricoes" in j["detalhes"], "simulado: consulta CPF")
ok("documento" not in j and "12345678909" not in r.text, "o documento não volta para o navegador")
ok(bfc.SPC_CONSULTAS[-1]["doc"] == "12345678909", "o documento usado é o do cadastro")
j2 = c.post("/api/clientes/625871/spc", headers=H, json=MOTIVO).json()
ok(j2.get("reaproveitada") and j2["score"] == j["score"], "mesmo documento de novo: reaproveitada")
ok(c.get("/api/clientes/625871/spc").json()["ultima"]["score"] == j["score"], "última consulta aparece na ficha")
j = c.post("/api/clientes/555937/spc", headers=H, json=MOTIVO).json()
ok(j["status"] == "ok" and j["tipo"] == "CNPJ", "simulado: consulta CNPJ")
limpar()
dois = ["Atualizar contato do cliente", "Análise de crédito para venda", "Atualizar contato do cliente"]
ok(c.post("/api/clientes/555937/spc", headers=H, json=MOTIVO | {"motivos": dois}).status_code == 200
   and bfc.SPC_CONSULTAS[-1]["motivo"] == "Atualizar contato do cliente; Análise de crédito para venda",
   "mais de um motivo: gravados juntos, sem repetir")
ok(c.post("/api/clientes/999/spc", headers=H, json=MOTIVO).status_code == 400, "cliente fora da carteira -> 400")

# ---------------------------------------------------------------- sem autorização
bfc.PODE_SPC.discard("beatriz")
r = c.get("/api/clientes/625871/spc").json()
ok(r["pode"] is False and "ultima" not in r, "sem autorização: não vê a última consulta")
r = c.post("/api/clientes/625871/spc", headers=H, json=MOTIVO)
ok(r.status_code == 400 and "autorização" in r.json()["detail"], "sem autorização: consultar -> 400")
bfc.PODE_SPC.add("beatriz")

# ---------------------------------------------------------------- ambiente de teste do SPC (HTTP falso)
# Mesmo formato da resposta real do ambiente de treinamento (dados fictícios); datas em milissegundos
MS_10_03 = 1773111600000   # 2026-03-10 00:00 em Brasília
RESULTADO = {
    "protocolo": {"numero": 123, "digito": 4},
    "consumidor": {"consumidorPessoaFisica": {"nome": "FULANO DE TAL", "situacaoCpf": {"descricaoSituacao": "REGULAR"},
                                              "endereco": {"cidade": {"nome": "SAO PAULO"}},
                                              "telefoneResidencial": {"numeroDdd": 11, "numero": 40028922}}},
    "telefoneConsultado": {"resumo": {"quantidadeTotal": 4}},              # informação, não restrição
    "creditoConcedido": {"resumo": {"quantidadeTotal": 1, "valorTotal": 500}},  # idem
    "spc": {"resumo": {"quantidadeTotal": 2, "valorTotal": 1530.4, "dataUltimaOcorrencia": MS_10_03},
            "detalheSpc": [{"valor": 1000}, {"valor": 530.4}]},
    "protesto": {"resumo": {"quantidadeTotal": 0}},
    "alertaDocumento": {"resumo": {"quantidadeTotal": 1}, "detalheAlertaDocumento": [{"motivo": "Roubo/Furto"}]},
    "consultaRealizada": {"resumo": {"quantidadeTotal": 3}, "quantidadeDiasConsultados": 90},
    "scoreCadastroPositivo": {"resumo": {"quantidadeTotal": 742}, "detalheScoreCadastroPositivo": [
        {"indiceRiscoCreditoScore": "BAIXO", "probabilidadeInadimplencia": 8.1, "score": 742, "scoreMaximoEscala": 1000}]},
    "baseInoperante": [],
    "restricao": True,
}
RESPOSTA = {"result": {"return_object": {"resultado": RESULTADO}}}
pedidos = []


class Resp:
    def __init__(self, status, corpo):
        self.status_code, self._corpo = status, corpo
        self.text = corpo if isinstance(corpo, str) else __import__("json").dumps(corpo)

    def json(self):
        if isinstance(self._corpo, str):
            raise ValueError
        return self._corpo


proxima = [Resp(200, RESPOSTA)]


def post_falso(url, json=None, timeout=None, headers=None):
    pedidos.append({"url": url, "json": json, "headers": headers})
    r = proxima.pop(0)
    if isinstance(r, Exception):
        raise r
    return r


spc.requests.post = post_falso
configurar(SPC_MODO="teste", SPC_OPERADOR=" wsteste ", SPC_SENHA="çenha333\n", SPC_PRODUTO_PF="632",
           SPC_PRODUTO_PJ="325", SPC_CUSTO="4,90")
limpar()
r = c.post("/api/clientes/625871/spc", headers=H, json=MOTIVO)
j = r.json()
p = pedidos[-1]
ok(p["url"].startswith("https://treinamento.spcbrasil.com.br/"), "teste: endereço de homologação")
ok(p["json"] == {"codigoProduto": 632, "tipoConsumidor": "F", "documentoConsumidor": "12345678909"},
   "teste: corpo do pedido (produto PF, F, só dígitos)")
ok(p["headers"]["Authorization"] == "Basic " + base64.b64encode("wsteste:çenha333".encode()).decode(),
   "Basic em UTF-8, sem espaços/quebras de linha")
d = j["detalhes"]
ok(j["status"] == "ok" and j["origem"] == "teste" and j["score"] == 742, "teste: score lido")
ok(d["probabilidade_inadimplencia"] == 8.1 and d["risco"] == "BAIXO", "probabilidade de inadimplência e risco")
ok(d["alertas"] == ["Alerta de documento (roubo, furto ou extravio): Roubo/Furto"], "alerta de documento")
ok(not d["nada_consta"] and not d["base_incompleta"], "restrição pelo campo do próprio SPC")
ok(d["total_restricoes"] == 2 and d["valor_total"] == 1530.4 and d["restricoes"][0]["nome"] == "Registros no SPC"
   and d["restricoes"][0]["ultima"] == "2026-03-10", "teste: restrições do SPC")
ok("Protestos" in d["secoes"] and len(d["restricoes"]) == 1 and "Telefoneconsultado" not in str(d),
   "seção sem ocorrência e seções informativas não viram restrição")
ok(d["consultas_recentes"] == 3 and d["dias_consultas"] == 90 and d["nome"] == "FULANO DE TAL" and d["situacao"] == "REGULAR", "consultas, nome e situação")
ok(j["telefone"] == "(11) 4002-8922", "telefone do SPC")
ok(j["resposta"] == RESPOSTA, "teste: guarda a resposta completa (para conferir o formato)")
ok(bfc.SPC_CONSULTAS[-1]["custo"] == 0, "teste: sem custo")

# erros
casos = [
    (Resp(401, "AutenticacaoService$2"), "Acesso ao Web Service"),
    (Resp(401, "Unauthorized"), "senha de WebService"),
    (Resp(400, '{"codigo":"CD_OPE_WS000.E3","mensagem":"IP nao autorizado"}'), "IP"),
    (Resp(500, {"result": {"return_object": {"resultado": None}, "error": "true",
                           "message": "CPF inválido [CN_WEB001.E12.5]"}}), "recusou a consulta: CPF inválido"),
    (Resp(200, {"result": {"return_object": {"resultado": None}, "error": "true",
                           "message": "Tipo de documento invalido [IE_SPC000.E01]"}}), "CPF/CNPJ"),
    (Resp(503, "fora"), "indisponível"),
    (requests.ConnectionError("x"), "indisponível"),
    (Resp(200, "<html>manutenção</html>"), "formato inesperado"),
]
for resp, trecho in casos:
    limpar()
    proxima.append(resp)
    j = c.post("/api/clientes/625871/spc", headers=H, json=MOTIVO).json()
    ok(j["status"] == "erro" and trecho in j["erro"] and bfc.SPC_CONSULTAS[-1]["custo"] == 0,
       f"erro do SPC vira mensagem clara: {trecho}")

# produção: endereço real, produto PJ e custo
configurar(SPC_MODO="producao", SPC_OPERADOR="op", SPC_SENHA="x", SPC_PRODUTO_PF="632", SPC_PRODUTO_PJ="325",
           SPC_CUSTO="4,90")
limpar()
proxima.append(Resp(200, {"result": {"return_object": {"resultado": {
    "consumidor": {"consumidorPessoaJuridica": {"razaoSocial": "EMPRESA TESTE LTDA", "situacaoCnpj": {"descricaoSituacao": "ATIVA"}}},
    "spc": {"resumo": {"quantidadeTotal": 0}}, "protesto": {"resumo": {"quantidadeTotal": 0}}, "restricao": False}}}}))
j = c.post("/api/clientes/555937/spc", headers=H, json=MOTIVO).json()
ok(pedidos[-1]["url"].startswith("https://api.spcbrasil.com.br/") and pedidos[-1]["json"]["codigoProduto"] == 325
   and pedidos[-1]["json"]["tipoConsumidor"] == "J", "produção: endereço real, produto PJ")
ok(j["origem"] == "spc" and j["detalhes"]["nada_consta"] and j.get("resposta") is None, "produção: nada consta, sem guardar resposta")
ok(j["detalhes"]["nome"] == "EMPRESA TESTE LTDA" and j["detalhes"]["situacao"] == "ATIVA", "CNPJ: razão social e situação")
ok(bfc.SPC_CONSULTAS[-1]["custo"] == 4.9, "produção: custo da consulta")

# resumir: nomes em camelCase / maiúsculas
r = spc.resumir({"Protesto": {"Resumo": {"QUANTIDADE_TOTAL": "1", "VALOR_TOTAL": "1.250,00"}}})
ok(r["detalhes"]["restricoes"] == [{"nome": "Protestos", "quantidade": 1, "valor": 1250.0, "ultima": None}]
   and not r["detalhes"]["nada_consta"], "resumir: outros formatos de nome e número")
ok(spc._resultado({"x": 1}) is None and spc._resultado(RESPOSTA) is RESULTADO, "envelope da resposta")

# ---------------------------------------------------------------- senha errada 5 vezes: bloqueia e sai
configurar(SPC_MODO="simulado")
limpar()
bfc.SENHA_ERROS.clear()
for _ in range(4):
    c.post("/api/clientes/625871/spc", headers=H, json=MOTIVO | {"senha": "errada"})
r = c.post("/api/clientes/625871/spc", headers=H, json=MOTIVO | {"senha": "errada"})
ok(r.status_code == 401 and "bloqueado" in r.json()["detail"] and TOKEN not in banco_falso.SESSOES and not bfc.SPC_CONSULTAS,
   "5ª senha errada: bloqueia, encerra a sessão e não consulta")
banco_falso.SESSOES[TOKEN] = {"login": "beatriz", "pendente": False}
c.post("/api/clientes/625871/spc", headers=H, json=MOTIVO | {"senha": "errada"})
c.post("/api/clientes/625871/spc", headers=H, json=MOTIVO)
ok(bfc.SENHA_ERROS.get("beatriz") is None, "senha certa zera os erros")

# ---------------------------------------------------------------- ficha do lead (OpenBot, migração 029)
import banco_falso_leads as bl  # noqa: E402
bl.instalar(com_exemplos=True)
configurar(SPC_MODO="simulado")
limpar()
com = next(x for x in bl.LEADS.values() if x["cnpj"])
sem = next((x for x in bl.LEADS.values() if not x["cnpj"]), None)
r = c.get(f"/api/leads/{com['id']}/spc").json()
ok(r["pode"] and r["ligado"] and r["ultima"] is None, "lead: situação")
j = c.post(f"/api/leads/{com['id']}/spc", headers=H, json=MOTIVO).json()
ok(j["status"] == "ok" and j["tipo"] == "CNPJ" and bfc.SPC_CONSULTAS[-1]["doc"] == com["cnpj"]
   and bfc.SPC_CONSULTAS[-1]["cliente"] == ("lead", com["id"]), "lead: consulta pelo CNPJ do lead")
ok(c.get(f"/api/leads/{com['id']}/spc").json()["ultima"]["consulta_id"] == j["consulta_id"], "lead: última consulta na ficha")
if sem:
    r = c.post(f"/api/leads/{sem['id']}/spc", headers=H, json=MOTIVO)
    ok(r.status_code == 400 and "sem CNPJ" in r.json()["detail"], "lead sem CNPJ -> 400")
ok(c.post("/api/leads/999999/spc", headers=H, json=MOTIVO).status_code in (400, 404), "lead inexistente -> erro")
print("\nTUDO CERTO" if not falhas else f"\n{falhas} FALHA(S)")
sys.exit(1 if falhas else 0)
