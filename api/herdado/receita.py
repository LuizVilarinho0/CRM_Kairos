"""Consulta pública da Receita via OpenCNPJ (gratuita, sem chave).

Usada pela sincronização (em lote, no servidor) e pelo botão "Consultar de novo" da ficha.
"""
import re

import requests

import regras

OPENCNPJ_URL = "https://kitana.opencnpj.com/cnpj/{}"
_http = requests.Session()
_http.headers["User-Agent"] = "CRM-Comercial/1.0"


class LimiteAPI(Exception):
    """A OpenCNPJ pediu para esperar (HTTP 429)."""


def _socios(d: dict) -> list[dict]:
    """Quadro de sócios (pessoas). Sócio pessoa jurídica entra pelo representante.
    MEI/empresário individual não tem sócios: o dono está na razão social."""
    out, vistos = [], set()

    def add(nome, qualif):
        n = regras.nome_proprio(nome)
        if n and n not in vistos:
            vistos.add(n)
            out.append({"nome": n, "qualificacao": qualif})

    for sc in d.get("socios") or []:
        if sc.get("identificadorSocio") == 1 or sc.get("nomeRepresentante"):  # sócio é empresa
            if sc.get("nomeRepresentante"):
                add(sc["nomeRepresentante"], f"Representante de {regras.nome_proprio(sc.get('nomeSocio'))}")
            continue
        add(sc.get("nomeSocio"), sc.get("descricao") or "Sócio")
    individual = "individual" in (d.get("naturezaJuridica") or "").lower() or d.get("opcaoMei") == "S"
    if not out and individual:
        nome = re.sub(r"^[\d./-]+\s*|\s*[\d./-]+$", "", d.get("razaoSocial") or "").strip()
        if nome:
            add(nome, "Titular (MEI)" if d.get("opcaoMei") == "S" else "Titular")
    return out


def normalizar(d: dict) -> dict:
    cnaes = d.get("cnaes") or []
    socios = _socios(d)
    return {
        "socios": socios,
        "responsavel": ", ".join(x["nome"] for x in regras.responsaveis(socios)) or None,
        "email": (d.get("email") or "").strip().lower() or None,
        "telefone": (d.get("telefone") or "").strip() or None,
        "situacao": d.get("situacaoCadastral"),
        "cnae": cnaes[0].get("descricao") if cnaes else None,
        "cnae_codigo": cnaes[0].get("cnae") if cnaes else None,   # o primeiro é o principal
        "cidade_uf": f"{d.get('municipio') or ''}/{d.get('uf') or ''}".strip("/") or None,
        "nome_fantasia": d.get("nomeFantasia"),
    }


def consultar(cnpj: str) -> dict | None:
    """Dados normalizados; {'erro': msg} para CNPJ inexistente/inválido;
    None se a API estiver fora ou sem internet. Levanta LimiteAPI no 429."""
    c = regras.so_digitos(cnpj)
    if not regras.cnpj_valido(c):
        return {"erro": "CNPJ inválido no cadastro"}
    try:
        r = _http.get(OPENCNPJ_URL.format(c), timeout=10)
    except requests.RequestException:
        return None
    if r.status_code == 429:
        raise LimiteAPI()
    try:
        corpo = r.json()
    except ValueError:
        return None
    if r.status_code in (400, 404) or not corpo.get("success"):
        return {"erro": corpo.get("message") or "CNPJ não encontrado na Receita"}
    if r.status_code == 200 and corpo.get("data"):
        return normalizar(corpo["data"])
    return None
