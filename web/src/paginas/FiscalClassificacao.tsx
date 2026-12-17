import { AlertCircle, BadgeCheck, Loader2, RefreshCw, Search, TriangleAlert, X } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { api, ErroApi } from '../api'
import { avisar } from '../componentes/Aviso'
import { StatusCalculadora } from '../componentes/StatusCalculadora'
import {
  ncmFormatado, REGIMES, soDigitos, STATUS_PRODUTO, useStatusCalculadora, useTabelaCst, type Cst, type ProdutoFiscal,
} from '../fiscal'
import { useFecharComEsc } from '../ganchos'
import { useSessao } from '../sessao'
import { BotaoFiltros, GrupoFiltro } from '../componentes/Filtros'
import { Paginacao, usePaginaLocal } from '../componentes/Paginacao'

interface Lista { contagem: { todos: number; pendente: number; validado: number }; produtos: ProdutoFiscal[] }
type Filtro = 'todos' | 'pendente' | 'validado'

/** Classificação fiscal dos produtos: NCM/NBS, CST, cClassTrib e regime. Só o fiscal edita e valida. */
export function FiscalClassificacao() {
  const { usuario } = useSessao()
  const podeEditar = !!usuario?.telas.includes('fiscal_classificacao')
  const status = useStatusCalculadora()
  const [filtro, setFiltro] = useState<Filtro>('pendente')
  const [busca, setBusca] = useState('')
  const [buscaFeita, setBuscaFeita] = useState('')
  const [lista, setLista] = useState<Lista | null>(null)
  const [erro, setErro] = useState('')
  const [editando, setEditando] = useState<ProdutoFiscal | null>(null)

  useEffect(() => { const t = setTimeout(() => setBuscaFeita(busca.trim()), 300); return () => clearTimeout(t) }, [busca])
  const carregar = useCallback(() => {
    api.get<Lista>(`/fiscal/produtos?status=${filtro}&busca=${encodeURIComponent(buscaFeita)}`)
      .then((x) => { setLista(x); setErro('') })
      .catch((e) => setErro(e instanceof ErroApi ? e.message : 'Não foi possível carregar.'))
  }, [filtro, buscaFeita])
  useEffect(() => {
    let vivo = true
    api.get<Lista>(`/fiscal/produtos?status=${filtro}&busca=${encodeURIComponent(buscaFeita)}`)
      .then((x) => { if (vivo) { setLista(x); setErro('') } })
      .catch((e) => { if (vivo) setErro(e instanceof ErroApi ? e.message : 'Não foi possível carregar.') })
    return () => { vivo = false }
  }, [filtro, buscaFeita])

  const c = lista?.contagem
  const { ancora, ...pag } = usePaginaLocal(lista?.produtos ?? [], [filtro, buscaFeita])
  const NOMES: Record<Filtro, string> = { pendente: 'Pendentes', validado: 'Validados', todos: 'Todos' }
  return (
    <div className="aparecer">
      <div className="pagina-cabecalho">
        <div className="pagina-titulo">
          <h1>Classificação fiscal</h1>
        </div>
        <StatusCalculadora s={status} />
      </div>
      <p className="sub fiscal-intro">
        NCM (ou NBS), CST e classificação tributária (cClassTrib) de cada produto, usados no cálculo da CBS, do IBS e do
        Imposto Seletivo. {podeEditar ? 'Depois de conferir, clique em Validar: produtos não validados aparecem com alerta no simulador.'
          : 'Só o fiscal altera e valida.'}
      </p>

      <div className="barra-filtros" ref={ancora}>
        <label className="busca vidro">
          <Search size={16} />
          <input value={busca} onChange={(e) => setBusca(e.target.value)} placeholder="Código, descrição, NCM ou cClassTrib" aria-label="Buscar produto" />
        </label>
        <BotaoFiltros ligados={filtro !== 'pendente' ? 1 : 0} aoLimpar={() => setFiltro('pendente')}>
          <GrupoFiltro titulo="Situação" valor={filtro} aoMudar={(k) => setFiltro(k as Filtro)}
            opcoes={(['pendente', 'validado', 'todos'] as Filtro[]).map((f) => ({ chave: f, nome: NOMES[f], n: c ? c[f] : '' }))} />
        </BotaoFiltros>
      </div>

      {erro && (
        <div className="cartao vidro estado-erro"><AlertCircle size={22} /><div><b>Não foi possível carregar</b><p className="sub">{erro}</p></div>
          <button className="botao botao-vidro" onClick={carregar}><RefreshCw size={16} /> Tentar de novo</button></div>
      )}
      {!lista && !erro && <div className="vazio"><Loader2 className="girando" /></div>}
      {lista && (
        <section className="cartao vidro tabela-cartao">
          {lista.produtos.length === 0 ? <p className="sub">Nenhum produto nesta situação.</p> : (
            <table className="tabela tabela-dados tabela-clicavel">
              <thead><tr><th>Produto</th><th>NCM / NBS</th><th>CST · cClassTrib</th><th>Regime</th><th>Situação</th></tr></thead>
              <tbody>
                {pag.itens.map((p) => {
                  const st = STATUS_PRODUTO[p.status]
                  return (
                    <tr key={p.codigo} onClick={() => setEditando(p)} tabIndex={0}
                      onKeyDown={(e) => { if (e.key === 'Enter') setEditando(p) }}>
                      <td data-rotulo="Produto"><b>{p.descricao}</b><span className="mini"> · {p.codigo}{p.grupo ? ` · ${p.grupo}` : ''}</span></td>
                      <td data-rotulo="NCM / NBS" className="num">{p.ncm ? ncmFormatado(p.ncm) : p.nbs ? `NBS ${p.nbs}` : '—'}</td>
                      <td data-rotulo="CST · cClassTrib" className="num">{p.cst ? `${p.cst} · ${p.cclass_trib ?? '—'}` : '—'}</td>
                      <td data-rotulo="Regime">{p.status === 'sem_classificacao' ? '—' : REGIMES[p.regime]}</td>
                      <td data-rotulo="Situação"><span className={`tag tag-${st.tom}`}>{st.nome}</span></td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          )}
          {lista.produtos.length >= 1000 && <p className="mini dica-tabela">A lista mostra os 1.000 primeiros. Use a busca para achar os outros.</p>}
        </section>
      )}
      {lista && <Paginacao {...pag} />}

      {editando && (
        <EditarClassificacao p={editando} podeEditar={podeEditar} onFechar={() => setEditando(null)}
          onMudou={(novo) => { setEditando(novo); carregar() }} />
      )}
    </div>
  )
}

function EditarClassificacao({ p, podeEditar, onFechar, onMudou }: {
  p: ProdutoFiscal; podeEditar: boolean; onFechar: () => void; onMudou: (p: ProdutoFiscal) => void
}) {
  const { tabela } = useTabelaCst()
  const [tipo, setTipo] = useState<'ncm' | 'nbs'>(p.nbs ? 'nbs' : 'ncm')
  const [codigo, setCodigo] = useState(p.nbs ?? p.ncm ?? '')
  const [cst, setCst] = useState(p.cst ?? '')
  const [cclass, setCclass] = useState(p.cclass_trib ?? '')
  const [regime, setRegime] = useState(p.regime)
  const [obs, setObs] = useState(p.obs ?? '')
  const [erro, setErro] = useState('')
  const [aviso, setAviso] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const [infoNcm, setInfoNcm] = useState<{ texto: string; ok: boolean | null } | null>(null)
  useFecharComEsc(onFechar, ocupado)

  const classificacoes = useMemo(() => tabela?.find((x: Cst) => x.codigo === cst)?.classificacoes ?? [], [tabela, cst])
  const digitos = soDigitos(codigo)

  // NCM completo: descrição oficial e se combina com a classificação escolhida
  useEffect(() => {
    if (tipo !== 'ncm' || digitos.length !== 8) return
    let vivo = true
    const t = setTimeout(() => {
      api.get<{ descricao?: string; posicao?: string; combina_com_classificacao?: boolean | null }>(
        `/fiscal/tabelas/ncm/${digitos}${cclass.length === 6 ? `?cclass=${cclass}` : ''}`)
        .then((r) => { if (vivo) setInfoNcm({ texto: [r.posicao, r.descricao].filter(Boolean).join(' — ') || 'NCM encontrado', ok: r.combina_com_classificacao ?? null }) })
        .catch((e) => { if (vivo) setInfoNcm({ texto: e instanceof ErroApi ? e.message : 'Não deu para conferir o NCM.', ok: false }) })
    }, 350)
    return () => { vivo = false; clearTimeout(t) }
  }, [tipo, digitos, cclass])

  const salvar = async (e: FormEvent) => {
    e.preventDefault()
    if (digitos && digitos.length !== (tipo === 'ncm' ? 8 : 9)) { setErro(tipo === 'ncm' ? 'O NCM tem 8 dígitos.' : 'A NBS tem 9 dígitos.'); return }
    setErro(''); setAviso(''); setOcupado(true)
    try {
      const r = await api.post<{ produto: ProdutoFiscal; aviso: string | null }>(`/fiscal/produtos/${encodeURIComponent(p.codigo)}`, {
        ncm: tipo === 'ncm' && digitos ? digitos : null, nbs: tipo === 'nbs' && digitos ? digitos : null,
        cst: cst || null, cclass_trib: cclass || null, regime, obs: obs.trim() || null,
      })
      if (r.aviso) setAviso(r.aviso)
      else avisar('Classificação salva')
      onMudou(r.produto)
    } catch (err) {
      setErro(err instanceof ErroApi ? err.message : 'Não foi possível salvar.')
    } finally {
      setOcupado(false)
    }
  }
  const validar = async () => {
    setErro(''); setOcupado(true)
    try {
      onMudou(await api.post<ProdutoFiscal>(`/fiscal/produtos/${encodeURIComponent(p.codigo)}/validar`, {}))
      avisar('Classificação validada')
    } catch (err) {
      setErro(err instanceof ErroApi ? err.message : 'Não foi possível validar.')
    } finally {
      setOcupado(false)
    }
  }
  const mudouAlgo = (tipo === 'ncm' ? digitos !== (p.ncm ?? '') || !!p.nbs : digitos !== (p.nbs ?? '') || !!p.ncm)
    || cst !== (p.cst ?? '') || cclass !== (p.cclass_trib ?? '') || regime !== p.regime || obs.trim() !== (p.obs ?? '')
  const st = STATUS_PRODUTO[p.status]

  return (
    <div className="modal-fundo" role="dialog" aria-modal="true" aria-labelledby="cf-titulo" onClick={() => !ocupado && onFechar()}>
      <form className="modal modal-largo vidro vidro-forte aparecer" onClick={(e) => e.stopPropagation()} onSubmit={salvar}>
        <div className="modal-cabecalho">
          <div>
            <h2 id="cf-titulo">{p.descricao}</h2>
            <p className="sub">Cód. {p.codigo}{p.unidade ? ` · ${p.unidade}` : ''} · <span className={`tag tag-${st.tom}`}>{st.nome}</span>
              {p.validado_por && <span className="mini"> por {p.validado_por}{p.validado_em ? ` em ${new Date(p.validado_em).toLocaleDateString('pt-BR')}` : ''}</span>}</p>
          </div>
          <button type="button" className="botao botao-texto botao-icone" onClick={onFechar} aria-label="Fechar"><X size={20} /></button>
        </div>
        <fieldset className="grupo-escolha" disabled={!podeEditar || ocupado}>
          <legend>Tipo</legend>
          <div className="pilulas">
            <button type="button" className={`pilula ${tipo === 'ncm' ? 'ativa' : ''}`} aria-pressed={tipo === 'ncm'} onClick={() => setTipo('ncm')}>Mercadoria (NCM)</button>
            <button type="button" className={`pilula ${tipo === 'nbs' ? 'ativa' : ''}`} aria-pressed={tipo === 'nbs'} onClick={() => setTipo('nbs')}>Serviço (NBS)</button>
          </div>
        </fieldset>
        <div className="duas-colunas">
          <div className="campo">
            <label htmlFor="cf-cod">{tipo === 'ncm' ? 'NCM (8 dígitos)' : 'NBS (9 dígitos)'}</label>
            <input id="cf-cod" className="entrada num" inputMode="numeric" value={codigo} maxLength={12} disabled={!podeEditar || ocupado}
              onChange={(e) => { setCodigo(e.target.value); setInfoNcm(null) }} placeholder={tipo === 'ncm' ? '8516.80.90' : '1.0101.00.00'} />
            {tipo === 'ncm' && infoNcm && digitos.length === 8 && (
              <span className={`mini ${infoNcm.ok === false ? 'texto-alerta' : ''}`}>
                {infoNcm.texto}{infoNcm.ok === true ? ' · combina com a classificação' : infoNcm.ok === false && cclass.length === 6 ? ' · NÃO combina com a classificação' : ''}
              </span>
            )}
          </div>
          <div className="campo">
            <label htmlFor="cf-reg">Regime</label>
            <select id="cf-reg" className="entrada" value={regime} disabled={!podeEditar || ocupado} onChange={(e) => setRegime(e.target.value as ProdutoFiscal['regime'])}>
              {Object.entries(REGIMES).map(([k, n]) => <option key={k} value={k}>{n}</option>)}
            </select>
          </div>
          <div className="campo">
            <label htmlFor="cf-cst">CST (CBS/IBS)</label>
            <select id="cf-cst" className="entrada" value={cst} disabled={!podeEditar || ocupado || !tabela}
              onChange={(e) => { setCst(e.target.value); setCclass('') }}>
              <option value="">{tabela ? 'Escolha' : 'Carregando tabela…'}</option>
              {tabela?.map((x) => <option key={x.codigo} value={x.codigo}>{x.codigo} · {x.descricao}</option>)}
              {cst && tabela && !tabela.some((x) => x.codigo === cst) && <option value={cst}>{cst}</option>}
            </select>
          </div>
          <div className="campo">
            <label htmlFor="cf-cct">Classificação tributária (cClassTrib)</label>
            <select id="cf-cct" className="entrada" value={cclass} disabled={!podeEditar || ocupado || !cst}
              onChange={(e) => setCclass(e.target.value)}>
              <option value="">{cst ? 'Escolha' : 'Escolha o CST antes'}</option>
              {classificacoes.map((x) => <option key={x.codigo} value={x.codigo}>{x.codigo} · {x.descricao}</option>)}
              {cclass && !classificacoes.some((x) => x.codigo === cclass) && <option value={cclass}>{cclass}</option>}
            </select>
          </div>
        </div>
        <div className="campo">
          <label htmlFor="cf-obs">Observação (opcional)</label>
          <textarea id="cf-obs" className="entrada area" rows={2} maxLength={1000} value={obs} disabled={!podeEditar || ocupado} onChange={(e) => setObs(e.target.value)} />
        </div>
        {aviso && <div className="alerta alerta-laranja" role="status"><TriangleAlert size={16} />{aviso}</div>}
        {erro && <div className="erro-caixa" role="alert"><AlertCircle size={18} />{erro}</div>}
        {podeEditar ? (
          <div className="modal-botoes">
            <button type="button" className="botao botao-vidro" onClick={onFechar} disabled={ocupado}>Fechar</button>
            {p.status === 'pendente' && !mudouAlgo && (
              <button type="button" className="botao botao-vidro" onClick={validar} disabled={ocupado}><BadgeCheck size={16} /> Validar</button>
            )}
            <button className="botao botao-primario" disabled={ocupado || !mudouAlgo}>
              {ocupado ? <Loader2 size={16} className="girando" /> : null} Salvar
            </button>
          </div>
        ) : <p className="mini">Só o fiscal altera e valida a classificação.</p>}
        {podeEditar && p.status === 'pendente' && mudouAlgo && <p className="mini">Salve antes de validar. Alterar a classificação de um produto validado faz ele voltar a pendente.</p>}
      </form>
    </div>
  )
}
