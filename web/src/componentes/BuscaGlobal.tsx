import { Building2, CornerDownLeft, Loader2, Search, Target, X } from 'lucide-react'
import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import { useFecharComEsc } from '../ganchos'
import { useSessao } from '../sessao'
import { telasDo } from '../telas'

interface ClienteAchado {
  codigo: number; nome: string; documento: string | null; tipo_doc: string; cidade_uf: string | null
  status: string | null; telefone: string | null; vendedor: string | null
}
interface LeadAchado { id: number; nome: string; cnpj: string | null; cidade: string | null; uf: string | null; status: string | null; origem: string | null }
interface Resposta { clientes: ClienteAchado[]; leads: LeadAchado[]; aviso?: string }
interface Item { chave: string; grupo: string; icone: ReactNode; titulo: string; sub: string; rota: string }

const simples = (t: string) => t.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
const cnpj = (c: string) => (c.length === 14 ? `${c.slice(0, 2)}.${c.slice(2, 5)}.${c.slice(5, 8)}/${c.slice(8, 12)}-${c.slice(12)}` : c)

/** Menu lateral: parece um campo de busca (só a lupa com o menu recolhido). Barra do celular: só a lupa. */
export function BotaoBusca({ aoAbrir, compacto = false, estreito = false }: { aoAbrir: () => void; compacto?: boolean; estreito?: boolean }) {
  const mac = typeof navigator !== 'undefined' && /mac/i.test(navigator.platform)
  if (compacto) {
    return <button type="button" className="botao botao-texto botao-icone" onClick={aoAbrir} aria-label="Buscar"><Search size={19} /></button>
  }
  return (
    <button type="button" className="busca-global-botao" onClick={aoAbrir} aria-label="Buscar cliente, lead ou tela"
      title={estreito ? `Buscar (${mac ? '⌘' : 'Ctrl'}+K)` : undefined}>
      <Search size={15} aria-hidden="true" />
      <span className="menu-texto">Buscar…</span>
      <kbd className="menu-texto so-desktop">{mac ? '⌘' : 'Ctrl'} K</kbd>
    </button>
  )
}

/** Busca global: telas, clientes e leads. Quem vê o quê é decidido no servidor (as mesmas regras das fichas). */
export function BuscaGlobal({ onFechar }: { onFechar: () => void }) {
  const { usuario } = useSessao()
  const navegar = useNavigate()
  const [texto, setTexto] = useState('')
  const [resp, setResp] = useState<Resposta | null>(null)
  const [buscando, setBuscando] = useState(false)
  const [ativo, setAtivo] = useState(0)
  const lista = useRef<HTMLUListElement>(null)
  useFecharComEsc(onFechar)

  const termo = texto.trim()
  useEffect(() => {
    if (termo.length < 2) return
    let vivo = true
    const t = setTimeout(() => {
      setBuscando(true)
      api.get<Resposta>(`/busca?q=${encodeURIComponent(termo)}`)
        .then((r) => { if (vivo) { setResp(r); setAtivo(0) } })
        .catch(() => { if (vivo) setResp({ clientes: [], leads: [], aviso: 'Não foi possível buscar agora.' }) })
        .finally(() => { if (vivo) setBuscando(false) })
    }, 220)
    return () => { vivo = false; clearTimeout(t) }
  }, [termo])

  const itens = useMemo<Item[]>(() => {
    const out: Item[] = []
    const q = simples(termo)
    if (q) {
      for (const t of telasDo(usuario?.telas ?? []).filter((x) => simples(x.nome).includes(q)).slice(0, 4)) {
        out.push({ chave: `t-${t.chave}`, grupo: 'Telas', icone: <t.icone size={16} />, titulo: t.nome, sub: 'Abrir a tela', rota: t.rota })
      }
    }
    if (termo.length >= 2 && resp) {
      for (const c of resp.clientes) {
        out.push({
          chave: `c-${c.codigo}`, grupo: 'Clientes', icone: <Building2 size={16} />, titulo: c.nome, rota: `/clientes/${c.codigo}`,
          sub: [`Cód. ${c.codigo}`, c.documento, c.cidade_uf, c.vendedor ? `Carteira: ${c.vendedor}` : 'Sem vendedor'].filter(Boolean).join(' · '),
        })
      }
      for (const l of resp.leads) {
        out.push({
          chave: `l-${l.id}`, grupo: 'Leads', icone: <Target size={16} />, titulo: l.nome, rota: `/leads/${l.id}`,
          sub: [l.origem, l.cnpj ? cnpj(l.cnpj) : null, l.cidade ? `${l.cidade}${l.uf ? `/${l.uf}` : ''}` : null, l.status].filter(Boolean).join(' · '),
        })
      }
    }
    return out
  }, [termo, resp, usuario?.telas])

  const ir = (i: Item | undefined) => { if (i) { onFechar(); navegar(i.rota) } }
  const teclas = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setAtivo((a) => Math.min(a + 1, itens.length - 1)) }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setAtivo((a) => Math.max(a - 1, 0)) }
    else if (e.key === 'Enter') { e.preventDefault(); ir(itens[ativo]) }
  }
  useEffect(() => {
    lista.current?.querySelector<HTMLElement>(`[data-indice="${ativo}"]`)?.scrollIntoView({ block: 'nearest' })
  }, [ativo])

  let grupoAnterior = ''
  const curto = termo.length < 2
  return (
    <div className="modal-fundo busca-global-fundo" role="dialog" aria-modal="true" aria-label="Busca" onClick={onFechar}>
      <div className="busca-global vidro vidro-forte aparecer" onClick={(e) => e.stopPropagation()}>
        <div className="busca-global-campo">
          {buscando ? <Loader2 size={18} className="girando" aria-hidden="true" /> : <Search size={18} aria-hidden="true" />}
          <input autoFocus value={texto} onChange={(e) => setTexto(e.target.value)} onKeyDown={teclas} maxLength={100}
            placeholder="Cliente, lead, código, CNPJ/CPF, telefone, e-mail, cidade ou tela" aria-label="Buscar"
            role="combobox" aria-expanded={itens.length > 0} aria-controls="busca-global-lista"
            aria-activedescendant={itens[ativo] ? `bg-${itens[ativo].chave}` : undefined} />
          <button type="button" className="botao botao-texto botao-icone" onClick={onFechar} aria-label="Fechar"><X size={18} /></button>
        </div>
        <ul className="busca-global-lista" id="busca-global-lista" role="listbox" ref={lista}>
          {itens.map((i, n) => {
            const titulo = i.grupo !== grupoAnterior ? i.grupo : null
            grupoAnterior = i.grupo
            return (
              <li key={i.chave} role="presentation">
                {titulo && <span className="busca-global-grupo">{titulo}</span>}
                <button type="button" id={`bg-${i.chave}`} role="option" aria-selected={n === ativo} data-indice={n}
                  className={`busca-global-item ${n === ativo ? 'ativo' : ''}`} onMouseMove={() => setAtivo(n)} onClick={() => ir(i)}>
                  <span className="busca-global-icone" aria-hidden="true">{i.icone}</span>
                  <span className="busca-global-texto"><b>{i.titulo}</b><span className="mini">{i.sub}</span></span>
                  {n === ativo && <CornerDownLeft size={14} className="busca-global-enter" aria-hidden="true" />}
                </button>
              </li>
            )
          })}
        </ul>
        {curto && <p className="busca-global-dica mini">Digite pelo menos 2 letras ou números. Use ↑ ↓ e Enter para abrir.</p>}
        {!curto && !buscando && resp && itens.length === 0 && <p className="busca-global-dica sub">Nada encontrado para “{termo}”.</p>}
        {!curto && resp?.aviso && <p className="busca-global-dica mini">{resp.aviso}</p>}
      </div>
    </div>
  )
}
