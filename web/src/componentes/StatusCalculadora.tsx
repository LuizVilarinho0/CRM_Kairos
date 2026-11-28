import { CircleCheck, CircleOff, Loader2 } from 'lucide-react'
import type { StatusCalc } from '../fiscal'

/** Selo no cabeçalho das telas fiscais: a calculadora oficial está no ar? (versão em detalhe só para o admin) */
export function StatusCalculadora({ s }: { s: StatusCalc | null }) {
  if (!s) return <span className="tag"><Loader2 size={12} className="girando" /> Calculadora…</span>
  if (s.online) {
    return (
      <span className="tag tag-verde" title={s.versao ? `Calculadora da Receita: ${s.versao}` : 'Calculadora da Receita no ar'}>
        <CircleCheck size={12} /> Calculadora no ar{s.versao_app ? ` · v${s.versao_app}` : ''}
      </span>
    )
  }
  return (
    <span className="tag tag-vermelho" title={s.erro ?? ''}>
      <CircleOff size={12} /> {s.configurada ? 'Calculadora fora do ar' : 'Calculadora não ligada'}
    </span>
  )
}
