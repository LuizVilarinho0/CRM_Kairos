"""Leads do OpenBot: chave de integração, envio, cruzamento com o ERP e leitura no CRM.  Rodar: testar.bat

Os 15 leads são os da "Qualificação — Rodada 01" (Pesquisador/Qualificador do OpenBot, 13/11/2026).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fastapi.testclient import TestClient  # noqa: E402

import banco_falso  # noqa: E402
import banco_falso_leads as bl  # noqa: E402
from kairos.principal import app  # noqa: E402
from kairos.rotas import integracao  # noqa: E402

bl.instalar()
URL = "http://localhost:8080"
H = {"Origin": URL, "X-Kairos": "1"}
falhas = 0


def ok(cond, msg):
    global falhas
    print(("OK    " if cond else "FALHA ") + msg)
    falhas += 0 if cond else 1


def cliente(login, token):
    banco_falso.SESSOES[token] = {"login": login, "pendente": False}
    c = TestClient(app, base_url=URL)
    c.cookies.set("kairos_sessao", token)
    return c


def bot(chave):
    """Outro sistema: sem cookie, sem Origin, sem X-Kairos; só a chave."""
    return TestClient(app, base_url=URL, headers={"Authorization": f"Bearer {chave}"} if chave else {})


RODADA = [   # nome, cidade, nota, oferta, telefones
    ("Extrusora Ribeira", "Ribeirão Preto", "Resistências de cartucho e coleira para extrusoras", ["(16) 4000-1006", "(16) 99007-1008"]),
    ("Ferronorte Máquinas", "Ribeirão Preto", "Resistências de coleira para extrusão", ["(16) 4000-1007", "(16) 99009-1010"]),
    ("Fornalha Equipamentos", "São Carlos", "Resistências para fornos e muflas", ["(16) 99005-1006"]),
    ("Lumiar", "Piracicaba", "Resistências aletadas/tubulares para estufas", ["(19) 4000-1011"]),
    ("Vitrum", "Piracicaba", "Resistências tubulares e de imersão", ["(19) 4000-1009"]),
    ("Quimera Científica", "Piracicaba", "Resistências tubulares e de imersão", ["(19) 4000-1012", "(19) 99015-1016"]),
    ("Astra Instruments", "Piracicaba", "Resistências tubulares e controladores", ["(19) 4000-1008", "(19) 99013-1014"]),
    ("Astratecnica", "Piracicaba", "Resistências sob medida", ["(19) 4000-1013"]),
    ("Selamax", "Piracicaba", "Resistências para seladoras", ["(19) 4000-1010", "(19) 99011-1012"]),
    ("Cerri Zanola", "Americana", "Resistências de coleira e cartucho", ["(19) 4000-1017", "(19) 99017-1018"]),
    ("Helix", "Campinas", "Resistências de coleira (cinta)", ["(19) 4000-1019", "(19) 99019-1020"]),
    ("Durano", "Santa Bárbara d'Oeste", "Resistências de coleira para injetoras", ["(19) 4000-1016"]),
    ("Incubra", "Amparo", "Resistências aletadas para incubadoras", ["(19) 4000-1020"]),
    ("Clarivo", "Itu", "Resistências de imersão para autoclaves", ["(11) 4000-1004", "(11) 99001-1002"]),
    ("Termaq", "Ourinhos", "Resistências de cartucho para seladoras", ["(14) 4000-1005"]),
]
CNPJ = {"Helix": bl.CNPJ_HELIX, "Durano": f"{bl.CNPJ_DURANO[:2]}.{bl.CNPJ_DURANO[2:5]}.{bl.CNPJ_DURANO[5:8]}/{bl.CNPJ_DURANO[8:12]}-{bl.CNPJ_DURANO[12:]}"}
LOTE = {"rodada": "Rodada 01", "leads": [
    {"nome": n, "cidade": c, "uf": "SP", "nota": 5, "oferta": o, "telefones": f} | ({"cnpj": CNPJ[n]} if n in CNPJ else {})
    for n, c, o, f in RODADA]}

# ---------------------------------------------------------------- normalização (unidade)
ok(bl.lead_norm("Cerri Zanola Ltda") == "cerri zanola" and bl.lead_norm("INDÚSTRIAS DURANO S/A") == "industrias durano",
   "nome normalizado sem acento e sem LTDA/S.A.")
ok(bl.lead_fone("+55 (19) 99015-1016") == "19990151016" and bl.lead_fone("019 4000-1011") == "1940001011"
   and bl.lead_fone("4000-1011") is None, "telefone: tira +55 e 0; sem DDD não vale")
ok(bl.cnpj_valido(bl.CNPJ_DURANO) and not bl.cnpj_valido("11111111111111") and not bl.cnpj_valido(bl.CNPJ_DURANO[:13] + "0"),
   "CNPJ: confere os dígitos verificadores")

# ---------------------------------------------------------------- chaves (admin)
adm, gest, vend = cliente("admin", "a" * 64), cliente("helena", "b" * 64), cliente("beatriz", "c" * 64)
ok(gest.post("/api/admin/integracoes", headers=H, json={"nome": "OpenBot"}).status_code == 403, "gestor não cria chave -> 403")
ok(vend.get("/api/admin/integracoes").status_code == 403, "vendedor não lista chaves -> 403")
ok(adm.post("/api/admin/integracoes", headers=H, json={"nome": "x"}).status_code == 422, "nome curto -> 422")
ok(adm.post("/api/admin/integracoes", json={"nome": "OpenBot"}).status_code == 403, "criar chave sem X-Kairos (CSRF) -> 403")
r = adm.post("/api/admin/integracoes", headers=H, json={"nome": "OpenBot"})
ok(r.status_code == 200 and r.json()["chave"].startswith("kai_") and len(r.json()["chave"]) == 52, "admin cria a chave OpenBot")
CHAVE, KID = r.json()["chave"], r.json()["id"]
lista = adm.get("/api/admin/integracoes").json()
ok(len(lista) == 1 and "chave" not in lista[0] and lista[0]["prefixo"] == CHAVE[:12], "lista mostra só o começo da chave")

# ---------------------------------------------------------------- autenticação
ok(bot(None).get("/api/integracao/ping").status_code == 401, "sem chave -> 401")
ok(bot("kai_" + "0" * 48).get("/api/integracao/ping").status_code == 401, "chave que não existe -> 401")
ok(bot("errada").get("/api/integracao/ping").status_code == 401, "formato errado -> 401")
r = bot(CHAVE).get("/api/integracao/ping")
ok(r.status_code == 200 and r.json()["nome"] == "OpenBot", "ping com a chave certa -> OpenBot")
ok(adm.get("/api/integracao/ping").status_code == 401, "cookie da sessão não vale na integração -> 401")
ok(adm.post("/api/integracao/leads", headers=H, json=LOTE).status_code == 401, "nem o admin envia leads sem a chave")

# ---------------------------------------------------------------- envio
b = bot(CHAVE)
ok(b.post("/api/integracao/leads", json={"leads": []}).status_code == 422, "lista vazia -> 422")
r = b.post("/api/integracao/leads", json={"leads": [{"nome": "A"}]})
ok(r.status_code == 422 and r.json()["erros"][0]["campo"] == "leads.0.nome", "422 diz qual campo está errado")
ok(b.post("/api/integracao/leads", json={"leads": [{"nome": "Empresa"}] * 101}).status_code == 422, "mais de 100 -> 422")
ok(b.post("/api/integracao/leads", json={"leads": [{"nome": "Empresa", "nota": 9}]}).status_code == 422, "nota 9 -> 422")

r = b.post("/api/integracao/leads", json=LOTE)
ok(r.status_code == 200, "rodada 01 com 15 leads (sem Origin nem X-Kairos)")
res = r.json()
ok(res["recebidos"] == 15 and res["criados"] == 15 and res["atualizados"] == 0 and res["erros"] == [], "15 criados, nenhum erro")
por = {x["nome"]: x for x in res["leads"]}
ok(por["Durano"]["situacao"] == "cliente_ativo" and por["Durano"]["cliente"]["codigo"] == 9001
   and por["Durano"]["cliente"]["vendedor"] == "DIEGO PRADO", "Durano: CNPJ com pontuação -> cliente ativo (carteira do Diego)")
ok(por["Helix"]["situacao"] == "cliente_inativo" and por["Helix"]["cliente"]["dias_sem_comprar"] == 250
   and por["Helix"]["rotulo"].startswith("Cliente inativo: sem comprar há 250 dias"), "Helix: CNPJ -> inativo há 250 dias")
ok(por["Vitrum"]["situacao"] == "provavel_cliente" and por["Vitrum"]["correspondencia"] == "telefone"
   and por["Vitrum"]["cliente"]["codigo"] == 9003, "Vitrum: mesmo telefone (campo com 2 números) -> provável cliente")
ok(por["Selamax"]["correspondencia"] == "telefone" and por["Selamax"]["cliente"]["codigo"] == 9006
   and "nunca comprou" in por["Selamax"]["rotulo"], "Selamax: telefone sem DDD no ERP vale com a mesma cidade")
ok(por["Lumiar"]["correspondencia"] == "nome" and por["Lumiar"]["cliente"]["codigo"] == 9004,
   "Lumiar: nome + cidade (não confunde com a Lumiar Transportes de Campinas)")
novos = sorted(n for n, x in por.items() if x["situacao"] == "novo")
ok(len(novos) == 10 and "Extrusora Ribeira" in novos and por["Extrusora Ribeira"]["rotulo"] == "Novo: sem cadastro no ERP", "os outros 10 são novos")
ok(por["Quimera Científica"]["telefones"] == ["1940001012", "19990151016"], "telefones guardados só com dígitos e DDD")

# reenvio: atualiza, não duplica
r = b.post("/api/integracao/leads", json={"rodada": "Rodada 02", "leads": [
    {"nome": "EXTRUSORA RIBEIRA LTDA", "cidade": "Ribeirao Preto", "nota": 4, "telefones": ["16 4000-1006", "16 3333-4444"]},
    {"nome": "Helix Máquinas", "cnpj": bl.CNPJ_HELIX, "cidade": "Campinas"},
    {"nome": "Indústria Nova", "cnpj": "12.345.678/0001-00", "telefones": ["3333-4444"], "uf": "São Paulo"[:2]},
    {"nome": "Empresa Livre", "cnpj": bl.CNPJ_LIVRE, "telefone": "(11) 4000-1003 / (11) 99003-1004"},
]}).json()
ok(r["criados"] == 2 and r["atualizados"] == 2, "reenvio: 2 atualizados (mesmo nome e cidade; mesmo CNPJ) e 2 novos")
m = next(x for x in r["leads"] if x["indice"] == 0)
ok(m["id"] == por["Extrusora Ribeira"]["id"] and m["nota"] == 4 and m["recebimentos"] == 2 and m["rodada"] == "Rodada 02"
   and m["telefones"] == ["1640001006", "16990071008", "1633334444"], "Extrusora Ribeira atualizado: nota nova e telefone somado")
w = next(x for x in r["leads"] if x["indice"] == 1)
ok(w["id"] == por["Helix"]["id"] and w["nome"] == "Helix Máquinas", "Helix: mesmo CNPJ com outro nome -> mesmo lead")
n = next(x for x in r["leads"] if x["indice"] == 2)
ok(n["cnpj"] is None and "CNPJ 12.345.678/0001-00 inválido: ignorado." in n["avisos"]
   and "Telefone sem DDD ou inválido: ignorado." in n["avisos"] and n["telefones"] == [], "CNPJ e telefone inválidos: avisa e ignora")
e = next(x for x in r["leads"] if x["indice"] == 3)
ok(e["telefones"] == ["1140001003", "11990031004"] and e["cnpj"] == bl.CNPJ_LIVRE, "telefone em texto único é separado")
ok(len(bl.LEADS) == 17, "nenhum lead duplicado")

# ---------------------------------------------------------------- leitura no CRM
r = gest.get("/api/leads")
ok(r.status_code == 200 and len(r.json()["itens"]) == 17 and r.json()["inativo_dias"] == 180, "gestor vê todos os leads")
ok(r.json()["itens"][0]["nota"] == 5, "nota maior primeiro")
ok([x["nome"] for x in gest.get("/api/leads?situacao=cliente_inativo").json()["itens"]] == ["Helix Máquinas"], "filtro: inativos")
ok(len(gest.get("/api/leads?situacao=provavel_cliente").json()["itens"]) == 3, "filtro: prováveis clientes")
ok(gest.get("/api/leads?situacao=xyz").status_code == 422, "situação inválida -> 422")
v = {x["nome"] for x in vend.get("/api/leads").json()["itens"]}
ok("Durano" not in v and "Helix Máquinas" in v and "EXTRUSORA RIBEIRA LTDA" in v and "Vitrum" in v,
   "vendedora vê os livres e os da carteira dela, não os da carteira de outro")
ok(TestClient(app, base_url=URL).get("/api/leads").status_code == 401, "sem login -> 401")

# ---------------------------------------------------------------- etapa 2: mesma regra das Oportunidades
banco_falso.USUARIOS["diego"] = banco_falso.USUARIOS["beatriz"] | {"id": 30, "login": "diego", "nome": "Diego Prado"}
bl.VENDEDOR_DO_USUARIO[30] = 4
raf = cliente("diego", "d" * 64)
ids = {x["nome"]: x["id"] for x in gest.get("/api/leads").json()["itens"]}
MAQ, DURANO, TEC = ids["EXTRUSORA RIBEIRA LTDA"], ids["Durano"], ids["Vitrum"]
c = gest.get("/api/leads").json()["contagem"]
ok(c == {"todas": 17, "novo": 12, "cliente_ativo": 1, "cliente_inativo": 1, "provavel_cliente": 3}, "contagem por situação")

lv = next(x for x in vend.get("/api/leads").json()["itens"] if x["id"] == MAQ)
ok(lv["acesso"] == {"pode": True, "marca": True, "motivo": None, "dono": None}, "lead livre: registrar vai marcar")
CONTATO = {"canal": "Telefone", "resultado": "Interessado", "obs": "Pediu orçamento de 20 coleiras"}
ok(vend.post(f"/api/leads/{MAQ}/contato", json=CONTATO).status_code == 403, "registrar sem X-Kairos (CSRF) -> 403")
r = vend.post(f"/api/leads/{MAQ}/contato", headers=H, json=CONTATO)
ok(r.status_code == 200 and r.json()["marcou"] is True, "Beatriz registra o primeiro contato e fica com o lead")
d = vend.get(f"/api/leads/{MAQ}").json()
ok(d["status"] == "Em negociação" and d["contato_feito_por_nome"] == "Beatriz Moura"
   and d["contatos"][0]["obs"] == "Pediu orçamento de 20 coleiras", "status, marcação e histórico do lead")
ok(raf.get(f"/api/leads/{MAQ}").status_code == 404 and MAQ not in {x["id"] for x in raf.get("/api/leads").json()["itens"]},
   "o colega não vê mais o lead marcado")
ok(raf.post(f"/api/leads/{MAQ}/contato", headers=H, json=CONTATO).status_code == 404, "nem registra contato nele")
ok(vend.post(f"/api/leads/{MAQ}/contato", headers=H, json=CONTATO | {"proximo": "2020-01-01"}).status_code == 400,
   "próximo contato no passado -> 400")
ok(vend.post(f"/api/leads/{MAQ}/contato", headers=H, json=CONTATO | {"canal": "Fax"}).status_code == 422, "canal inválido -> 422")

ok(vend.get(f"/api/leads/{DURANO}").status_code == 404, "Durano é da carteira do Diego: Beatriz não abre")
r = raf.post(f"/api/leads/{DURANO}/contato", headers=H, json=CONTATO | {"resultado": "Pedido fechado"})
ok(r.status_code == 200 and r.json()["marcou"] is False and raf.get(f"/api/leads/{DURANO}").json()["status"] == "Convertido",
   "Diego registra na Durano (já é dele, não marca) -> Convertido")
g = gest.post(f"/api/leads/{TEC}/contato", headers=H, json=CONTATO | {"resultado": "Não atendeu"})
ok(g.status_code == 200 and g.json()["marcou"] is False and gest.get(f"/api/leads/{TEC}").json()["contato_feito_por"] is None,
   "gestor registra contato sem marcar o lead")

ok(vend.post(f"/api/leads/{MAQ}/liberar", headers=H).status_code == 403, "vendedor não libera -> 403")
ok(gest.post(f"/api/leads/{MAQ}/liberar", headers=H).status_code == 200, "gestor libera a marcação")
ok(raf.get(f"/api/leads/{MAQ}").status_code == 200 and gest.get(f"/api/leads/{MAQ}").json()["contatos"][0]["resultado"]
   == "Lead liberado", "lead livre de novo, com registro no histórico")
ok(gest.post(f"/api/leads/{MAQ}/passar", headers=H, json={"vendedor_id": 99}).status_code == 400, "vendedor inexistente -> 400")
ok(gest.post(f"/api/leads/{MAQ}/passar", headers=H, json={"vendedor_id": 4}).status_code == 200, "gestor passa para o Diego")
ok(vend.get(f"/api/leads/{MAQ}").status_code == 404 and raf.get(f"/api/leads/{MAQ}").json()["vendedor"] == "DIEGO PRADO",
   "passado: só o Diego vê")
ok(gest.post(f"/api/leads/{MAQ}/passar", headers=H, json={"vendedor_id": None}).status_code == 200
   and vend.get(f"/api/leads/{MAQ}").status_code == 200, "devolvido: livre para todos")

ok(gest.post(f"/api/leads/{TEC}/descartar", headers=H, json={"motivo": ""}).status_code == 422, "descartar sem motivo -> 422")
ok(gest.post(f"/api/leads/{TEC}/descartar", headers=H, json={"motivo": "Fabrica fora do nosso ramo"}).status_code == 200,
   "gestor descarta com motivo")
ok(TEC not in {x["id"] for x in gest.get("/api/leads").json()["itens"]}
   and [x["id"] for x in gest.get("/api/leads?situacao=descartados").json()["itens"]] == [TEC], "descartado sai da lista")
ok(vend.get("/api/leads?situacao=descartados").status_code == 400, "vendedor não vê descartados -> 400")
ok(gest.post(f"/api/leads/{TEC}/passar", headers=H, json={"vendedor_id": 4}).status_code == 400, "descartado não é passado")
ok(gest.post(f"/api/leads/{TEC}/restaurar", headers=H).status_code == 200
   and TEC in {x["id"] for x in gest.get("/api/leads").json()["itens"]}, "restaurar devolve à lista")

ok({x["nome"] for x in gest.get("/api/leads?busca=ourinhos").json()["itens"]} == {"Termaq"}, "busca pela cidade")
ok({x["nome"] for x in gest.get("/api/leads?busca=(19) 4000-1012").json()["itens"]} == {"Quimera Científica"}, "busca pelo telefone")

IMPORT = {"rodada": "Planilha", "leads": [{"nome": "Termofix", "cidade": "Limeira", "nota": 4,
                                           "telefone": "(19) 4000-1014"}, {"nome": "Termaq", "cidade": "Ourinhos"}]}
ok(vend.post("/api/leads/importar", headers=H, json=IMPORT).status_code == 403, "vendedor não importa -> 403")
r = gest.post("/api/leads/importar", headers=H, json=IMPORT)
ok(r.status_code == 200 and r.json()["criados"] == 1 and r.json()["atualizados"] == 1
   and r.json()["leads"][0]["origem"] == "Importação", "gestor importa: 1 novo, 1 já existia")

# ---------------------------------------------------------------- lista única: Oportunidades > Geral
r = b.post("/api/integracao/leads", json={"leads": [{"nome": "Metalúrgica Monte Aço", "cnpj": bl.CNPJ_MONTE_ACO, "nota": 5,
                                                     "oferta": "Resistências tubulares"}]})
ok(r.json()["leads"][0]["correspondencia"] == "cnpj", "lead com o CNPJ de um cliente sem vendedor")
g = gest.get("/api/oportunidades").json()
por_tipo = {x["tipo"] for x in g["itens"]}
nomes = {x["nome"] for x in g["itens"]}
sj = next(x for x in g["itens"] if x.get("codigo") == 700103)
ok(por_tipo == {"cliente", "lead"} and g["leads"] is True, "Geral junta clientes do ERP e leads")
ok(sj["indicacao"]["nota"] == 5 and sj["indicacao"]["oferta"] == "Resistências tubulares"
   and "indicado pelo OpenBot" in sj["motivo_prioridade"] and "Metalúrgica Monte Aço" not in nomes,
   "mesmo CNPJ de cliente sem vendedor: vira indicação na linha dele, sem linha duplicada")
ok("Durano" not in nomes and "Helix Máquinas" not in nomes, "lead de cliente com carteira não entra nas Oportunidades")
ok({"Vitrum", "Termofix", "Selamax"} <= nomes, "leads novos e prováveis clientes entram como linha própria")
ok(g["contagem"]["sem_registro"] == 16 and g["contagem"]["todas"] == 21 and len(g["itens"]) == 21,
   "contagem: 19 leads, 3 casam por CNPJ -> 16 linhas próprias (Sem registro) + 1 indicação; 5 do ERP; 21 linhas")
ok([g["contagem"][k] for k in ("ano1", "ano2", "ano3", "mais3")] == [3, 1, 1, 0], "contagem por faixa da última compra")
livres = [x for x in g["itens"] if not (x.get("contato_feito_por") or x.get("vendedor_id"))]
ok(all(livres[i]["prioridade"] >= livres[i + 1]["prioridade"] for i in range(len(livres) - 1)),
   "ordem pela prioridade (nota 5 do lead = 85)")
lead5 = next(x for x in g["itens"] if x["nome"] == "Termaq")
ok(lead5["prioridade"] == 85 and lead5["motivo_prioridade"] == "nota 5 do Qualificador", "nota 5 vira prioridade 85")
a1 = gest.get("/api/oportunidades?periodo=ano1").json()["itens"]
ok({x["tipo"] for x in a1} == {"cliente"} and len(a1) == 3, "1 ano: só os clientes que compraram nos últimos 12 meses")
ok([x["codigo"] for x in gest.get("/api/oportunidades?periodo=ano2").json()["itens"]] == [700102],
   "2 anos: última compra entre 1 e 2 anos")
a3 = gest.get("/api/oportunidades?periodo=ano3").json()["itens"]
ok([x["codigo"] for x in a3] == [700103] and a3[0].get("indicacao"), "3 anos: o cliente indicado continua com a etiqueta")
ok(gest.get("/api/oportunidades?periodo=mais3").json()["itens"] == [], "mais de 3 anos: nenhum aqui")
o = gest.get("/api/oportunidades?periodo=sem_registro").json()["itens"]
ok({x["tipo"] for x in o} == {"lead"} and len(o) == 16, "Sem registro: só os leads do OpenBot")
ok(gest.get("/api/oportunidades?periodo=xyz").status_code == 422, "período inválido -> 422")
ok({x["tipo"] for x in gest.get("/api/oportunidades?categoria=industrias").json()["itens"]} == {"cliente"},
   "Indústrias: só clientes (lead não tem ramo)")
ok([x["nome"] for x in gest.get("/api/oportunidades?busca=termofix").json()["itens"]] == ["Termofix"], "busca acha o lead")
FER = next(x["id"] for x in g["itens"] if x["nome"] == "Ferronorte Máquinas")
vend.post(f"/api/leads/{FER}/contato", headers=H, json=CONTATO)
m = vend.get("/api/oportunidades?situacao=minhas").json()["itens"]
ok(any(x.get("id") == FER and x["tipo"] == "lead" for x in m), "Minhas: o lead que a vendedora marcou")
ok(all(x["tipo"] == "cliente" or not (x["contato_feito_por"] or x["vendedor_id"])
       for x in vend.get("/api/oportunidades?situacao=livres").json()["itens"]), "Livres: leads sem dono")
ok(raf.get("/api/oportunidades").json()["contagem"]["sem_registro"] < g["contagem"]["sem_registro"],
   "o colega não conta o lead marcado")
ok(vend.get("/api/oportunidades?situacao=descartados").status_code == 403, "vendedor não vê descartados -> 403")
gest.post(f"/api/leads/{TEC}/descartar", headers=H, json={"motivo": "Sem perfil"})
ok([x["nome"] for x in gest.get("/api/oportunidades?situacao=descartados").json()["itens"]] == ["Vitrum"],
   "Descartados (gestor): os leads descartados")
f = gest.get("/api/clientes/700103").json()
ok(len(f["indicacoes"]) == 1 and f["indicacoes"][0]["nota"] == 5, "ficha do cliente mostra a indicação do OpenBot")

# ---------------------------------------------------------------- Receita Federal dos leads (OpenCNPJ simulada)
from kairos import receita_leads  # noqa: E402

w = bl.LEADS[por["Helix"]["id"]]
ok(w["situacao_receita"] == "ATIVA" and w["responsavel"] == "Sérgio Bastos" and w["telefone_receita"] == "(19) 4000-1018",
   "depois do envio, a Receita dos leads com CNPJ é consultada em segundo plano")
ok(bl.LEADS[por["Durano"]["id"]]["receita_status"] == "Receita: CNPJ não encontrado na Receita", "CNPJ que a Receita não conhece")
CNPJ_PLASTIFORTE = bl.cnpj_com_dv("555666770001")
consultas = []
PLASTICO = {"situacao": "ATIVA", "cnae": "Fabricação de artefatos de material plástico", "cnae_codigo": "22.29-3-99",
            "cidade_uf": "LIMEIRA/SP", "nome_fantasia": "Plastiforte", "responsavel": "Ana Souza",
            "socios": [{"nome": "Ana Souza", "qualificacao": "Sócia-Administradora"}], "telefone": "(19) 4000-1015",
            "email": "Compras@Plastiforte.exemplo"}
receita_leads.receita.consultar = lambda c: (consultas.append(c), dict(PLASTICO))[1]
r = b.post("/api/integracao/leads", json={"leads": [{"nome": "Plastiforte Indústria", "cnpj": CNPJ_PLASTIFORTE, "cidade": "Limeira",
                                                     "telefones": ["(19) 4000-1015"]}]})
PL = r.json()["leads"][0]["id"]
ok(consultas == [CNPJ_PLASTIFORTE], "só consulta o que ainda não tem Receita (não repete os já consultados)")
d = gest.get(f"/api/leads/{PL}").json()
ok(d["receita"]["situacao"] == "ATIVA" and d["receita"]["email"] == "compras@plastiforte.exemplo" and d["receita"]["telefone"] is None
   and d["categoria"] == "plastico", "Receita na ficha do lead; telefone igual ao do Pesquisador não repete; ramo pelo CNAE")
ok(any(x.get("id") == PL for x in gest.get("/api/oportunidades?categoria=industrias").json()["itens"])
   and any(x.get("id") == PL for x in gest.get("/api/oportunidades?categoria=plastico").json()["itens"]),
   "com o ramo da Receita, o lead entra na aba Indústrias")
ok(vend.post(f"/api/leads/{PL}/receita", headers=H).status_code == 403, "vendedor não reconsulta -> 403")
ok(gest.post(f"/api/leads/{PL}/receita", headers=H).status_code == 200 and len(consultas) == 2, "gestor: consultar de novo")
ok(gest.post(f"/api/leads/{ids['Termaq']}/receita", headers=H).status_code == 400, "lead sem CNPJ -> 400")


def limite(_c):
    raise receita_leads.LimiteAPI()


receita_leads.receita.consultar = limite
ok(gest.post(f"/api/leads/{PL}/receita", headers=H).status_code == 429, "OpenCNPJ pediu para esperar -> 429")
receita_leads.receita.consultar = lambda _c: None
ok(gest.post(f"/api/leads/{PL}/receita", headers=H).status_code == 503, "OpenCNPJ fora do ar -> 503")
receita_leads.receita.consultar = bl.receita_simulada
ok(gest.post(f"/api/leads/{PL}/ramo", headers=H, json={"categoria": "borracha"}).status_code == 200
   and gest.get(f"/api/leads/{PL}").json()["categoria"] == "borracha", "gestor corrige o ramo")
ok(vend.post(f"/api/leads/{PL}/ramo", headers=H, json={"categoria": "geral"}).status_code == 403, "vendedor não muda o ramo -> 403")
ok(gest.post(f"/api/leads/{PL}/ramo", headers=H, json={"categoria": None}).status_code == 200
   and gest.get(f"/api/leads/{PL}").json()["categoria"] == "plastico", "ramo automático de novo (pelo CNAE)")

# ---------------------------------------------------------------- consultar os leads (permissão "consulta", migração 025)
ok(b.get("/api/integracao/ping").json()["escopos"] == ["leads"], "ping mostra as permissões da chave")
integracao.LIMITE_CHAVE_ERRADA_IP._eventos.clear()
r = b.get("/api/integracao/leads")
ok(r.status_code == 403 and "consultar" in r.json()["detail"], "chave só de envio não consulta -> 403 (com o motivo)")
ok(not integracao.LIMITE_CHAVE_ERRADA_IP._eventos, "sem permissão não conta como chave errada")
ok(adm.post("/api/admin/integracoes", headers=H, json={"nome": "Leitor", "escopos": []}).status_code == 422,
   "chave sem nenhuma permissão -> 422")
ok(adm.post("/api/admin/integracoes", headers=H, json={"nome": "Leitor", "escopos": ["tudo"]}).status_code == 422,
   "permissão que não existe -> 422")
r = adm.post("/api/admin/integracoes", headers=H, json={"nome": "Leitor", "escopos": ["consulta"]})
ok(r.status_code == 200 and r.json()["escopos"] == ["consulta"], "admin cria chave só de consulta")
LEITOR, LID = bot(r.json()["chave"]), r.json()["id"]
ok(LEITOR.post("/api/integracao/leads", json=LOTE).status_code == 403, "chave só de consulta não envia -> 403")

descartados = {x["id"]: x["descarte_motivo"] for x in bl.LEADS.values() if x["descartado_em"]}
ativos = [x for x in bl.LEADS.values() if not x["descartado_em"]]
r = LEITOR.get("/api/integracao/leads")
j = r.json()
ok(r.status_code == 200 and j["total"] == len(ativos) and j["pagina"] == 1 and not j["tem_mais"],
   "consulta sem filtro: todos os leads da aba (sem os descartados)")
ok(all("cliente" not in x and "acesso" not in x and "vendedor_id" not in x for x in j["itens"]),
   "nada da carteira: só a situação e o vendedor responsável")
m = next(x for x in j["itens"] if x["id"] == MAQ)
ok(m["contatos"] and {"em", "autor", "canal", "resultado", "obs"} <= set(m["contatos"][0]) and m["status"],
   "cada lead vem com o histórico de contatos e o status")
ok([x["atualizado_em"] for x in j["itens"]] == sorted((x["atualizado_em"] for x in j["itens"]), reverse=True),
   "o que mudou por último vem primeiro")
d = LEITOR.get("/api/integracao/leads?situacao=descartados").json()["itens"]
ok(descartados and {x["id"]: x["descarte_motivo"] for x in d} == descartados and all(x["descartado"] for x in d),
   "descartados, com o motivo")
ok(LEITOR.get("/api/integracao/leads?situacao=tudo").json()["total"] == len(bl.LEADS), "tudo = aba + descartados")
w = LEITOR.get("/api/integracao/leads", params={"cnpj": CNPJ["Durano"]}).json()["itens"]
ok([x["nome"] for x in w] == ["Durano"] and w[0]["situacao"] == "cliente_ativo", "por CNPJ (formatado), com a situação")
ok(LEITOR.get("/api/integracao/leads?situacao=cliente_inativo").json()["total"] == 1, "filtro de situação")
ok(LEITOR.get("/api/integracao/leads", params={"status": "Em contato"}).json()["total"] ==
   sum(1 for x in ativos if x["status"] == "Em contato"), "filtro de status")
ok(LEITOR.get("/api/integracao/leads?origem=importação").json()["total"] ==
   sum(1 for x in ativos if x["origem"] == "Importação"), "filtro de origem (sem diferença de maiúsculas)")
p1 = LEITOR.get("/api/integracao/leads?limite=5").json()
p2 = LEITOR.get("/api/integracao/leads?limite=5&pagina=2").json()
ok(len(p1["itens"]) == 5 and p1["tem_mais"] and not {x["id"] for x in p1["itens"]} & {x["id"] for x in p2["itens"]},
   "em páginas (limite e pagina)")
ok(LEITOR.get("/api/integracao/leads", params={"desde": "2099-01-01T00:00:00-03:00"}).json()["total"] == 0,
   "desde: só o que mudou depois da data")
ok(LEITOR.get("/api/integracao/leads", params={"desde": "2020-01-01"}).json()["total"] == len(ativos),
   "desde sem hora/fuso vale (horário de Brasília)")
ok(LEITOR.get("/api/integracao/leads?situacao=xyz").status_code == 422
   and LEITOR.get("/api/integracao/leads?limite=501").status_code == 422
   and LEITOR.get("/api/integracao/leads?desde=ontem").status_code == 422, "filtro inválido -> 422")

ok(vend.post(f"/api/admin/integracoes/{KID}/permissoes", headers=H, json={"escopos": ["leads", "consulta"]}).status_code
   == 403, "vendedor não muda permissões -> 403")
ok(adm.post(f"/api/admin/integracoes/{KID}/permissoes", headers=H, json={"escopos": []}).status_code == 422,
   "tirar todas as permissões -> 422")
ok(adm.post(f"/api/admin/integracoes/{KID}/permissoes", headers=H, json={"escopos": ["leads", "consulta"]}).status_code
   == 200 and b.get("/api/integracao/leads").status_code == 200
   and b.post("/api/integracao/leads", json=LOTE).status_code == 200, "admin libera a consulta na mesma chave do OpenBot")
ok(next(k for k in adm.get("/api/admin/integracoes").json() if k["id"] == KID)["escopos"] == ["consulta", "leads"],
   "a lista de chaves mostra as permissões")
ok(adm.post(f"/api/admin/integracoes/{LID}/cancelar", headers=H).status_code == 200
   and LEITOR.get("/api/integracao/leads").status_code == 401, "chave de consulta cancelada -> 401")

# ---------------------------------------------------------------- cancelar a chave
ok(adm.post(f"/api/admin/integracoes/{KID}/cancelar", headers=H).status_code == 200, "admin cancela a chave")
ok(b.post("/api/integracao/leads", json=LOTE).status_code == 401, "chave cancelada -> 401")
ok(adm.post(f"/api/admin/integracoes/{KID}/cancelar", headers=H).status_code == 400, "cancelar de novo -> 400")

# ---------------------------------------------------------------- força bruta
integracao.LIMITE_CHAVE_ERRADA_IP._eventos.clear()
codigos = [bot("kai_" + f"{i:048x}").get("/api/integracao/ping").status_code for i in range(12)]
ok(codigos[:10] == [401] * 10 and codigos[10:] == [429, 429], "10 chaves erradas -> o IP espera (429)")

print(f"\n{'TUDO CERTO' if not falhas else f'{falhas} FALHA(S)'}")
sys.exit(1 if falhas else 0)
