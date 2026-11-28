import { AlertCircle, CalendarClock, Loader2, X } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { api, ErroApi } from '../api'
import { useFecharComEsc } from '../ganchos'
import { hojeIso } from '../formato'

/** Mesmos valores que a API aceita (clientes e leads). */
export const CANAIS = ['Telefone', 'WhatsApp', 'E-mail', 'Visita'] as const
export const RESULTADOS = ['Não atendeu', 'Contato errado', 'Sem interesse agora', 'Interessado', 'Pedido fechado'] as const

export interface ClienteContato { codigo: number; nome: string; telefone: string | null; email: string | null }

/** Janela "Registrar contato" (Ficha, Oportunidades, Contatos). marca: registrar vai marcar a oportunidade. */
export function RegistrarContato({ cliente: c, marca, campanhas, campanhaInicial, onFechar, onSalvo }: {
  cliente: ClienteContato
  marca: boolean
  campanhas: { id: number; nome: string }[]
  campanhaInicial?: number
  onFechar: () => void
  onSalvo: (msg: string) => void
}) {
  const minimo = hojeIso()
  const [canal, setCanal] = useState<(typeof CANAIS)[number] | ''>('')
  const [resultado, setResultado] = useState<(typeof RESULTADOS)[number] | ''>('')
  const [obs, setObs] = useState('')
  const [telefone, setTelefone] = useState(c.telefone || '')
  const [email, setEmail] = useState(c.email || '')
  const [proximo, setProximo] = useState('')
  const [campanha, setCampanha] = useState(campanhaInicial ? String(campanhaInicial) : '')
  const [erro, setErro] = useState('')
  const [ocupado, setOcupado] = useState(false)

  useFecharComEsc(onFechar, ocupado)

  const salvar = async (e: FormEvent) => {
    e.preventDefault()
    if (!canal || !resultado) { setErro('Escolha o canal e o resultado do contato.'); return }
    setErro('')
    setOcupado(true)
    try {
      const r = await api.post<{ marcou_oportunidade?: boolean }>(`/clientes/${c.codigo}/contato`, {
        canal, resultado, obs: obs.trim() || null,
        telefone: telefone.trim() === (c.telefone || '') ? null : telefone.trim(),
        email: email.trim().toLowerCase() === (c.email || '').toLowerCase() ? null : email.trim(),
        proximo: proximo || null, campanha_id: campanha ? Number(campanha) : null,
      })
      onSalvo(r?.marcou_oportunidade ? 'Contato registrado — o cliente está nos seus Contatos' : 'Contato registrado')
    } catch (err) {
      setErro(err instanceof ErroApi ? err.message : 'Não foi possível salvar.')
    } finally {
      setOcupado(false)
    }
  }

  return (
    <div className="modal-fundo" role="dialog" aria-modal="true" aria-labelledby="reg-titulo" onClick={() => !ocupado && onFechar()}>
      <form className="modal modal-largo vidro vidro-forte aparecer" onClick={(e) => e.stopPropagation()} onSubmit={salvar}>
        <div className="modal-cabecalho">
          <div>
            <h2 id="reg-titulo">Registrar contato</h2>
            <p className="sub">{c.nome}</p>
          </div>
          <button type="button" className="botao botao-texto botao-icone" onClick={onFechar} aria-label="Fechar"><X size={20} /></button>
        </div>
        {marca && (
          <div className="aviso-caixa"><AlertCircle size={18} />Ao salvar, a oportunidade fica marcada no seu nome e vai para Contatos.</div>
        )}
        <fieldset className="grupo-escolha">
          <legend>Canal</legend>
          <div className="pilulas">
            {CANAIS.map((x) => (
              <button type="button" key={x} className={`pilula ${canal === x ? 'ativa' : ''}`} aria-pressed={canal === x} onClick={() => setCanal(x)}>{x}</button>
            ))}
          </div>
        </fieldset>
        <fieldset className="grupo-escolha">
          <legend>Resultado</legend>
          <div className="pilulas">
            {RESULTADOS.map((x) => (
              <button type="button" key={x} className={`pilula ${resultado === x ? 'ativa' : ''}`} aria-pressed={resultado === x} onClick={() => setResultado(x)}>{x}</button>
            ))}
          </div>
        </fieldset>
        <div className="campo">
          <label htmlFor="obs">O que foi conversado (opcional)</label>
          <textarea id="obs" className="entrada area" rows={3} maxLength={4000} value={obs} onChange={(e) => setObs(e.target.value)} />
        </div>
        <div className="duas-colunas">
          <div className="campo">
            <label htmlFor="tel">Telefone</label>
            <input id="tel" className="entrada" value={telefone} maxLength={40} onChange={(e) => setTelefone(e.target.value)} inputMode="tel" />
          </div>
          <div className="campo">
            <label htmlFor="mail">E-mail</label>
            <input id="mail" className="entrada" type="email" value={email} maxLength={120} onChange={(e) => setEmail(e.target.value)} />
          </div>
          <div className="campo">
            <label htmlFor="prox"><CalendarClock size={14} /> Próximo contato (opcional)</label>
            <input id="prox" className="entrada" type="date" min={minimo} value={proximo} onChange={(e) => setProximo(e.target.value)} />
          </div>
          {campanhas.length > 0 && (
            <div className="campo">
              <label htmlFor="camp">Campanha (opcional)</label>
              <select id="camp" className="entrada" value={campanha} onChange={(e) => setCampanha(e.target.value)}>
                <option value="">Nenhuma</option>
                {campanhas.map((x) => <option key={x.id} value={x.id}>{x.nome}</option>)}
              </select>
            </div>
          )}
        </div>
        {erro && <div className="erro-caixa" role="alert"><AlertCircle size={18} />{erro}</div>}
        <div className="modal-botoes">
          <button type="button" className="botao botao-vidro" onClick={onFechar} disabled={ocupado}>Cancelar</button>
          <button className="botao botao-primario" disabled={ocupado}>
            {ocupado ? <Loader2 size={16} className="girando" /> : null} Salvar contato
          </button>
        </div>
      </form>
    </div>
  )
}
