"""Servidor de autorização OAuth do conector de IA (Claude, ChatGPT, Copilot, Gemini... qualquer cliente MCP).

O SDK de MCP cuida do protocolo (PKCE, validade do código, endereço de retorno, segredo do programa); aqui só
guardamos e buscamos no banco. Códigos e tokens são aleatórios (256 bits) e o banco guarda só o sha256 deles.
Pedidos de aprovação pendentes ficam em memória por 10 minutos (o tempo de a pessoa clicar em "Permitir").
"""
import hashlib
import json
import secrets
import threading
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

import anyio

from mcp.server.auth.provider import (
    AccessToken, AuthorizationCode, AuthorizationParams, AuthorizeError, RefreshToken, RegistrationError, TokenError,
    construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken

from ..banco import ErroCRM, chamar

DURACAO_ACESSO = 3600              # token de acesso: 1 hora
DURACAO_RENOVACAO = 30 * 24 * 3600  # token de renovação: 30 dias (trocado a cada uso)
DURACAO_PEDIDO = 600               # tela de aprovação: 10 minutos


def hash_token(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


def _quando(segundos: int) -> datetime:
    return datetime.fromtimestamp(time.time() + segundos, tz=timezone.utc)


async def _db(funcao: str, **p):
    """Funções de token: sem sessão (a API do site é a única que pode chamá-las, papel crm_web)."""
    return await anyio.to_thread.run_sync(lambda: chamar(funcao, None, **p))


def endereco_aceito(uri: str) -> bool:
    """Para onde o assistente pode voltar: https em qualquer site, ou o próprio computador (Claude Code, VS Code...)."""
    u = urlparse(uri)
    if u.scheme == "https" and u.hostname:
        return True
    return u.scheme == "http" and u.hostname in ("localhost", "127.0.0.1", "::1")


# nome mostrado na tela de aprovação e nas conexões quando o programa não diz o próprio nome no registro
_NOMES_POR_SITE = (("chatgpt.com", "ChatGPT"), ("openai.com", "ChatGPT"), ("claude.ai", "Claude"), ("claude.com", "Claude"),
                   ("anthropic.com", "Claude"), ("gemini.google.com", "Gemini"), ("google.com", "Gemini"),
                   ("copilot.microsoft.com", "Copilot"), ("microsoft.com", "Copilot"), ("github.com", "Copilot"),
                   ("cursor.com", "Cursor"), ("cursor.sh", "Cursor"))


def nome_programa(nome_registrado: str | None, redirect_uri: str) -> str:
    """Nome do assistente: o que ele registrou; senão, pelo site de retorno; senão, genérico."""
    if nome_registrado and nome_registrado.strip():
        return nome_registrado.strip()[:100]
    host = (urlparse(redirect_uri).hostname or "").lower()
    if host in ("localhost", "127.0.0.1", "::1"):
        return "Assistente de IA neste computador"
    for site, nome in _NOMES_POR_SITE:
        if host == site or host.endswith("." + site):
            return nome
    return "Assistente de IA"


# ---------------------------------------------------------------- pedidos de aprovação (tela "Conectar uma IA")
_pedidos: dict[str, dict] = {}
_trava = threading.Lock()


def pedido(pid: str) -> dict | None:
    with _trava:
        for k in [k for k, v in _pedidos.items() if v["criado"] < time.time() - DURACAO_PEDIDO]:
            del _pedidos[k]
        return _pedidos.get(pid)


def pedido_encerrar(pid: str) -> dict | None:
    with _trava:
        return _pedidos.pop(pid, None)


class Provedor:
    """Implementa o OAuthAuthorizationServerProvider do SDK de MCP com o banco do Kairos."""

    def __init__(self, base: str):
        self.base = base.rstrip("/")

    # -- programas (registro dinâmico)
    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        if not (16 <= len(client_id) <= 100):
            return None
        info = await _db("claude_cliente_obter", i=("TEXT", client_id))
        return OAuthClientInformationFull.model_validate(info) if info else None

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        uris = [str(u) for u in client_info.redirect_uris or []]
        if not uris or not all(endereco_aceito(u) for u in uris):
            raise RegistrationError("invalid_redirect_uri", "Só endereços https ou do próprio computador (localhost).")
        # sem nome no registro (ex.: ChatGPT), guarda o nome pelo site de retorno: é o que aparece nas conexões
        nome = nome_programa(client_info.client_name, uris[0])
        try:
            await _db("claude_cliente_salvar", i=("TEXT", client_info.client_id),
                      d=("JSONB", client_info.model_copy(update={"client_name": nome}).model_dump_json(exclude_none=True)))
        except ErroCRM as e:
            raise RegistrationError("invalid_client_metadata", str(e)) from None

    # -- aprovação: manda a pessoa para a tela do Kairos
    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        if not endereco_aceito(str(params.redirect_uri)):
            raise AuthorizeError("invalid_request", "Endereço de retorno não aceito.")
        pid = secrets.token_urlsafe(24)
        with _trava:
            _pedidos[pid] = {"criado": time.time(), "client_id": client.client_id,
                             "programa": nome_programa(client.client_name, str(params.redirect_uri)), "params": params}
        return f"{self.base}/conectar-ia?pedido={pid}"

    # -- código -> tokens
    async def load_authorization_code(self, client: OAuthClientInformationFull, authorization_code: str) -> AuthorizationCode | None:
        k = await _db("claude_codigo_obter", h=("TEXT", hash_token(authorization_code)))
        if not k or k["client_id"] != client.client_id:
            return None
        d = k["dados"]
        return AuthorizationCode(code=authorization_code, scopes=d.get("scopes") or [], expires_at=float(k["expira_em"]),
                                 client_id=k["client_id"], code_challenge=d["code_challenge"], redirect_uri=d["redirect_uri"],
                                 redirect_uri_provided_explicitly=d["redirect_uri_provided_explicitly"],
                                 resource=d.get("resource"), subject=str(k["usuario_id"]))

    async def exchange_authorization_code(self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode) -> OAuthToken:
        acesso, renova = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        try:
            await _db("claude_codigo_trocar", c=("TEXT", hash_token(authorization_code.code)), k=("TEXT", client.client_id),
                      a=("TEXT", hash_token(acesso)), ae=("TIMESTAMPTZ", _quando(DURACAO_ACESSO)),
                      r=("TEXT", hash_token(renova)), re=("TIMESTAMPTZ", _quando(DURACAO_RENOVACAO)))
        except ErroCRM as e:
            raise TokenError("invalid_grant", str(e)) from None
        return OAuthToken(access_token=acesso, expires_in=DURACAO_ACESSO, refresh_token=renova,
                          scope=" ".join(authorization_code.scopes) or None)

    # -- renovação (troca os dois tokens)
    async def load_refresh_token(self, client: OAuthClientInformationFull, refresh_token: str) -> RefreshToken | None:
        c = await _db("claude_refresh_obter", h=("TEXT", hash_token(refresh_token)))
        if not c or c["client_id"] != client.client_id:
            return None
        return RefreshToken(token=refresh_token, client_id=c["client_id"], scopes=c.get("escopos") or [],
                            expires_at=c.get("refresh_expira"), resource=c.get("recurso"), subject=str(c["usuario_id"]))

    async def exchange_refresh_token(self, client: OAuthClientInformationFull, refresh_token: RefreshToken,
                                     scopes: list[str]) -> OAuthToken:
        acesso, renova = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        try:
            await _db("claude_refresh_trocar", h=("TEXT", hash_token(refresh_token.token)), k=("TEXT", client.client_id),
                      a=("TEXT", hash_token(acesso)), ae=("TIMESTAMPTZ", _quando(DURACAO_ACESSO)),
                      r=("TEXT", hash_token(renova)), re=("TIMESTAMPTZ", _quando(DURACAO_RENOVACAO)))
        except ErroCRM as e:
            raise TokenError("invalid_grant", str(e)) from None
        return OAuthToken(access_token=acesso, expires_in=DURACAO_ACESSO, refresh_token=renova,
                          scope=" ".join(scopes) or None)

    # -- uso do token
    async def load_access_token(self, token: str) -> AccessToken | None:
        if not (20 <= len(token) <= 200):
            return None
        c = await _db("claude_access_obter", h=("TEXT", hash_token(token)))
        if not c:
            return None
        return AccessToken(token=token, client_id=c["client_id"], scopes=c.get("escopos") or [],
                           expires_at=c.get("access_expira"), resource=c.get("recurso"), subject=str(c["usuario_id"]))

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        await _db("claude_token_revogar", h=("TEXT", hash_token(token.token)))


def aprovar(token_sessao: str, pid: str) -> str:
    """A pessoa clicou em "Permitir": gera o código (uso único, 5 min) e devolve para onde o navegador vai."""
    p = pedido_encerrar(pid)
    if not p:
        raise ErroCRM("Este pedido expirou. Comece a conexão de novo pelo assistente de IA.")
    params: AuthorizationParams = p["params"]
    codigo = secrets.token_urlsafe(32)
    dados = {"redirect_uri": str(params.redirect_uri), "redirect_uri_provided_explicitly": params.redirect_uri_provided_explicitly,
             "code_challenge": params.code_challenge, "scopes": params.scopes or [], "resource": params.resource}
    chamar("claude_autorizar", token_sessao, k=("TEXT", p["client_id"]), h=("TEXT", hash_token(codigo)),
           d=("JSONB", json.dumps(dados)))
    return construct_redirect_uri(str(params.redirect_uri), code=codigo, state=params.state)


def recusar(pid: str) -> str | None:
    p = pedido_encerrar(pid)
    if not p:
        return None
    params: AuthorizationParams = p["params"]
    return construct_redirect_uri(str(params.redirect_uri), error="access_denied",
                                  error_description="A pessoa não permitiu o acesso.", state=params.state)
