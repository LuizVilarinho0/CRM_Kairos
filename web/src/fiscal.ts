/** Módulo fiscal: tipos e utilidades usados pelas telas Simulador fiscal e Classificação fiscal. */
import { useEffect, useState } from 'react'
import { api } from './api'

export interface StatusCalc {
  configurada: boolean; online: boolean; erro?: string | null
  versao?: string; versao_app?: string; versao_base?: string; descricao_base?: string; data_base?: string
}

export interface ProdutoFiscal {
  codigo: string; descricao: string; grupo: string | null; unidade: string | null
  ncm: string | null; nbs: string | null; cst: string | null; cclass_trib: string | null
  regime: 'padrao' | 'reduzido' | 'isento' | 'outro'; obs: string | null
  status: 'sem_classificacao' | 'pendente' | 'validado'
  validado_por: string | null; validado_em: string | null; atualizado_por: string | null; atualizado_em: string | null
}

export interface Cst { codigo: string; descricao: string; classificacoes: { codigo: string; descricao: string }[] }

export const REGIMES: Record<ProdutoFiscal['regime'], string> = {
  padrao: 'Padrão', reduzido: 'Reduzido', isento: 'Isento', outro: 'Outro',
}
export const STATUS_PRODUTO: Record<ProdutoFiscal['status'], { nome: string; tom: string }> = {
  sem_classificacao: { nome: 'Sem classificação', tom: 'laranja' },
  pendente: { nome: 'Pendente', tom: 'amarelo' },
  validado: { nome: 'Validado', tom: 'verde' },
}

export const ncmFormatado = (n: string | null) => (n && n.length === 8 ? `${n.slice(0, 4)}.${n.slice(4, 6)}.${n.slice(6)}` : n ?? '')
export const soDigitos = (t: string) => t.replace(/\D/g, '')

/** Situação da calculadora (no ar / fora / não ligada). */
export function useStatusCalculadora() {
  const [s, setS] = useState<StatusCalc | null>(null)
  useEffect(() => {
    let vivo = true
    api.get<StatusCalc>('/fiscal/status')
      .then((x) => { if (vivo) setS(x) })
      .catch(() => { if (vivo) setS({ configurada: false, online: false, erro: 'Não foi possível saber da calculadora.' }) })
    return () => { vivo = false }
  }, [])
  return s
}

/** Tabela oficial de CST e cClassTrib (vem da calculadora; carregada uma vez por página). */
export function useTabelaCst() {
  const [t, setT] = useState<Cst[] | null>(null)
  const [erro, setErro] = useState('')
  useEffect(() => {
    let vivo = true
    api.get<Cst[]>('/fiscal/tabelas/cst')
      .then((x) => { if (vivo) setT(x) })
      .catch((e) => { if (vivo) setErro(e?.message || 'Tabela de CST indisponível.') })
    return () => { vivo = false }
  }, [])
  return { tabela: t, erro }
}
