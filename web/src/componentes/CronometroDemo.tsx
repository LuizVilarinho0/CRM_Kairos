import { Timer } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useSessao } from '../sessao'

/**
 * Cronômetro do visitante da demonstração (canto superior direito, meio transparente).
 * É só um aviso: quem encerra a visita é o banco (crm._fim_acesso). Mexer no relógio do computador ou apagar
 * este elemento não dá mais tempo; no fim, qualquer pedido volta para a tela de entrada.
 */
export function CronometroDemo() {
  const { fimSessao } = useSessao()
  const [agora, setAgora] = useState(Date.now())

  useEffect(() => {
    const t = window.setInterval(() => setAgora(Date.now()), 1000)
    return () => window.clearInterval(t)
  }, [])

  if (!fimSessao) return null
  const resta = Math.max(0, Math.ceil((fimSessao.em - agora) / 1000))
  const mm = String(Math.floor(resta / 60)).padStart(2, '0')
  const ss = String(resta % 60).padStart(2, '0')
  const fim = resta <= 60

  return (
    <div className={`cronometro-demo${fim ? ' cronometro-fim' : ''}`} role="timer" aria-live="off"
      aria-label={`Demonstração: restam ${mm} minutos e ${ss} segundos`}>
      <Timer size={15} aria-hidden="true" />
      <span className="cronometro-rotulo">Demonstração</span>
      <b className="num">{mm}:{ss}</b>
    </div>
  )
}
