import type { Etiqueta } from '../api'

/** Etiqueta (sempre com texto: a cor, quando há, nunca é a única informação). */
export function Tag({ e }: { e: Etiqueta }) {
  return <span className={`tag tag-${e.tom}`}>{e.texto}</span>
}

/** Prioridade sugerida 0–100 num anel: o arco mostra o valor; as altas (70+) ficam na cor de destaque. */
export function Prioridade({ valor, motivo, grande = false }: { valor: number; motivo?: string; grande?: boolean }) {
  const nivel = valor >= 70 ? 'alta' : valor >= 45 ? 'media' : 'baixa'
  const tam = grande ? 64 : 42
  const r = tam / 2 - 4
  const volta = 2 * Math.PI * r
  return (
    <span className={`prioridade prioridade-${nivel}`} title={`Prioridade sugerida: ${valor}${motivo ? ` — ${motivo}` : ''}`}
      style={{ width: tam, height: tam }}>
      <svg width={tam} height={tam} aria-hidden="true">
        <circle cx={tam / 2} cy={tam / 2} r={r} className="prioridade-trilho" />
        <circle cx={tam / 2} cy={tam / 2} r={r} className="prioridade-arco"
          strokeDasharray={`${(valor / 100) * volta} ${volta}`} transform={`rotate(-90 ${tam / 2} ${tam / 2})`} />
      </svg>
      <b className="num">{valor}</b>
      <span className="sr">Prioridade {valor} de 100</span>
    </span>
  )
}

/** "há 3 meses", "nunca comprou" */
export function diasTexto(dias: number | null) {
  if (dias == null) return 'nunca comprou'
  if (dias === 0) return 'hoje'
  if (dias === 1) return 'ontem'
  if (dias < 60) return `há ${dias} dias`
  if (dias < 730) return `há ${Math.floor(dias / 30)} meses`
  return `há ${Math.floor(dias / 365)} anos`
}

/** Link do WhatsApp a partir do telefone do cadastro (só dígitos; DDI 55 se faltar). */
export function linkWhatsApp(tel: string | null) {
  const d = (tel || '').replace(/\D/g, '')
  if (d.length < 10) return null
  return `https://wa.me/${d.length <= 11 ? `55${d}` : d}`
}

export const semAcento = (t: string) => t.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
