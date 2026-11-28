import { useEffect, useRef, useState } from 'react'

const semMovimento = () => {
  try {
    return document.documentElement.dataset.movimento === 'reduzido' || window.matchMedia('(prefers-reduced-motion: reduce)').matches
  } catch {
    return false
  }
}

/** Número que "conta" do valor anterior até o novo (quem pede menos movimento no sistema vê o valor direto). */
export function NumeroAnimado({ valor, formatar, duracao = 900 }: {
  valor: number; formatar: (v: number) => string; duracao?: number
}) {
  const [mostrado, setMostrado] = useState(() => (semMovimento() ? valor : 0))
  const atual = useRef(mostrado)
  useEffect(() => {
    if (semMovimento()) { atual.current = valor; setMostrado(valor); return }
    const de = atual.current
    const inicio = performance.now()
    let quadro = 0
    const passo = (agora: number) => {
      const t = Math.min((agora - inicio) / duracao, 1)
      const suave = 1 - Math.pow(1 - t, 3)   // desacelera no fim
      const v = de + (valor - de) * suave
      atual.current = v
      setMostrado(v)
      if (t < 1) quadro = requestAnimationFrame(passo)
    }
    quadro = requestAnimationFrame(passo)
    return () => cancelAnimationFrame(quadro)
  }, [valor, duracao])
  return <span className="num" aria-label={formatar(valor)}><span aria-hidden="true">{formatar(mostrado)}</span></span>
}
