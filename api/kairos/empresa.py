"""A empresa que usa o Kairos: o nome aparece nas mensagens de WhatsApp sugeridas e nas instruções do assistente de IA.

Esta instalação é uma DEMONSTRAÇÃO, com uma empresa fictícia. Para um cliente de verdade, defina no api/.env (ou no
Environment do Render):
    EMPRESA_NOME=Aurora Térmica Indústria de Resistências      nome completo
    EMPRESA_CURTO=Aurora                                       como o vendedor se apresenta ("Aqui é Ana, da Aurora")
    EMPRESA_DESCRICAO=fabricante de resistências elétricas industriais
O nome que aparece na tela de entrada fica em web/src/empresa.ts.
"""
from .config import RAIZ_API, _ler_env

_c = _ler_env(RAIZ_API / ".env")
NOME = _c.get("EMPRESA_NOME") or "Aurora Térmica Indústria de Resistências (empresa fictícia de demonstração)"
CURTO = _c.get("EMPRESA_CURTO") or "Aurora"
DESCRICAO = _c.get("EMPRESA_DESCRICAO") or "fabricante de resistências elétricas industriais"
