import { Check, Clock3 } from 'lucide-react'
import type { ReactNode } from 'react'

/**
 * Presença (como no Teams): bolinha no canto da foto.
 * online (verde, com ✓) · ausente (laranja, com relógio: 5 minutos sem mexer) · offline (cinza, só o contorno).
 * O estado vem do servidor junto com as novidades do chat (conversas.tsx, migração 043). Visual em estilos/casca.css.
 */
export type EstadoPresenca = 'online' | 'ausente' | 'offline'

const NOMES: Record<EstadoPresenca, string> = { online: 'Online', ausente: 'Ausente', offline: 'Offline' }

export function PontoPresenca({ estado, tamanho = 12 }: { estado: EstadoPresenca; tamanho?: number }) {
  const icone = Math.round(tamanho * 0.62)
  return (
    <span className={`presenca-ponto ${estado}`} style={{ width: tamanho, height: tamanho }} role="img" aria-label={NOMES[estado]} title={NOMES[estado]}>
      {estado === 'online' && <Check size={icone} strokeWidth={4} aria-hidden="true" />}
      {estado === 'ausente' && <Clock3 size={icone} strokeWidth={3} aria-hidden="true" />}
    </span>
  )
}

/** A foto com a bolinha no canto de baixo (sem estado conhecido, só a foto). */
export function FotoPresenca({ estado, tamanho = 12, children }: { estado?: EstadoPresenca | null; tamanho?: number; children: ReactNode }) {
  return (
    <span className="presenca-foto">
      {children}
      {estado && <PontoPresenca estado={estado} tamanho={tamanho} />}
    </span>
  )
}

/** "Online", "Ausente" ou "Offline · visto por último hoje às 14:02". */
export function textoPresenca(estado: EstadoPresenca, visto?: string | null) {
  if (estado !== 'offline' || !visto) return NOMES[estado]
  const d = new Date(visto)
  const hoje = new Date()
  const dias = Math.round((new Date(hoje.getFullYear(), hoje.getMonth(), hoje.getDate()).getTime()
    - new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()) / 86_400_000)
  const hora = d.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })
  const quando = dias <= 0 ? `hoje às ${hora}` : dias === 1 ? `ontem às ${hora}`
    : `em ${d.toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit' })}`
  return `Offline · visto por último ${quando}`
}
