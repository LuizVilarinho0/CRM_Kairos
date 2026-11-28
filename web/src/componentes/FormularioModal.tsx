import { AlertCircle, Loader2, X } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { ErroApi } from '../api'
import { useFecharComEsc } from '../ganchos'

export interface CampoForm {
  chave: string
  rotulo: string
  tipo?: 'texto' | 'data' | 'hora' | 'area' | 'selecao'
  opcoes?: (string | { valor: string; nome: string })[]
  obrigatorio?: boolean
  max?: number
  largo?: boolean          // ocupa a linha inteira
  vazio?: string           // texto da opção "nenhum" numa seleção
}

/** Janela de formulário simples (nota, tarefa...). */
export function FormularioModal({ titulo, sub, campos, inicial, rotuloSalvar = 'Salvar', onFechar, onSalvar, children }: {
  titulo: string
  sub?: string
  campos: CampoForm[]
  inicial?: Record<string, string>
  rotuloSalvar?: string
  onFechar: () => void
  onSalvar: (valores: Record<string, string>) => Promise<void>
  children?: ReactNode     // mais conteúdo depois dos campos (ex.: caixas de marcar)
}) {
  const [v, setV] = useState<Record<string, string>>(() => {
    const base: Record<string, string> = {}
    for (const c of campos) base[c.chave] = inicial?.[c.chave] ?? ''
    return base
  })
  const [erro, setErro] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const form = useRef<HTMLFormElement>(null)

  useFecharComEsc(onFechar, ocupado)
  useEffect(() => { form.current?.querySelector<HTMLElement>('input, select, textarea')?.focus() }, [])

  const salvar = async (e: FormEvent) => {
    e.preventDefault()
    const falta = campos.find((c) => c.obrigatorio && !v[c.chave]?.trim())
    if (falta) { setErro(`Preencha: ${falta.rotulo}.`); return }
    setErro('')
    setOcupado(true)
    try {
      await onSalvar(v)
    } catch (err) {
      setErro(err instanceof ErroApi ? err.message : 'Não foi possível salvar.')
      setOcupado(false)
    }
  }

  return (
    <div className="modal-fundo" role="dialog" aria-modal="true" aria-labelledby="form-titulo"
      onMouseDown={(e) => { if (e.target === e.currentTarget && !ocupado) onFechar() }}>
      <form ref={form} className="modal modal-largo vidro vidro-forte aparecer" onSubmit={salvar} noValidate>
        <div className="modal-cabecalho">
          <div>
            <h2 id="form-titulo">{titulo}</h2>
            {sub && <p className="sub">{sub}</p>}
          </div>
          <button type="button" className="botao botao-texto botao-icone" onClick={onFechar} aria-label="Fechar"><X size={18} /></button>
        </div>
        {campos.length > 0 && <div className="duas-colunas">
          {campos.map((c) => (
            <div key={c.chave} className={`campo ${c.largo || c.tipo === 'area' ? 'campo-largo' : ''}`}>
              <label htmlFor={`f-${c.chave}`}>{c.rotulo}{c.obrigatorio && <span className="obrigatorio" aria-hidden="true"> *</span>}</label>
              <Entrada campo={c} valor={v[c.chave] ?? ''} aoMudar={(x) => setV((a) => ({ ...a, [c.chave]: x }))} />
            </div>
          ))}
        </div>}
        {children}
        {erro && <div className="erro-caixa" role="alert"><AlertCircle size={18} />{erro}</div>}
        <div className="modal-botoes">
          <button type="button" className="botao botao-vidro" onClick={onFechar} disabled={ocupado}>Cancelar</button>
          <button className="botao botao-primario" disabled={ocupado}>
            {ocupado ? <Loader2 size={16} className="girando" /> : null} {rotuloSalvar}
          </button>
        </div>
      </form>
    </div>
  )
}

function Entrada({ campo: c, valor, aoMudar }: { campo: CampoForm; valor: string; aoMudar: (v: string) => void }) {
  const id = `f-${c.chave}`
  if (c.tipo === 'selecao') {
    return (
      <select id={id} className="entrada" value={valor} onChange={(e) => aoMudar(e.target.value)}>
        {!c.obrigatorio || !valor ? <option value="">{c.vazio ?? 'Escolha…'}</option> : null}
        {(c.opcoes ?? []).map((o) => {
          const op = typeof o === 'string' ? { valor: o, nome: o } : o
          return <option key={op.valor} value={op.valor}>{op.nome}</option>
        })}
      </select>
    )
  }
  if (c.tipo === 'area') {
    return <textarea id={id} className="entrada area" rows={4} maxLength={c.max ?? 8000} value={valor}
      onChange={(e) => aoMudar(e.target.value)} />
  }
  return <input id={id} className="entrada" value={valor} maxLength={c.max ?? 200}
    type={c.tipo === 'data' ? 'date' : c.tipo === 'hora' ? 'time' : 'text'} onChange={(e) => aoMudar(e.target.value)} />
}

/** Janela de confirmação simples (excluir, etc.). */
export function Confirmar({ titulo, texto, rotulo, onFechar, onConfirmar }: {
  titulo: string; texto: ReactNode; rotulo: string; onFechar: () => void; onConfirmar: () => Promise<void>
}) {
  const [ocupado, setOcupado] = useState(false)
  const [erro, setErro] = useState('')
  const confirmar = async () => {
    setOcupado(true)
    try {
      await onConfirmar()
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : 'Não foi possível concluir.')
      setOcupado(false)
    }
  }
  return (
    <div className="modal-fundo" role="dialog" aria-modal="true" aria-labelledby="conf-titulo"
      onMouseDown={(e) => { if (e.target === e.currentTarget && !ocupado) onFechar() }}>
      <div className="modal vidro vidro-forte aparecer">
        <h2 id="conf-titulo">{titulo}</h2>
        <p className="sub">{texto}</p>
        {erro && <div className="erro-caixa" role="alert"><AlertCircle size={18} />{erro}</div>}
        <div className="modal-botoes">
          <button className="botao botao-vidro" onClick={onFechar} disabled={ocupado} autoFocus>Cancelar</button>
          <button className="botao botao-primario perigo-cheio" onClick={confirmar} disabled={ocupado}>
            {ocupado ? <Loader2 size={16} className="girando" /> : null} {rotulo}
          </button>
        </div>
      </div>
    </div>
  )
}
