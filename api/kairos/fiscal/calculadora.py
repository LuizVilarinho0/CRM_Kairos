"""Cliente da Calculadora de Tributos da Receita (calculadora-rtc-regime-regular, licença MIT).

A calculadora roda como serviço interno (CALCULADORA_URL, ex.: http://calculadora:8080/api) e não tem
login nenhum: por isso NUNCA pode ficar aberta na internet. Só esta API fala com ela.

- Timeout curto para conectar, mais folga para calcular; uma nova tentativa em falha de rede ou erro 5xx.
- Cache em memória de respostas idênticas (mesmo pedido + mesma versão da calculadora).
- Fora do ar: ErroCalculadora com mensagem clara. Nunca inventamos valor.
"""
import hashlib
import json
import logging
import threading
import time
from collections import OrderedDict

import requests

from ..config import CFG

log = logging.getLogger("kairos.fiscal")

FORA_DO_AR = "A calculadora fiscal está fora do ar no momento. Nenhum valor foi calculado; tente de novo em alguns minutos."
NAO_CONFIGURADA = "A calculadora fiscal ainda não foi ligada neste servidor. Fale com o administrador."
TIMEOUT = (4, 40)   # conectar, responder


class ErroCalculadora(Exception):
    """Mensagem pronta para mostrar."""


class NaoEncontrado(ErroCalculadora):
    """A calculadora respondeu 404 (ex.: NCM inexistente)."""


def url_base() -> str:
    return CFG.calculadora_url


def configurada() -> bool:
    return bool(url_base())


# ---------------------------------------------------------------- cache (LRU simples, thread-safe)
_CACHE: "OrderedDict[str, object]" = OrderedDict()
_CACHE_MAX = 400
_trava = threading.Lock()


def _chave(*partes) -> str:
    return hashlib.sha256(json.dumps(partes, sort_keys=True, default=str, ensure_ascii=False).encode()).hexdigest()


def _do_cache(chave: str):
    with _trava:
        if chave in _CACHE:
            _CACHE.move_to_end(chave)
            return _CACHE[chave]
    return None


def _guardar(chave: str, valor):
    with _trava:
        _CACHE[chave] = valor
        _CACHE.move_to_end(chave)
        while len(_CACHE) > _CACHE_MAX:
            _CACHE.popitem(last=False)


def limpar_cache():
    with _trava:
        _CACHE.clear()
    _VERSAO.update(em=0.0, dados=None)


# ---------------------------------------------------------------- pedido
def _pedir(metodo: str, caminho: str, *, params: dict | None = None, corpo: dict | None = None):
    """Devolve (json, cabeçalhos). Levanta ErroCalculadora / NaoEncontrado."""
    if not configurada():
        raise ErroCalculadora(NAO_CONFIGURADA)
    url = f"{url_base()}/calculadora/{caminho.lstrip('/')}"
    ultimo = None
    for tentativa in (1, 2):
        try:
            r = requests.request(metodo, url, params=params, json=corpo, timeout=TIMEOUT,
                                 headers={"Accept": "application/json"})
        except requests.RequestException as e:
            ultimo = type(e).__name__
            log.warning("calculadora: falha de rede em %s %s (tentativa %s): %s", metodo, caminho, tentativa, ultimo)
            continue
        if r.status_code >= 500:
            ultimo = f"HTTP {r.status_code}"
            log.warning("calculadora: %s em %s %s (tentativa %s)", ultimo, metodo, caminho, tentativa)
            continue
        try:
            dados = r.json()
        except ValueError:
            log.warning("calculadora: resposta sem JSON em %s %s (HTTP %s)", metodo, caminho, r.status_code)
            raise ErroCalculadora("A calculadora fiscal respondeu num formato inesperado.") from None
        if r.status_code == 404:
            raise NaoEncontrado(_detalhe(dados) or "Não encontrado na calculadora.")
        if r.status_code >= 400:
            log.info("calculadora recusou %s %s: HTTP %s %s", metodo, caminho, r.status_code, _detalhe(dados))
            raise ErroCalculadora(f"A calculadora recusou os dados: {_detalhe(dados) or 'pedido inválido'}.")
        return dados, r.headers
    log.error("calculadora fora do ar (%s %s): %s", metodo, caminho, ultimo)
    raise ErroCalculadora(FORA_DO_AR)


def _detalhe(dados) -> str | None:
    """Erro no formato "problem+json" da calculadora: detail, ou a lista de campos inválidos."""
    if not isinstance(dados, dict):
        return None
    campos = dados.get("objects") or dados.get("campos") or dados.get("errors")
    if isinstance(campos, list) and campos:
        partes = [str(c.get("userMessage") or c.get("detail") or c.get("message") or c.get("name"))
                  for c in campos[:5] if isinstance(c, dict)]
        if any(partes):
            return "; ".join(p for p in partes if p and p != "None")
    return dados.get("detail") or dados.get("title")


def _get(caminho: str, **params):
    chave = _chave("GET", caminho, params, versao_texto(cache_apenas=True))
    em_cache = _do_cache(chave)
    if em_cache is not None:
        return em_cache
    dados, _ = _pedir("GET", caminho, params=params)
    _guardar(chave, dados)
    return dados


# ---------------------------------------------------------------- versão e saúde
_VERSAO = {"em": 0.0, "dados": None}


def versao() -> dict:
    """{versaoApp, versaoDb, descricaoVersaoDb, dataVersaoDb, ambiente}. Guardada por 10 min."""
    if _VERSAO["dados"] and time.monotonic() - _VERSAO["em"] < 600:
        return _VERSAO["dados"]
    dados, _ = _pedir("GET", "dados-abertos/versao")
    _VERSAO.update(em=time.monotonic(), dados=dados)
    return dados


def versao_texto(cache_apenas: bool = False) -> str:
    """"app 1.6.1 · base V0059 (2026-09-30)" — vai em cada cálculo guardado."""
    v = _VERSAO["dados"] if cache_apenas else versao()
    if not v:
        return "?"
    return f"app {v.get('versaoApp')} · base {v.get('versaoDb')} ({v.get('dataVersaoDb')})"


def status() -> dict:
    if not configurada():
        return {"configurada": False, "online": False, "erro": NAO_CONFIGURADA}
    try:
        _VERSAO.update(em=0.0)   # sempre pergunta de novo
        v = versao()
        return {"configurada": True, "online": True, "versao": versao_texto(), "versao_app": v.get("versaoApp"),
                "versao_base": v.get("versaoDb"), "descricao_base": v.get("descricaoVersaoDb"),
                "data_base": v.get("dataVersaoDb"), "ambiente": v.get("ambiente")}
    except ErroCalculadora as e:
        return {"configurada": True, "online": False, "erro": str(e)}


# ---------------------------------------------------------------- tabelas oficiais (dados abertos)
def situacoes(data: str) -> list:
    """CST de CBS/IBS com as classificações (cClassTrib) de cada um."""
    return _get("dados-abertos/situacoes-tributarias/cbs-ibs", data=data)


def classificacao(cclass: str, data: str) -> dict:
    return _get(f"dados-abertos/classificacoes-tributarias/cbs-ibs/class-trib/{cclass}", data=data)


def base_legal(cclass: str, data: str) -> dict | None:
    """Fundamentação legal da classificação: {textoCurto, texto, referenciaNormativa}."""
    for f in _get("dados-abertos/fundamentacoes-legais", data=data) or []:
        if f.get("codigoClassificacaoTributaria") == cclass:
            return {"curto": f.get("textoCurto"), "texto": f.get("texto"),
                    "referencia": (f.get("referenciaNormativa") or "").replace("\\n", "\n").strip() or None}
    return None


def ncm(codigo: str, data: str) -> dict | None:
    try:
        return _get("dados-abertos/ncm", ncm=codigo, data=data)
    except NaoEncontrado:
        return None


def ncm_aplicavel(cclass: str, codigo: str, data: str) -> bool | None:
    try:
        r = _get("dados-abertos/classificacoes-tributarias/ncm-aplicavel", cClassTrib=cclass, ncm=codigo,
                 dataOcorrenciaFatoGerador=data)
        return bool(r.get("valido")) if isinstance(r, dict) else None
    except NaoEncontrado:
        return False


def ufs() -> list:
    return _get("dados-abertos/ufs")


def municipios(uf: str) -> list:
    return _get("dados-abertos/ufs/municipios", siglaUf=uf)


# ---------------------------------------------------------------- cálculo
def calcular(operacao: dict) -> tuple[dict, bool]:
    """Cálculo com observabilidade (erros por item, sem derrubar os outros).
    Devolve (resposta, simulado). simulado: a calculadora avisou que usou dados simulados (alíquotas informadas)."""
    corpo = {k: v for k, v in operacao.items() if k != "id"}   # o id muda a cada pedido; não entra no cache
    chave = _chave("calc", corpo, versao_texto())
    em_cache = _do_cache(chave)
    if em_cache is not None:
        return em_cache
    dados, cab = _pedir("POST", "observabilidade/regime-geral", corpo=operacao)
    simulado = bool(cab.get("x-warning-dados-simulados")) or any(
        o.get("estadoItem") == "CALCULO_SIMULADO" for o in (dados.get("objetos") or []) if isinstance(o, dict))
    _guardar(chave, (dados, simulado))
    return dados, simulado
