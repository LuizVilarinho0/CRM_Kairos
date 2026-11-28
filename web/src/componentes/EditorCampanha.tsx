import { AlertCircle, Loader2, Plus, Search, X } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { api, ErroApi } from '../api'
import { useFecharComEsc } from '../ganchos'
import { hojeIso } from '../formato'

/** Criar ou editar campanha (só o gestor). */
export interface DadosCampanha {
  nome: string; descricao: string | null; inicio: string; fim: string; meta_valor: number | null
  produtos: string[]; grupos: string[]; categorias: string[]; sem_compra_dias: number | null; incluir_oportunidades: boolean
}
interface Produto { codigo: string; descricao: string; grupo: string | null }

const CATEGORIAS = [
  { chave: 'geral', nome: 'Geral' }, { chave: 'plastico', nome: 'Indústria plástica' },
  { chave: 'borracha', nome: 'Indústria da borracha' }, { chave: 'alimenticio', nome: 'Indústria alimentícia' },
]

export function EditorCampanha({ id, inicial, nomesProdutos, onFechar, onSalva }: {
  id?: number
  inicial?: DadosCampanha
  nomesProdutos?: { codigo: string; descricao: string }[]
  onFechar: () => void
  onSalva: (id: number) => void
}) {
  const [d, setD] = useState<DadosCampanha>(inicial ?? {
    nome: '', descricao: '', inicio: hojeIso(), fim: '', meta_valor: null, produtos: [], grupos: [], categorias: [],
    sem_compra_dias: null, incluir_oportunidades: false,
  })
  const [nomes, setNomes] = useState<Record<string, string>>(
    Object.fromEntries((nomesProdutos ?? []).map((p) => [p.codigo, p.descricao])))
  const [grupos, setGrupos] = useState<string[]>([])
  const [busca, setBusca] = useState('')
  const [achados, setAchados] = useState<Produto[]>([])
  const [erro, setErro] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const espera = useRef<number>(undefined)

  useEffect(() => { api.get<string[]>('/produtos/grupos').then(setGrupos).catch(() => setGrupos([])) }, [])
  useEffect(() => {
    window.clearTimeout(espera.current)
    if (busca.trim().length < 2) { setAchados([]); return }
    espera.current = window.setTimeout(() => {
      api.get<Produto[]>(`/produtos?busca=${encodeURIComponent(busca.trim())}`).then(setAchados).catch(() => setAchados([]))
    }, 300)
  }, [busca])
  useFecharComEsc(onFechar, ocupado)

  const muda = <K extends keyof DadosCampanha>(k: K, v: DadosCampanha[K]) => setD((x) => ({ ...x, [k]: v }))
  const alterna = (k: 'grupos' | 'categorias', v: string) =>
    muda(k, d[k].includes(v) ? d[k].filter((x) => x !== v) : [...d[k], v])

  const salvar = async (e: FormEvent) => {
    e.preventDefault()
    if (d.nome.trim().length < 3) return setErro('Dê um nome à campanha.')
    if (!d.inicio || !d.fim || d.fim < d.inicio) return setErro('Escolha o período: o fim deve ser depois do início.')
    if (!d.produtos.length && !d.grupos.length) return setErro('Escolha pelo menos um produto ou linha de produto.')
    setErro('')
    setOcupado(true)
    try {
      const r = await api.post<{ id: number }>(id ? `/campanhas/${id}` : '/campanhas', {
        ...d, nome: d.nome.trim(), descricao: d.descricao?.trim() || null,
      })
      onSalva(r.id)
    } catch (err) {
      setErro(err instanceof ErroApi ? err.message : 'Não foi possível salvar.')
    } finally {
      setOcupado(false)
    }
  }

  return (
    <div className="modal-fundo" role="dialog" aria-modal="true" aria-labelledby="camp-titulo" onClick={() => !ocupado && onFechar()}>
      <form className="modal modal-largo vidro vidro-forte aparecer" onClick={(e) => e.stopPropagation()} onSubmit={salvar}>
        <div className="modal-cabecalho">
          <h2 id="camp-titulo">{id ? 'Editar campanha' : 'Nova campanha'}</h2>
          <button type="button" className="botao botao-texto botao-icone" onClick={onFechar} aria-label="Fechar"><X size={20} /></button>
        </div>
        <div className="campo">
          <label htmlFor="c-nome">Nome</label>
          <input id="c-nome" className="entrada" maxLength={120} value={d.nome} onChange={(e) => muda('nome', e.target.value)} autoFocus />
        </div>
        <div className="campo">
          <label htmlFor="c-desc">Descrição (opcional)</label>
          <textarea id="c-desc" className="entrada area" rows={2} maxLength={1000} value={d.descricao ?? ''}
            onChange={(e) => muda('descricao', e.target.value)} />
        </div>
        <div className="duas-colunas">
          <div className="campo"><label htmlFor="c-ini">Início</label>
            <input id="c-ini" type="date" className="entrada" value={d.inicio} onChange={(e) => muda('inicio', e.target.value)} /></div>
          <div className="campo"><label htmlFor="c-fim">Fim</label>
            <input id="c-fim" type="date" className="entrada" value={d.fim} min={d.inicio} onChange={(e) => muda('fim', e.target.value)} /></div>
          <div className="campo"><label htmlFor="c-meta">Meta em R$ (opcional)</label>
            <input id="c-meta" className="entrada" inputMode="decimal" value={d.meta_valor ?? ''} placeholder="ex.: 120000"
              onChange={(e) => { const v = e.target.value.replace(/\./g, '').replace(',', '.'); muda('meta_valor', v === '' || isNaN(Number(v)) ? null : Number(v)) }} /></div>
        </div>

        <fieldset className="grupo-escolha">
          <legend>Linhas de produto</legend>
          <div className="pilulas">
            {grupos.map((g) => (
              <button type="button" key={g} className={`pilula ${d.grupos.includes(g) ? 'ativa' : ''}`} aria-pressed={d.grupos.includes(g)}
                onClick={() => alterna('grupos', g)}>{g}</button>
            ))}
            {!grupos.length && <span className="mini">Nenhuma linha cadastrada.</span>}
          </div>
        </fieldset>
        <fieldset className="grupo-escolha">
          <legend>Produtos avulsos</legend>
          {d.produtos.length > 0 && (
            <div className="pilulas">
              {d.produtos.map((p) => (
                <span key={p} className="pilula ativa">{nomes[p] ?? p}
                  <button type="button" className="tirar" aria-label={`Tirar ${p}`} onClick={() => muda('produtos', d.produtos.filter((x) => x !== p))}><X size={14} /></button>
                </span>
              ))}
            </div>
          )}
          <label className="busca vidro">
            <Search size={16} />
            <input type="search" placeholder="Buscar produto por código ou descrição…" value={busca} maxLength={80}
              onChange={(e) => setBusca(e.target.value)} aria-label="Buscar produto" />
          </label>
          {achados.length > 0 && (
            <ul className="achados">
              {achados.filter((p) => !d.produtos.includes(p.codigo)).slice(0, 8).map((p) => (
                <li key={p.codigo}>
                  <button type="button" onClick={() => { muda('produtos', [...d.produtos, p.codigo]); setNomes((n) => ({ ...n, [p.codigo]: p.descricao })); setBusca('') }}>
                    <Plus size={15} /> <b>{p.descricao}</b> <span className="mini">· {p.codigo}{p.grupo ? ` · ${p.grupo}` : ''}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </fieldset>
        <fieldset className="grupo-escolha">
          <legend>Público (vazio = todos os ramos)</legend>
          <div className="pilulas">
            {CATEGORIAS.map((c) => (
              <button type="button" key={c.chave} className={`pilula ${d.categorias.includes(c.chave) ? 'ativa' : ''}`}
                aria-pressed={d.categorias.includes(c.chave)} onClick={() => alterna('categorias', c.chave)}>{c.nome}</button>
            ))}
          </div>
        </fieldset>
        <div className="duas-colunas">
          <div className="campo"><label htmlFor="c-dias">Só quem não comprou nos últimos N dias (opcional)</label>
            <input id="c-dias" className="entrada" inputMode="numeric" value={d.sem_compra_dias ?? ''} placeholder="ex.: 90"
              onChange={(e) => { const v = e.target.value.replace(/\D/g, ''); muda('sem_compra_dias', v ? Math.min(Number(v), 3650) : null) }} /></div>
          <label className="marcar caixa-marcar">
            <input type="checkbox" checked={d.incluir_oportunidades} onChange={(e) => muda('incluir_oportunidades', e.target.checked)} />
            Incluir clientes de Oportunidades (sem vendedor)
          </label>
        </div>
        {erro && <div className="erro-caixa" role="alert"><AlertCircle size={18} />{erro}</div>}
        <div className="modal-botoes">
          <button type="button" className="botao botao-vidro" onClick={onFechar} disabled={ocupado}>Cancelar</button>
          <button className="botao botao-primario" disabled={ocupado}>{ocupado ? <Loader2 size={16} className="girando" /> : null}
            {id ? 'Salvar' : 'Criar campanha'}</button>
        </div>
      </form>
    </div>
  )
}
