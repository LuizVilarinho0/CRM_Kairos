const moedaFmt = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL', maximumFractionDigits: 0 })
const moedaCentavos = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' })
const compacto = new Intl.NumberFormat('pt-BR', { notation: 'compact', maximumFractionDigits: 1 })
const pctFmt = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 1 })

export const moeda = (v: number | null | undefined, centavos = false) =>
  v == null ? '—' : (centavos ? moedaCentavos : moedaFmt).format(v)

/** R$ 12,9 mil / R$ 1,2 mi — para eixos e espaços curtos */
export const moedaCurta = (v: number | null | undefined) => (v == null ? '—' : `R$ ${compacto.format(v)}`)

export const pct = (v: number | null | undefined) => (v == null ? '—' : `${pctFmt.format(v)}%`)

const MESES = ['janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro',
  'outubro', 'novembro', 'dezembro']
const MESES_CURTOS = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez']

/** "2026-11" -> "novembro de 2026" */
export const nomeMes = (aaaamm: string) => {
  const [a, m] = aaaamm.split('-').map(Number)
  return `${MESES[m - 1]} de ${a}`
}
export const nomeMesTitulo = (aaaamm: string) => {
  const t = nomeMes(aaaamm)
  return t[0]!.toUpperCase() + t.slice(1)
}
export const mesCurto = (iso: string) => {
  const [a, m] = iso.split('-').map(Number)
  return `${MESES_CURTOS[m - 1]}/${String(a).slice(2)}`
}
export const dataCurta = (iso: string) => {
  const [, m, d] = iso.slice(0, 10).split('-').map(Number)
  return `${String(d).padStart(2, '0')}/${String(m).padStart(2, '0')}`
}

/** Data do relógio DESTE computador em AAAA-MM-DD (toISOString daria a de Greenwich: depois das 21h, "amanhã"). */
export const dataIso = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
export const hojeIso = () => dataIso(new Date())

export const mesAtual = () => hojeIso().slice(0, 7)
export const somarMes = (aaaamm: string, n: number) => {
  const [a, m] = aaaamm.split('-').map(Number)
  return dataIso(new Date(a, m - 1 + n, 1)).slice(0, 7)
}

export const iniciais = (nome: string) =>
  nome.trim().split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0]!.toUpperCase()).join('') || '?'

const MINUSCULAS = new Set(['da', 'das', 'de', 'do', 'dos', 'e'])
/** "BEATRIZ DE SOUZA" -> "Beatriz de Souza" (nomes de pessoas que vêm do sistema em maiúsculas) */
export const nomeProprio = (nome: string) =>
  nome.toLocaleLowerCase('pt-BR').split(/\s+/).filter(Boolean)
    .map((p, i) => (i > 0 && MINUSCULAS.has(p) ? p : p[0]!.toLocaleUpperCase('pt-BR') + p.slice(1)))
    .join(' ')
