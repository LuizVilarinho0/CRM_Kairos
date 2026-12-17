import { X } from 'lucide-react'
import { useCallback, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { useFecharComEsc } from '../ganchos'

/**
 * Folha: janela que sobe de baixo no celular e entra pela direita no computador (Filtros, "Mais").
 * Fecha no fundo, no X ou com Esc; ao fechar, sai deslizando antes de sumir. `rodape` fica preso embaixo.
 */
export function Folha({ titulo, onFechar, rodape, classe = '', children }: {
  titulo: string; onFechar: () => void; rodape?: (fechar: () => void) => ReactNode; classe?: string; children: ReactNode
}) {
  const painel = useRef<HTMLDivElement>(null)
  const [saindo, setSaindo] = useState(false)
  const fechar = useCallback(() => {
    if (saindo) return
    const reduzido = matchMedia('(prefers-reduced-motion: reduce)').matches || document.documentElement.dataset.movimento === 'reduzido'
    if (reduzido) { onFechar(); return }
    setSaindo(true)
    setTimeout(onFechar, 230)
  }, [onFechar, saindo])
  useFecharComEsc(fechar)
  useLayoutEffect(() => { painel.current?.focus() }, [])
  const id = `folha-${titulo.toLowerCase().replace(/\W+/g, '-')}`
  return createPortal(
    <div className={`mais-fundo ${saindo ? 'saindo' : ''}`} onClick={fechar}>
      <div ref={painel} className={`mais-painel ${classe}`} role="dialog" aria-modal="true" aria-labelledby={id} tabIndex={-1}
        onClick={(e) => e.stopPropagation()}>
        <div className="mais-cabeca">
          <span className="mais-pegador" aria-hidden="true" />
          <h2 id={id}>{titulo}</h2>
          <button type="button" className="botao botao-fantasma botao-icone botao-fechar" onClick={fechar} aria-label="Fechar"><X size={18} /></button>
        </div>
        <div className="folha-corpo">{children}</div>
        {rodape && <div className="folha-rodape">{rodape(fechar)}</div>}
      </div>
    </div>,
    document.body,
  )
}
