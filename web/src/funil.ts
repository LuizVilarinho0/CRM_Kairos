/** Funil de vendas: tipos e utilidades (API /api/funil, migração 033). */
export interface Etapa { id: number; nome: string; ordem: number; probabilidade: number; tipo: 'aberta' | 'ganho' | 'perdido' }
export interface OpcoesFunil {
  eu: number; gestor: boolean; etapas: Etapa[]; motivos_perda: string[]; origens: string[]
  usuarios: { id: number; nome: string }[]
}
export interface Negocio {
  id: number; titulo: string; situacao: 'aberto' | 'ganho' | 'perdido'; valor: number
  cliente_codigo: number | null; lead_id: number | null; alvo_nome: string; alvo: 'cliente' | 'lead' | null
  etapa_id: number; etapa: string; etapa_tipo: Etapa['tipo']; probabilidade: number; probabilidade_propria: boolean
  previsao: string | null; origem: string | null; obs: string | null; dono_id: number; dono: string | null
  motivo_perda: string | null; motivo_perda_obs: string | null; fechado_em: string | null; orcamento_numero: string | null
  etapa_desde: string; dias_parado: number; previsao_vencida: boolean; criado_em: string; atualizado_em: string
  historico?: { em: string; autor: string; evento: string; detalhe: string | null }[]
}

export const linkAlvo = (n: Pick<Negocio, 'cliente_codigo' | 'lead_id'>) =>
  n.cliente_codigo ? `/clientes/${n.cliente_codigo}` : n.lead_id ? `/leads/${n.lead_id}` : null

/** Parado há muitos dias na mesma etapa: atenção (7+) e alerta (15+). */
export const tomParado = (dias: number) => (dias >= 15 ? 'vermelho' : dias >= 7 ? 'laranja' : '')

export const dataBr = (iso: string | null) => (iso ? iso.slice(0, 10).split('-').reverse().join('/') : '')

export const EVENTOS: Record<string, string> = {
  criado: 'Criou o negócio', etapa: 'Mudou para', ganho: 'Marcou como ganho', perdido: 'Marcou como perdido',
  reaberto: 'Reabriu em', editado: 'Alterou', dono: 'Passou para',
}
