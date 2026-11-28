"""Avisos no celular (Web Push, migração 038).  Rodar: testar.bat

1. A criptografia: o teste faz o papel do celular (decifra o conteúdo como manda a RFC 8291 e confere a assinatura
   VAPID da RFC 8292). Se isto passa, Google, Apple e Mozilla aceitam e o celular lê.
2. A API: autorizar/desligar o aparelho, quem recebe o aviso e o aparelho recusado sendo apagado.
"""
import base64
import json
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature  # noqa: E402
from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: E402
from cryptography.hazmat.primitives.kdf.hkdf import HKDF  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import banco_falso  # noqa: E402
import banco_falso_chat as bc  # noqa: E402
import banco_falso_leads as bl  # noqa: E402
from kairos import push  # noqa: E402
from kairos.principal import app  # noqa: E402
from kairos.rotas import conversas  # noqa: E402

falhas = 0


def ok(cond, msg):
    global falhas
    print(("OK    " if cond else "FALHA ") + msg)
    falhas += 0 if cond else 1


# ---------------------------------------------------------------- 1. criptografia (o teste é o celular)
class Celular:
    def __init__(self):
        self.priv = ec.generate_private_key(ec.SECP256R1())
        self.pub = self.priv.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        self.auth = bytes(range(16))

    def chaves(self, endpoint):
        return {"endpoint": endpoint, "p256dh": push.b64u(self.pub), "auth": push.b64u(self.auth)}

    def decifrar(self, corpo: bytes) -> bytes:
        sal, rs, n = corpo[:16], int.from_bytes(corpo[16:20], "big"), corpo[20]
        as_pub = corpo[21:21 + n]
        cifrado = corpo[21 + n:]
        assert rs == 4096 and n == 65
        comp = self.priv.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_pub))
        ikm = HKDF(hashes.SHA256(), 32, salt=self.auth, info=b"WebPush: info\x00" + self.pub + as_pub).derive(comp)
        cek = HKDF(hashes.SHA256(), 16, salt=sal, info=b"Content-Encoding: aes128gcm\x00").derive(ikm)
        nonce = HKDF(hashes.SHA256(), 12, salt=sal, info=b"Content-Encoding: nonce\x00").derive(ikm)
        claro = AESGCM(cek).decrypt(nonce, cifrado, None)
        assert claro.endswith(b"\x02")
        return claro[:-1]


chave = push.nova_chave()
ok(len(push.de64u(chave)) == 32 and len(push.de64u(push.chave_publica(chave))) == 65, "chave nova: 32 bytes; pública: ponto de 65 bytes")
cel = Celular()
dados = {"titulo": "Diego Prado", "texto": "Você já mandou a proposta? Ação ✓", "url": "/conversas/2"}
corpo = push.cifrar(json.dumps(dados, ensure_ascii=False).encode(), push.b64u(cel.pub), push.b64u(cel.auth))
ok(json.loads(cel.decifrar(corpo)) == dados, "o celular decifra o aviso (RFC 8291), acentos incluídos")
ok(b"proposta" not in corpo, "o texto não vai às claras para o serviço de push")

ENDP = "https://fcm.googleapis.com/fcm/send/abc123def456ghi789"
cab = push.vapid(ENDP, chave, agora=1_800_000_000)
t, k = cab.removeprefix("vapid t=").split(", k=")
h, c, a = t.split(".")
claims = json.loads(push.de64u(c))
ok(json.loads(push.de64u(h)) == {"typ": "JWT", "alg": "ES256"}, "VAPID: JWT ES256")
ok(claims["aud"] == "https://fcm.googleapis.com" and claims["exp"] == 1_800_003_600 and claims["sub"].startswith("https://"),
   "VAPID: aud = serviço de push, validade 1 h, sub = endereço do site")
assin = push.de64u(a)
pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), push.de64u(k))
try:
    pub.verify(encode_dss_signature(int.from_bytes(assin[:32], "big"), int.from_bytes(assin[32:], "big")),
               f"{h}.{c}".encode(), ec.ECDSA(hashes.SHA256()))
    ok(k == push.chave_publica(chave), "VAPID: assinatura confere com a chave pública que vai ao navegador")
except Exception:  # noqa: BLE001
    ok(False, "VAPID: assinatura confere com a chave pública que vai ao navegador")

for e, esperado in [(ENDP, True), ("https://web.push.apple.com/QGabc", True), ("https://updates.push.services.mozilla.com/wpush/v2/x", True),
                    ("https://wns2-bn3p.notify.windows.com/w/?token=x", True), ("http://fcm.googleapis.com/fcm/send/x", False),
                    ("https://fcm.googleapis.com.ataque.com/x", False), ("https://169.254.169.254/latest/meta-data", False),
                    ("https://localhost/x", False), ("https://user@fcm.googleapis.com/x", False), ("https://fcm.googleapis.com:8443/x", False)]:
    ok(push.endereco_aceito(e) is esperado, f"endereço {'aceito' if esperado else 'recusado'}: {e}")


class HttpFalso:
    def __init__(self, status=201):
        self.status, self.pedidos = status, []

    def post(self, url, **kw):
        self.pedidos.append((url, kw))
        return type("R", (), {"status_code": self.status})()


http = HttpFalso()
ok(push.enviar(cel.chaves(ENDP), dados, chave, http=http) == 201, "enviar: o serviço aceitou (201)")
url, kw = http.pedidos[0]
ok(kw["headers"]["Content-Encoding"] == "aes128gcm" and kw["headers"]["Urgency"] == "high" and kw["headers"]["TTL"] == "43200"
   and kw["allow_redirects"] is False, "cabeçalhos do push (cifrado, urgente, guarda 12 h, sem seguir redirecionamento)")
ok(json.loads(cel.decifrar(kw["data"])) == dados, "o que foi enviado o celular lê")
ok(push.enviar(cel.chaves("https://169.254.169.254/x"), dados, chave, http=http) == 0 and len(http.pedidos) == 1,
   "endereço fora dos serviços de push: nem tenta enviar")

# ---------------------------------------------------------------- 2. API
bl.instalar()
URL = "http://localhost:8080"
H = {"Origin": URL, "X-Kairos": "1"}


def cliente(login):
    token = {"beatriz": "a7" * 32, "helena": "b8" * 32, "admin": "c9" * 32}[login]
    banco_falso.SESSOES[token] = {"login": login, "pendente": False}
    cl = TestClient(app, base_url=URL)
    cl.cookies.set("kairos_sessao", token)
    return cl


beatriz, helena, admin = cliente("beatriz"), cliente("helena"), cliente("admin")
LE, CA = banco_falso.USUARIOS["beatriz"]["id"], banco_falso.USUARIOS["helena"]["id"]

conversas.chave_push = lambda: ""
ok(beatriz.get("/api/chat/push").json() == {"chave": None}, "servidor sem a chave: o site sabe que não há avisos")
cel_carla = Celular()
ok(helena.post("/api/chat/push/inscrever", json=cel_carla.chaves(ENDP) | {"aparelho": "Android · Chrome"}, headers=H).status_code == 400,
   "sem a chave no servidor, não autoriza")

conversas.chave_push = lambda: chave
ok(beatriz.get("/api/chat/push").json()["chave"] == push.chave_publica(chave), "a chave pública vai para o navegador")
ok(helena.post("/api/chat/push/inscrever", json=cel_carla.chaves("https://169.254.169.254/latest"), headers=H).status_code == 400,
   "endereço que não é de serviço de push é recusado (o servidor não chama endereço interno)")
ok(helena.post("/api/chat/push/inscrever", json=cel_carla.chaves(ENDP) | {"p256dh": "x' OR 1=1"}, headers=H).status_code == 422,
   "chave do aparelho fora do formato: 422")
r = helena.post("/api/sessao/avisos", json=cel_carla.chaves(ENDP) | {"aparelho": "Android · Chrome"}, headers=H)
ok(r.status_code == 200 and r.json()["guardado"] is False and bc.APARELHOS[ENDP]["usuario_id"] == CA,
   "a Helena liga os avisos no celular dela (aparelho não guardado: sem o 'confiar neste dispositivo')")
ok(helena.post("/api/chat/push/inscrever", json=cel_carla.chaves(ENDP), headers=H).json() == {"ok": True, "guardado": False},
   "o endereço antigo (service worker de antes) continua funcionando")
ok(helena.post("/api/chat/push/inscrever", json=cel_carla.chaves(ENDP)).status_code == 403, "sem o cabeçalho anti-CSRF: 403")

enviados = []
conversas.push.enviar = lambda a, d, k, http=None: enviados.append((a["endpoint"], d)) or 201
equipe = beatriz.get("/api/chat/conversas").json()[0]["id"]
helena.get("/api/chat/novidades")
r = beatriz.post(f"/api/chat/conversas/{equipe}/mensagens", json={"texto": "Reunião às 14h"}, headers=H)
mid = r.json()["id"]
ok(r.status_code == 200 and enviados == [(ENDP, {"titulo": "Toda a equipe", "texto": "Beatriz Moura: Reunião às 14h",
                                                  "url": f"/conversas/{equipe}", "conversa": equipe, "tag": f"kairos-msg-{mid}"})],
   "mensagem na equipe: aviso no celular da Helena (título = grupo; texto = quem mandou + mensagem)")
beatriz.post(f"/api/chat/conversas/{equipe}/mensagens", json={"texto": "E traga o relatório"}, headers=H)
ok(len(enviados) == 2 and enviados[0][1]["tag"] != enviados[1][1]["tag"],
   "cada mensagem é um aviso próprio (etiqueta diferente): o segundo não substitui o primeiro")
enviados.clear()
d = beatriz.post("/api/chat/direta", json={"usuario_id": CA}, headers=H).json()["id"]
beatriz.post(f"/api/chat/conversas/{d}/mensagens", json={"texto": "Aprova o desconto?"}, headers=H)
ok(enviados and enviados[0][1]["titulo"] == "Beatriz Moura" and enviados[0][1]["texto"] == "Aprova o desconto?",
   "conversa direta: título = quem mandou; texto = a mensagem (como no WhatsApp)")
enviados.clear()
helena.post(f"/api/chat/conversas/{d}/mensagens", json={"texto": "Aprovo."}, headers=H)
ok(enviados == [], "quem manda não recebe aviso da própria mensagem")
helena.post(f"/api/chat/conversas/{equipe}/silenciar", json={"silenciar": True}, headers=H)
beatriz.post(f"/api/chat/conversas/{equipe}/mensagens", json={"texto": "Outra"}, headers=H)
ok(enviados == [], "conversa silenciada não manda aviso")
helena.post(f"/api/chat/conversas/{equipe}/silenciar", json={"silenciar": False}, headers=H)

conversas.push.enviar = lambda a, d, k, http=None: 410
beatriz.post(f"/api/chat/conversas/{d}/mensagens", json={"texto": "Oi?"}, headers=H)
ok(ENDP not in bc.APARELHOS, "o serviço disse que o aparelho não existe mais (410): ele é apagado")

conversas.push.enviar = lambda a, d, k, http=None: (_ for _ in ()).throw(RuntimeError("rede"))
helena.post("/api/chat/push/inscrever", json=cel_carla.chaves(ENDP), headers=H)
r = beatriz.post(f"/api/chat/conversas/{d}/mensagens", json={"texto": "Falha no aviso não atrapalha"}, headers=H)
ok(r.status_code == 200, "se o aviso falhar, a mensagem é enviada do mesmo jeito")

ok(admin.post("/api/chat/push/remover", json={"endpoint": ENDP}, headers=H).status_code == 200 and ENDP in bc.APARELHOS,
   "outra pessoa não desliga o aparelho da Helena")
ok(helena.post("/api/chat/push/remover", json={"endpoint": ENDP}, headers=H).status_code == 200 and ENDP not in bc.APARELHOS,
   "a Helena desliga os avisos no aparelho dela")

# ---------------------------------------------------------------- já está olhando a conversa (migração 040)
conversas.push.enviar = lambda a, d, k, http=None: enviados.append((a["endpoint"], d)) or 201
helena.post("/api/sessao/avisos", json=cel_carla.chaves(ENDP), headers=H)
ok(helena.get(f"/api/chat/novidades?conversa={d}&depois=0&olhando=true").status_code == 200, "o site diz: estou olhando a conversa")
enviados.clear()
beatriz.post(f"/api/chat/conversas/{d}/mensagens", json={"texto": "Está vendo?"}, headers=H)
ok(enviados == [], "a Helena está com a conversa aberta na tela: não vai aviso para o celular dela")
grupo = beatriz.post("/api/chat/grupos", json={"nome": "Outro assunto", "membros": [CA]}, headers=H).json()["id"]
helena.get(f"/api/chat/novidades?conversa={d}&depois=0&olhando=true")
beatriz.post(f"/api/chat/conversas/{grupo}/mensagens", json={"texto": "Em outra conversa"}, headers=H)
ok([x[1]["texto"] for x in enviados] == ["Beatriz Moura: Em outra conversa"], "mensagem de OUTRA conversa avisa normalmente")
enviados.clear()
helena.get(f"/api/chat/novidades?conversa={d}&depois=0&olhando=false")   # minimizou o app / bloqueou o celular
beatriz.post(f"/api/chat/conversas/{d}/mensagens", json={"texto": "E agora?"}, headers=H)
ok(len(enviados) == 1, "saiu da tela (app minimizado): volta a receber o aviso")
enviados.clear()
helena.get(f"/api/chat/novidades?conversa={d}&depois=0&olhando=true")
for t, x in list(bc.PRESENCA.items()):
    bc.PRESENCA[t] = (x[0], x[1], x[2] - timedelta(seconds=13))   # parou de perguntar (o celular suspendeu o app)
beatriz.post(f"/api/chat/conversas/{d}/mensagens", json={"texto": "Sumiu?"}, headers=H)
ok(len(enviados) == 1, "app suspenso (parou de perguntar): em 12 segundos volta a receber")
helena.get("/api/chat/novidades")   # fora da conversa

# ---------------------------------------------------------------- aparelho guardado x não guardado (migração 039)
conversas.push.enviar = lambda a, d, k, http=None: enviados.append((a["endpoint"], d)) or 201
TOKEN_CARLA = "b8" * 32
ENDP2 = "https://web.push.apple.com/QGcarla-iphone"
helena.post("/api/sessao/avisos", json=cel_carla.chaves(ENDP), headers=H)
banco_falso.SESSOES.pop(TOKEN_CARLA)   # a sessão da Helena acabou (Sair, 1 hora parado, fim do expediente)
enviados.clear()
beatriz.post(f"/api/chat/conversas/{d}/mensagens", json={"texto": "Está aí?"}, headers=H)
ok(enviados == [], "aparelho NÃO guardado: com a sessão encerrada, não recebe mais")

helena = cliente("helena")
banco_falso.DISPOSITIVOS["e1" * 32] = "helena"   # entrou marcando "Confiar neste dispositivo por 30 dias"
helena.cookies.set(conversas.CFG.cookie_dispositivo, "e1" * 32)
r = helena.post("/api/sessao/avisos", json=cel_carla.chaves(ENDP2) | {"aparelho": "iPhone · Safari"}, headers=H)
ok(r.json()["guardado"] is True, "com o 'confiar neste dispositivo', o aparelho fica guardado")
banco_falso.SESSOES.pop(TOKEN_CARLA)   # fechou o app e a sessão acabou
enviados.clear()
beatriz.post(f"/api/chat/conversas/{d}/mensagens", json={"texto": "Chegou o pedido"}, headers=H)
ok([e for e, _ in enviados] == [ENDP2], "aparelho guardado: recebe mesmo com o app fechado e a sessão encerrada (o outro não)")
banco_falso.DISPOSITIVOS.pop("e1" * 32)   # o admin revogou / a senha foi redefinida / passaram 30 dias
enviados.clear()
beatriz.post(f"/api/chat/conversas/{d}/mensagens", json={"texto": "E agora?"}, headers=H)
ok(enviados == [], "confiança revogada ou vencida: para de receber")

helena = cliente("helena")
helena.cookies.set(conversas.CFG.cookie_dispositivo, "nao-e-da-helena")
banco_falso.DISPOSITIVOS["f2" * 32] = "beatriz"
helena.cookies.set(conversas.CFG.cookie_dispositivo, "f2" * 32)
ok(helena.post("/api/sessao/avisos", json=cel_carla.chaves(ENDP2), headers=H).json()["guardado"] is False,
   "o cookie de confiança de OUTRA pessoa não guarda o aparelho da Helena")

print("\nFALHAS:", falhas)
sys.exit(1 if falhas else 0)
