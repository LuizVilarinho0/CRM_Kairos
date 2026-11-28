/** Leads de prospecção (OpenBot ou importação), já cruzados com os clientes do ERP. */

export type SituacaoLead = 'novo' | 'cliente_ativo' | 'cliente_inativo' | 'provavel_cliente'
export type StatusLead = 'Novo' | 'Em contato' | 'Em negociação' | 'Sem interesse' | 'Contato a revisar' | 'Convertido'

export interface LeadAcesso { pode: boolean; marca: boolean; motivo: string | null; dono: string | null }
export interface LeadCliente {
  codigo: number; nome: string; documento: string | null; cidade_uf: string | null; ultima_compra: string | null
  dias_sem_comprar: number | null; ativo: boolean; vendedor_id: number | null; vendedor: string | null
}
export type Ramo = 'geral' | 'plastico' | 'borracha' | 'alimenticio'
export interface LeadReceita {
  situacao: string | null; cnae: string | null; cnae_codigo: string | null; cidade_uf: string | null
  nome_fantasia: string | null; responsavel: string | null; socios: { nome: string; qualificacao: string }[]
  telefone: string | null; email: string | null; consultado_em: string; status: string | null
}
export interface LeadContato { id: number; em: string; autor: string; canal: string; resultado: string; obs: string | null }
export interface Lead {
  id: number; origem: string; rodada: string | null; nome: string; cnpj: string | null; telefones: string[]
  cidade: string | null; uf: string | null; nota: number | null; oferta: string | null; observacao: string | null
  situacao: SituacaoLead; rotulo: string; correspondencia: 'cnpj' | 'telefone' | 'nome' | null; cliente: LeadCliente | null
  status: StatusLead; proximo_contato: string | null
  ultimo_contato: Pick<LeadContato, 'em' | 'autor' | 'canal' | 'resultado'> | null
  contato_feito_por: number | null; contato_feito_em: string | null; contato_feito_por_nome: string | null
  vendedor_id: number | null; vendedor: string | null; descartado_em: string | null; descarte_motivo: string | null
  recebimentos: number; recebido_em: string; acesso: LeadAcesso
  categoria: Ramo; categoria_auto: Ramo | null; categoria_manual: Ramo | null
  receita: LeadReceita | null   // null = ainda não consultado na Receita
}
export interface LeadFicha extends Lead { contatos: LeadContato[]; prioridade: number; motivo_prioridade: string }
/** Lead com o mesmo CNPJ de um cliente sem vendedor: vira etiqueta na linha do cliente (Oportunidades). */
export interface Indicacao { lead_id: number; origem: string; rodada: string | null; nota: number | null; oferta: string | null }
export const TOM_SITUACAO: Record<SituacaoLead, { nome: string; tom: 'azul' | 'verde' | 'laranja' | 'roxo' }> = {
  novo: { nome: 'Novo', tom: 'azul' },
  cliente_ativo: { nome: 'Cliente ativo', tom: 'verde' },
  cliente_inativo: { nome: 'Cliente inativo', tom: 'laranja' },
  provavel_cliente: { nome: 'Provável cliente', tom: 'roxo' },
}

/** "1640001006" -> "(16) 4000-1006"; "16990071008" -> "(16) 99007-1008" */
export function fone(d: string) {
  if (d.length === 10) return `(${d.slice(0, 2)}) ${d.slice(2, 6)}-${d.slice(6)}`
  if (d.length === 11) return `(${d.slice(0, 2)}) ${d.slice(2, 7)}-${d.slice(7)}`
  return d
}
export const celular = (d: string) => d.length === 11 && d[2] === '9'

/** "11222333000181" -> "11.222.333/0001-81" */
export const cnpjFormatado = (c: string) =>
  c.length === 14 ? `${c.slice(0, 2)}.${c.slice(2, 5)}.${c.slice(5, 8)}/${c.slice(8, 12)}-${c.slice(12)}` : c

// ---------------------------------------------------------------- importação: tabela colada
export interface LinhaImportada {
  nome: string; cnpj?: string; cidade?: string; uf?: string; nota?: number; oferta?: string; observacao?: string
  telefone?: string
}
type Campo = keyof LinhaImportada

const semAcento = (t: string) => t.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim()
function campoDoTitulo(t: string): Campo | null {
  const x = semAcento(t)
  if (/^(empresa|nome|razao social|cliente|lead)\b/.test(x)) return 'nome'
  if (/^cnpj/.test(x)) return 'cnpj'
  if (/^(cidade|municipio)/.test(x)) return 'cidade'
  if (/^(uf|estado)$/.test(x)) return 'uf'
  if (/^(nota|score|qualidade)/.test(x)) return 'nota'
  if (/(telefone|fone|celular|whats|contato)/.test(x)) return 'telefone'
  if (/(linha|oferta|oferecer|produto)/.test(x)) return 'oferta'
  if (/^(obs|observac|motivo|justificativa)/.test(x)) return 'observacao'
  return null
}

function celulas(linha: string, sep: string) {
  let c = linha.split(sep).map((x) => x.trim())
  if (sep === '|') c = c.slice(linha.trim().startsWith('|') ? 1 : 0, linha.trim().endsWith('|') ? -1 : undefined)
  return c.map((x) => x.replace(/<br\s*\/?>/gi, ' / ').replace(/^\*\*(.*)\*\*$/, '$1').trim())   // <br> e negrito do markdown
}

/**
 * Lê uma tabela colada: do Markdown do Qualificador (| Empresa | Cidade | ... |), de planilha (Excel/Google,
 * separada por tabulação) ou com ponto e vírgula. A primeira linha com títulos conhecidos define as colunas.
 */
export function lerTabela(texto: string): { linhas: LinhaImportada[]; ignoradas: number; colunas: Campo[] } {
  const brutas = texto.split(/\r?\n/).filter((l) => l.trim())
  const sep = brutas.some((l) => l.includes('|')) ? '|' : brutas.some((l) => l.includes('\t')) ? '\t' : ';'
  let mapa: (Campo | null)[] | null = null
  const linhas: LinhaImportada[] = []
  let ignoradas = 0
  for (const l of brutas) {
    if (sep === '|' && /^\s*\|?\s*:?-{2,}/.test(l)) continue   // linha | --- | --- |
    const c = celulas(l, sep)
    if (!mapa) {
      const m = c.map(campoDoTitulo)
      if (m.includes('nome')) mapa = m
      continue
    }
    const r: Partial<Record<Campo, string>> = {}
    c.forEach((v, i) => {
      const k = mapa![i]
      if (!k || !v) return
      r[k] = k === 'telefone' && r.telefone ? `${r.telefone} / ${v}` : v
    })
    if (!r.nome || r.nome.length < 2) { ignoradas++; continue }
    const lin: LinhaImportada = { nome: r.nome.slice(0, 150) }
    if (r.cnpj) lin.cnpj = r.cnpj
    if (r.cidade) {
      const m = r.cidade.match(/^(.*?)\s*[/-]\s*([A-Za-z]{2})$/)   // "Piracicaba/SP" ou "Piracicaba - SP"
      lin.cidade = (m ? m[1] : r.cidade).slice(0, 80)
      if (m && !r.uf) lin.uf = m[2].toUpperCase()
    }
    if (r.uf && /^[A-Za-z]{2}$/.test(r.uf)) lin.uf = r.uf.toUpperCase()
    const nota = Number((r.nota || '').replace(',', '.'))
    if (nota >= 1 && nota <= 5) lin.nota = Math.round(nota)
    if (r.oferta) lin.oferta = r.oferta.slice(0, 500)
    if (r.observacao) lin.observacao = r.observacao.slice(0, 2000)
    if (r.telefone) lin.telefone = r.telefone.slice(0, 200)
    linhas.push(lin)
  }
  return { linhas, ignoradas, colunas: (mapa || []).filter((x): x is Campo => !!x) }
}
