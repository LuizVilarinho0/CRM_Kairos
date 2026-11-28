"""Consulta ao SPC Brasil — só CONSULTA (REST/JSON, serviço consultarPadrao). Nada de inclusão/exclusão.

Modos (variável SPC_MODO no servidor):
  desligado  a ficha avisa que a consulta ainda não foi ligada (padrão)
  simulado   resultado FICTÍCIO e estável (o mesmo documento dá sempre o mesmo resultado), sem custo
  teste      ambiente de homologação do SPC (treinamento.spcbrasil.com.br), com o operador de testes.
             Guarda a resposta completa para conferirmos o formato (só neste modo).
  producao   api.spcbrasil.com.br: consulta real, conta no limite do mês e tem custo (SPC_CUSTO)

Autenticação (manual, fase 2): HTTP Basic com "operador:senha_de_webservice" em base64 UTF-8.
A senha de WebService NÃO é a do portal do SPC.

O formato da RESPOSTA não está no manual: foi conferido no ambiente de treinamento em 17/11/2026 (produtos 12,
633 e 337, CPF e CNPJ, com e sem restrição, e com erro). Ver `resumir()`.
Nunca grava em log o documento consultado nem a resposta (dados pessoais).
"""
import base64
import hashlib
import logging
import re
import unicodedata
from datetime import datetime, timedelta, timezone

import requests

from .config import CFG

log = logging.getLogger("kairos.spc")

URLS = {
    "teste": "https://treinamento.spcbrasil.com.br/spcconsulta/recurso/consulta/padrao",
    "producao": "https://api.spcbrasil.com.br/spcconsulta/recurso/consulta/padrao",
}
# origem gravada no banco (crm.spc_consultas.origem)
ORIGEM = {"simulado": "simulado", "teste": "teste", "producao": "spc"}
MOTIVOS = ("Análise de crédito para venda", "Venda a prazo / limite de crédito", "Cobrança de pedido em aberto",
           "Atualizar contato do cliente")

# Erros do manual (fases 8 e 9) que fazem sentido numa CONSULTA. O resto vira a mensagem genérica.
ERROS = {
    "CD_OPE_WS000.E1": "O operador do SPC não tem permissão de WebService. Fale com o administrador.",
    "CD_OPE_WS000.E2": "O operador do SPC está sem perfil de acesso. Fale com o administrador (a CDL configura).",
    "CD_OPE_WS000.E3": "O SPC recusou o endereço (IP) do servidor do Kairos. A CDL precisa liberar o IP.",
    "CD_OPE_WS000.E5": "Operador do SPC não informado. Fale com o administrador.",
    "IE_SPC000.E01": "O SPC recusou o CPF/CNPJ do cadastro (número inválido). Confira o documento do cliente.",
    "IE_SPC001.E01": "A empresa está suspensa no SPC. Fale com o administrador.",
    "IE_SPC001.E02": "A empresa está inativa no SPC. Fale com o administrador.",
    "IE_SPC001.E03": "Acesso ao SPC bloqueado por pendência financeira com a CDL. Fale com o administrador.",
    "CD_FIL.E1": "O SPC recusou o CNPJ da empresa. Fale com o administrador.",
}
SEM_WEBSERVICE = "AutenticacaoService$2"   # FAQ 1: login certo, mas sem "Acesso ao Web Service"
INDISPONIVEL = "SPC indisponível no momento. Tente de novo em alguns minutos."


class ErroSPC(Exception):
    """Falha da consulta, com mensagem pronta para mostrar."""


# ---------------------------------------------------------------- configuração
def _cfg() -> dict:
    return CFG.spc or {}


def modo() -> str:
    m = (_cfg().get("SPC_MODO") or "desligado").strip().lower()
    return m if m in ("desligado", "simulado", "teste", "producao") else "desligado"


def falta_configurar() -> list[str]:
    """Variáveis que faltam para o modo atual (teste/produção)."""
    if modo() not in ("teste", "producao"):
        return []
    c = _cfg()
    return [k for k in ("SPC_OPERADOR", "SPC_SENHA", "SPC_PRODUTO_PF", "SPC_PRODUTO_PJ") if not (c.get(k) or "").strip()]


def situacao() -> dict:
    """O que a ficha mostra antes de consultar (sem nada secreto)."""
    m = modo()
    falta = falta_configurar()
    return {"modo": m, "ligado": m != "desligado" and not falta,
            "aviso": ("A consulta ao SPC ainda não foi ligada." if m == "desligado" else
                      "A consulta ao SPC está com a configuração incompleta. Fale com o administrador." if falta else
                      None)}


def custo() -> float:
    if modo() != "producao":
        return 0.0
    try:
        return max(float((_cfg().get("SPC_CUSTO") or "0").replace(",", ".")), 0.0)
    except ValueError:
        return 0.0


def origem() -> str:
    return ORIGEM[modo()]


# ---------------------------------------------------------------- consulta
def consultar(tipo: str, documento: str) -> dict:
    """tipo 'F' (CPF) ou 'J' (CNPJ); documento só com dígitos.
    Devolve {score, telefone, email, detalhes, resposta?} ou levanta ErroSPC."""
    m = modo()
    if m == "simulado":
        return _simular(tipo, documento)
    if m not in URLS:
        raise ErroSPC("A consulta ao SPC ainda não foi ligada.")
    if falta_configurar():
        raise ErroSPC("A consulta ao SPC está com a configuração incompleta. Fale com o administrador.")
    c = _cfg()
    produto = (c["SPC_PRODUTO_PJ"] if tipo == "J" else c["SPC_PRODUTO_PF"]).strip()
    if not produto.isdigit():
        raise ErroSPC("Código do produto SPC inválido na configuração. Fale com o administrador.")
    # FAQ 2: sem espaços nem quebras de linha escondidas nas credenciais
    token = base64.b64encode(f"{c['SPC_OPERADOR'].strip()}:{c['SPC_SENHA'].strip()}".encode("utf-8")).decode("ascii")
    corpo = {"codigoProduto": int(produto), "tipoConsumidor": tipo, "documentoConsumidor": documento}
    try:
        r = requests.post(URLS[m], json=corpo, timeout=(10, 45), headers={
            "Authorization": f"Basic {token}", "Accept": "application/json",
            "Content-Type": "application/json; charset=utf-8"})
    except requests.RequestException as e:
        log.warning("SPC fora do ar ou lento: %s", type(e).__name__)
        raise ErroSPC(INDISPONIVEL) from None
    texto = r.text or ""
    try:
        dados = r.json()
    except ValueError:
        dados = None
    falha = _falha(dados)
    if r.status_code >= 400 or falha:
        raise ErroSPC(_mensagem_erro(r.status_code, texto, falha))
    resultado = _resultado(dados)
    if not isinstance(resultado, dict):
        log.warning("SPC respondeu %s num formato inesperado", r.status_code)
        raise ErroSPC("O SPC respondeu num formato inesperado. Tente de novo mais tarde.")
    out = resumir(resultado)
    if m == "teste":
        out["resposta"] = dados
    return out


def _resultado(dados):
    """Formato do REST: {"result": {"return_object": {"resultado": {...}}, "error": ..., "message": ...}}"""
    res = dados.get("result") if isinstance(dados, dict) else None
    ret = res.get("return_object") if isinstance(res, dict) else None
    return ret.get("resultado") if isinstance(ret, dict) else None


def _falha(dados) -> str | None:
    """Erro que o SPC manda dentro do JSON (ex.: "CPF inválido [CN_WEB001.E12.5]", às vezes com HTTP 500)."""
    res = dados.get("result") if isinstance(dados, dict) else None
    if isinstance(res, dict) and str(res.get("error")).lower() == "true":
        return str(res.get("message") or "erro sem mensagem")
    return None


def _codigo_erro(texto: str) -> str | None:
    for codigo in ERROS:
        if codigo in texto:
            return codigo
    achou = re.search(r"\b(?:CD|IE|CN)_[A-Z_]+\d*\.E\d+(?:\.\d+)*", texto)
    return achou.group(0) if achou else None


def _mensagem_erro(status: int, texto: str, falha: str | None = None) -> str:
    if SEM_WEBSERVICE in texto:
        return "O operador do SPC não tem o \"Acesso ao Web Service\" ligado. Peça à CDL para habilitar."
    codigo = _codigo_erro(texto)
    log.warning("SPC recusou a consulta: HTTP %s %s", status, codigo or "(sem código)")
    if codigo in ERROS:
        return ERROS[codigo]
    if falha:   # a mensagem do SPC já é clara (ex.: "CPF inválido"); tira o código entre colchetes
        msg = re.sub(r"\s*\[[^\]]*\]\s*", " ", falha).strip().rstrip(".")
        if re.search(r"produto|operador|perfil|insumo", msg, re.I):   # configuração, não o cadastro do cliente
            return f"O SPC recusou a consulta: {msg}. Confira a configuração do SPC (fale com o administrador)."
        return f"O SPC recusou a consulta: {msg}. Confira o documento no cadastro do cliente."
    if status == 401:
        return ("O SPC recusou o operador/senha. Confira se é a senha de WebService (não a do portal). "
                "Fale com o administrador.")
    if status == 403:
        return "O SPC negou o acesso a esta consulta. Fale com o administrador."
    if status >= 500:
        return INDISPONIVEL
    return f"O SPC não aceitou a consulta{f' ({codigo})' if codigo else ''}. Fale com o administrador."


# ---------------------------------------------------------------- leitura da resposta
# Formato conferido no ambiente de treinamento (produtos 12, 633 e 337): as seções ficam no primeiro nível de
# "resultado", cada uma com {"resumo": {"quantidadeTotal", "valorTotal", "dataUltimaOcorrencia"}, "detalhe...": []};
# datas em milissegundos; "restricao": true/false é o resumo do próprio SPC.
RESTRITIVAS = {
    "spc": "Registros no SPC", "pendenciafinanceira": "Pendências financeiras", "protesto": "Protestos",
    "chequelojista": "Cheques devolvidos (lojistas)", "ccf": "Cheques sem fundo (CCF)",
    "chequesemfundovarejo": "Cheques sem fundo (varejo)", "acao": "Ações judiciais",
    "informacaopoderjudiciario": "Informações do Poder Judiciário", "participacaofalencia": "Falência / recuperação",
    "contumaciasrs": "Contumácia", "contraordem": "Cheques sustados",
    "contraordemdocumentodiferente": "Cheques sustados (outro documento)",
}
ALERTAS = {"alertadocumento": "Alerta de documento (roubo, furto ou extravio)"}
BRASILIA = timezone(timedelta(hours=-3))


def _chave(k) -> str:
    """'quantidade-total' / 'quantidadeTotal' / 'QUANTIDADE_TOTAL' -> 'quantidadetotal' (sem acento)."""
    s = unicodedata.normalize("NFKD", str(k)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, str):
        s = v.strip().replace(" ", "")
        if re.fullmatch(r"-?\d{1,3}(\.\d{3})*(,\d+)?", s):
            s = s.replace(".", "").replace(",", ".")
        try:
            return float(s) if s else None
        except ValueError:
            return None
    return None


def _data(v) -> str | None:
    """Milissegundos (o SPC manda assim) ou texto ISO -> AAAA-MM-DD."""
    if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
        return datetime.fromtimestamp(v / 1000, BRASILIA).date().isoformat()
    if isinstance(v, str) and re.match(r"\d{4}-\d{2}-\d{2}", v):
        return v[:10]
    return None


def _pegar(d, *nomes):
    if not isinstance(d, dict):
        return None
    for k, v in d.items():
        if _chave(k) in nomes and v not in (None, ""):
            return v
    return None


def _andar(no):
    if isinstance(no, dict):
        for k, v in no.items():
            yield _chave(k), v
            yield from _andar(v)
    elif isinstance(no, list):
        for v in no:
            yield "", v
            yield from _andar(v)


def _telefone(t) -> str | None:
    if not isinstance(t, dict):
        return None
    num = re.sub(r"\D", "", str(_pegar(t, "numero", "numerotelefone") or ""))
    if not re.fullmatch(r"\d{8,9}", num):
        return None
    ddd = _pegar(t, "numeroddd", "ddd", "codigoddd")
    return (f"({ddd}) " if ddd else "") + f"{num[:-4]}-{num[-4:]}"


def resumir(resultado: dict) -> dict:
    """"resultado" do SPC -> o que a tela mostra."""
    secoes = {_chave(k): v for k, v in resultado.items()}
    restricoes, alertas, presentes = [], [], []
    for k, v in secoes.items():
        resumo = _pegar(v, "resumo")
        if not isinstance(resumo, dict):
            continue
        qtd = int(_num(_pegar(resumo, "quantidadetotal", "quantidade")) or 0)
        valor = _num(_pegar(resumo, "valortotal", "valor"))
        ultima = _data(_pegar(resumo, "dataultimaocorrencia"))
        if k in RESTRITIVAS:
            presentes.append(RESTRITIVAS[k])
            if qtd > 0:
                restricoes.append({"nome": RESTRITIVAS[k], "quantidade": qtd,
                                   "valor": round(valor, 2) if valor is not None else None, "ultima": ultima})
        elif k in ALERTAS and qtd > 0:
            det = next((x for kk, x in v.items() if _chave(kk).startswith("detalhe") and isinstance(x, list) and x), [])
            motivo = _pegar(det[0], "motivo") if det else None
            alertas.append(ALERTAS[k] + (f": {motivo}" if motivo else ""))

    consulta = secoes.get("consultarealizada")
    consultas = dias = None
    if isinstance(consulta, dict):
        consultas = int(_num(_pegar(_pegar(consulta, "resumo"), "quantidadetotal")) or 0)
        dias = _num(_pegar(consulta, "quantidadediasconsultados"))

    # score: o primeiro objeto com "score" numérico (ex.: scoreCadastroPositivo.detalheScoreCadastroPositivo[0])
    score = prob = risco = None
    for _k, v in _andar(resultado):
        if isinstance(v, dict) and _num(_pegar(v, "score")) is not None:
            score = int(_num(_pegar(v, "score")))
            prob = _num(_pegar(v, "probabilidadeinadimplencia")) or None   # 0 = não calculada (ex.: CPF cancelado)
            risco = _pegar(v, "indiceriscocreditoscore", "classerisco", "faixarisco")
            break

    # consumidor: consumidorPessoaFisica / consumidorPessoaJuridica
    cons = _pegar(resultado, "consumidor")
    pessoa = next((v for v in cons.values() if isinstance(v, dict)), {}) if isinstance(cons, dict) else {}
    nome = _pegar(pessoa, "nome", "razaosocial", "nomefantasia")
    sit = _pegar(pessoa, "situacaocpf", "situacaocnpj", "situacao")
    situacao = _pegar(sit, "descricaosituacao", "descricao") if isinstance(sit, dict) else sit
    telefone = None
    for chave in ("telefonecelular", "telefoneresidencial", "telefonecomercial", "telefone"):
        telefone = telefone or _telefone(_pegar(pessoa, chave))
    email = next((v.strip().lower() for k, v in _andar(pessoa) if "email" in k and isinstance(v, str) and "@" in v), None)

    total = sum(r["quantidade"] for r in restricoes)
    flag = resultado.get("restricao")
    return {"score": score, "telefone": telefone, "email": email,
            "detalhes": {"nome": str(nome).strip() if nome else None,
                         "situacao": str(situacao).strip() if situacao else None,
                         "restricoes": restricoes, "secoes": presentes, "alertas": alertas,
                         "total_restricoes": total, "valor_total": round(sum(r["valor"] or 0 for r in restricoes), 2),
                         "nada_consta": (not flag) if isinstance(flag, bool) else total == 0,
                         "consultas_recentes": consultas, "dias_consultas": int(dias) if dias else None,
                         "probabilidade_inadimplencia": prob, "risco": str(risco) if risco else None,
                         "base_incompleta": bool(_pegar(resultado, "baseinoperante"))}}


# ---------------------------------------------------------------- simulação
def _simular(tipo: str, documento: str) -> dict:
    """Resultado FICTÍCIO e estável, no mesmo formato da resposta real (passa pelo mesmo resumir).
    Documento terminado em 00: "não encontrado" (para testar o erro)."""
    if documento.endswith("00"):
        raise ErroSPC("Documento não encontrado na base do SPC (simulação).")
    h = int(hashlib.sha256(documento.encode()).hexdigest(), 16)
    com_restricao = h % 3 == 0

    def ms(aaaammdd: str) -> int:
        return int(datetime.strptime(aaaammdd, "%Y-%m-%d").replace(tzinfo=BRASILIA).timestamp() * 1000)

    vazio = {"resumo": {"quantidadeTotal": 0}}
    pessoa = {"situacaoCpf" if tipo == "F" else "situacaoCnpj": {"descricaoSituacao": "REGULAR (SIMULAÇÃO)"},
              "telefoneCelular": {"numeroDdd": 11, "numero": 900000000 + h % 99999999}}
    resultado = {
        "consumidor": {"consumidorPessoaFisica" if tipo == "F" else "consumidorPessoaJuridica": pessoa},
        "spc": {"resumo": {"quantidadeTotal": 1 + h % 3, "valorTotal": 350 + h % 9000,
                           "dataUltimaOcorrencia": ms("2026-07-14")}} if com_restricao else vazio,
        "protesto": {"resumo": {"quantidadeTotal": 1, "valorTotal": 1200 + h % 5000,
                                "dataUltimaOcorrencia": ms("2025-11-03")}} if com_restricao and h % 2 == 0 else vazio,
        "ccf": vazio, "acao": vazio,
        "consultaRealizada": {"resumo": {"quantidadeTotal": h % 6}, "quantidadeDiasConsultados": 90},
        "restricao": com_restricao,
    }
    if tipo == "F" or h % 2:
        resultado["scoreCadastroPositivo"] = {"detalheScoreCadastroPositivo": [
            {"score": 150 + h % 801, "probabilidadeInadimplencia": round(1 + h % 4000 / 100, 2),
             "indiceRiscoCreditoScore": "MÉDIO"}]}
    return resumir(resultado)
