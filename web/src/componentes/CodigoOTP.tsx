import { useRef, type ClipboardEvent, type KeyboardEvent } from 'react'

/** 6 caixinhas para o código do app autenticador. Aceita colar o código inteiro. */
export function CodigoOTP({ valor, onChange, onCompleto, desabilitado }: {
  valor: string
  onChange: (v: string) => void
  onCompleto?: (v: string) => void
  desabilitado?: boolean
}) {
  const refs = useRef<(HTMLInputElement | null)[]>([])
  const digitos = valor.padEnd(6, ' ').slice(0, 6).split('')

  const definir = (novo: string, foco: number) => {
    const limpo = novo.replace(/\D/g, '').slice(0, 6)
    onChange(limpo)
    refs.current[Math.min(foco, 5)]?.focus()
    if (limpo.length === 6) onCompleto?.(limpo)
  }

  const digitar = (i: number, v: string) => {
    const d = v.replace(/\D/g, '')
    if (!d) return
    if (d.length > 1) return definir(d, d.length)   // autocompletar do celular / colar
    const lista = valor.padEnd(6, ' ').split('')
    lista[i] = d
    definir(lista.join('').replace(/\s/g, ''), i + 1)
  }

  const tecla = (i: number, e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Backspace') {
      e.preventDefault()
      const lista = valor.split('')
      if (lista[i] !== undefined) lista.splice(i, 1)
      else if (i > 0) lista.splice(i - 1, 1)
      onChange(lista.join(''))
      refs.current[Math.max(lista[i] === undefined ? i - 1 : i, 0)]?.focus()
    } else if (e.key === 'ArrowLeft') refs.current[Math.max(i - 1, 0)]?.focus()
    else if (e.key === 'ArrowRight') refs.current[Math.min(i + 1, 5)]?.focus()
  }

  const colar = (e: ClipboardEvent) => {
    e.preventDefault()
    definir(e.clipboardData.getData('text'), 6)
  }

  return (
    <div className="otp" role="group" aria-label="Código de 6 dígitos">
      {digitos.map((d, i) => (
        <input
          key={i}
          ref={(el) => { refs.current[i] = el }}
          className="otp-caixa"
          inputMode="numeric"
          autoComplete={i === 0 ? 'one-time-code' : 'off'}
          aria-label={`Dígito ${i + 1}`}
          maxLength={i === 0 ? 6 : 1}
          value={d.trim()}
          disabled={desabilitado}
          autoFocus={i === 0}
          onChange={(e) => digitar(i, e.target.value)}
          onKeyDown={(e) => tecla(i, e)}
          onPaste={colar}
          onFocus={(e) => e.target.select()}
        />
      ))}
    </div>
  )
}
