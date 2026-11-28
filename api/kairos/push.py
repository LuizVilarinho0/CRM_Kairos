"""Avisos no celular (Web Push) das Conversas: a mensagem chega mesmo com o Kairos fechado.

Padrões: RFC 8291 (conteúdo cifrado, aes128gcm) e RFC 8292 (VAPID: o Kairos se identifica ao serviço de push).
Só usa a biblioteca cryptography (já usada pela API) e requests; nada de dependência nova.

- A chave PUSH_CHAVE_PRIVADA (P-256, 32 bytes em base64url) fica no api/.env e no Render. A pública sai dela e vai
  para o navegador na hora de autorizar.
- O conteúdo vai CIFRADO para o serviço de push (Google, Apple, Mozilla, Microsoft): só o aparelho lê o texto.
- Só mandamos para os serviços de push conhecidos (ENDERECOS_ACEITOS). O endereço vem do navegador; sem essa
  lista, alguém poderia cadastrar um endereço interno e fazer o servidor chamá-lo.
"""
import base64
import json
import logging
import os
import struct
import time
from urllib.parse import urlparse

import requests
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

log = logging.getLogger("kairos.push")

# serviços de push dos navegadores (Chrome/Edge no Android e no PC, Safari no iPhone e Mac, Firefox, Windows)
ENDERECOS_ACEITOS = ("fcm.googleapis.com", "push.services.mozilla.com", "push.apple.com", "notify.windows.com")
CONTATO_PADRAO = "https://kairos.onrender.com"   # "sub" do VAPID: quem manda (o site, não uma pessoa)
VALIDADE_SEG = 12 * 60 * 60           # o serviço guarda o aviso até 12 h se o celular estiver desligado


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def de64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def nova_chave() -> str:
    """Chave privada nova (32 bytes em base64url) para o PUSH_CHAVE_PRIVADA."""
    n = ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value
    return b64u(n.to_bytes(32, "big"))


def chave_privada(texto: str) -> ec.EllipticCurvePrivateKey:
    raw = de64u(texto.strip())
    if len(raw) != 32:
        raise ValueError("PUSH_CHAVE_PRIVADA precisa ter 32 bytes em base64url.")
    return ec.derive_private_key(int.from_bytes(raw, "big"), ec.SECP256R1())


def _ponto(chave: ec.EllipticCurvePublicKey) -> bytes:
    return chave.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def chave_publica(texto: str) -> str:
    """A chave pública (base64url) que o navegador usa ao autorizar."""
    return b64u(_ponto(chave_privada(texto).public_key()))


def endereco_aceito(endpoint: str) -> bool:
    try:
        u = urlparse(endpoint)
    except ValueError:
        return False
    host = (u.hostname or "").lower()
    return (u.scheme == "https" and u.port in (None, 443) and not u.username and len(endpoint) <= 1000
            and any(host == h or host.endswith("." + h) for h in ENDERECOS_ACEITOS))


def cifrar(conteudo: bytes, p256dh: str, auth: str) -> bytes:
    """RFC 8291: um registro aes128gcm, com a chave do aparelho (p256dh) e o segredo de autenticação (auth)."""
    ua_pub = de64u(p256dh)
    segredo = de64u(auth)
    if len(ua_pub) != 65 or len(segredo) != 16:
        raise ValueError("Chaves do aparelho inválidas.")
    nosso = ec.generate_private_key(ec.SECP256R1())
    nosso_pub = _ponto(nosso.public_key())
    compartilhado = nosso.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub))
    ikm = HKDF(hashes.SHA256(), 32, salt=segredo, info=b"WebPush: info\x00" + ua_pub + nosso_pub).derive(compartilhado)
    sal = os.urandom(16)
    cek = HKDF(hashes.SHA256(), 16, salt=sal, info=b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(hashes.SHA256(), 12, salt=sal, info=b"Content-Encoding: nonce\x00").derive(ikm)
    cifrado = AESGCM(cek).encrypt(nonce, conteudo + b"\x02", None)   # \x02 = último (e único) registro
    return sal + struct.pack("!I", 4096) + bytes([len(nosso_pub)]) + nosso_pub + cifrado


def contato() -> str:
    """O endereço do site (a primeira ORIGEM https); a Apple exige um https:// ou mailto: válido."""
    try:
        from .config import CFG
        return next((o for o in CFG.origens if o.startswith("https://")), CONTATO_PADRAO)
    except Exception:  # noqa: BLE001 - sem configuração (testes): o padrão
        return CONTATO_PADRAO


def vapid(endpoint: str, chave: str, agora: float | None = None) -> str:
    """RFC 8292: cabeçalho Authorization (JWT ES256 assinado com a nossa chave, válido por 1 hora)."""
    privada = chave_privada(chave)
    u = urlparse(endpoint)
    cab = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    corpo = b64u(json.dumps({"aud": f"{u.scheme}://{u.netloc}", "exp": int((agora or time.time()) + 3600),
                             "sub": contato()}, separators=(",", ":")).encode())
    r, s = decode_dss_signature(privada.sign(f"{cab}.{corpo}".encode(), ec.ECDSA(hashes.SHA256())))
    assinatura = b64u(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
    return f"vapid t={cab}.{corpo}.{assinatura}, k={b64u(_ponto(privada.public_key()))}"


def enviar(aparelho: dict, dados: dict, chave: str, http=requests) -> int:
    """Manda um aviso para um aparelho. Devolve o status do serviço de push (201 = entregue;
    404/410 = o aparelho não aceita mais: apagar). 0 = endereço recusado ou falha de rede."""
    endpoint = aparelho["endpoint"]
    if not endereco_aceito(endpoint):
        return 0
    corpo = cifrar(json.dumps(dados, ensure_ascii=False).encode(), aparelho["p256dh"], aparelho["auth"])
    try:
        r = http.post(endpoint, data=corpo, timeout=10, allow_redirects=False, headers={
            "Authorization": vapid(endpoint, chave), "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream", "TTL": str(VALIDADE_SEG), "Urgency": "high"})
    except requests.RequestException as e:
        log.warning("push: falha de rede (%s)", type(e).__name__)
        return 0
    if r.status_code >= 400 and r.status_code not in (404, 410):
        log.warning("push: serviço respondeu %s", r.status_code)
    return r.status_code
