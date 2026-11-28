"""Fluxo completo da API com o banco simulado (sem PostgreSQL).  Rodar: testar_api.bat"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pyotp  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import banco_falso  # noqa: E402
from kairos import mfa  # noqa: E402
from kairos.principal import app  # noqa: E402

banco_falso.instalar()
URL = "http://localhost:8080"
H = {"Origin": URL, "X-Kairos": "1"}
falhas = 0


def ok(cond, msg):
    global falhas
    print(("OK    " if cond else "FALHA ") + msg)
    falhas += 0 if cond else 1


c = TestClient(app, base_url=URL)
r = c.get("/api/saude")
ok(r.status_code == 200, "saúde")
for k in ("content-security-policy", "x-frame-options", "x-content-type-options", "referrer-policy", "cache-control"):
    ok(k in r.headers, f"cabeçalho de segurança {k}")
ok(c.post("/api/sessao/entrar", json={"login": "beatriz", "senha": "x"}).status_code == 403,
   "POST sem cabeçalho X-Kairos / origem -> 403 (anti-CSRF)")
ok(c.post("/api/sessao/entrar", json={"login": "beatriz", "senha": "x"},
          headers={"Origin": "https://site-malicioso.com", "X-Kairos": "1"}).status_code == 403,
   "POST vindo de outro site -> 403")
ok(TestClient(app, base_url="http://evil.com").get("/api/painel").status_code == 400, "host desconhecido -> 400")
ok(TestClient(app, base_url="http://10.0.0.5:10000").get("/api/saude").status_code == 200,
   "checagem de saúde do Render pelo IP interno -> 200")
ok(c.post("/api/sessao/entrar", json={"login": "beatriz", "senha": "errada"}, headers=H).status_code == 401,
   "senha errada -> 401")
ok(c.get("/api/painel").status_code == 401, "painel sem login -> 401")

r = c.post("/api/sessao/entrar", json={"login": "beatriz", "senha": "Cafe-com-leite-9h"}, headers=H)
ok(r.status_code == 200 and r.json()["etapa"] == "cadastrar", "senha certa -> pede para cadastrar o app (sem 2FA)")
ok(r.json()["qr_svg"].startswith("data:image/svg+xml"), "QR code como imagem data: (sem HTML injetado)")
ok("kairos_sessao" not in c.cookies, "nenhum cookie de sessão antes do código")
ok(c.get("/api/sessao/eu").status_code == 401, "sessão pendente não abre nada")
segredo = r.json()["chave"].replace(" ", "")
ok(c.post("/api/sessao/codigo", json={"codigo": "000000"}, headers=H).status_code == 400, "código errado -> 400")
cod = pyotp.TOTP(segredo).now()
r = c.post("/api/sessao/codigo", json={"codigo": cod}, headers=H)
ok(r.status_code == 200 and r.json()["usuario"]["login"] == "beatriz", "código certo -> entrou")
setc = r.headers.get("set-cookie", "")
ok("httponly" in setc.lower() and "samesite=strict" in setc.lower(), "cookie de sessão HttpOnly + SameSite=Strict")
cif = banco_falso.MFA["beatriz"]["segredo_cifrado"]
ok(segredo not in cif and mfa.decifrar(cif, 2) == segredo, "segredo do app guardado CIFRADO")
try:
    mfa.decifrar(cif, 5)
    ok(False, "segredo de um usuário serviu para outro")
except Exception:  # noqa: BLE001
    ok(True, "segredo cifrado de um usuário não serve para outro")
ok(c.get("/api/sessao/eu").json()["usuario"]["nome"] == "Beatriz Moura", "/eu com o cookie")
p = c.get("/api/painel?mes=2026-11")
ok(p.status_code == 200 and p.json()["meta"] == 240000, "Dashboard")
ok(c.get("/api/painel?mes=2026-13").status_code == 400, "mês inválido -> 400")
ok(c.get("/api/painel", params={"mes": "2026-11';drop"}).status_code in (400, 422), "parâmetro malicioso recusado")
ok(c.get("/api/vendedores").json() == [], "vendedor não recebe a lista de vendedores")
# atalhos favoritos da Home (migração 027)
r = c.get("/api/sessao/atalhos")
ok(r.status_code == 200 and r.json() == {"favoritos": [], "disponivel": True}, "Home: sem favoritos no começo")
r = c.post("/api/sessao/atalhos", json={"telas": ["oportunidades", "dashboard", "oportunidades"]}, headers=H)
ok(r.status_code == 200 and r.json()["favoritos"] == ["oportunidades", "dashboard"], "Home: grava sem repetir, na ordem")
ok(c.get("/api/sessao/atalhos").json()["favoritos"] == ["oportunidades", "dashboard"], "Home: favoritos voltam do banco")
r = c.post("/api/sessao/atalhos", json={"telas": ["usuarios"]}, headers=H)
ok(r.status_code == 400 and "liberadas" in r.json()["detail"], "Home: tela não liberada não vira favorito")
ok(c.post("/api/sessao/atalhos", json={"telas": ["x'; drop"]}, headers=H).status_code == 422, "Home: chave inválida -> 422")
ok(c.post("/api/sessao/atalhos", json={"telas": []}).status_code == 403, "Home: gravar sem o cabeçalho anti-CSRF -> 403")
ok(c.post("/api/sessao/sair", headers=H).status_code == 200, "sair")
ok(c.get("/api/sessao/eu").status_code == 401, "depois de sair -> 401")

c2 = TestClient(app, base_url=URL)
r = c2.post("/api/sessao/entrar", json={"login": "beatriz", "senha": "Cafe-com-leite-9h"}, headers=H)
ok(r.json()["etapa"] == "codigo" and "qr_svg" not in r.json(), "segundo login -> só pede o código (sem QR)")
r = c2.post("/api/sessao/codigo", json={"codigo": cod}, headers=H)
ok(r.status_code == 400 and "já foi usado" in r.json()["detail"], "o mesmo código não vale duas vezes")
for _ in range(4):
    r = c2.post("/api/sessao/codigo", json={"codigo": "123456"}, headers=H)
ok(r.status_code == 401 and "muitas vezes" in r.json()["detail"], "5 códigos errados -> volta para a senha")
ok(c2.get("/api/sessao/eu").status_code == 401, "e a sessão pendente foi encerrada")

c3 = TestClient(app, base_url=URL)
st = [c3.post("/api/sessao/entrar", json={"login": "helena", "senha": "x"}, headers=H).status_code for _ in range(9)]
ok(st[-1] == 429, f"muitas senhas erradas no mesmo usuário -> 429 {st}")
ok(c.get("/api/nao-existe").status_code == 404, "rota de API inexistente -> 404")
r = c.post("/api/sessao/entrar", content=b"x" * 70000, headers=H | {"Content-Type": "application/json"})
ok(r.status_code == 413, "pedido gigante recusado (413)")
ok(c.get("/").status_code == 200 and "Kairos" in c.get("/").text, "site servido pela API")
ok(c.get("/../../api/.env").status_code in (200, 404) and "MFA_CHAVE" not in c.get("/..%2f.env").text,
   "não sai da pasta do site")
print(f"\n{'TUDO CERTO' if not falhas else f'{falhas} FALHA(S)'} · funções do banco usadas: "
      f"{sorted(set(banco_falso.CHAMADAS))}")
sys.exit(1 if falhas else 0)
