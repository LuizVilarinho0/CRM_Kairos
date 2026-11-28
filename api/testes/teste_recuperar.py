""""Esqueceu a senha?" com o banco simulado.  Rodar: testar.bat"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pyotp  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import banco_falso as bf  # noqa: E402
import banco_falso_admin  # noqa: E402
from kairos import seguranca  # noqa: E402
from kairos.principal import app  # noqa: E402

banco_falso_admin.instalar()
URL = "http://localhost:8080"
H = {"Origin": URL, "X-Kairos": "1"}
falhas = 0


def ok(cond, msg):
    global falhas
    print(("OK    " if cond else "FALHA ") + msg)
    falhas += 0 if cond else 1


def limpar_limites():
    seguranca.LIMITE_LOGIN_IP._eventos.clear()
    seguranca.LIMITE_LOGIN_USUARIO._eventos.clear()


# Beatriz cadastra o app autenticador (primeiro login)
c = TestClient(app, base_url=URL)
r = c.post("/api/sessao/entrar", json={"login": "beatriz", "senha": "Cafe-com-leite-9h"}, headers=H)
totp = pyotp.TOTP(r.json()["chave"].replace(" ", ""))
c.post("/api/sessao/codigo", json={"codigo": totp.now(), "confiar": True}, headers=H)
ok(c.get("/api/sessao/eu").status_code == 200 and bf.DISPOSITIVOS, "Beatriz logada, com dispositivo confiável")
bf.MFA["beatriz"]["ultimo_passo"] = 0   # o teste reusa o código atual
limpar_limites()

# ---------------------------------------------------------------- passo 1: usuário + código
n = TestClient(app, base_url=URL)
COD = "/api/sessao/recuperar/codigo"
ok(n.post(COD, json={"login": "beatriz", "codigo": "123456"}).status_code == 403, "sem cabeçalho anti-CSRF -> 403")
r = n.post(COD, json={"login": "ninguem", "codigo": "123456"}, headers=H)
ok(r.status_code == 400 and r.json()["detail"] == "Usuário ou código incorretos.", "login inexistente: mensagem genérica")
r = n.post(COD, json={"login": "helena", "codigo": "123456"}, headers=H)
ok(r.status_code == 400 and "administrador" in r.json()["detail"], "sem 2 etapas: fala com o admin")
r = n.post(COD, json={"login": "beatriz", "codigo": "000000"}, headers=H)
ok(r.status_code == 400 and r.json()["detail"] == "Usuário ou código incorretos." and bf.FALHAS["beatriz"] == 1,
   "código errado: conta como tentativa errada no banco")
ok(n.post("/api/sessao/recuperar/senha", json={"nova": "Bola-de-gude-azul-7"}, headers=H).status_code == 401,
   "sem o código certo não cria senha")
bf.FORA_DO_HORARIO.add("beatriz")
r = n.post(COD, json={"login": "beatriz", "codigo": totp.now()}, headers=H)
ok(r.status_code == 400 and "Fora do horário" in r.json()["detail"], "fora do horário: bloqueado")
bf.FORA_DO_HORARIO.discard("beatriz")

r = n.post(COD, json={"login": " Beatriz ", "codigo": totp.now()}, headers=H)
ok(r.status_code == 200, "código certo -> pode criar a nova senha")
rec = next((v for k, v in r.headers.multi_items() if k == "set-cookie" and v.startswith("kairos_rec=")), "")
ok("httponly" in rec.lower() and "path=/api/sessao" in rec.lower() and "max-age=600" in rec.lower(),
   "tíquete em cookie HttpOnly, só em /api/sessao, 10 minutos")
ok(bf.FALHAS["beatriz"] == 0, "código certo zera as tentativas erradas")
r = TestClient(app, base_url=URL).post(COD, json={"login": "beatriz", "codigo": totp.now()}, headers=H)
ok(r.status_code == 400 and "já foi usado" in r.json()["detail"], "o mesmo código não vale duas vezes")

# ---------------------------------------------------------------- passo 2: nova senha
SEN = "/api/sessao/recuperar/senha"
r = n.post(SEN, json={"nova": "curta"}, headers=H)
ok(r.status_code == 400 and "12 caracteres" in r.json()["detail"], "regras de senha valem")
r = n.post(SEN, json={"nova": "Bola-de-gude-azul-7"}, headers=H)
ok(r.status_code == 200, "nova senha salva")
ok(n.post(SEN, json={"nova": "Outra-bola-azul-8"}, headers=H).status_code == 401, "tíquete só vale uma vez")
ok(c.get("/api/sessao/eu").status_code == 401, "sessões abertas caíram")
ok(not bf.DISPOSITIVOS, "dispositivos confiáveis esquecidos")
limpar_limites()
ok(TestClient(app, base_url=URL).post("/api/sessao/entrar", json={"login": "beatriz", "senha": "Cafe-com-leite-9h"},
                                      headers=H).status_code == 401, "senha antiga não entra")
ok(TestClient(app, base_url=URL).post("/api/sessao/entrar", json={"login": "beatriz", "senha": "Bola-de-gude-azul-7"},
                                      headers=H).json()["etapa"] == "codigo", "senha nova entra (e pede o código)")

# ---------------------------------------------------------------- aviso para o admin
adm = TestClient(app, base_url=URL)
bf.SESSOES["a" * 64] = {"login": "admin", "pendente": False}
adm.cookies.set("kairos_sessao", "a" * 64)
rec = adm.get("/api/admin/usuarios").json()["recuperacoes"]
ok(len(rec) == 1 and rec[0]["login"] == "beatriz", "admin vê: Beatriz redefiniu a própria senha")
vend = TestClient(app, base_url=URL)
bf.SESSOES["c" * 64] = {"login": "helena", "pendente": False}
vend.cookies.set("kairos_sessao", "c" * 64)
ok(vend.post("/api/admin/recuperacoes/vistas", headers=H).status_code == 403, "quem não é admin não marca como visto")
ok(adm.post("/api/admin/recuperacoes/vistas", headers=H).status_code == 200
   and adm.get("/api/admin/usuarios").json()["recuperacoes"] == [], "admin marca o aviso como visto")

# ---------------------------------------------------------------- limites
limpar_limites()
st = [TestClient(app, base_url=URL).post(COD, json={"login": "beatriz", "codigo": "111111"}, headers=H).status_code
      for _ in range(9)]
ok(st[-1] == 429, f"muitas tentativas no mesmo usuário -> 429 {st}")

# API ainda com o papel crm_app (sem crm_web)
limpar_limites()
bf.SEM_PAPEL_WEB = True
r = TestClient(app, base_url=URL).post(COD, json={"login": "beatriz", "codigo": "111111"}, headers=H)
ok(r.status_code == 503 and "ainda não está ativada" in r.json()["detail"], "servidor sem crm_web: avisa para falar com o admin")
bf.SEM_PAPEL_WEB = False

print("\nTUDO CERTO" if not falhas else f"\n{falhas} FALHA(S)")
sys.exit(1 if falhas else 0)
