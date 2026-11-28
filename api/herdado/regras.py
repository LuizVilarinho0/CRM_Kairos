"""Regras puras (sem banco, sem tela), usadas pelo app e pela sincronização."""
import re
import unicodedata


def so_digitos(txt) -> str:
    return re.sub(r"\D", "", str(txt or ""))


def sem_acento(txt: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", txt or "") if unicodedata.category(c) != "Mn").lower()


def tipo_documento(doc: str) -> str:
    d = so_digitos(doc)
    return "CNPJ" if len(d) == 14 else "CPF" if len(d) == 11 else "INVÁLIDO"


def cnpj_valido(cnpj: str) -> bool:
    c = so_digitos(cnpj)
    if len(c) != 14 or c == c[0] * 14:
        return False

    def dv(base, pesos):
        s = sum(int(a) * b for a, b in zip(base, pesos)) % 11
        return "0" if s < 2 else str(11 - s)
    p1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    d1 = dv(c[:12], p1)
    d2 = dv(c[:12] + d1, [6] + p1)
    return c[-2:] == d1 + d2


def cpf_valido(cpf: str) -> bool:
    c = so_digitos(cpf)
    if len(c) != 11 or c == c[0] * 11:
        return False
    for n in (9, 10):
        s = sum(int(c[i]) * (n + 1 - i) for i in range(n)) * 10 % 11
        if s % 10 != int(c[n]):
            return False
    return True


def alertas_cadastro(nome: str, documento: str) -> list[str]:
    """Alertas fixos do cadastro (calculados na sincronização)."""
    tipo = tipo_documento(documento)
    alertas = []
    if tipo == "CPF":
        alertas.append("Pessoa física (CPF): não há consulta na Receita")
    elif tipo == "CNPJ" and not cnpj_valido(documento):
        alertas.append("CNPJ com dígito verificador inválido")
    elif tipo == "INVÁLIDO":
        alertas.append("Documento (CPF/CNPJ) inválido no cadastro")
    if "RECUPERACAO JUDICIAL" in sem_acento(nome).upper():
        alertas.append("Empresa em recuperação judicial: avaliar crédito antes de vender")
    if tipo == "CNPJ" and so_digitos(documento)[8:12] != "0001":
        alertas.append("Cadastro é de uma FILIAL")
    return alertas


# ------------------------------------------------------------- contato
PREFIXOS_FISCAIS = {"fiscal", "nfe", "nf-e", "nfe.xml", "contabil", "contabilidade", "financeiro", "xml"}


def avisos_sugestao(email, telefone) -> list[str]:
    """Por que conferir antes de usar um contato vindo da Receita/SPC."""
    avisos = []
    if email:
        if email.split("@")[0].lower() in PREFIXOS_FISCAIS:
            avisos.append("O e-mail parece ser do setor fiscal ou da contabilidade.")
        elif re.search(r"contab|contador|escritorio|assessoria", email.lower()):
            avisos.append("O e-mail parece ser de escritório de contabilidade.")
    d = so_digitos(telefone)
    if len(d) == 10 and d[2] in "6789":
        avisos.append("O celular parece estar sem o 9 na frente (número antigo). Confira antes de ligar.")
    return avisos


# ------------------------------------------------------------- sócios
PARTICULAS = {"de", "da", "do", "das", "dos", "e"}
QUALIF_RESPONSAVEL = re.compile(r"administrador|titular|presidente|diretor|s[íi]ndico|propriet", re.I)


def nome_proprio(txt: str) -> str:
    """'WALLACE MICHELICK DE SOUZA' -> 'Wallace Michelick de Souza'"""
    partes = (txt or "").strip().lower().split()
    return " ".join(p if (p in PARTICULAS and i) else p.capitalize() for i, p in enumerate(partes))


def responsaveis(socios: list[dict]) -> list[dict]:
    """Quem decide: administradores/titular; se não houver, o primeiro sócio."""
    return [x for x in socios if QUALIF_RESPONSAVEL.search(x["qualificacao"])] or socios[:1]


# ------------------------------------------------------------- categorias (espelha crm._categoria_cnae)
CATEGORIAS = {"geral": "Geral", "plastico": "Indústria plástica", "borracha": "Indústria da borracha",
              "alimenticio": "Indústria alimentícia"}
INDUSTRIAS = ("plastico", "borracha", "alimenticio")
