"""Módulo Fiscal: Calculadora da Reforma Tributária (CBS, IBS e IS) da Receita Federal.

Isolado do resto do Kairos (pasta própria, rotas em /api/fiscal, tabelas crm.fiscal_*), para poder ser
extraído no futuro. NÃO calcula tributo nenhum: tudo vem da calculadora oficial (serviço interno, nunca
exposto à internet); aqui só montamos a entrada, guardamos e mostramos o resultado.

    calculadora.py  cliente da calculadora (timeout, nova tentativa, cache, log)
    rotas.py        /api/fiscal/... (status, tabelas, classificação dos produtos, simulador, histórico)
"""
