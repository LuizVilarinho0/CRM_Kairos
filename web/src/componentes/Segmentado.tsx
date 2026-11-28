import { useLayoutEffect, useRef, useState } from 'react'

/** Abas em "pílula" com um indicador que desliza até a aba escolhida (ex.: Geral / Indústrias). */
export function Segmentado({ abas, ativo, rotulo, onEscolher }: {
  abas: { chave: string; nome: string; n?: number | string }[]
  ativo: string
  rotulo: string
  onEscolher: (chave: string) => void
}) {
  const caixa = useRef<HTMLDivElement>(null)
  const [pos, setPos] = useState<{ x: number; w: number } | null>(null)

  // mede a aba ativa (e de novo quando o número ou a largura da tela muda o tamanho dela)
  useLayoutEffect(() => {
    const medir = () => {
      const b = caixa.current?.querySelector<HTMLElement>('button[aria-selected="true"]')
      if (b) setPos({ x: b.offsetLeft, w: b.offsetWidth })
    }
    medir()
    const obs = new ResizeObserver(medir)
    caixa.current?.querySelectorAll('button').forEach((b) => obs.observe(b))
    return () => obs.disconnect()
  }, [ativo, abas.length])

  return (
    <div ref={caixa} className="segmentado segmentado-deslizante" role="tablist" aria-label={rotulo}>
      {pos && <span className="segmentado-indicador" aria-hidden="true" style={{ transform: `translateX(${pos.x}px)`, width: pos.w }} />}
      {abas.map((a) => (
        <button key={a.chave} type="button" role="tab" aria-selected={ativo === a.chave} className={ativo === a.chave ? 'ativo' : ''}
          onClick={() => onEscolher(a.chave)}>
          {a.nome}{a.n !== undefined && a.n !== '' && <span className="num">{a.n}</span>}
        </button>
      ))}
    </div>
  )
}
