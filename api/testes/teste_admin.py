"""Administração pela web com o banco simulado.  Rodar: testar.bat"""
import base64
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fastapi.testclient import TestClient  # noqa: E402

import banco_falso  # noqa: E402
import banco_falso_admin  # noqa: E402
from kairos.principal import app  # noqa: E402

banco_falso_admin.instalar()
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


adm, gest, vend = cliente("admin", "a" * 64), cliente("helena", "b" * 64), cliente("beatriz", "c" * 64)
r = adm.get("/api/admin/usuarios")
ok(r.status_code == 200 and len(r.json()["usuarios"]) == 4 and r.json()["mfa"]["2"], "admin lista usuários, perfis e 2 etapas")
ok(gest.get("/api/admin/usuarios").status_code == 403, "gestor (sem a tela Usuários) -> 403")
ok(vend.get("/api/admin/usuarios").status_code == 403, "vendedor -> 403")
novo = {"nome": "Paula Lima", "login": "paula.lima", "perfil_id": 2, "vendedor_id": 4, "pode_consultar_spc": False,
        "telas": None, "senha": "Cafe-forte-as-8h"}
ok(adm.post("/api/admin/usuarios", headers=H, json=novo | {"senha": None}).status_code == 400, "novo sem senha -> 400")
ok(adm.post("/api/admin/usuarios", headers=H, json=novo | {"login": "Paula Lima!"}).status_code == 422, "login inválido -> 422")
ok(adm.post("/api/admin/usuarios", headers=H, json=novo | {"telas": ["hacker"]}).status_code == 422, "tela inválida -> 422")
r = adm.post("/api/admin/usuarios", headers=H, json=novo)
ok(r.status_code == 200, "criar usuário")
uid = r.json()["id"]
ok(adm.post(f"/api/admin/usuarios/{uid}", headers=H,
            json=novo | {"telas": ["dashboard", "carteira", "spc"], "senha": None}).status_code == 200, "editar com telas por usuário")
u = next(x for x in adm.get("/api/admin/usuarios").json()["usuarios"] if x["id"] == uid)
ok("spc" in u["telas_mais"], "tela liberada só para o usuário")
ok(gest.post(f"/api/admin/usuarios/{uid}", headers=H, json=novo).status_code == 403, "gestor não edita usuário -> 403")
jpeg = base64.b64encode(b"\xff\xd8\xff\xe0" + b"0" * 2000).decode()
ok(adm.post(f"/api/admin/usuarios/{uid}/foto", headers=H, json={"foto": jpeg}).status_code == 200, "foto (JPEG)")
grande = base64.b64encode(bytes([0xFF, 0xD8, 0xFF, 0xE0]) + b"0" * 100_000).decode()
ok(adm.post(f"/api/admin/usuarios/{uid}/foto", headers=H, json={"foto": grande}).status_code == 200,
   "foto de 100 KB (passa do limite geral de 64 KB dos pedidos)")
ok(adm.post("/api/admin/usuarios", headers=H, json=novo | {"nome": "x" * 70_000}).status_code == 413,
   "outros pedidos continuam limitados a 64 KB")
ok(adm.post(f"/api/admin/usuarios/{uid}/foto", headers=H,
            json={"foto": base64.b64encode(b"GIF89a" + b"0" * 50).decode()}).status_code == 400, "foto que não é JPEG/PNG -> 400")
ok(adm.post(f"/api/admin/usuarios/{uid}/foto", headers=H, json={"foto": "%%%"}).status_code == 400, "foto inválida -> 400")
ok(vend.post("/api/sessao/foto", headers=H, json={"foto": jpeg}).status_code == 200, "vendedor troca a própria foto")
ok(vend.post(f"/api/admin/usuarios/{uid}/foto", headers=H, json={"foto": jpeg}).status_code == 403,
   "vendedor não troca a foto de outro -> 403")
ok(adm.post(f"/api/admin/usuarios/{uid}/senha", headers=H, json={"senha": "curta"}).status_code == 400, "senha curta -> 400")
ok(adm.post(f"/api/admin/usuarios/{uid}/senha", headers=H, json={"senha": "Nova-senha-forte-1"}).status_code == 200,
   "redefinir senha")
ok(adm.post(f"/api/admin/usuarios/{uid}/spc", headers=H, json={"pode": True}).status_code == 200, "autorizar SPC")
ok(adm.post(f"/api/admin/usuarios/{uid}/ativo", headers=H, json={"ativo": False}).status_code == 200, "desativar")
ok(adm.post("/api/admin/usuarios/1/ativo", headers=H, json={"ativo": False}).status_code == 400, "não desativa o admin")
ok(adm.post("/api/admin/usuarios/2/zerar-2-etapas", headers=H).status_code == 200
   and "2" not in adm.get("/api/admin/usuarios").json()["mfa"], "zerar 2 etapas de quem trocou de celular")
ok(adm.post("/api/admin/usuarios/1/zerar-2-etapas", headers=H).status_code == 400, "não zera as próprias 2 etapas")
r = adm.post("/api/admin/perfis", headers=H, json={"nome": "Financeiro", "cor": "#15803d", "telas": ["dashboard", "relatorio"]})
ok(r.status_code == 200, "criar perfil")
pid = r.json()["id"]
ok(adm.post("/api/admin/perfis", headers=H, json={"nome": "X", "cor": "azul", "telas": ["dashboard"]}).status_code == 422,
   "cor inválida -> 422")
ok(adm.post(f"/api/admin/perfis/{pid}", headers=H, json={"nome": "Financeiro", "cor": "#15803D", "telas": ["dashboard"]}).status_code == 200,
   "editar perfil")
ok(adm.post("/api/admin/perfis/2/excluir", headers=H).status_code == 400, "perfil padrão não é excluído")
ok(adm.post(f"/api/admin/perfis/{pid}/excluir", headers=H).status_code == 200, "excluir perfil sem usuários")
ok(adm.get("/api/spc/relatorio").status_code == 200 and "***" in adm.get("/api/spc/relatorio").json()["consultas"][0]["cpf"],
   "relatório do SPC com CPF mascarado")
ok(vend.get("/api/spc/relatorio").status_code == 403, "vendedor sem a tela SPC -> 403")
ok(gest.get("/api/gestor/painel").status_code == 200 and vend.get("/api/gestor/painel").status_code == 403, "painel do gestor")
ok(gest.post("/api/clientes/555937/categoria", headers=H, json={"categoria": "borracha"}).status_code == 200, "gestor muda categoria")
ok(vend.post("/api/clientes/555937/categoria", headers=H, json={"categoria": "borracha"}).status_code == 403, "vendedor não muda categoria")
ok(gest.post("/api/clientes/700101/passar", headers=H, json={"vendedor_id": 3}).status_code == 200,
   "gestor passa cliente para um vendedor (Carteiras)")
print("\nTUDO CERTO" if not falhas else f"\n{falhas} FALHA(S)")
sys.exit(1 if falhas else 0)
