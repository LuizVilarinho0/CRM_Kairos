"""Contatos (pessoas) e anexos das fichas (migração 034) com o banco simulado.  Rodar: testar.bat"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fastapi.testclient import TestClient  # noqa: E402

import banco_falso  # noqa: E402
import banco_falso_leads as bl  # noqa: E402
import banco_falso_pessoas as bp  # noqa: E402
from kairos.principal import app  # noqa: E402

bl.instalar(com_exemplos=True)
URL = "http://localhost:8080"
H = {"Origin": URL, "X-Kairos": "1"}
falhas = 0


def ok(cond, msg):
    global falhas
    print(("OK    " if cond else "FALHA ") + msg)
    falhas += 0 if cond else 1


def cliente(login):
    token = {"beatriz": "b1" * 32, "helena": "c2" * 32}[login]
    banco_falso.SESSOES[token] = {"login": login, "pendente": False}
    c = TestClient(app, base_url=URL)
    c.cookies.set("kairos_sessao", token)
    return c


le, gestora = cliente("beatriz"), cliente("helena")
lead = next(iter(bl.LEADS.values()))

# ---------------------------------------------------------------- contatos
r = le.post("/api/clientes/555937/pessoas", headers=H, json={"nome": "Otávio Nunes", "cargo": "Compras", "telefone": "(11) 99003-1004",
                                                              "whatsapp": True, "principal": True})
ok(r.status_code == 200 and r.json()["principal"] and r.json()["pode_excluir"], "criar contato")
pid = r.json()["id"]
le.post("/api/clientes/555937/pessoas", headers=H, json={"nome": "Ana Lima", "email": "ana@empresa.com.br", "principal": True})
lst = le.get("/api/clientes/555937/pessoas").json()
ok([x["nome"] for x in lst] == ["Ana Lima", "Otávio Nunes"] and not lst[1]["principal"], "só um principal")
r = le.post("/api/clientes/555937/pessoas", headers=H, json={"nome": "X", "telefone": "11990031004"})
ok(r.status_code == 400 and "Já existe" in r.json()["detail"], "telefone duplicado -> 400")
ok(le.post("/api/clientes/555937/pessoas", headers=H, json={"nome": "X"}).status_code == 400, "sem telefone nem e-mail -> 400")
ok(le.post("/api/clientes/555937/pessoas", headers=H, json={"nome": ""}).status_code == 422, "sem nome -> 422")
ok(le.post("/api/clientes/555937/pessoas", headers=H, json={"nome": "X", "telefone": "1", "extra": 1}).status_code == 422, "campo desconhecido -> 422")
r = le.post(f"/api/clientes/555937/pessoas/{pid}", headers=H, json={"nome": "Otávio N.", "telefone": "(11) 99003-1004", "cargo": "Gerente"})
ok(r.status_code == 200 and r.json()["cargo"] == "Gerente", "editar contato")
ok(le.get("/api/clientes/999/pessoas").status_code == 404, "cliente fora da carteira -> 404")
ok(le.get("/api/outros/555937/pessoas").status_code in (404, 422), "tipo de ficha inválido")
ok(le.post(f"/api/leads/{lead['id']}/pessoas", headers=H, json={"nome": "Pessoa do lead", "telefone": "4133334444"}).status_code == 200,
   "contato em lead")
ok(len(le.get(f"/api/leads/{lead['id']}/pessoas").json()) == 1, "lista do lead")
ok(le.post("/api/clientes/555937/pessoas", json={"nome": "X", "email": "x@x.com"}).status_code == 403, "sem anti-CSRF -> 403")
ok(gestora.post(f"/api/pessoas/{pid}/excluir", headers=H).status_code == 200, "gestora exclui contato")

# ---------------------------------------------------------------- anexos
PDF = b"%PDF-1.4\n% teste\n" + b"0" * 2000
r = le.post("/api/clientes/555937/anexos?nome=Proposta%20Aurora%20v2.pdf&descricao=Proposta", headers=H | {"Content-Type": "application/octet-stream"}, content=PDF)
ok(r.status_code == 200 and r.json()["nome"] == "Proposta Aurora v2.pdf" and r.json()["tamanho"] == len(PDF), "enviar PDF")
aid = r.json()["id"]
d = le.get(f"/api/anexos/{aid}/arquivo")
ok(d.status_code == 200 and d.content == PDF and d.headers["content-type"] == "application/pdf"
   and d.headers["content-disposition"].startswith("inline"), "abrir PDF no navegador (mesmos bytes)")
ok("script-src" not in d.headers["content-security-policy"] and "default-src 'none'" in d.headers["content-security-policy"],
   "anexo vem com CSP fechada (sem script)")
d = le.get(f"/api/anexos/{aid}/arquivo?baixar=1")
ok(d.headers["content-disposition"].startswith("attachment") and "filename*=UTF-8''Proposta%20Aurora%20v2.pdf" in d.headers["content-disposition"],
   "baixar com o nome certo")
r = le.post("/api/clientes/555937/anexos?nome=foto.pdf", headers=H, content=b"<html><script>alert(1)</script>")
ok(r.status_code == 400 and "não é de um arquivo .pdf" in r.json()["detail"], "HTML disfarçado de PDF -> recusado")
ok(le.post("/api/clientes/555937/anexos?nome=virus.exe", headers=H, content=b"MZ\x90\x00").status_code == 400, ".exe -> recusado")
ok(le.post("/api/clientes/555937/anexos?nome=pagina.html", headers=H, content=b"<html>").status_code == 400, ".html -> recusado")
ok(le.post("/api/clientes/555937/anexos?nome=vazio.txt", headers=H, content=b"").status_code == 400, "vazio -> 400")
r = le.post("/api/clientes/555937/anexos?nome=..%2F..%2Fetc%2Fdesenho.dxf", headers=H, content=b"0\nSECTION\n")
ok(r.status_code == 200 and r.json()["nome"] == "desenho.dxf", "nome com pastas vira só o nome do arquivo")
dx = le.get(f"/api/anexos/{r.json()['id']}/arquivo")
ok(dx.headers["content-disposition"].startswith("attachment"), "DXF sempre como download")
grande = b"%PDF-" + b"0" * (10 * 1024 * 1024)
ok(le.post("/api/clientes/555937/anexos?nome=grande.pdf", headers=H, content=grande).status_code == 413, "maior que 10 MB -> 413")
ok(le.post("/api/clientes/555937/contato", headers=H, content=b"x" * 70000).status_code == 413, "outras rotas continuam com o limite pequeno")
lst = le.get("/api/clientes/555937/anexos").json()
ok([a["nome"] for a in lst] == ["desenho.dxf", "Proposta Aurora v2.pdf"], "listar anexos (mais novo primeiro)")
ok(le.get("/api/anexos/espaco").json()["usado"] == sum(a["tamanho"] for a in lst), "espaço usado")
ok(le.get("/api/clientes/999/anexos").status_code == 404, "anexos de cliente fora da carteira -> 404")
ok(le.post(f"/api/leads/{lead['id']}/anexos?nome=cartao.png", headers=H, content=b"\x89PNG\r\n\x1a\n" + b"0" * 50).status_code == 200,
   "anexo em lead (PNG)")
ok(le.post("/api/clientes/555937/anexos?nome=a.pdf", content=PDF).status_code == 403, "upload sem anti-CSRF -> 403")
bp.LIMITE_TOTAL["bytes"] = 3000
r = le.post("/api/clientes/555937/anexos?nome=outro.pdf", headers=H, content=PDF)
ok(r.status_code == 400 and "espaço" in r.json()["detail"], "espaço total acabou -> 400")
bp.LIMITE_TOTAL["bytes"] = 800 * 1048576

# excluir: quem enviou ou gestor
ok(gestora.post(f"/api/anexos/{aid}/excluir", headers=H).status_code == 200 and le.get(f"/api/anexos/{aid}/arquivo").status_code == 404,
   "gestora exclui anexo")
sem = TestClient(app, base_url=URL)
ok(sem.get("/api/clientes/555937/anexos").status_code == 401 and sem.get(f"/api/anexos/{aid}/arquivo").status_code == 401, "sem login -> 401")

print("\nTUDO CERTO" if not falhas else f"\n{falhas} FALHA(S)")
sys.exit(1 if falhas else 0)
