import { AlertCircle, Inbox, Loader2, NotebookPen, RefreshCw } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, ErroApi, type Cliente, type Ficha } from '../api'
import { avisar } from '../componentes/Aviso'
import { Prioridade } from '../componentes/Pecas'
import { RegistrarContato } from '../componentes/RegistrarContato'
import { dataCurta, moeda, hojeIso } from '../formato'

/** Contatos: clientes que o vendedor marcou em Oportunidades, até a venda entrar no ERP. */
const FILTROS = [
  { chave: 'todos', nome: 'Todos' }, { chave: 'retorno', nome: 'Para retornar' },
  { chave: 'orcamento', nome: 'Com orçamento aberto' }, { chave: 'parados', nome: 'Sem contato há 15+ dias' },
] as const
type Filtro = (typeof FILTROS)[number]['chave']

const diasDesde = (iso?: string | null) => (iso ? Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000) : null)

function filtrosDo(c: Cliente): Set<Filtro> {
  const f = new Set<Filtro>()
  if (c.proximo_contato && c.proximo_contato.slice(0, 10) <= hojeIso()) f.add('retorno')
  if (c.orcamento) f.add('orcamento')
  const d = diasDesde(c.ultimo_contato?.em ?? c.contato_feito_em)
  if (d != null && d >= 15) f.add('parados')
  return f
}

function situacao(c: Cliente): { texto: string; tom: string } {
  if (c.orcamento) return { texto: 'Orçamento aberto', tom: 'azul' }
  const p = c.proximo_contato?.slice(0, 10)
  if (p && p < hojeIso()) return { texto: 'Retorno atrasado', tom: 'vermelho' }
  if (p && p === hojeIso()) return { texto: 'Retorno hoje', tom: 'laranja' }
  return { texto: 'Aguardando venda', tom: 'cinza' }
}

export function Contatos() {
  const [params, setParams] = useSearchParams()
  const filtro = (params.get('filtro') as Filtro) || 'todos'
  const [itens, setItens] = useState<Cliente[] | null>(null)
  const [erro, setErro] = useState('')
  const [contato, setContato] = useState<{ c: Cliente; f: Ficha } | null>(null)

  const carregar = useCallback(() => {
    setErro('')
    api.get<Cliente[]>('/contatos').then(setItens)
      .catch((e) => setErro(e instanceof ErroApi ? e.message : 'Não foi possível carregar.'))
  }, [])
  useEffect(carregar, [carregar])

  const contagem = useMemo(() => {
    const c: Record<Filtro, number> = { todos: 0, retorno: 0, orcamento: 0, parados: 0 }
    for (const x of itens ?? []) { c.todos += 1; filtrosDo(x).forEach((k) => { c[k] += 1 }) }
    return c
  }, [itens])
  const lista = (itens ?? []).filter((c) => filtro === 'todos' || filtrosDo(c).has(filtro))

  const abrirContato = async (c: Cliente) => {
    try {
      setContato({ c, f: await api.get<Ficha>(`/clientes/${c.codigo}`) })
    } catch (e) {
      avisar(e instanceof ErroApi ? e.message : 'Não foi possível abrir o cliente.', true)
    }
  }

  return (
    <div className="aparecer">
      <div className="pagina-cabecalho">
        <div className="pagina-titulo">
          <h1>Contatos</h1>
        </div>
      </div>
      <div className="barra-filtros">
        <div className="pilulas">
          {FILTROS.map((f) => (
            <button key={f.chave} className={`pilula ${filtro === f.chave ? 'ativa' : ''}`} aria-pressed={filtro === f.chave}
              onClick={() => setParams(f.chave === 'todos' ? {} : { filtro: f.chave }, { replace: true })}>
              {f.nome} <span className="num">{itens ? contagem[f.chave] : ''}</span>
            </button>
          ))}
        </div>
      </div>

      {erro && (
        <div className="cartao vidro estado-erro">
          <AlertCircle size={22} /><div><b>Não foi possível carregar</b><p className="sub">{erro}</p></div>
          <button className="botao botao-vidro" onClick={carregar}><RefreshCw size={16} /> Tentar de novo</button>
        </div>
      )}
      {!itens && !erro && <div className="vazio"><Loader2 className="girando" /></div>}
      {itens && lista.length === 0 && (
        <div className="cartao vidro vazio">
          <Inbox size={26} />
          <b>{itens.length ? 'Nenhum contato neste filtro' : 'Nenhum contato ainda'}</b>
          <span className="sub">{itens.length ? 'Escolha outro filtro.'
            : 'Em Oportunidades, use "Contato feito" depois de falar com o cliente: ele aparece aqui até a venda entrar no ERP.'}</span>
          {!itens.length && <Link to="/oportunidades" className="botao botao-vidro">Ver oportunidades</Link>}
        </div>
      )}

      <ul className="lista-clientes">
        {lista.map((c) => {
          const s = situacao(c)
          const u = c.ultimo_contato
          return (
            <li key={c.codigo}>
              <div className="linha-cliente vidro">
                <Prioridade valor={c.prioridade} motivo={c.motivo_prioridade} />
                <Link to={`/clientes/${c.codigo}`} className="linha-cliente-info">
                  <b className="linha-cliente-nome">{c.nome}</b>
                  <span className="mini">
                    Cód. {c.codigo}{c.cidade_uf ? ` · ${c.cidade_uf}` : ''}
                    {c.contato_feito_em ? ` · marcado em ${dataCurta(c.contato_feito_em)}` : ''}
                    {c.proximo_contato ? ` · retorno ${dataCurta(c.proximo_contato)}` : ''}
                  </span>
                  <span className="mini">
                    {c.orcamento ? `Orçamento ${c.orcamento.numero} de ${dataCurta(c.orcamento.emitido_em)} · ${moeda(c.orcamento.valor_total, true)}`
                      : u ? `Último contato: ${u.resultado} (${u.canal}, ${dataCurta(u.em)})` : ''}
                  </span>
                </Link>
                <div className="linha-cliente-tags"><span className={`tag tag-${s.tom}`}>{s.texto}</span></div>
                <div className="linha-acoes">
                  <button className="botao botao-vidro" onClick={() => abrirContato(c)}><NotebookPen size={16} /> Registrar contato</button>
                </div>
              </div>
            </li>
          )
        })}
      </ul>

      {contato && (
        <RegistrarContato cliente={contato.c} marca={contato.f.acesso.marca} campanhas={contato.f.campanhas}
          onFechar={() => setContato(null)} onSalvo={(msg) => { setContato(null); avisar(msg); carregar() }} />
      )}
    </div>
  )
}
