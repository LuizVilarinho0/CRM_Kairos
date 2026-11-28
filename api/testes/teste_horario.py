"""Dispositivo confiável (2 etapas) e horário de acesso, com o banco simulado.  Rodar: testar.bat"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pyotp  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import banco_falso as bf  # noqa: E402
import banco_falso_admin  # noqa: E402
from kairos.principal import app  # noqa: E402

banco_falso_admin.instalar()
URL = "http://localhost:8080"
H = {"Origin": URL, "X-Kairos": "1"}
BEATRIZ = {"login": "beatriz", "senha": "Cafe-com-leite-9h"}
falhas = 0


def ok(cond, msg):
    global falhas
    print(("OK    " if cond else "FALHA ") + msg)
    falhas += 0 if cond else 1


# ---------------------------------------------------------------- dispositivo confiável
c = TestClient(app, base_url=URL)
r = c.post("/api/sessao/entrar", json=BEATRIZ, headers=H)
segredo = r.json()["chave"].replace(" ", "")
totp = pyotp.TOTP(segredo)
r = c.post("/api/sessao/codigo", json={"codigo": totp.now(), "confiar": True}, headers=H)
ok(r.status_code == 200, "código certo + 'confiar neste dispositivo' -> entrou")
setc = [v for k, v in r.headers.multi_items() if k == "set-cookie"]
disp = next((v for v in setc if v.startswith("kairos_disp=")), "")
ok(disp != "", "navegador recebeu o cookie do dispositivo")
ok("httponly" in disp.lower() and "samesite=strict" in disp.lower() and "path=/api/sessao" in disp.lower(),
   "cookie do dispositivo HttpOnly + SameSite=Strict, só em /api/sessao")
ok("max-age=2592000" in disp.lower(), "cookie do dispositivo vale 30 dias")
ok(len(bf.DISPOSITIVOS) == 1, "dispositivo registrado no banco")
c.post("/api/sessao/sair", headers=H)
ok(c.cookies.get("kairos_disp") is not None, "sair NÃO esquece o dispositivo confiável")

r = c.post("/api/sessao/entrar", json=BEATRIZ, headers=H)
ok(r.status_code == 200 and r.json()["etapa"] == "pronto" and r.json()["usuario"]["login"] == "beatriz",
   "próximo login no mesmo navegador: entra sem o código")
ok(c.get("/api/sessao/eu").status_code == 200, "e a sessão está aberta")
c.post("/api/sessao/sair", headers=H)

r = c.post("/api/sessao/entrar", json=BEATRIZ | {"senha": "errada"}, headers=H)
ok(r.status_code == 401, "dispositivo confiável NÃO dispensa a senha")

outro = TestClient(app, base_url=URL)
r = outro.post("/api/sessao/entrar", json=BEATRIZ, headers=H)
ok(r.json()["etapa"] == "codigo", "outro navegador (sem o cookie): pede o código")
outro.cookies.set("kairos_disp", "f" * 64, path="/api/sessao")
r = outro.post("/api/sessao/entrar", json=BEATRIZ, headers=H)
ok(r.json()["etapa"] == "codigo", "cookie de dispositivo inventado: pede o código")

# mesmo navegador, outra pessoa: o dispositivo é da Beatriz
bf.MFA["helena"] = {"segredo_cifrado": "x", "ultimo_passo": 0}
r = c.post("/api/sessao/entrar", json={"login": "helena", "senha": "Gestao-forte-2026"}, headers=H)
ok(r.json()["etapa"] == "codigo", "dispositivo de outra pessoa não vale (pede o código)")

# sem marcar "confiar": não cria dispositivo
n = len(bf.DISPOSITIVOS)
c3 = TestClient(app, base_url=URL)
c3.post("/api/sessao/entrar", json=BEATRIZ, headers=H)
bf.MFA["beatriz"]["ultimo_passo"] = 0
r = c3.post("/api/sessao/codigo", json={"codigo": totp.now()}, headers=H)
ok(r.status_code == 200 and len(bf.DISPOSITIVOS) == n and "kairos_disp" not in r.headers.get("set-cookie", ""),
   "sem marcar 'confiar': não guarda o dispositivo")

# admin esquece os dispositivos da Beatriz
adm = TestClient(app, base_url=URL)
bf.SESSOES["a" * 64] = {"login": "admin", "pendente": False}
adm.cookies.set("kairos_sessao", "a" * 64)
ok(adm.get("/api/admin/usuarios").json()["dispositivos"].get("2") == 1, "admin vê os dispositivos confiáveis de cada um")
ok(adm.post("/api/admin/usuarios/2/esquecer-dispositivos", headers=H).status_code == 200, "admin esquece os dispositivos")
r = c.post("/api/sessao/entrar", json=BEATRIZ, headers=H)
ok(r.json()["etapa"] == "codigo", "depois disso, o navegador volta a pedir o código")

# ---------------------------------------------------------------- horário
vend = TestClient(app, base_url=URL)
bf.SESSOES["c" * 64] = {"login": "beatriz", "pendente": False}
vend.cookies.set("kairos_sessao", "c" * 64)
r = vend.get("/api/sessao/horario")
ok(r.status_code == 200 and "T18:00:00" in r.json()["encerra_em"] and r.json()["aviso_minutos"] == 20,
   "/horario diz quando a sessão termina")
ok(adm.get("/api/sessao/horario").json()["encerra_em"] is None, "admin: sem fim")
ok(TestClient(app, base_url=URL).get("/api/sessao/horario").status_code == 401, "/horario sem login -> 401")

from kairos import seguranca  # noqa: E402

seguranca.LIMITE_LOGIN_USUARIO._eventos.clear()   # o teste já entrou muitas vezes com a Beatriz
seguranca.LIMITE_LOGIN_IP._eventos.clear()
bf.FORA_DO_HORARIO.add("beatriz")
r = vend.get("/api/sessao/horario")
ok(r.status_code == 401 and "Fora do horário de expediente" in r.json()["detail"], "passou do horário: sai (401 com o aviso)")
r = TestClient(app, base_url=URL).post("/api/sessao/entrar", json=BEATRIZ, headers=H)
ok(r.status_code == 401 and r.json()["detail"] == bf.MSG_HORARIO,
   "fora do horário: não entra, com a mensagem 'Fora do horário de expediente (seg–sex, 8h–18h)...'")
r = c.post("/api/sessao/entrar", json=BEATRIZ, headers=H)
ok(r.status_code == 401 and "Fora do horário" in r.json()["detail"], "nem com dispositivo confiável")
bf.FORA_DO_HORARIO.discard("beatriz")

# liberações (aba do admin)
LIB = {"usuario_id": 2, "data": "2026-11-10", "de": "18:00", "ate": "20:00", "motivo": "Fechamento"}
ok(vend.get("/api/admin/horario").status_code == 403, "vendedor não vê as liberações")
ok(vend.post("/api/admin/horario", headers=H, json=LIB).status_code == 403, "vendedor não libera horário")
ok(adm.post("/api/admin/horario", headers=H, json=LIB | {"de": "25:00"}).status_code == 422, "hora inválida -> 422")
ok(adm.post("/api/admin/horario", headers=H, json=LIB | {"de": "18:00'; drop"}).status_code == 422, "texto malicioso -> 422")
ok(adm.post("/api/admin/horario", headers=H, json=LIB | {"ate": "17:00"}).status_code == 400, "fim antes do início -> 400")
ok(adm.post("/api/admin/horario", headers=H, json=LIB | {"usuario_id": 1}).status_code == 400, "admin não precisa de liberação")
r = adm.post("/api/admin/horario", headers=H, json=LIB)
ok(r.status_code == 200, "liberar Beatriz hoje até as 20h")
lid = r.json()["id"]
lst = adm.get("/api/admin/horario").json()
ok(lst["liberacoes"][0]["fim"].startswith("2026-11-10T20:00") and lst["expediente"]["texto"].startswith("Segunda"),
   "lista de liberações + expediente")
ok(adm.post(f"/api/admin/horario/{lid}/cancelar", headers=H).status_code == 200, "cancelar liberação")
ok(adm.post(f"/api/admin/horario/{lid}/cancelar", headers=H).status_code == 400, "cancelar de novo -> 400")

print("\nTUDO CERTO" if not falhas else f"\n{falhas} FALHA(S)")
sys.exit(1 if falhas else 0)
