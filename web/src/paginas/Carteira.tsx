import { AlertCircle, ArrowRightLeft, CalendarClock, ChevronRight, Loader2, PackageX, RefreshCw, Search, TriangleAlert, Users } from 'lucide-react'
import { avisar } from '../componentes/Aviso'
import { Confirmar } from '../componentes/FormularioModal'
import { PainelGestor } from '../componentes/PainelGestor'
import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, ErroApi, type Cliente } from '../api'
import { diasTexto, Prioridade, semAcento, Tag } from '../componentes/Pecas'
import { dataCurta, moeda } from '../formato'
import { useSessao } from '../sessao'
import { NumeroAnimado } from '../componentes/NumeroAnimado'

const FILTROS = [
  { chave: 'todos', nome: 'Todos' },
  { chave: 'novo', nome: 'Novos' },
  { chave: 'retorno', nome: 'Retorno hoje' },
  { chave: 'parado90', nome: 'Sem comprar 90+ dias' },
  { chave: 'revisar', nome: 'Contato a revisar' },
  { chave: 'receita', nome: 'Contato na Receita' },
] as const
type Filtro = (typeof FILTROS)[number]['chave']
const POR_PAGINA = 60

function casa(c: Cliente, termo: string) {
  if (!termo) return true
  const alvo = semAcento([c.nome, c.codigo, c.documento, c.responsavel, c.telefone, c.email, c.cidade_uf].join(' '))
  const dig = termo.replace(/\D/g, '')
  return alvo.includes(semAcento(termo)) || (dig.length >= 3 && alvo.replace(/\D/g, '').includes(dig))
}

export function Carteira() {
  const { usuario } = useSessao()
  const gestor = usuario?.perfil === 'gestor'
  const [params, setParams] = useSearchParams()
  const filtro = (params.get('filtro') as Filtro) || 'todos'
  const busca = params.get('busca') || ''
  const vendedor = params.get('vendedor') || ''
  const [clientes, setClientes] = useState<Cliente[] | null>(null)
  const [vendedores, setVendedores] = useState<{ id: number; nome: string; ativo: boolean }[]>([])
  const [erro, setErro] = useState('')
  const [limite, setLimite] = useState(POR_PAGINA)
  const [passar, setPassar] = useState<{ c: Cliente; v: { id: number; nome: string } } | null>(null)

  const mudar = (k: string, v: string) => {
    const p = new URLSearchParams(params)
    if (v) p.set(k, v); else p.delete(k)
    setParams(p, { replace: true })
    setLimite(POR_PAGINA)
  }

  const carregar = () => {
    setErro('')
    setClientes(null)
    api.get<Cliente[]>(`/carteira${vendedor ? `?vendedor_id=${vendedor}` : ''}`)
      .then(setClientes)
      .catch((e) => setErro(e instanceof ErroApi ? e.message : 'Não foi possível carregar.'))
  }
  useEffect(carregar, [vendedor])  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (gestor) api.get<typeof vendedores>('/vendedores').then(setVendedores).catch(() => setVendedores([]))
  }, [gestor])

  const contagem = useMemo(() => {
    const c: Record<Filtro, number> = { todos: 0, novo: 0, retorno: 0, parado90: 0, revisar: 0, receita: 0 }
    for (const x of clientes ?? []) {
      c.todos += 1
      for (const k of Object.keys(x.marcas) as (keyof Cliente['marcas'])[]) if (x.marcas[k]) c[k] += 1
    }
    return c
  }, [clientes])

  const lista = useMemo(() => (clientes ?? [])
    .filter((c) => filtro === 'todos' || c.marcas[filtro as keyof Cliente['marcas']])
    .filter((c) => casa(c, busca.trim())), [clientes, filtro, busca])

  const titulo = gestor ? 'Carteiras' : 'Minha carteira'
  return (
    <div className="aparecer">
      <div className="pagina-cabecalho">
        <div className="pagina-titulo">
          <h1>{titulo}</h1>
        </div>
        {gestor && (
          <select className="entrada vidro seletor-vendedor" value={vendedor} onChange={(e) => mudar('vendedor', e.target.value)}
            aria-label="Vendedor">
            <option value="">Todos os clientes</option>
            {vendedores.filter((v) => v.ativo).map((v) => <option key={v.id} value={v.id}>{v.nome}</option>)}
          </select>
        )}
      </div>

      {gestor && <PainelGestor vendedor={vendedor} aoEscolher={(id) => mudar('vendedor', id)} />}

      {erro && (
        <div className="cartao vidro estado-erro">
          <AlertCircle size={22} />
          <div><b>Não foi possível carregar a carteira</b><p className="sub">{erro}</p></div>
          <button className="botao botao-vidro" onClick={carregar}><RefreshCw size={16} /> Tentar de novo</button>
        </div>
      )}

      <div className="resumo-carteira">
        {([
          ['todos', 'Clientes', Users],
          ['retorno', 'Retorno hoje', CalendarClock],
          ['parado90', 'Sem comprar 90+ dias', PackageX],
          ['revisar', 'Contato a revisar', TriangleAlert],
        ] as const).map(([k, nome, Icone]) => (
          <button key={k} className={`resumo-item vidro ${filtro === k ? 'ativo' : ''}`} onClick={() => mudar('filtro', k === 'todos' ? '' : k)}
            aria-pressed={filtro === k}>
            <span className={`resumo-icone resumo-${k}`}><Icone size={18} /></span>
            <span className="resumo-texto"><b className="num">{clientes ? <NumeroAnimado valor={contagem[k]} formatar={(v) => Math.round(v).toLocaleString('pt-BR')} /> : '–'}</b><span className="mini">{nome}</span></span>
          </button>
        ))}
      </div>

      <div className="barra-filtros">
        <div className="pilulas" role="tablist" aria-label="Filtros">
          {FILTROS.map((f) => (
            <button key={f.chave} role="tab" aria-selected={filtro === f.chave} className={`pilula ${filtro === f.chave ? 'ativa' : ''}`}
              onClick={() => mudar('filtro', f.chave === 'todos' ? '' : f.chave)}>
              {f.nome} <span className="num">{clientes ? contagem[f.chave] : ''}</span>
            </button>
          ))}
        </div>
        <label className="busca vidro">
          <Search size={17} />
          <input type="search" placeholder="Nome, código, CNPJ/CPF, cidade…" value={busca} maxLength={80}
            onChange={(e) => mudar('busca', e.target.value)} aria-label="Buscar cliente" />
        </label>
      </div>

      {!clientes && !erro && <div className="vazio"><Loader2 className="girando" /></div>}
      {clientes && lista.length === 0 && (
        <div className="cartao vidro vazio"><Search size={26} /><b>Nenhum cliente encontrado</b>
          <span className="sub">Tente outro filtro ou outra busca.</span></div>
      )}
      <ul className="lista-clientes">
        {lista.slice(0, limite).map((c) => (
          <LinhaCliente key={c.codigo} c={c} vendedores={gestor ? vendedores.filter((v) => v.ativo) : undefined}
            aoPassar={(v) => setPassar({ c, v })} />
        ))}
      </ul>
      {lista.length > limite && (
        <div className="centro">
          <button className="botao botao-vidro" onClick={() => setLimite(limite + POR_PAGINA)}>
            Mostrar mais ({lista.length - limite} restantes)
          </button>
        </div>
      )}
      {passar && (
        <Confirmar titulo="Passar o cliente?" rotulo="Passar"
          texto={`${passar.c.nome} vai para a carteira de ${passar.v.nome}${passar.c.vendedor ? ` (hoje é de ${passar.c.vendedor})` : ''}. Fica registrado no histórico de carteiras.`}
          onFechar={() => setPassar(null)}
          onConfirmar={async () => {
            await api.post(`/clientes/${passar.c.codigo}/passar`, { vendedor_id: passar.v.id })
            avisar(`${passar.c.nome} passou para a carteira de ${passar.v.nome}`)
            setPassar(null)
            carregar()
          }} />
      )}
    </div>
  )
}

function LinhaCliente({ c, vendedores, aoPassar }: {
  c: Cliente; vendedores?: { id: number; nome: string }[]; aoPassar: (v: { id: number; nome: string }) => void
}) {
  const compra = c.dias_sem_comprar == null ? 'Nunca comprou nos últimos 2 anos'
    : `Última compra ${diasTexto(c.dias_sem_comprar)}${c.ultima_compra ? ` (${dataCurta(c.ultima_compra)})` : ''}`
  return (
    <li>
      <Link to={`/clientes/${c.codigo}`} className="linha-cliente vidro">
        <Prioridade valor={c.prioridade} motivo={c.motivo_prioridade} />
        <div className="linha-cliente-info">
          <b className="linha-cliente-nome">{c.nome}</b>
          <span className="mini">
            Cód. {c.codigo}{c.documento ? ` · ${c.documento}` : ''}{c.cidade_uf ? ` · ${c.cidade_uf}` : ''}
            {` · ${c.telefone || 'sem telefone'}`}
          </span>
          <span className="mini">
            {compra}{c.valor_12m > 0 ? ` · ${moeda(c.valor_12m)} em 12 meses` : ''}
            {c.proximo_contato ? ` · retorno ${dataCurta(c.proximo_contato)}` : ''}
          </span>
        </div>
        <div className="linha-cliente-tags">
          {c.retorno_vencido && <span className="tag tag-laranja">Retorno hoje</span>}
          {c.etiquetas.map((e) => <Tag key={e.texto} e={e} />)}
        </div>
        {vendedores ? (
          <label className="passar vidro" onClick={(e) => e.preventDefault()}>
            <ArrowRightLeft size={15} />
            <select value="" aria-label={`Passar ${c.nome} para outro vendedor`}
              onClick={(e) => e.stopPropagation()}
              onChange={(e) => { const v = vendedores.find((x) => x.id === Number(e.target.value)); if (v) aoPassar(v) }}>
              <option value="">Passar para…</option>
              {vendedores.filter((v) => v.nome !== c.vendedor).map((v) => <option key={v.id} value={v.id}>{v.nome}</option>)}
            </select>
          </label>
        ) : <ChevronRight size={18} className="seta" aria-hidden="true" />}
      </Link>
    </li>
  )
}
