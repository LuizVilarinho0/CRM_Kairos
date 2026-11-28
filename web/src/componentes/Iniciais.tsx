import { iniciais } from '../formato'

/** Iniciais num círculo cinza (o nome inteiro aparece ao lado ou ao passar o mouse). */
export function Iniciais({ nome, tamanho = 22 }: { nome: string | null | undefined; tamanho?: number }) {
  const n = nome || '?'
  return (
    <span className="iniciais" title={n} aria-hidden="true" style={{ width: tamanho, height: tamanho, fontSize: tamanho * 0.42 }}>
      {iniciais(n)}
    </span>
  )
}
