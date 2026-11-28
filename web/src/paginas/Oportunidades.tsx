import { AlertCircle, ArrowRightLeft, Bot, ClipboardPaste, Flag, Loader2, RefreshCw, Search, Unlock } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, ErroApi, type Cliente, type Ficha } from '../api'
import { avisar } from '../componentes/Aviso'
import { LinhaLead, useAcoesLead, type LinhaLeadDados, type Vendedor } from '../componentes/Leads'
import { diasTexto, Prioridade, Tag } from '../componentes/Pecas'
import { RegistrarContato } from '../componentes/RegistrarContato'
import { Segmentado } from '../componentes/Segmentado'
import { dataCurta, moeda } from '../formato'
import type { Indicacao } from '../leads'
import { useSessao } from '../sessao'

const RAMOS = [
  { chave: 'industrias', nome: 'Todas' }, { chave: 'plastico', nome: 'Plástica' },
  { chave: 'borracha', nome: 'Borracha' }, { chave: 'alimenticio', nome: 'Alimentícia' },
]
const SITUACOES = [
  { chave: 'todas', nome: 'Todas' }, { chave: 'livres', nome: 'Livres' },
  { chave: 'minhas', nome: 'Minhas' }, { chave: 'com_contato', nome: 'Com contato feito' },
]
/** Última compra do cliente (cada um numa faixa só); "Sem registro" = os leads do OpenBot (sem cadastro no ERP). */
const PERIODOS = [
  { chave: 'todas', nome: 'Todas' }, { chave: 'ano1', nome: '1 ano' }, { chave: 'ano2', nome: '2 anos' },
  { chave: 'ano3', nome: '3 anos' }, { chave: 'mais3', nome: 'Mais de 3 anos' }, { chave: 'sem_registro', nome: 'Sem registro' },
]
const DICA_PERIODO: Record<string, string> = {
  ano1: 'Comprou nos últimos 12 meses', ano2: 'Última compra entre 1 e 2 anos atrás',
  ano3: 'Última compra entre 2 e 3 anos atrás', mais3: 'Sem comprar há mais de 3 anos, ou nunca comprou',
  sem_registro: 'Leads do OpenBot: empresas sem cadastro no ERP',
}
type Contagem = Record<string, number>
type LinhaCliente = Cliente & { tipo: 'cliente'; indicacao?: Indicacao }
type Item = LinhaCliente | LinhaLeadDados
interface Dados { contagem: Contagem; itens: Item[]; leads?: boolean }

export function Oportunidades() {
  const { usuario } = useSessao()
  const gestor = usuario?.perfil === 'gestor'
  const [params, setParams] = useSearchParams()
  const aba = params.get('aba') === 'industrias' ? 'industrias' : 'geral'
  const ramo = params.get('ramo') || 'industrias'
  const situacao = params.get('situacao') || (gestor ? 'todas' : 'livres')
  const periodo = aba === 'geral' ? params.get('periodo') || 'todas' : 'todas'
  const busca = params.get('busca') || ''
  const [texto, setTexto] = useState(busca)
  const [dados, setDados] = useState<Dados | null>(null)
  const [erro, setErro] = useState('')
  const [carregando, setCarregando] = useState(true)
  const [vendedores, setVendedores] = useState<Vendedor[]>([])
  const [contato, setContato] = useState<{ c: Cliente; f: Ficha } | null>(null)
  const [passar, setPassar] = useState<{ c: Cliente; vendedor: { id: number; nome: string } } | null>(null)

  const mudar = useCallback((mudancas: Record<string, string>) => {
    const p = new URLSearchParams(params)
    for (const [k, v] of Object.entries(mudancas)) { if (v) p.set(k, v); else p.delete(k) }
    setParams(p, { replace: true })
  }, [params, setParams])

  const categoria = aba === 'geral' ? 'todas' : ramo
  const descartados = situacao === 'descartados'
  const carregar = useCallback(() => {
    setCarregando(true)
    setErro('')
    const q = new URLSearchParams({ categoria, situacao, periodo })
    if (busca.trim()) q.set('busca', busca.trim())
    api.get<Dados>(`/oportunidades?${q}`)
      .then(setDados)
      .catch((e) => setErro(e instanceof ErroApi ? e.message : 'Não foi possível carregar.'))
      .finally(() => setCarregando(false))
  }, [categoria, situacao, periodo, busca])
  useEffect(carregar, [carregar])
  useEffect(() => {
    if (gestor) api.get<Vendedor[]>('/vendedores').then(setVendedores).catch(() => setVendedores([]))
  }, [gestor])
  const acoesLead = useAcoesLead(carregar)

  // busca: espera a pessoa parar de digitar
  const espera = useRef<number>(undefined)
  const digitar = (v: string) => {
    setTexto(v)
    window.clearTimeout(espera.current)
    espera.current = window.setTimeout(() => mudar({ busca: v }), 350)
  }

  const abrirContato = async (c: Cliente) => {
    try {
      setContato({ c, f: await api.get<Ficha>(`/clientes/${c.codigo}`) })
    } catch (e) {
      avisar(e instanceof ErroApi ? e.message : 'Não foi possível abrir o cliente.', true)
    }
  }
  const liberar = async (c: Cliente) => {
    try {
      await api.post(`/clientes/${c.codigo}/liberar`)
      avisar('Oportunidade liberada para todos')
      carregar()
    } catch (e) {
      avisar(e instanceof ErroApi ? e.message : 'Não foi possível liberar.', true)
    }
  }
  const confirmarPassar = async () => {
    if (!passar) return
    try {
      await api.post(`/clientes/${passar.c.codigo}/passar`, { vendedor_id: passar.vendedor.id })
      avisar(`${passar.c.nome} passou para a carteira de ${passar.vendedor.nome}`)
      setPassar(null)
      carregar()
    } catch (e) {
      avisar(e instanceof ErroApi ? e.message : 'Não foi possível passar o cliente.', true)
    }
  }

  const n = (k: string) => (dados && !descartados ? dados.contagem[k] ?? 0 : '')
  const comLeads = !!dados?.leads || descartados
  return (
    <div className="aparecer">
      <div className="pagina-cabecalho">
        <div className="pagina-titulo">
          <h1>Oportunidades</h1>
        </div>
        {gestor && comLeads && aba === 'geral' && (
          <div className="filtros">
            <button className="botao botao-vidro" onClick={acoesLead.importar}><ClipboardPaste size={16} /> Importar leads</button>
          </div>
        )}
      </div>

      <div className="topo-oportunidades">
        <Segmentado ativo={aba} rotulo="Tipo de cliente"
          abas={[{ chave: 'geral', nome: 'Geral', n: n('todas') }, { chave: 'industrias', nome: 'Indústrias', n: n('industrias') }]}
          onEscolher={(k) => mudar({ aba: k === 'geral' ? '' : k, periodo: '', situacao: descartados ? '' : situacao })} />
        <label className="busca vidro">
          <Search size={17} />
          <input type="search" placeholder="Nome, cidade, CNPJ, telefone, ramo…" value={texto} maxLength={80}
            onChange={(e) => digitar(e.target.value)} aria-label="Buscar oportunidade" />
        </label>
      </div>

      <div className="filtros-oportunidade">
        {aba === 'industrias' && (
          <div className="linha-filtro">
            <span className="rotulo">Ramo</span>
            <div className="pilulas">
              {RAMOS.map((r) => (
                <button key={r.chave} className={`pilula ${ramo === r.chave ? 'ativa' : ''}`} aria-pressed={ramo === r.chave}
                  onClick={() => mudar({ ramo: r.chave === 'industrias' ? '' : r.chave })}>{r.nome} <span className="num">{n(r.chave)}</span></button>
              ))}
            </div>
          </div>
        )}
        {aba === 'geral' && (
          <div className="linha-filtro">
            <span className="rotulo">Última compra</span>
            <div className="pilulas">
              {PERIODOS.filter((o) => o.chave !== 'sem_registro' || comLeads).map((o) => (
                <button key={o.chave} className={`pilula ${periodo === o.chave && !descartados ? 'ativa' : ''}`}
                  aria-pressed={periodo === o.chave && !descartados} title={DICA_PERIODO[o.chave]}
                  onClick={() => mudar({ periodo: o.chave === 'todas' ? '' : o.chave, situacao: descartados ? '' : situacao })}>
                  {o.chave === 'sem_registro' && <Bot size={14} aria-hidden="true" />} {o.nome} <span className="num">{n(o.chave)}</span>
                </button>
              ))}
            </div>
          </div>
        )}
        <div className="linha-filtro">
          <span className="rotulo">Situação</span>
          <div className="pilulas">
            {SITUACOES.map((s) => (
              <button key={s.chave} className={`pilula ${situacao === s.chave ? 'ativa' : ''}`} aria-pressed={situacao === s.chave}
                onClick={() => mudar({ situacao: s.chave })}>{s.nome} <span className="num">{n(s.chave)}</span></button>
            ))}
            {gestor && aba === 'geral' && comLeads && (
              <button className={`pilula ${descartados ? 'ativa' : ''}`} aria-pressed={descartados}
                title="Leads do OpenBot que o gestor descartou" onClick={() => mudar({ situacao: descartados ? '' : 'descartados' })}>
                Descartados
              </button>
            )}
          </div>
        </div>
      </div>

      {erro && (
        <div className="cartao vidro estado-erro">
          <AlertCircle size={22} /><div><b>Não foi possível carregar</b><p className="sub">{erro}</p></div>
          <button className="botao botao-vidro" onClick={carregar}><RefreshCw size={16} /> Tentar de novo</button>
        </div>
      )}
      {!dados && carregando && <div className="vazio"><Loader2 className="girando" /></div>}
      {dados && dados.itens.length === 0 && (
        <div className="cartao vidro vazio"><Search size={26} />
          <b>{descartados ? 'Nenhum lead descartado' : 'Nenhuma oportunidade aqui'}</b>
          <span className="sub">{descartados ? 'Leads descartados aparecem aqui e podem ser restaurados.' : 'Tente outro filtro ou outra busca.'}</span></div>
      )}

      {dados && dados.itens.length >= 300 && (
        <p className="mini dica-lista">Mostrando os 300 primeiros: use a busca para achar outros.</p>
      )}
      <ul className={`lista-clientes ${carregando ? 'atualizando' : ''}`}>
        {dados?.itens.map((it) => it.tipo === 'lead' ? (
          <li key={`lead-${it.id}`}><LinhaLead l={it} gestor={gestor} vendedores={vendedores} acoes={acoesLead} /></li>
        ) : (
          <li key={it.codigo}><LinhaCliente c={it} gestor={gestor} vendedores={vendedores} onContato={abrirContato}
            onLiberar={liberar} onPassar={(c, v) => setPassar({ c, vendedor: v })} /></li>
        ))}
      </ul>

      {acoesLead.modais}
      {contato && (
        <RegistrarContato cliente={contato.c} marca={contato.f.acesso.marca} campanhas={contato.f.campanhas}
          onFechar={() => setContato(null)}
          onSalvo={(msg) => { setContato(null); avisar(msg); carregar() }} />
      )}
      {passar && (
        <div className="modal-fundo" role="dialog" aria-modal="true" aria-labelledby="passar-titulo" onClick={() => setPassar(null)}>
          <div className="modal vidro vidro-forte aparecer" onClick={(e) => e.stopPropagation()}>
            <h2 id="passar-titulo">Passar para a carteira?</h2>
            <p className="sub"><b>{passar.c.nome}</b> sai de Oportunidades e vai para a carteira de <b>{passar.vendedor.nome}</b>.
              {passar.c.contato_feito_por && !passar.c.minha ? ` A marcação de ${passar.c.contato_feito_por_nome} é removida.` : ''}</p>
            <div className="modal-botoes">
              <button className="botao botao-vidro" onClick={() => setPassar(null)} autoFocus>Cancelar</button>
              <button className="botao botao-primario" onClick={confirmarPassar}>Passar</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

function LinhaCliente({ c, gestor, vendedores, onContato, onLiberar, onPassar }: {
  c: LinhaCliente; gestor: boolean; vendedores: Vendedor[]
  onContato: (c: Cliente) => void; onLiberar: (c: Cliente) => void; onPassar: (c: Cliente, v: Vendedor) => void
}) {
  return (
    <div className="linha-cliente vidro">
      <Prioridade valor={c.prioridade} motivo={c.motivo_prioridade} />
      <Link to={`/clientes/${c.codigo}`} className="linha-cliente-info">
        <b className="linha-cliente-nome">{c.nome}</b>
        <span className="mini">
          Cód. {c.codigo}{c.cidade_uf ? ` · ${c.cidade_uf}` : ''}{c.cnae ? ` · ${c.cnae}` : ''}
        </span>
        <span className="mini">
          {c.dias_sem_comprar == null ? 'Nunca comprou nos últimos 2 anos' : `Última compra ${diasTexto(c.dias_sem_comprar)}`}
          {c.valor_24m ? ` · ${moeda(c.valor_24m)} em 24 meses` : ''}
        </span>
        {c.indicacao?.oferta && <span className="mini oferta-lead">Oferecer: {c.indicacao.oferta}</span>}
      </Link>
      <div className="linha-cliente-tags">
        {c.indicacao && (
          <span className="tag tag-azul" title={c.indicacao.rodada ? `${c.indicacao.origem} · ${c.indicacao.rodada}` : c.indicacao.origem}>
            <Bot size={12} aria-hidden="true" /> Indicado pelo {c.indicacao.origem}{c.indicacao.nota ? ` · nota ${c.indicacao.nota}` : ''}
          </span>
        )}
        {c.etiquetas.filter((e) => e.texto !== c.status).map((e) => <Tag key={e.texto} e={e} />)}
        {c.vendedor_anterior && <span className="tag tag-roxo">Era de {c.vendedor_anterior}</span>}
        {c.contato_feito_por
          ? <span className={`tag ${c.minha ? 'tag-verde' : 'tag-cinza'}`}>
              Contato feito por {c.minha ? 'você' : c.contato_feito_por_nome} · {c.contato_feito_em ? dataCurta(c.contato_feito_em) : ''}
            </span>
          : <span className="tag tag-verde">Livre</span>}
      </div>
      <div className="linha-acoes">
        {!gestor && !c.contato_feito_por && (
          <button className="botao botao-primario" onClick={() => onContato(c)}><Flag size={16} /> Contato feito</button>
        )}
        {gestor && c.contato_feito_por && (
          <button className="botao botao-vidro" onClick={() => onLiberar(c)}><Unlock size={16} /> Liberar</button>
        )}
        {gestor && (
          <label className="passar vidro">
            <ArrowRightLeft size={15} />
            <select value="" aria-label={`Passar ${c.nome} para um vendedor`}
              onChange={(e) => {
                const v = vendedores.find((x) => x.id === Number(e.target.value))
                if (v) onPassar(c, v)
              }}>
              <option value="">Passar para…</option>
              {vendedores.filter((v) => v.ativo).map((v) => <option key={v.id} value={v.id}>{v.nome}</option>)}
            </select>
          </label>
        )}
      </div>
    </div>
  )
}
