"""Integração com o ERP da empresa (qualquer sistema: Bling, Omie, Tiny, Sankhya, TOTVS, SAP...).

O Kairos não depende de um ERP específico. A sincronização (sincronizador.py) lê de uma FONTE e grava no banco
pelas funções crm.sync_*; ela não sabe de onde os dados vieram. Toda fonte entrega o MESMO formato (Fonte abaixo).

    ERP_MODO=simulado   ERP de demonstração: empresa, clientes e vendas FICTÍCIOS (erp/simulado.py)
    ERP_MODO=api        ERP com API HTTP/JSON (erp/api.py). O ERP (ou um pequeno conector no meio) responde
                        GET {ERP_URL}/vendedores, /produtos, /clientes e /documentos?desde=AAAA-MM-DD
                        já neste formato. Detalhes e exemplo em erp/api.py.

Para um ERP com outro jeito de entregar os dados (outro formato de API, banco de dados, planilha exportada),
crie erp/<nome>.py com uma classe que tenha os 4 métodos de Fonte e acrescente o modo em criar_fonte().
"""
from datetime import date
from typing import Iterable, Protocol


class Fonte(Protocol):
    nome: str     # aparece no histórico de sincronizações
    origem: str   # 'simulado' ou 'erp' (vendas simuladas podem ser apagadas depois)

    def vendedores(self) -> list[dict]:
        """[{codigo, nome, ativo}]"""

    def produtos(self) -> list[dict]:
        """[{codigo, descricao, grupo, unidade}]"""

    def clientes(self) -> list[dict]:
        """[{codigo:int, nome, documento, telefone, email, cadastrado_em:'AAAA-MM-DD',
             vendedor_codigo, vendedor_nome}]"""

    def documentos(self, desde: date) -> Iterable[dict]:
        """Orçamentos, pedidos e notas emitidos/alterados desde a data:
        [{tipo:'orcamento'|'pedido'|'faturado', numero, cliente_codigo, vendedor_codigo,
          emitido_em:'AAAA-MM-DD', situacao, valor_total, documento_origem,
          itens:[{produto_codigo, descricao, quantidade, valor_unitario, valor_total}]}]

        IMPORTANTE para Contatos: o vendedor_codigo do pedido/nota tem que ser o do vendedor que fez a
        venda. Pedido ou nota de um cliente marcado em Oportunidades, no nome de quem marcou, leva o
        cliente para a carteira dele (gatilho no servidor, migracoes/010_contatos.sql)."""


def criar_fonte(cfg: dict) -> Fonte:
    modo = (cfg.get("ERP_MODO") or "simulado").strip().lower()
    if modo == "api":
        from erp.api import FonteAPI
        return FonteAPI(cfg)
    if modo == "simulado":
        from erp.simulado import FonteSimulada
        return FonteSimulada(cfg)
    raise ValueError(f"ERP_MODO inválido: {modo!r} (use simulado ou api)")
