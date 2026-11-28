"""Camada de IA do CRM.

Se a variável de ambiente ANTHROPIC_API_KEY estiver definida, usa o Claude
para gerar o briefing e a mensagem. Sem chave, usa uma versão baseada em
regras, só para o protótipo funcionar.
"""
import json
import os
from datetime import date

from kairos import empresa

MODELO = "claude-sonnet-5-5"


def _dinheiro(v):
    return ("R$ " + f"{float(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")) if v else "R$ 0,00"


def _resumo_compras(compras):
    out = []
    for d in (compras or [])[:5]:
        itens = ", ".join(i["descricao"] for i in d.get("itens", [])[:3])
        out.append({"data": d["emitido_em"], "valor": d["valor_total"], "produtos": itens})
    return out


def _contexto(c: dict, compras=None) -> str:
    return json.dumps({
        "nome": c["nome"], "documento": c["documento"], "tipo": c["tipo_doc"],
        "telefone": c.get("telefone") or c.get("telefone_receita"),
        "email": c.get("email") or c.get("email_receita"),
        "ramo": c.get("cnae"), "cidade": c.get("cidade_uf"),
        "responsaveis_na_receita": c.get("responsavel"),
        "problemas_contato": c.get("problemas") or [],
        "alertas": c.get("alertas") or [],
        "vendedor": c.get("vendedor") or "sem vendedor (oportunidade)",
        "cliente_desde": c.get("cadastrado_em"), "ultima_compra": c.get("ultima_compra"),
        "dias_sem_comprar": c.get("dias_sem_comprar"), "comprado_12_meses": c.get("valor_12m"),
        "ultimas_compras": _resumo_compras(compras),
    }, ensure_ascii=False, default=str)


def _claude(prompt: str) -> str | None:
    if not os.getenv("ANTHROPIC_API_KEY"):
        return None
    try:
        import anthropic
        r = anthropic.Anthropic().messages.create(
            model=MODELO, max_tokens=600,
            messages=[{"role": "user", "content": prompt}])
        return r.content[0].text
    except Exception as e:  # noqa: BLE001
        return f"(IA indisponível: {e})"


def prioridade(c: dict) -> tuple[int, str]:
    """0-100: quem vale a pena procurar primeiro (recência, valor, retorno agendado)."""
    pts, motivos = 40, []
    alertas = c.get("alertas") or []
    problemas = c.get("problemas") or []
    if c.get("tipo_doc") == "CNPJ":
        pts += 10
        motivos.append("empresa")
    v12 = float(c.get("valor_12m") or 0)
    if v12 >= 20000:
        pts += 20
        motivos.append("compra bem")
    elif v12 >= 5000:
        pts += 10
        motivos.append("compra com frequência")
    dias = c.get("dias_sem_comprar")
    if dias is not None and 60 <= dias <= 365:
        pts += 20
        motivos.append(f"sem comprar há {dias} dias")
    elif dias is not None and dias > 365:
        pts += 5
        motivos.append("parado há mais de 1 ano")
    if c.get("proximo_contato") and c["proximo_contato"] <= date.today().isoformat():
        pts += 15
        motivos.append("retorno agendado")
    if c.get("vendedor_anterior") and "não está mais" in (c.get("motivo_atribuicao") or ""):
        pts += 10
        motivos.append("ficou sem vendedor")
    if any("recuperação" in a for a in alertas):
        pts -= 30
        motivos.append("recuperação judicial")
    if "Sem telefone" in problemas and "Sem e-mail" in problemas:
        pts -= 25
        motivos.append("sem nenhum contato")
    return max(0, min(100, pts)), ", ".join(motivos)


def briefing(c: dict, compras=None) -> str:
    resp = _claude(
        "Você ajuda vendedores B2B de resistências elétricas industriais. Escreva um briefing curto (máx. 6 linhas) "
        "sobre este cliente: quem é, histórico de compras, o que checar antes de ligar e sugestão de abordagem "
        f"(ex.: oferecer reposição do que ele já compra). Dados: {_contexto(c, compras)}")
    if resp:
        return resp
    linhas = [f"{c['nome']} ({c['tipo_doc']})" + (f", cliente desde {c['cadastrado_em'][:4]}." if c.get("cadastrado_em") else ".")]
    if c.get("responsavel"):
        varios = ", " in c["responsavel"]
        linhas.append(f"{'Responsáveis' if varios else 'Responsável'} na Receita: {c['responsavel']}. "
                      f"Pergunte por {'uma dessas pessoas' if varios else 'essa pessoa'}.")
    if compras:
        ult = compras[0]
        prods = ", ".join(i["descricao"] for i in ult.get("itens", [])[:2])
        linhas.append(f"Última compra {c.get('dias_sem_comprar')} dias atrás ({_dinheiro(ult['valor_total'])}): {prods}. "
                      "Ofereça reposição desses itens.")
        if (c.get("dias_sem_comprar") or 0) > 90:
            linhas.append("Está há mais de 3 meses sem comprar: pergunte se algo mudou (preço, prazo, concorrente).")
    else:
        linhas.append("Ainda não comprou com a gente nos últimos 2 anos: apresente a empresa e entenda a necessidade.")
    if c.get("vendedor_id") is None:
        linhas.append("É uma OPORTUNIDADE (sem vendedor): o primeiro contato registrado fica no seu nome.")
    elif c.get("vendedor_anterior"):
        linhas.append(f"Era atendido por {c['vendedor_anterior']}: apresente-se como o novo contato.")
    for a in c.get("alertas") or []:
        linhas.append(f"Atenção: {a}.")
    probs = c.get("problemas") or []
    if probs:
        linhas.append("Antes de contatar, confirme os dados: " + "; ".join(probs).lower() + ".")
    return "\n".join(linhas)


def mensagem(c: dict, vendedor: str, compras=None) -> str:
    resp = _claude(
        f"Escreva uma mensagem curta de WhatsApp (máx. 4 linhas, tom cordial e profissional) "
        f"do vendedor {vendedor}, da {empresa.CURTO} ({empresa.DESCRICAO}), para este cliente. Se ele já comprou, mencione de forma natural o tipo "
        f"de produto que costuma comprar. Não invente preços nem promoções. Dados: {_contexto(c, compras)}")
    if resp:
        return resp
    primeiro = c["nome"].split()[0].title()
    # só chama pelo nome quando há UMA pessoa responsável (com vários sócios, não dá para saber quem atende)
    resp = [n for n in (c.get("responsavel") or "").split(", ") if n]
    ola = f"Olá, {resp[0].split()[0]}, tudo bem?" if len(resp) == 1 else "Olá, tudo bem?"
    if compras:
        item = (compras[0].get("itens") or [{}])[0].get("descricao", "").split(" ")[0:2]
        prod = " ".join(item).lower() or "nossos produtos"
        return (f"{ola} Aqui é {vendedor}, da {empresa.CURTO}. Vi que vocês compraram {prod} com a gente e queria saber "
                f"como está o estoque aí na {primeiro}. Posso te ajudar com a reposição?")
    return (f"{ola} Aqui é {vendedor}, da {empresa.CURTO}. Agora sou eu quem cuida do "
            f"atendimento da {primeiro} por aqui. Queria entender como estão as "
            f"necessidades de vocês e ver como posso ajudar. Podemos conversar rapidinho?")
