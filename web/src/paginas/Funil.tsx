import { AlertCircle, ArrowDown, ArrowUp, Columns3, List, Loader2, Plus, RefreshCw, Search, Settings2, Trash2, X } from 'lucide-react'
import { useCallback, useEffect, useMemo, useState, type DragEvent } from 'react'
import { api, ErroApi } from '../api'
import { avisar } from '../componentes/Aviso'
import { DetalheNegocio, NovoNegocio } from '../componentes/Negocio'
import { moeda, moedaCurta } from '../formato'
import { dataBr, tomParado, type Etapa, type Negocio, type OpcoesFunil } from '../funil'
import { useFecharComEsc } from '../ganchos'

type Situacao = 'aberto' | 'ganho' | 'perdido'
const lerLocal = (k: string, padrao: string) => { try { return localStorage.getItem(k) ?? padrao } catch { return padrao } }
const gravarLocal = (k: string, v: string) => { try { localStorage.setItem(k, v) } catch { /* sem armazenamento */ } }

/** Funil de vendas: negócios em kanban (ou lista), por etapa. Arrastar o cartão muda a etapa. */
export function Funil() {
  const [op, setOp] = useState<OpcoesFunil | null>(null)
  const [lista, setLista] = useState<Negocio[] | null>(null)
  const [erro, setErro] = useState('')
  const [situacao, setSituacao] = useState<Situacao>('aberto')
  const [vista, setVista] = useState<'quadro' | 'lista'>(() => (lerLocal('funil.vista', 'quadro') === 'lista' ? 'lista' : 'quadro'))
  const [dono, setDono] = useState('')
  const [busca, setBusca] = useState('')
  const [feita, setFeita] = useState('')
  const [novo, setNovo] = useState<{ etapa?: number } | null>(null)
  const [aberto, setAberto] = useState<number | null>(null)
  const [etapas, setEtapas] = useState(false)
  const [versao, setVersao] = useState(0)
  const [arrastando, setArrastando] = useState<number | null>(null)
  const [sobre, setSobre] = useState<number | null>(null)

  useEffect(() => { const t = setTimeout(() => setFeita(busca.trim()), 250); return () => clearTimeout(t) }, [busca])
  useEffect(() => {
    let vivo = true
    api.get<OpcoesFunil>('/funil/opcoes').then((x) => { if (vivo) setOp(x) })
      .catch((e) => { if (vivo) setErro(e instanceof ErroApi ? e.message : 'Não foi possível carregar.') })
    return () => { vivo = false }
  }, [versao])
  useEffect(() => {
    let vivo = true
    const q = new URLSearchParams({ situacao })
    if (dono) q.set('dono_id', dono)
    if (feita) q.set('busca', feita)
    api.get<Negocio[]>(`/funil/negocios?${q}`).then((x) => { if (vivo) { setLista(x); setErro('') } })
      .catch((e) => { if (vivo) setErro(e instanceof ErroApi ? e.message : 'Não foi possível carregar.') })
    return () => { vivo = false }
  }, [situacao, dono, feita, versao])
  const recarregar = useCallback(() => setVersao((v) => v + 1), [])

  const abertas = useMemo(() => (op?.etapas ?? []).filter((e) => e.tipo === 'aberta'), [op])
  const total = (l: Negocio[]) => l.reduce((s, n) => s + Number(n.valor), 0)
  const ponderado = (lista ?? []).reduce((s, n) => s + Number(n.valor) * n.probabilidade / 100, 0)

  const mover = async (n: Negocio, etapa: Etapa) => {
    if (n.etapa_id === etapa.id) return
    const antes = lista
    setLista((l) => l && l.map((x) => (x.id === n.id ? { ...x, etapa_id: etapa.id, etapa: etapa.nome, probabilidade: x.probabilidade_propria ? x.probabilidade : etapa.probabilidade, dias_parado: 0 } : x)))
    try {
      await api.post(`/funil/negocios/${n.id}/mover`, { etapa_id: etapa.id })
    } catch (e) {
      setLista(antes)
      avisar(e instanceof ErroApi ? e.message : 'Não foi possível mover.', true)
    }
  }
  const soltar = (e: DragEvent, etapa: Etapa) => {
    e.preventDefault()
    setSobre(null)
    const n = lista?.find((x) => x.id === Number(e.dataTransfer.getData('text/plain')))
    if (n) mover(n, etapa)
  }

  // resumo dos perdidos: por que perdemos
  const motivos = useMemo(() => {
    if (situacao !== 'perdido' || !lista) return []
    const m = new Map<string, { qtd: number; valor: number }>()
    for (const n of lista) {
      const k = n.motivo_perda ?? '—'
      const x = m.get(k) ?? { qtd: 0, valor: 0 }
      m.set(k, { qtd: x.qtd + 1, valor: x.valor + Number(n.valor) })
    }
    return [...m.entries()].sort((a, b) => b[1].qtd - a[1].qtd)
  }, [situacao, lista])

  return (
    <div className="aparecer funil-pagina">
      <div className="pagina-cabecalho">
        <div className="pagina-titulo">
          <h1>Funil de vendas</h1>
        </div>
        <div className="funil-acoes">
          {op?.gestor && <button type="button" className="botao botao-vidro" onClick={() => setEtapas(true)}><Settings2 size={16} /> Etapas</button>}
          <button type="button" className="botao botao-primario" onClick={() => setNovo({})} disabled={!op}><Plus size={16} /> Novo negócio</button>
        </div>
      </div>

      <div className="barra-filtros funil-filtros">
        <div className="pilulas" role="group" aria-label="Situação">
          {(['aberto', 'ganho', 'perdido'] as Situacao[]).map((s) => (
            <button key={s} type="button" className={`pilula ${situacao === s ? 'ativa' : ''}`} aria-pressed={situacao === s} onClick={() => setSituacao(s)}>
              {s === 'aberto' ? 'Em aberto' : s === 'ganho' ? 'Ganhos' : 'Perdidos'}
            </button>
          ))}
        </div>
        {op?.gestor && (
          <select className="entrada funil-dono" value={dono} onChange={(e) => setDono(e.target.value)} aria-label="Responsável">
            <option value="">Todos os responsáveis</option>
            {op.usuarios.map((u) => <option key={u.id} value={u.id}>{u.nome}</option>)}
          </select>
        )}
        <label className="busca vidro">
          <Search size={16} />
          <input value={busca} onChange={(e) => setBusca(e.target.value)} placeholder="Negócio ou cliente" aria-label="Buscar negócio" />
        </label>
        {situacao === 'aberto' && (
          <div className="segmentado funil-vista" role="group" aria-label="Visualização">
            <button type="button" aria-pressed={vista === 'quadro'} className={vista === 'quadro' ? 'ativo' : ''} onClick={() => { setVista('quadro'); gravarLocal('funil.vista', 'quadro') }} title="Quadro"><Columns3 size={16} /></button>
            <button type="button" aria-pressed={vista === 'lista'} className={vista === 'lista' ? 'ativo' : ''} onClick={() => { setVista('lista'); gravarLocal('funil.vista', 'lista') }} title="Lista"><List size={16} /></button>
          </div>
        )}
      </div>

      {erro && (
        <div className="cartao vidro estado-erro"><AlertCircle size={22} /><div><b>Não foi possível carregar</b><p className="sub">{erro}</p></div>
          <button className="botao botao-vidro" onClick={recarregar}><RefreshCw size={16} /> Tentar de novo</button></div>
      )}
      {(!lista || !op) && !erro && <div className="vazio"><Loader2 className="girando" /></div>}

      {lista && op && (
        <>
          <div className="funil-totais">
            <div><span className="mini">{situacao === 'aberto' ? 'Em aberto' : situacao === 'ganho' ? 'Ganhos' : 'Perdidos'}</span><b className="num">{lista.length}</b></div>
            <div><span className="mini">Valor</span><b className="num">{moeda(total(lista))}</b></div>
            {situacao === 'aberto' && <div title="Soma de valor × probabilidade de cada negócio"><span className="mini">Previsão ponderada</span><b className="num">{moeda(ponderado)}</b></div>}
            {situacao === 'aberto' && <div><span className="mini">Parados há 15+ dias</span><b className="num">{lista.filter((n) => n.dias_parado >= 15).length}</b></div>}
          </div>

          {situacao === 'perdido' && motivos.length > 0 && (
            <section className="cartao vidro funil-motivos">
              <h2>Por que perdemos</h2>
              <ul>{motivos.map(([m, x]) => (
                <li key={m}><span>{m}</span><span className="funil-motivo-barra"><span style={{ width: `${(x.qtd / lista.length) * 100}%` }} /></span>
                  <b className="num">{x.qtd}</b><span className="mini num">{moedaCurta(x.valor)}</span></li>
              ))}</ul>
            </section>
          )}

          {situacao === 'aberto' && vista === 'quadro' ? (
            <div className="funil-quadro" style={{ ['--colunas' as string]: abertas.length }}>
              {abertas.map((et) => {
                const daEtapa = lista.filter((n) => n.etapa_id === et.id)
                return (
                  <section key={et.id} className={`funil-coluna ${sobre === et.id ? 'sobre' : ''}`} aria-label={et.nome}
                    onDragOver={(e) => { e.preventDefault(); if (sobre !== et.id) setSobre(et.id) }}
                    onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setSobre(null) }}
                    onDrop={(e) => soltar(e, et)}>
                    <header>
                      <b title={et.nome}>{et.nome}</b><span className="mini">{et.probabilidade}%</span>
                      <span className="funil-coluna-total"><b className="num">{moedaCurta(total(daEtapa))}</b><span className="mini">{daEtapa.length} {daEtapa.length === 1 ? 'negócio' : 'negócios'}</span></span>
                    </header>
                    <div className="funil-cartoes">
                      {daEtapa.map((n) => {
                        const tom = tomParado(n.dias_parado)
                        return (
                          <article key={n.id} className={`funil-cartao ${arrastando === n.id ? 'arrastando' : ''}`} draggable tabIndex={0}
                            onDragStart={(e) => { e.dataTransfer.setData('text/plain', String(n.id)); e.dataTransfer.effectAllowed = 'move'; setArrastando(n.id) }}
                            onDragEnd={() => { setArrastando(null); setSobre(null) }}
                            onClick={() => setAberto(n.id)} onKeyDown={(e) => { if (e.key === 'Enter') setAberto(n.id) }}>
                            <b className="funil-cartao-titulo">{n.titulo}</b>
                            <span className="mini funil-cartao-alvo">{n.alvo_nome}</span>
                            <span className="funil-cartao-rodape">
                              <b className="num">{moeda(Number(n.valor))}</b>
                              {n.previsao && <span className={`mini ${n.previsao_vencida ? 'texto-alerta' : ''}`} title="Previsão de fechamento">{dataBr(n.previsao).slice(0, 5)}</span>}
                              {n.dias_parado > 0 && <span className={`tag ${tom ? `tag-${tom}` : ''}`} title="Dias nesta etapa">{n.dias_parado}d</span>}
                              {op.gestor && n.dono && <span className="funil-dono-inicial" title={n.dono}>{n.dono.split(' ').map((p) => p[0]).slice(0, 2).join('')}</span>}
                            </span>
                          </article>
                        )
                      })}
                      <button type="button" className="funil-adicionar" onClick={() => setNovo({ etapa: et.id })}><Plus size={14} /> Adicionar</button>
                    </div>
                  </section>
                )
              })}
            </div>
          ) : (
            <section className="cartao vidro tabela-cartao">
              {lista.length === 0 ? <p className="sub">Nenhum negócio aqui.</p> : (
                <table className="tabela tabela-dados tabela-clicavel">
                  <thead><tr><th>Negócio</th><th>{situacao === 'aberto' ? 'Etapa' : situacao === 'ganho' ? 'Ganho em' : 'Motivo'}</th>
                    <th className="dir">Valor</th><th>Previsão</th>{op.gestor && <th>Responsável</th>}{situacao === 'aberto' && <th className="dir">Parado</th>}</tr></thead>
                  <tbody>
                    {lista.map((n) => (
                      <tr key={n.id} onClick={() => setAberto(n.id)} tabIndex={0} onKeyDown={(e) => { if (e.key === 'Enter') setAberto(n.id) }}>
                        <td data-rotulo="Negócio"><b>{n.titulo}</b><span className="mini"> · {n.alvo_nome}</span></td>
                        <td data-rotulo={situacao === 'aberto' ? 'Etapa' : situacao === 'ganho' ? 'Ganho em' : 'Motivo'}>
                          {situacao === 'aberto' ? `${n.etapa} · ${n.probabilidade}%` : situacao === 'ganho' ? dataBr(n.fechado_em) : n.motivo_perda}</td>
                        <td data-rotulo="Valor" className="dir num">{moeda(Number(n.valor))}</td>
                        <td data-rotulo="Previsão" className={n.previsao_vencida ? 'texto-alerta' : ''}>{dataBr(n.previsao) || '—'}</td>
                        {op.gestor && <td data-rotulo="Responsável">{n.dono}</td>}
                        {situacao === 'aberto' && <td data-rotulo="Parado" className="dir num">{n.dias_parado}d</td>}
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </section>
          )}
        </>
      )}

      {novo && op && <NovoNegocio op={op} etapaId={novo.etapa} onFechar={() => setNovo(null)} onCriado={(id) => { setNovo(null); recarregar(); setAberto(id) }} />}
      {aberto && op && <DetalheNegocio id={aberto} op={op} onFechar={() => setAberto(null)} onMudou={recarregar} />}
      {etapas && op && <EditarEtapas op={op} onFechar={() => setEtapas(false)} onSalvo={() => { setEtapas(false); recarregar() }} />}
    </div>
  )
}

/** Gestor: nome, probabilidade e ordem das etapas abertas (Ganho e Perdido são fixos). */
function EditarEtapas({ op, onFechar, onSalvo }: { op: OpcoesFunil; onFechar: () => void; onSalvo: () => void }) {
  const [itens, setItens] = useState(() => op.etapas.filter((e) => e.tipo === 'aberta').map((e) => ({ id: e.id as number | null, nome: e.nome, probabilidade: String(e.probabilidade), chave: e.id })))
  const [erro, setErro] = useState('')
  const [ocupado, setOcupado] = useState(false)
  useFecharComEsc(onFechar, ocupado)
  const trocar = (i: number, j: number) => setItens((l) => { const c = [...l]; [c[i], c[j]] = [c[j], c[i]]; return c })
  const salvar = async () => {
    if (itens.some((x) => !x.nome.trim())) { setErro('Toda etapa precisa de nome.'); return }
    setErro(''); setOcupado(true)
    try {
      await api.post('/funil/etapas', { etapas: itens.map((x) => ({ id: x.id, nome: x.nome.trim(), probabilidade: Math.min(100, Number(x.probabilidade) || 0) })) })
      avisar('Etapas salvas')
      onSalvo()
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : 'Não foi possível salvar.')
      setOcupado(false)
    }
  }
  return (
    <div className="modal-fundo" role="dialog" aria-modal="true" aria-labelledby="ee-titulo" onClick={() => !ocupado && onFechar()}>
      <div className="modal vidro vidro-forte aparecer" onClick={(e) => e.stopPropagation()}>
        <div className="modal-cabecalho">
          <div><h2 id="ee-titulo">Etapas do funil</h2><p className="sub">Na ordem do quadro. Ganho e Perdido ficam sempre no fim.</p></div>
          <button type="button" className="botao botao-texto botao-icone" onClick={onFechar} aria-label="Fechar"><X size={20} /></button>
        </div>
        <ul className="etapas-edicao">
          {itens.map((x, i) => (
            <li key={x.chave}>
              <span className="etapas-ordem">
                <button type="button" className="botao botao-texto botao-icone" disabled={i === 0} onClick={() => trocar(i, i - 1)} aria-label="Subir"><ArrowUp size={14} /></button>
                <button type="button" className="botao botao-texto botao-icone" disabled={i === itens.length - 1} onClick={() => trocar(i, i + 1)} aria-label="Descer"><ArrowDown size={14} /></button>
              </span>
              <input className="entrada" value={x.nome} maxLength={40} aria-label="Nome da etapa" onChange={(e) => setItens((l) => l.map((y, k) => (k === i ? { ...y, nome: e.target.value } : y)))} />
              <span className="etapas-prob"><input className="entrada num" value={x.probabilidade} maxLength={3} inputMode="numeric" aria-label="Probabilidade (%)"
                onChange={(e) => setItens((l) => l.map((y, k) => (k === i ? { ...y, probabilidade: e.target.value.replace(/\D/g, '') } : y)))} />%</span>
              <button type="button" className="botao botao-texto botao-icone" disabled={itens.length <= 1} aria-label="Tirar etapa"
                onClick={() => setItens((l) => l.filter((_, k) => k !== i))}><Trash2 size={15} /></button>
            </li>
          ))}
        </ul>
        {itens.length < 12 && (
          <button type="button" className="botao botao-sutil" onClick={() => setItens((l) => [...l, { id: null, nome: '', probabilidade: '50', chave: -Date.now() }])}>
            <Plus size={15} /> Etapa</button>
        )}
        {erro && <div className="erro-caixa" role="alert"><AlertCircle size={18} />{erro}</div>}
        <div className="modal-botoes">
          <button type="button" className="botao botao-vidro" onClick={onFechar} disabled={ocupado}>Cancelar</button>
          <button type="button" className="botao botao-primario" onClick={salvar} disabled={ocupado}>{ocupado && <Loader2 size={16} className="girando" />} Salvar</button>
        </div>
      </div>
    </div>
  )
}
