import { useEffect, useState } from 'react'
import { api } from './api'
import { useSessao } from './sessao'
import { hojeIso } from './formato'

/** Linha do tempo do cliente: comentários, notas e tarefas (migração 015) + os contatos registrados. */
export interface Atividade {
  id: number
  tipo: 'comentario' | 'nota' | 'tarefa'
  titulo: string | null
  texto: string | null
  prazo: string | null
  prioridade: 'Baixa' | 'Média' | 'Alta' | null
  situacao: 'A fazer' | 'Em andamento' | 'Concluída' | 'Cancelada' | null
  responsavel_id: number | null
  responsavel: string | null
  autor: string
  em: string
  editado_em: string | null
  pode_editar: boolean
  pode_excluir: boolean
}

export interface Opcoes { eu: number; gestor: boolean; usuarios: { id: number; nome: string }[] }

// uma busca por pessoa logada (a lista de responsáveis quase nunca muda)
let guardado: { usuario: number; pedido: Promise<Opcoes> } | null = null

export function useOpcoes(): Opcoes | null {
  const { usuario } = useSessao()
  const [op, setOp] = useState<Opcoes | null>(null)
  const id = usuario?.id
  useEffect(() => {
    if (id == null) return
    if (!guardado || guardado.usuario !== id) {
      guardado = { usuario: id, pedido: api.get<Opcoes>('/atividades/opcoes') }
      guardado.pedido.catch(() => { guardado = null })
    }
    let vivo = true
    guardado.pedido.then((o) => { if (vivo) setOp(o) }).catch(() => { /* sem opções: tarefa fica com quem cria */ })
    return () => { vivo = false }
  }, [id])
  return op
}

const DIA = 86_400_000

/** "agora", "há 5 min", "há 3 h", "ontem", "há 4 dias", "12/08/2026" */
export function haQuanto(iso: string): string {
  const ms = Date.now() - new Date(iso).getTime()
  if (ms < 60_000) return 'agora'
  if (ms < 3_600_000) return `há ${Math.floor(ms / 60_000)} min`
  if (ms < DIA) return `há ${Math.floor(ms / 3_600_000)} h`
  if (ms < 2 * DIA) return 'ontem'
  if (ms < 30 * DIA) return `há ${Math.floor(ms / DIA)} dias`
  return new Date(iso).toLocaleDateString('pt-BR')
}

export const dataHora = (iso: string) => {
  const d = new Date(iso)
  return `${d.toLocaleDateString('pt-BR')} às ${d.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })}`
}

/** "2026-12-20" -> "20/12/2026" (sem passar por fuso horário) */
export const dataBR = (iso: string | null | undefined) => {
  if (!iso) return ''
  const [a, m, d] = iso.slice(0, 10).split('-')
  return `${d}/${m}/${a}`
}

/** Prazo da tarefa: atrasada, hoje, ou a data */
export function prazoTexto(iso: string | null | undefined): { texto: string; tom: 'vermelho' | 'laranja' | 'cinza' } | null {
  if (!iso) return null
  const dia = iso.slice(0, 10)
  const hoje = hojeIso()
  if (dia < hoje) return { texto: `Atrasada · ${dataBR(dia)}`, tom: 'vermelho' }
  if (dia === hoje) return { texto: 'Hoje', tom: 'laranja' }
  return { texto: dataBR(dia), tom: 'cinza' }
}
