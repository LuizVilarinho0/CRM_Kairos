"""Últimas vendas e Relatório de vendas (com exportação para Excel).

Vendas = notas faturadas não canceladas. O vendedor vê só as dele (o banco garante).
"""
import io
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from ..banco import FaltaMigracao, chamar
from .sessao import exigir_tela

rotas = APIRouter(prefix="/api", tags=["vendas"])

FiltroUltimas = Literal["todos", "60", "90", "180", "365", "nunca", "novos"]
Ordem = Literal["recentes", "parados", "valor", "cadastro"]
Agrupar = Literal["cliente", "produto", "grupo", "vendedor", "mes", "notas"]
NOMES_AGRUPAR = {"cliente": "por cliente", "produto": "por produto", "grupo": "por linha de produto",
                 "vendedor": "por vendedor", "mes": "por mês", "notas": "notas fiscais"}


# ---------------------------------------------------------------- consultas
def _ultimas(req: Request, filtro, ordem, busca, vendedor_id, limite, desloc=0):
    """Uma página dos clientes (limite por página, desloc = quantos pular) e o total do filtro.
    Banco sem a migração 051: pede até o fim da página (teto de 2.000) e corta aqui."""
    args = dict(v=("BIGINT", vendedor_id), f=("TEXT", filtro), b=("TEXT", busca.strip() or None), o=("TEXT", ordem))
    try:
        return chamar("ultimas_vendas", req.state.token, **args, l=("INTEGER", limite), d=("INTEGER", desloc))
    except FaltaMigracao:
        r = chamar("ultimas_vendas", req.state.token, **args, l=("INTEGER", min(desloc + limite, 2000)))
        itens = r.get("itens") or []
        total = (r.get("contagem") or {}).get(filtro, len(itens))
        return r | {"itens": itens[desloc:desloc + limite], "total": min(total, 2000)}


def _relatorio(req: Request, de: date, ate: date, agrupar, busca, vendedor_id):
    if ate < de:
        raise HTTPException(400, "A data final é antes da inicial.")
    return chamar("relatorio_vendas", req.state.token, d=("DATE", de), a=("DATE", ate),
                  v=("BIGINT", vendedor_id), g=("TEXT", agrupar), b=("TEXT", busca.strip() or None))


@rotas.get("/ultimas")
def ultimas(req: Request, filtro: FiltroUltimas = "todos", ordem: Ordem = "recentes",
            busca: str = Query("", max_length=80), vendedor_id: int | None = Query(None, ge=1),
            por_pagina: int = Query(20, ge=1, le=200), pagina: int = Query(1, ge=1, le=50_000),
            u: dict = Depends(exigir_tela("ultimas"))):
    return _ultimas(req, filtro, ordem, busca, vendedor_id, por_pagina, (pagina - 1) * por_pagina)


@rotas.get("/relatorio")
def relatorio(req: Request, de: date, ate: date, agrupar: Agrupar = "cliente", busca: str = Query("", max_length=80),
              vendedor_id: int | None = Query(None, ge=1), u: dict = Depends(exigir_tela("relatorio"))):
    return _relatorio(req, de, ate, agrupar, busca, vendedor_id)


# ---------------------------------------------------------------- Excel
def _celula(v):
    """Texto vindo do cadastro nunca vira fórmula no Excel (=, +, -, @ no começo: "injeção de fórmula")."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def _planilha(titulo: str, subtitulo: str, colunas: list[tuple[str, str, str]], linhas: list[dict], nome_arquivo: str):
    """colunas: (chave, título, formato) — formato: texto | moeda | inteiro | data | numero."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = titulo[:31]
    ws["A1"] = titulo
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = subtitulo
    ws["A2"].font = Font(color="666666")
    cab = 4
    for j, (_k, nome, _f) in enumerate(colunas, start=1):
        c = ws.cell(row=cab, column=j, value=nome)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="0A66E8")
        c.alignment = Alignment(vertical="center")
    formatos = {"moeda": 'R$ #,##0.00', "inteiro": "#,##0", "numero": "#,##0.##", "data": "DD/MM/YYYY"}
    for i, linha in enumerate(linhas, start=cab + 1):
        for j, (k, _n, fmt) in enumerate(colunas, start=1):
            v = linha.get(k)
            if fmt == "data" and v:
                v = date.fromisoformat(str(v)[:10])
            elif fmt in ("moeda", "numero") and v is not None:
                v = float(v)
            c = ws.cell(row=i, column=j, value=_celula(v))
            if fmt in formatos:
                c.number_format = formatos[fmt]
    for j, (_k, nome, fmt) in enumerate(colunas, start=1):
        largura = max([len(nome)] + [len(str(l.get(colunas[j - 1][0]) or "")) for l in linhas[:500]])
        ws.column_dimensions[get_column_letter(j)].width = min(max(largura + 2, 10 if fmt != "texto" else 14), 60)
    ws.freeze_panes = ws.cell(row=cab + 1, column=1)
    ws.auto_filter.ref = f"A{cab}:{get_column_letter(len(colunas))}{cab + max(len(linhas), 1)}"
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="{nome_arquivo}"',
                                      "Cache-Control": "no-store"})


def _br(d: date) -> str:
    return d.strftime("%d/%m/%Y")


@rotas.get("/relatorio/excel")
def relatorio_excel(req: Request, de: date, ate: date, agrupar: Agrupar = "cliente",
                    busca: str = Query("", max_length=80), vendedor_id: int | None = Query(None, ge=1),
                    u: dict = Depends(exigir_tela("relatorio"))):
    r = _relatorio(req, de, ate, agrupar, busca, vendedor_id)
    g = r.get("agrupar") or agrupar
    cols = {
        "cliente": [("cliente_codigo", "Código", "texto"), ("nome", "Cliente", "texto"), ("docs", "Notas", "inteiro"),
                    ("ultima", "Última compra", "data"), ("valor", "Valor", "moeda")],
        "produto": [("chave", "Código", "texto"), ("nome", "Produto", "texto"), ("quantidade", "Quantidade", "numero"),
                    ("docs", "Notas", "inteiro"), ("clientes", "Clientes", "inteiro"), ("valor", "Valor", "moeda")],
        "grupo": [("nome", "Linha de produto", "texto"), ("quantidade", "Quantidade", "numero"),
                  ("docs", "Notas", "inteiro"), ("clientes", "Clientes", "inteiro"), ("valor", "Valor", "moeda")],
        "vendedor": [("nome", "Vendedor", "texto"), ("docs", "Notas", "inteiro"), ("clientes", "Clientes", "inteiro"),
                     ("valor", "Valor", "moeda")],
        "mes": [("nome", "Mês", "texto"), ("docs", "Notas", "inteiro"), ("clientes", "Clientes", "inteiro"),
                ("valor", "Valor", "moeda")],
        "notas": [("emitido_em", "Data", "data"), ("numero", "Nota", "texto"), ("cliente_codigo", "Código", "texto"),
                  ("nome", "Cliente", "texto"), ("vendedor", "Vendedor", "texto"), ("valor", "Valor", "moeda")],
    }[g]
    sub = (f"{_br(de)} a {_br(ate)} · {NOMES_AGRUPAR[g]} · total {r.get('total_docs', 0)} notas, "
           f"R$ {float(r.get('total_valor') or 0):,.2f}".replace(",", "X").replace(".", ",").replace("X", "."))
    return _planilha("Relatório de vendas", sub, cols, r.get("linhas") or [],
                     f"relatorio_vendas_{de.isoformat()}_a_{ate.isoformat()}_{g}.xlsx")


@rotas.get("/ultimas/excel")
def ultimas_excel(req: Request, filtro: FiltroUltimas = "todos", ordem: Ordem = "recentes",
                  busca: str = Query("", max_length=80), vendedor_id: int | None = Query(None, ge=1),
                  u: dict = Depends(exigir_tela("ultimas"))):
    r = _ultimas(req, filtro, ordem, busca, vendedor_id, 2000)
    cols = [("codigo", "Código", "texto"), ("nome", "Cliente", "texto"), ("documento", "CNPJ/CPF", "texto")]
    if u.get("perfil") == "gestor":
        cols.append(("vendedor", "Vendedor", "texto"))
    cols += [("cadastrado_em", "Cadastro", "data"), ("ultima_compra", "Última compra", "data"),
             ("dias_sem_comprar", "Dias sem comprar", "inteiro"), ("valor_ultima_compra", "Valor da última", "moeda"),
             ("valor_12m", "12 meses", "moeda"), ("valor_24m", "24 meses", "moeda"), ("status", "Status", "texto")]
    return _planilha("Últimas vendas", f"Filtro: {filtro} · gerado em {_br(date.today())}", cols, r.get("itens") or [],
                     f"ultimas_vendas_{date.today().isoformat()}.xlsx")
