import { CheckCircle2, AlertCircle } from 'lucide-react'
import { useEffect, useState } from 'react'

/** Avisos rápidos no rodapé ("Contato registrado"). Qualquer tela chama avisar('texto'). */
const canal = new EventTarget()

export function avisar(texto: string, erro = false) {
  canal.dispatchEvent(new CustomEvent('aviso', { detail: { texto, erro } }))
}

export function Avisos() {
  const [itens, setItens] = useState<{ id: number; texto: string; erro: boolean }[]>([])
  useEffect(() => {
    let seq = 0
    const novo = (e: Event) => {
      const { texto, erro } = (e as CustomEvent<{ texto: string; erro: boolean }>).detail
      const id = ++seq
      setItens((l) => [...l.slice(-2), { id, texto, erro }])
      window.setTimeout(() => setItens((l) => l.filter((x) => x.id !== id)), erro ? 6000 : 3500)
    }
    canal.addEventListener('aviso', novo)
    return () => canal.removeEventListener('aviso', novo)
  }, [])
  return (
    <div className="avisos" role="status" aria-live="polite">
      {itens.map((a) => (
        <div key={a.id} className={`aviso vidro vidro-forte aparecer ${a.erro ? 'erro' : ''}`}>
          {a.erro ? <AlertCircle size={18} /> : <CheckCircle2 size={18} />}
          {a.texto}
        </div>
      ))}
    </div>
  )
}
