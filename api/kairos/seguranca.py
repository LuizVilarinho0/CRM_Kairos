"""Proteções da API (camadas, de fora para dentro):

1. Cabeçalhos de segurança em todas as respostas (CSP rígida, HSTS, anti-clickjacking...).
2. Host aceito (TrustedHost) e tamanho máximo do pedido.
3. Pedidos que mudam algo (POST/PUT/PATCH/DELETE): origem do próprio site + cabeçalho X-Kairos
   (bloqueia CSRF: outro site não consegue enviar esse cabeçalho sem ser barrado pelo navegador).
4. Limite de tentativas por IP (login, código de verificação e geral).
5. Sessão só em cookie HttpOnly + Secure + SameSite=Strict: o JavaScript da página não lê o cookie
   (um eventual XSS não rouba a sessão).
"""
import logging
import re
import threading
import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from .config import CFG

log = logging.getLogger("kairos.seguranca")
MAX_CORPO = 64 * 1024
MAX_CORPO_FOTO = 450 * 1024   # rotas .../foto: até 300 KB de imagem em base64 (a API e o banco conferem de novo)
MAX_CORPO_INTEGRACAO = 512 * 1024   # /api/integracao/...: até 100 leads com observações
MAX_CORPO_ANEXO = 10 * 1024 * 1024 + 1024   # POST /api/(clientes|leads)/<id>/anexos: arquivo de até 10 MB (a rota conta de novo)
# conector do Claude (MCP/OAuth): chamadas vêm dos servidores do Claude, autenticadas por token (sem cookie, sem CSRF)
CAMINHOS_CLAUDE = ("/mcp", "/authorize", "/token", "/register", "/revoke", "/.well-known/oauth-authorization-server",
                   "/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp")
MAX_CORPO_CLAUDE = 1024 * 1024
ROTA_ANEXO = re.compile(r"^/api/(clientes|leads)/\d{1,13}/anexos$")
ROTA_CHAT_ARQUIVO = re.compile(r"^/api/chat/conversas/\d{1,16}/arquivos$")
MAX_CORPO_CHAT_ARQUIVO = 16 * 1024 * 1024 + 1024   # vídeo de até 16 MB nas conversas (a rota conta de novo)
PREFIXO_INTEGRACAO = "/api/integracao/"   # outros sistemas: chave no cabeçalho, nunca cookie (sem risco de CSRF)
METODOS_ESCRITA = {"POST", "PUT", "PATCH", "DELETE"}

CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; "
       "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; "
       "frame-ancestors 'none'; manifest-src 'self'; worker-src 'self'")


def ip_cliente(req: Request) -> str:
    # Em produção o Render fica atrás do Cloudflare, que grava o IP real em CF-Connecting-IP e substitui o valor
    # que o navegador mandar nesse cabeçalho (não dá para forjar). Em dev não há proxy: vale o IP da conexão.
    return (req.headers.get("cf-connecting-ip") if CFG.producao else None) or (req.client.host if req.client else "?")


class Limite:
    """Janela deslizante em memória: no máximo `max` eventos em `segundos` por chave."""

    def __init__(self, maximo: int, segundos: int):
        self.maximo, self.segundos = maximo, segundos
        self._eventos: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def esgotado(self, chave: str) -> bool:
        """Já chegou no máximo (sem contar um evento novo)."""
        agora = time.monotonic()
        with self._lock:
            fila = self._eventos.get(chave)
            return bool(fila) and sum(1 for t in fila if agora - t <= self.segundos) >= self.maximo

    def permitir(self, chave: str) -> bool:
        agora = time.monotonic()
        with self._lock:
            fila = self._eventos[chave]
            while fila and agora - fila[0] > self.segundos:
                fila.popleft()
            if len(fila) >= self.maximo:
                return False
            fila.append(agora)
            if len(self._eventos) > 50_000:   # não deixa a memória crescer sem fim: tira quem já saiu da janela
                for k in [k for k, f in self._eventos.items() if not f or agora - f[-1] > self.segundos]:
                    del self._eventos[k]
            return True


LIMITE_LOGIN_IP = Limite(10, 15 * 60)       # 10 tentativas de senha por IP a cada 15 min
LIMITE_LOGIN_USUARIO = Limite(8, 15 * 60)   # e por nome de usuário (vários IPs atacando o mesmo login)
LIMITE_CODIGO_IP = Limite(15, 15 * 60)      # códigos de verificação
LIMITE_GERAL_IP = Limite(600, 60)           # qualquer pedido à API


def _erro(status: int, msg: str) -> JSONResponse:
    return JSONResponse({"detail": msg}, status_code=status, headers={"Cache-Control": "no-store"})


class Protecao(BaseHTTPMiddleware):
    async def dispatch(self, req: Request, call_next):
        caminho = req.url.path
        api = caminho.startswith("/api/")
        if caminho in CAMINHOS_CLAUDE:
            if not LIMITE_GERAL_IP.permitir(ip_cliente(req)):
                return _erro(429, "Muitos pedidos. Espere um minuto.")
            tam = req.headers.get("content-length")
            if tam and (not tam.isdigit() or int(tam) > MAX_CORPO_CLAUDE):
                return _erro(413, "Pedido grande demais.")
            resp = await call_next(req)
            resp.headers["X-Content-Type-Options"] = "nosniff"
            resp.headers["Cache-Control"] = "no-store"
            if CFG.producao:
                resp.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains; preload"
            return resp
        if api:
            if not LIMITE_GERAL_IP.permitir(ip_cliente(req)):
                return _erro(429, "Muitos pedidos. Espere um minuto.")
            tam = req.headers.get("content-length")
            integracao = caminho.startswith(PREFIXO_INTEGRACAO)
            limite = (MAX_CORPO_FOTO if caminho.endswith("/foto") else MAX_CORPO_INTEGRACAO if integracao
                      else MAX_CORPO_ANEXO if req.method == "POST" and ROTA_ANEXO.match(caminho)
                      else MAX_CORPO_CHAT_ARQUIVO if req.method == "POST" and ROTA_CHAT_ARQUIVO.match(caminho) else MAX_CORPO)
            if tam and (not tam.isdigit() or int(tam) > limite):
                return _erro(413, "Pedido grande demais.")
            if req.method in METODOS_ESCRITA and not integracao:
                origem = (req.headers.get("origin") or "").rstrip("/")
                if origem not in CFG.origens or req.headers.get("x-kairos") != "1":
                    log.warning("pedido bloqueado (origem/CSRF): %s %s origem=%r ip=%s",
                                req.method, caminho, origem, ip_cliente(req))
                    return _erro(403, "Pedido bloqueado por segurança.")
        resp = await call_next(req)
        h = resp.headers
        if "content-security-policy" not in h:   # anexos mandam a sua (mais fechada, sem script nenhum)
            h["Content-Security-Policy"] = CSP
        h["X-Content-Type-Options"] = "nosniff"
        h["X-Frame-Options"] = "DENY"
        h["Referrer-Policy"] = "no-referrer"
        # câmera e microfone: só o próprio Kairos (foto e mensagem de voz nas Conversas)
        h["Permissions-Policy"] = "camera=(self), microphone=(self), geolocation=(), payment=(), usb=(), interest-cohort=()"
        h["Cross-Origin-Opener-Policy"] = "same-origin"
        h["Cross-Origin-Resource-Policy"] = "same-origin"
        if CFG.producao:
            h["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains; preload"
        if api:
            h["Cache-Control"] = "no-store"
        return resp


def opcoes_cookie(max_age: int | None, caminho: str = "/") -> dict:
    return {"httponly": True, "secure": CFG.producao, "samesite": "strict", "path": caminho, "max_age": max_age}
