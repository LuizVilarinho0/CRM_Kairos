"""Entrar, verificação em duas etapas, sair, trocar senha e "quem sou eu".

Fluxo de entrada:
  1. POST /api/sessao/entrar {login, senha}
     - o banco confere a senha (bloqueio depois de 5 erros) e cria uma sessão PENDENTE;
     - o token da sessão NÃO vai para o navegador: fica guardado aqui, ligado a um "desafio"
       (cookie HttpOnly de 5 minutos);
     - resposta: etapa "codigo" (já tem app autenticador) ou "cadastrar" (+ QR code).
  2. POST /api/sessao/codigo {codigo, confiar}
     - confere o código de 6 dígitos (no máximo 5 tentativas por desafio);
     - só então o navegador recebe o cookie da sessão (HttpOnly, Secure, SameSite=Strict);
     - confiar=true: o navegador recebe também o cookie do DISPOSITIVO CONFIÁVEL (30 dias).

Dispositivo confiável: no passo 1, com a senha certa e o cookie do dispositivo válido para ESSA
pessoa, o banco libera a sessão sem o código (etapa "pronto"). Senha e horário continuam valendo.
"""
import logging
import secrets
import threading
import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .. import mfa
from ..banco import ErroCRM, SessaoExpirada, chamar, erro_http
from ..config import CFG
from ..seguranca import (LIMITE_CODIGO_IP, LIMITE_LOGIN_IP, LIMITE_LOGIN_USUARIO, METODOS_ESCRITA, ROTA_ANEXO,
                         ROTA_CHAT_ARQUIVO, Limite, ip_cliente, opcoes_cookie)

log = logging.getLogger("kairos.sessao")
rotas = APIRouter(prefix="/api/sessao", tags=["sessão"])

DESAFIO_SEG = 5 * 60
MAX_TENTATIVAS_CODIGO = 5
SESSAO_SEG = 12 * 60 * 60
DISPOSITIVO_SEG = 30 * 24 * 60 * 60   # o banco tem o mesmo prazo (parâmetro dispositivo_dias)


# ---------------------------------------------------------------- desafios pendentes (em memória)
class _Desafios:
    def __init__(self):
        self._d: dict[str, dict] = {}
        self._lock = threading.Lock()

    def criar(self, dados: dict) -> str:
        ident = secrets.token_urlsafe(32)
        with self._lock:
            vencidos = self._tirar_vencidos()
            self._d[ident] = dados | {"expira": time.monotonic() + DESAFIO_SEG, "tentativas": 0}
        _encerrar(*vencidos)
        return ident

    def obter(self, ident: str | None) -> dict | None:
        with self._lock:
            vencidos = self._tirar_vencidos()
            d = self._d.get(ident) if ident else None
        _encerrar(*vencidos)
        return d

    def remover(self, ident: str | None) -> dict | None:
        with self._lock:
            return self._d.pop(ident, None) if ident else None

    def _tirar_vencidos(self) -> list[str]:
        """Tira os desafios vencidos e devolve as sessões deles, encerradas no banco FORA da trava
        (senão um login esperaria o banco responder o de outra pessoa)."""
        agora = time.monotonic()
        return [self._d.pop(k)["token"] for k in [k for k, v in self._d.items() if v["expira"] < agora]]


def _encerrar(*tokens: str):
    for token in tokens:
        esquecer(token)
        try:
            chamar("logout", token)
        except Exception:  # noqa: BLE001
            pass


desafios = _Desafios()


# ---------------------------------------------------------------- "quem sou eu" guardado por alguns segundos
CACHE_EU_SEG = 15


class _CacheEu:
    """Cada função do banco confere a sessão de novo (crm._usuario_atual): guardar o "quem sou eu" por 15 s
    só poupa uma ida ao banco (~0,2 s) em cada pedido. Telas tiradas pelo admin valem aqui em até 15 s;
    no banco, na hora. Sair, sessão expirada e /sessao/eu sempre vão ao banco."""

    def __init__(self):
        self._d: dict[str, tuple[float, dict]] = {}
        self._lock = threading.Lock()

    def obter(self, token: str) -> dict | None:
        with self._lock:
            x = self._d.get(token)
        return x[1] if x and x[0] > time.monotonic() else None

    def guardar(self, token: str, u: dict):
        agora = time.monotonic()
        with self._lock:
            if len(self._d) > 5000:
                self._d = {k: v for k, v in self._d.items() if v[0] > agora}
            self._d[token] = (agora + CACHE_EU_SEG, u)

    def esquecer(self, token: str | None):
        if token:
            with self._lock:
                self._d.pop(token, None)


_cache_eu = _CacheEu()
esquecer = _cache_eu.esquecer


# ---------------------------------------------------------------- sessão do navegador
def _token_valido(token: str | None) -> bool:
    return bool(token) and len(token) == 64 and all(c in "0123456789abcdef" for c in token)


def token_da_sessao(req: Request) -> str:
    token = req.cookies.get(CFG.cookie_sessao)
    if not _token_valido(token):
        raise HTTPException(401, "Entre com seu usuário e senha.")
    return token


def _eu(token: str) -> dict:
    """Confere a sessão no banco (desativado, expirado ou parado há 1 h = sai) e guarda a resposta."""
    try:
        u = chamar("eu", token)
    except SessaoExpirada as e:
        esquecer(token)
        raise HTTPException(401, str(e)) from None
    _cache_eu.guardar(token, u)
    return u


def usuario_logado(req: Request, token: str = Depends(token_da_sessao)) -> dict:
    u = _cache_eu.obter(token) or _eu(token)
    req.state.token = token
    if u.get("visitante"):
        _conferir_visitante(req, u)
    return u


# Visitante da demonstração (migração 047). O banco já recusa arquivos, integrações etc. (gatilhos); aqui o pedido
# para ANTES de o arquivo subir para o R2, e as gravações têm um teto por minuto.
LIMITE_VISITANTE_ESCRITA = Limite(40, 60)


def _conferir_visitante(req: Request, u: dict):
    caminho, metodo = req.url.path, req.method
    if metodo in METODOS_ESCRITA:
        if (ROTA_ANEXO.match(caminho) or ROTA_CHAT_ARQUIVO.match(caminho) or caminho.endswith("/foto")
                or caminho.startswith(("/api/admin", "/api/integracao", "/api/claude", "/api/spc"))):
            raise HTTPException(403, "Na demonstração este recurso fica desligado.")
        if not LIMITE_VISITANTE_ESCRITA.permitir(str(u.get("id"))):
            raise HTTPException(429, "Calma! Muitas alterações seguidas. Espere um minuto.")


def exigir_tela(tela: str):
    def dep(u: dict = Depends(usuario_logado)) -> dict:
        if tela not in (u.get("telas") or []):
            raise HTTPException(403, "Você não tem acesso a esta tela.")
        return u
    return dep


def _gravar_sessao(resp: Response, token: str):
    resp.set_cookie(CFG.cookie_sessao, token, **opcoes_cookie(SESSAO_SEG))


def _falha(status: int, msg: str) -> JSONResponse:
    """Erro que também desfaz os cookies (um HTTPException descartaria o set-cookie)."""
    r = JSONResponse({"detail": msg}, status_code=status)
    _apagar_cookies(r)
    return r


def _apagar(resp: Response, nome: str, caminho: str = "/api/sessao"):
    resp.delete_cookie(nome, path=caminho, secure=CFG.producao, httponly=True, samesite="strict")


def _apagar_cookies(resp: Response):
    _apagar(resp, CFG.cookie_sessao, "/")
    _apagar(resp, CFG.cookie_desafio)


# ---------------------------------------------------------------- rotas
class Entrar(BaseModel):
    login: str = Field(min_length=1, max_length=50)
    senha: str = Field(min_length=1, max_length=200)


@rotas.post("/entrar")
def entrar(dados: Entrar, req: Request, resp: Response):
    ip = ip_cliente(req)
    login = dados.login.strip().lower()
    if not LIMITE_LOGIN_IP.permitir(ip) or not LIMITE_LOGIN_USUARIO.permitir(login):
        log.warning("login: limite de tentativas ip=%s login=%s", ip, login)
        raise HTTPException(429, "Muitas tentativas. Espere 15 minutos e tente de novo.")
    origem = f"{ip} {req.headers.get('user-agent', '')[:60]}"
    try:
        r = chamar("login_web", None, l=("TEXT", login), s=("TEXT", dados.senha), o=("TEXT", origem))
    except ErroCRM as e:
        raise HTTPException(400, str(e)) from None
    if not r.get("ok"):
        raise HTTPException(401, r.get("mensagem") or "Usuário ou senha incorretos.")
    if not r.get("usuario_id") or not r.get("token"):
        _encerrar(r.get("token") or "")
        log.error("login_web sem usuario_id: falta aplicar a migração 014")
        raise HTTPException(503, "O servidor precisa de uma atualização (migração 014). Rode o configurar_banco.bat.")
    # perfil de demonstração (migração 046): o banco já abriu a sessão sem a verificação em duas etapas
    usuario = chamar("eu", r["token"]) if r.get("demonstracao") else _entrar_com_dispositivo(req, r)
    if usuario:
        _apagar(resp, CFG.cookie_desafio)
        _gravar_sessao(resp, r["token"])
        return {"etapa": "pronto", "usuario": usuario}
    _apagar_cookies(resp)
    dados_desafio = {"token": r["token"], "usuario_id": int(r["usuario_id"]), "login": r["login"],
                     "nome": r["nome"], "segredo_novo": None}
    resposta = {"etapa": "codigo", "nome": r["nome"]}
    if not r.get("mfa_configurado"):
        segredo = mfa.novo_segredo()
        dados_desafio["segredo_novo"] = segredo
        uri = mfa.uri_cadastro(segredo, r["login"])
        resposta = {"etapa": "cadastrar", "nome": r["nome"], "qr_svg": mfa.qr_svg(uri),
                    "chave": " ".join(segredo[i:i + 4] for i in range(0, len(segredo), 4))}
    ident = desafios.criar(dados_desafio)
    resp.set_cookie(CFG.cookie_desafio, ident, **opcoes_cookie(DESAFIO_SEG, "/api/sessao"))
    return resposta


def _entrar_com_dispositivo(req: Request, r: dict) -> dict | None:
    """Senha certa + cookie de dispositivo confiável desta pessoa -> sessão liberada sem o código."""
    disp = req.cookies.get(CFG.cookie_dispositivo)
    if not r.get("mfa_configurado") or not _token_valido(disp):
        return None
    try:
        return chamar("dispositivo_usar", r["token"], t=("TEXT", disp)) or None
    except ErroCRM as e:   # servidor sem a migração 017, por exemplo: segue pedindo o código
        log.warning("dispositivo confiável não conferido: %s", e)
        return None


def _descricao_dispositivo(req: Request) -> str:
    """'Chrome · Windows' a partir do navegador (só para o admin reconhecer; não é usado na segurança)."""
    ua = req.headers.get("user-agent", "")
    nav = next((n for chave, n in (("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"),
                                    ("Chrome/", "Chrome"), ("Safari/", "Safari")) if chave in ua), "Navegador")
    so = next((n for chave, n in (("Windows", "Windows"), ("Android", "Android"), ("iPhone", "iPhone"),
                                   ("iPad", "iPad"), ("Mac OS", "Mac"), ("Linux", "Linux")) if chave in ua), "")
    return f"{nav} · {so}" if so else nav


class Codigo(BaseModel):
    codigo: str = Field(min_length=6, max_length=10)
    confiar: bool = False


@rotas.post("/codigo")
def codigo(dados: Codigo, req: Request, resp: Response):
    ip = ip_cliente(req)
    if not LIMITE_CODIGO_IP.permitir(ip):
        raise HTTPException(429, "Muitas tentativas. Espere 15 minutos e entre de novo.")
    ident = req.cookies.get(CFG.cookie_desafio)
    d = desafios.obter(ident)
    if not d:
        return _falha(401, "O tempo para digitar o código acabou. Entre de novo.")
    token = d["token"]
    try:
        if d["segredo_novo"]:
            segredo, ultimo = d["segredo_novo"], 0
        else:
            s = chamar("mfa_segredo", token)
            segredo, ultimo = mfa.decifrar(s["segredo_cifrado"], d["usuario_id"]), int(s["ultimo_passo"])
        passo = mfa.conferir(segredo, dados.codigo, ultimo)
        if passo is None or passo == mfa.REUSADO:
            d["tentativas"] += 1
            chamar("mfa_falhou", token)
            if d["tentativas"] >= MAX_TENTATIVAS_CODIGO:
                desafios.remover(ident)
                _encerrar(token)
                log.warning("2 etapas: tentativas esgotadas login=%s ip=%s", d["login"], ip)
                return _falha(401, "Código errado muitas vezes. Entre de novo com usuário e senha.")
            restam = MAX_TENTATIVAS_CODIGO - d["tentativas"]
            if passo == mfa.REUSADO:
                raise HTTPException(400, "Este código já foi usado. Espere o próximo código aparecer no app "
                                         f"(restam {restam} tentativa(s)).")
            raise HTTPException(400, f"Código incorreto. Restam {restam} tentativa(s).")
        if d["segredo_novo"]:
            chamar("mfa_definir", token, s=("TEXT", mfa.cifrar(segredo, d["usuario_id"])))
        usuario = chamar("mfa_concluir", token, p=("BIGINT", passo))
    except SessaoExpirada as e:
        desafios.remover(ident)
        return _falha(401, str(e))
    except ErroCRM as e:
        raise HTTPException(400, str(e)) from None
    desafios.remover(ident)
    _apagar(resp, CFG.cookie_desafio)
    _gravar_sessao(resp, token)
    if dados.confiar:
        try:
            disp = chamar("dispositivo_confiar", token, d=("TEXT", _descricao_dispositivo(req)))
            resp.set_cookie(CFG.cookie_dispositivo, disp, **opcoes_cookie(DISPOSITIVO_SEG, "/api/sessao"))
        except ErroCRM as e:   # não impede a entrada: só não lembra o dispositivo
            log.warning("não foi possível confiar no dispositivo (login=%s): %s", d["login"], e)
    return {"usuario": usuario}


@rotas.get("/eu")
def eu(token: str = Depends(token_da_sessao)):
    """Sempre do banco: o site chama ao abrir, depois de trocar a foto e para manter a sessão viva."""
    return {"usuario": _eu(token)}


@rotas.get("/horario")
def horario(token: str = Depends(token_da_sessao)):
    """Até quando a sessão vai (fim do expediente ou da liberação do admin). Não conta como uso:
    o site pergunta sozinho a cada minuto e isso não pode segurar a sessão parada."""
    try:
        return chamar("acesso_horario", token)
    except SessaoExpirada as e:
        raise HTTPException(401, str(e)) from None
    except ErroCRM:   # servidor sem a migração 017: sem limite de horário
        return {"encerra_em": None}


LIMITE_DEMO_IP = Limite(6, 60 * 60)   # cliques em "Experimentar" por IP/hora (o banco ainda deixa 1 visita/hora)


@rotas.post("/demo")
def demo(req: Request, resp: Response):
    """Visita de 10 min à demonstração: o banco cria o visitante, zera os dados e abre a sessão (migração 047)."""
    ip = ip_cliente(req)
    if not LIMITE_DEMO_IP.permitir(ip):
        raise HTTPException(429, "Muitas tentativas. Tente de novo mais tarde.")
    try:
        r = chamar("demo_entrar", None, i=("TEXT", ip), o=("TEXT", req.headers.get("user-agent", "")[:60]))
    except ErroCRM as e:
        log.error("demonstração: %s", e)
        raise HTTPException(503, "A demonstração não está disponível agora.") from None
    if not r.get("ok"):
        return JSONResponse({"detail": r.get("mensagem"), "motivo": r.get("motivo"), "livre_em": r.get("livre_em")},
                            status_code=409)
    _apagar(resp, CFG.cookie_desafio)
    _gravar_sessao(resp, r["token"])
    return {"etapa": "pronto", "usuario": chamar("eu", r["token"])}


@rotas.post("/sair")
def sair(req: Request, resp: Response):
    token = req.cookies.get(CFG.cookie_sessao)
    if token:
        try:
            chamar("demo_encerrar", token)   # visitante: libera a vaga na hora
        except Exception:  # noqa: BLE001  (banco antigo sem a 047, sessão já vencida...)
            pass
        _encerrar(token)
    desafios.remover(req.cookies.get(CFG.cookie_desafio))
    _apagar_cookies(resp)
    return {"ok": True}


class TrocarSenha(BaseModel):
    atual: str = Field(min_length=1, max_length=200)
    nova: str = Field(min_length=1, max_length=200)


@rotas.post("/senha")
def trocar_senha(dados: TrocarSenha, req: Request, u: dict = Depends(usuario_logado)):
    try:
        chamar("trocar_senha", req.state.token, a=("TEXT", dados.atual), n=("TEXT", dados.nova))
    except ErroCRM as e:
        raise erro_http(e) from None
    return {"ok": True}



# ---------------------------------------------------------------- atalhos favoritos da Home (migração 027)
ChaveTela = Annotated[str, Field(pattern=r"^[a-z_]{1,40}$")]


class Favoritos(BaseModel):
    telas: list[ChaveTela] = Field(default_factory=list, max_length=50)


@rotas.get("/atalhos")
def atalhos(req: Request, u: dict = Depends(usuario_logado)):
    """Telas que a pessoa marcou com a estrela na Home (só as que continuam liberadas para ela)."""
    try:
        return {"favoritos": chamar("atalhos_favoritos", req.state.token) or [], "disponivel": True}
    except SessaoExpirada as e:
        raise HTTPException(401, str(e)) from None
    except ErroCRM:   # banco ainda sem a migração 027: a Home funciona, só sem a estrela
        return {"favoritos": [], "disponivel": False}


@rotas.post("/atalhos")
def definir_atalhos(d: Favoritos, req: Request, u: dict = Depends(usuario_logado)):
    return {"favoritos": chamar("atalhos_favoritos_definir", req.state.token, t=("TEXT[]", d.telas)) or []}

# ---------------------------------------------------------------- "Esqueceu a senha?"
# 1. usuário + código do app autenticador -> tíquete de 10 min (cookie HttpOnly)
# 2. tíquete + nova senha -> senha trocada; sessões e dispositivos confiáveis caem; o admin é avisado.
# Código errado conta como senha errada no banco (5 = bloqueio de 15 min) e nos limites por IP/usuário.
RECUPERACAO_SEG = 10 * 60
MSG_RECUPERACAO_OFF = ("A recuperação de senha ainda não está ativada no servidor. "
                       "Fale com o administrador para redefinir a sua senha.")


def _erro_recuperacao(e: ErroCRM) -> HTTPException:
    if str(e) in ("Permissão negada.", "Operação não permitida.") or "não foi atualizado" in str(e):
        log.error("recuperação de senha indisponível (API sem o papel crm_web / migração 018): %s", e)
        return HTTPException(503, MSG_RECUPERACAO_OFF)
    return HTTPException(400, str(e))


class RecuperarCodigo(BaseModel):
    login: str = Field(min_length=1, max_length=50)
    codigo: str = Field(min_length=6, max_length=10)


@rotas.post("/recuperar/codigo")
def recuperar_codigo(dados: RecuperarCodigo, req: Request, resp: Response):
    ip = ip_cliente(req)
    login = dados.login.strip().lower()
    if not LIMITE_LOGIN_IP.permitir(ip) or not LIMITE_LOGIN_USUARIO.permitir(login):
        log.warning("recuperação: limite de tentativas ip=%s login=%s", ip, login)
        raise HTTPException(429, "Muitas tentativas. Espere 15 minutos e tente de novo.")
    origem = f"{ip} {req.headers.get('user-agent', '')[:60]}"
    try:
        r = chamar("recuperacao_iniciar", None, l=("TEXT", login), o=("TEXT", origem))
        if not r.get("ok"):
            raise HTTPException(400, r.get("mensagem") or "Usuário ou código incorretos.")
        segredo = mfa.decifrar(r["segredo_cifrado"], int(r["usuario_id"]))
        passo = mfa.conferir(segredo, dados.codigo, int(r["ultimo_passo"]))
        if passo is None or passo == mfa.REUSADO:
            chamar("recuperacao_falhou", None, u=("BIGINT", int(r["usuario_id"])), o=("TEXT", origem))
            log.warning("recuperação: código errado login=%s ip=%s", login, ip)
            raise HTTPException(400, "Este código já foi usado. Espere o próximo código aparecer no app."
                                if passo == mfa.REUSADO else "Usuário ou código incorretos.")
        ticket = chamar("recuperacao_autorizar", None, u=("BIGINT", int(r["usuario_id"])), p=("BIGINT", passo),
                        o=("TEXT", origem))
    except ErroCRM as e:
        raise _erro_recuperacao(e) from None
    resp.set_cookie(CFG.cookie_recuperacao, ticket, **opcoes_cookie(RECUPERACAO_SEG, "/api/sessao"))
    return {"ok": True}


class RecuperarSenha(BaseModel):
    nova: str = Field(min_length=1, max_length=200)


@rotas.post("/recuperar/senha")
def recuperar_senha(dados: RecuperarSenha, req: Request, resp: Response):
    ticket = req.cookies.get(CFG.cookie_recuperacao)
    if not _token_valido(ticket):
        raise HTTPException(401, "O tempo para criar a nova senha acabou. Comece de novo.")
    try:
        r = chamar("recuperacao_concluir", None, t=("TEXT", ticket), n=("TEXT", dados.nova))
    except ErroCRM as e:
        raise _erro_recuperacao(e) from None
    _apagar(resp, CFG.cookie_recuperacao)
    log.info("senha redefinida pelo próprio usuário (%s)", r.get("nome"))
    return {"ok": True}
