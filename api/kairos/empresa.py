"""A empresa que usa o Kairos: o nome aparece nas mensagens de WhatsApp sugeridas e nas instruções do assistente de IA.

Esta instalação é uma DEMONSTRAÇÃO, com uma empresa fictícia. Para um cliente de verdade, defina no api/.env (ou no
Environment do Render):
    EMPRESA_NOME=Aurora Térmica Indústria de Resistências      nome completo
    EMPRESA_CURTO=Aurora                                       como o vendedor se apresenta ("Aqui é Ana, da Aurora")
    EMPRESA_DESCRICAO=fabricante de resistências elétricas industriais
Na tela de entrada aparece EMPRESA_NOME (sem ele: o nome da demonstração, se ela estiver ligada; senão, nada).
"""
from .config import RAIZ_API, _ler_env

_c = _ler_env(RAIZ_API / ".env")
NOME = _c.get("EMPRESA_NOME") or "Aurora Térmica Indústria de Resistências (empresa fictícia de demonstração)"
CURTO = _c.get("EMPRESA_CURTO") or "Aurora"
NOME_TELA = (_c.get("EMPRESA_NOME") or "").strip()   # vazio = não definido para este cliente
DESCRICAO = _c.get("EMPRESA_DESCRICAO") or "fabricante de resistências elétricas industriais"
