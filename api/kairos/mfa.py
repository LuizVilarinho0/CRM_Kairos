"""Verificação em duas etapas (TOTP: o código de 6 dígitos do Google/Microsoft Authenticator).

O segredo de cada pessoa é cifrado com AES-256-GCM antes de ir para o banco. A chave (MFA_CHAVE)
fica só no servidor da API: quem copiar o banco não consegue gerar códigos.
"""
import base64
import os
import time

import pyotp
import segno
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .config import CFG

EMISSOR = "Kairos"
PASSO = 30          # segundos de cada código
_VERSAO = b"v1"     # prefixo: permite trocar o formato/chave no futuro


def novo_segredo() -> str:
    return pyotp.random_base32(length=32)   # 160 bits


def cifrar(segredo: str, usuario_id: int) -> str:
    nonce = os.urandom(12)
    dados = AESGCM(CFG.mfa_chave).encrypt(nonce, segredo.encode(), _VERSAO + str(usuario_id).encode())
    return base64.b64encode(_VERSAO + nonce + dados).decode()


def decifrar(cifrado: str, usuario_id: int) -> str:
    bruto = base64.b64decode(cifrado)
    if bruto[:2] != _VERSAO:
        raise ValueError("formato de segredo desconhecido")
    # o id da pessoa entra como "dado associado": o segredo de um não serve para outro
    return AESGCM(CFG.mfa_chave).decrypt(bruto[2:14], bruto[14:], _VERSAO + str(usuario_id).encode()).decode()


REUSADO = -1


def conferir(segredo: str, codigo: str, ultimo_passo: int = 0) -> int | None:
    """Passo (janela de 30 s) do código válido; REUSADO se é um código certo que já foi usado; None se errado.
    Aceita o código anterior e o seguinte (relógio do celular um pouco adiantado/atrasado)."""
    codigo = "".join(ch for ch in str(codigo) if ch.isdigit())
    if len(codigo) != 6:
        return None
    totp = pyotp.TOTP(segredo, interval=PASSO)
    agora = int(time.time()) // PASSO
    for passo in (agora - 1, agora, agora + 1):
        if pyotp.utils.strings_equal(totp.at(passo * PASSO), codigo):
            return passo if passo > ultimo_passo else REUSADO
    return None


def uri_cadastro(segredo: str, login: str) -> str:
    return pyotp.TOTP(segredo, interval=PASSO).provisioning_uri(name=login, issuer_name=EMISSOR)


def qr_svg(uri: str) -> str:
    """QR code como imagem data: (o site mostra num <img>; nada de HTML injetado na página)."""
    return segno.make(uri, error="m").svg_data_uri(scale=5, dark="#0B1A33", light="#FFFFFF", border=2)
