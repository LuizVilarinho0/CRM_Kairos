import { AlertCircle, Building2, ExternalLink, Loader2, RotateCcw, Search, Target, ThumbsDown, ThumbsUp, Trash2, X } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api, ErroApi } from '../api'
import { moeda } from '../formato'
import { dataBr, EVENTOS, linkAlvo, tomParado, type Negocio, type OpcoesFunil } from '../funil'
import { useFecharComEsc } from '../ganchos'
import { avisar } from './Aviso'

const num = (t: string) => {
  const s = t.trim()
  if (!s) return 0
  return Number(s.includes(',') ? s.replace(/\./g, '').replace(',', '.') : s)
}

interface Alvo { tipo: 'cliente' | 'lead'; id: number; nome: string; sub?: string }

/** Novo negócio em poucos campos. alvo: quando abre pela ficha (cliente/lead já escolhido). */
export function NovoNegocio({ op, alvo: alvoInicial, etapaId, onFechar, onCriado }: {
  op: OpcoesFunil; alvo?: Alvo; etapaId?: number; onFechar: () => void; onCriado: (id: number) => void
}) {
  const abertas = op.etapas.filter((e) => e.tipo === 'aberta')
  const [alvo, setAlvo] = useState<Alvo | null>(alvoInicial ?? null)
  const [busca, setBusca] = useState('')
  const [achados, setAchados] = useState<Alvo[]>([])
  const [titulo, setTitulo] = useState('')
  const [valor, setValor] = useState('')
  const [previsao, setPrevisao] = useState('')
  const [etapa, setEtapa] = useState(String(etapaId ?? abertas[0]?.id ?? ''))
  const [origem, setOrigem] = useState(alvoInicial?.tipo === 'lead' ? 'OpenBot' : alvoInicial ? 'Cliente da carteira' : '')
  const [dono, setDono] = useState(String(op.eu))
  const [erro, setErro] = useState('')
  const [ocupado, setOcupado] = useState(false)
  useFecharComEsc(onFechar, ocupado)

  useEffect(() => {
    if (alvo || busca.trim().length < 2) return
    let vivo = true
    const t = setTimeout(() => {
      api.get<{ clientes: { codigo: number; nome: string; cidade_uf: string | null; documento: string | null }[]; leads: { id: number; nome: string; cidade: string | null; uf: string | null }[] }>(
        `/busca?q=${encodeURIComponent(busca.trim())}`)
        .then((r) => {
          if (!vivo) return
          setAchados([
            ...r.clientes.map((c) => ({ tipo: 'cliente' as const, id: c.codigo, nome: c.nome, sub: [`Cód. ${c.codigo}`, c.documento, c.cidade_uf].filter(Boolean).join(' · ') })),
            ...r.leads.map((l) => ({ tipo: 'lead' as const, id: l.id, nome: l.nome, sub: ['Lead', l.cidade && `${l.cidade}/${l.uf ?? ''}`].filter(Boolean).join(' · ') })),
          ])
        }).catch(() => { if (vivo) setAchados([]) })
    }, 220)
    return () => { vivo = false; clearTimeout(t) }
  }, [busca, alvo])

  const salvar = async (e: FormEvent) => {
    e.preventDefault()
    if (!alvo) { setErro('Escolha o cliente ou o lead.'); return }
    if (!titulo.trim()) { setErro('Dê um título ao negócio (ex.: o que o cliente quer comprar).'); return }
    const v = num(valor)
    if (Number.isNaN(v) || v < 0) { setErro('Valor inválido.'); return }
    setErro(''); setOcupado(true)
    try {
      const r = await api.post<{ id: number }>('/funil/negocios', {
        titulo: titulo.trim(), [alvo.tipo === 'cliente' ? 'cliente_codigo' : 'lead_id']: alvo.id, valor: v,
        previsao: previsao || null, etapa_id: Number(etapa), origem: origem || null,
        ...(op.gestor && Number(dono) !== op.eu ? { dono_id: Number(dono) } : {}),
      })
      avisar('Negócio criado')
      onCriado(r.id)
    } catch (err) {
      setErro(err instanceof ErroApi ? err.message : 'Não foi possível criar.')
      setOcupado(false)
    }
  }

  return (
    <div className="modal-fundo" role="dialog" aria-modal="true" aria-labelledby="nn-titulo" onClick={() => !ocupado && onFechar()}>
      <form className="modal modal-largo vidro vidro-forte aparecer" onClick={(e) => e.stopPropagation()} onSubmit={salvar}>
        <div className="modal-cabecalho">
          <div><h2 id="nn-titulo">Novo negócio</h2><p className="sub">Só o cliente e o título são obrigatórios.</p></div>
          <button type="button" className="botao botao-texto botao-icone" onClick={onFechar} aria-label="Fechar"><X size={20} /></button>
        </div>
        <div className="campo">
          <label htmlFor="nn-alvo">Cliente ou lead</label>
          {alvo ? (
            <div className="neg-alvo-escolhido">
              {alvo.tipo === 'lead' ? <Target size={16} /> : <Building2 size={16} />}
              <span><b>{alvo.nome}</b>{alvo.sub && <span className="mini"> · {alvo.sub}</span>}</span>
              {!alvoInicial && <button type="button" className="botao botao-texto" onClick={() => { setAlvo(null); setBusca('') }}>Trocar</button>}
            </div>
          ) : (
            <>
              <label className="busca vidro">
                <Search size={16} />
                <input id="nn-alvo" autoFocus value={busca} onChange={(e) => setBusca(e.target.value)} placeholder="Nome, código, CNPJ ou telefone" />
              </label>
              {achados.length > 0 && (
                <ul className="neg-achados">
                  {achados.map((a) => (
                    <li key={`${a.tipo}${a.id}`}><button type="button" onClick={() => { setAlvo(a); setAchados([]) }}>
                      {a.tipo === 'lead' ? <Target size={15} /> : <Building2 size={15} />}
                      <span><b>{a.nome}</b><span className="mini"> · {a.sub}</span></span>
                    </button></li>
                  ))}
                </ul>
              )}
            </>
          )}
        </div>
        <div className="campo">
          <label htmlFor="nn-tit">Título</label>
          <input id="nn-tit" className="entrada" value={titulo} maxLength={150} onChange={(e) => setTitulo(e.target.value)}
            placeholder="Ex.: Coleiras cerâmicas para a extrusora" autoFocus={!!alvoInicial} />
        </div>
        <div className="duas-colunas">
          <div className="campo">
            <label htmlFor="nn-valor">Valor estimado (R$)</label>
            <input id="nn-valor" className="entrada num" inputMode="decimal" value={valor} onChange={(e) => setValor(e.target.value)} placeholder="0,00" />
          </div>
          <div className="campo">
            <label htmlFor="nn-prev">Previsão de fechamento</label>
            <input id="nn-prev" type="date" className="entrada" value={previsao} onChange={(e) => setPrevisao(e.target.value)} />
          </div>
          <div className="campo">
            <label htmlFor="nn-etapa">Etapa</label>
            <select id="nn-etapa" className="entrada" value={etapa} onChange={(e) => setEtapa(e.target.value)}>
              {abertas.map((e) => <option key={e.id} value={e.id}>{e.nome}</option>)}
            </select>
          </div>
          <div className="campo">
            <label htmlFor="nn-origem">Origem</label>
            <select id="nn-origem" className="entrada" value={origem} onChange={(e) => setOrigem(e.target.value)}>
              <option value="">—</option>
              {op.origens.map((o) => <option key={o}>{o}</option>)}
            </select>
          </div>
          {op.gestor && (
            <div className="campo">
              <label htmlFor="nn-dono">Responsável</label>
              <select id="nn-dono" className="entrada" value={dono} onChange={(e) => setDono(e.target.value)}>
                {!op.usuarios.some((u) => u.id === op.eu) && <option value={op.eu}>Eu</option>}
                {op.usuarios.map((u) => <option key={u.id} value={u.id}>{u.nome}</option>)}
              </select>
            </div>
          )}
        </div>
        {erro && <div className="erro-caixa" role="alert"><AlertCircle size={18} />{erro}</div>}
        <div className="modal-botoes">
          <button type="button" className="botao botao-vidro" onClick={onFechar} disabled={ocupado}>Cancelar</button>
          <button className="botao botao-primario" disabled={ocupado}>{ocupado && <Loader2 size={16} className="girando" />} Criar negócio</button>
        </div>
      </form>
    </div>
  )
}

/** Detalhe do negócio: editar, mudar de etapa, ganhar/perder, reabrir, excluir e histórico. */
export function DetalheNegocio({ id, op, onFechar, onMudou }: {
  id: number; op: OpcoesFunil; onFechar: () => void; onMudou: () => void
}) {
  const [n, setN] = useState<Negocio | null>(null)
  const [erro, setErro] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const [fechar, setFechar] = useState<'ganho' | 'perdido' | null>(null)
  const [motivo, setMotivo] = useState('')
  const [obsFim, setObsFim] = useState('')
  const [edit, setEdit] = useState<{ titulo: string; valor: string; previsao: string; origem: string; obs: string; probabilidade: string; dono: string } | null>(null)
  const [confirmarExclusao, setConfirmarExclusao] = useState(false)
  useFecharComEsc(onFechar, ocupado)

  const carregar = (dados?: Negocio) => {
    const aplicar = (x: Negocio) => {
      setN(x)
      setEdit({ titulo: x.titulo, valor: String(x.valor).replace('.', ','), previsao: x.previsao ?? '', origem: x.origem ?? '', obs: x.obs ?? '',
        probabilidade: x.probabilidade_propria ? String(x.probabilidade) : '', dono: String(x.dono_id) })
    }
    if (dados) { aplicar(dados); return }
    api.get<Negocio>(`/funil/negocios/${id}`).then(aplicar).catch((e) => setErro(e instanceof ErroApi ? e.message : 'Não foi possível abrir.'))
  }
  useEffect(() => {
    let vivo = true
    api.get<Negocio>(`/funil/negocios/${id}`)
      .then((x) => {
        if (!vivo) return
        setN(x)
        setEdit({ titulo: x.titulo, valor: String(x.valor).replace('.', ','), previsao: x.previsao ?? '', origem: x.origem ?? '', obs: x.obs ?? '',
          probabilidade: x.probabilidade_propria ? String(x.probabilidade) : '', dono: String(x.dono_id) })
      })
      .catch((e) => { if (vivo) setErro(e instanceof ErroApi ? e.message : 'Não foi possível abrir.') })
    return () => { vivo = false }
  }, [id])

  const acao = async (f: () => Promise<unknown>, msg: string) => {
    setErro(''); setOcupado(true)
    try {
      await f()
      avisar(msg)
      onMudou()
      carregar()
      setFechar(null)
    } catch (e) {
      setErro(e instanceof ErroApi ? e.message : 'Não foi possível salvar.')
    } finally {
      setOcupado(false)
    }
  }

  if (!n || !edit) {
    return (
      <div className="modal-fundo" role="dialog" aria-modal="true" onClick={onFechar}>
        <div className="modal vidro vidro-forte aparecer" onClick={(e) => e.stopPropagation()}>
          {erro ? <div className="erro-caixa"><AlertCircle size={18} />{erro}</div> : <div className="vazio pequeno"><Loader2 className="girando" /></div>}
        </div>
      </div>
    )
  }

  const aberto = n.situacao === 'aberto'
  const abertas = op.etapas.filter((e) => e.tipo === 'aberta')
  const mudou = edit.titulo.trim() !== n.titulo || num(edit.valor) !== Number(n.valor) || edit.previsao !== (n.previsao ?? '')
    || edit.origem !== (n.origem ?? '') || edit.obs.trim() !== (n.obs ?? '') || edit.dono !== String(n.dono_id)
    || edit.probabilidade !== (n.probabilidade_propria ? String(n.probabilidade) : '')
  const salvar = (e: FormEvent) => {
    e.preventDefault()
    const v = num(edit.valor)
    if (Number.isNaN(v) || v < 0) { setErro('Valor inválido.'); return }
    acao(() => api.post(`/funil/negocios/${n.id}`, {
      titulo: edit.titulo.trim(), valor: v, previsao: edit.previsao || null, origem: edit.origem || null, obs: edit.obs.trim() || null,
      probabilidade: edit.probabilidade === '' ? null : Number(edit.probabilidade),
      ...(op.gestor && edit.dono !== String(n.dono_id) ? { dono_id: Number(edit.dono) } : {}),
    }), 'Negócio atualizado')
  }
  const link = linkAlvo(n)
  const parado = tomParado(n.dias_parado)

  return (
    <div className="modal-fundo" role="dialog" aria-modal="true" aria-labelledby="dn-titulo" onClick={() => !ocupado && onFechar()}>
      <form className="modal modal-largo vidro vidro-forte aparecer negocio-detalhe" onClick={(e) => e.stopPropagation()} onSubmit={salvar}>
        <div className="modal-cabecalho">
          <div>
            <h2 id="dn-titulo">{n.titulo}</h2>
            <p className="sub">
              {link ? <Link to={link} className="neg-link">{n.alvo === 'lead' ? <Target size={13} /> : <Building2 size={13} />} {n.alvo_nome} <ExternalLink size={12} /></Link> : n.alvo_nome}
              {' · '}{n.dono}
            </p>
          </div>
          <button type="button" className="botao botao-texto botao-icone" onClick={onFechar} aria-label="Fechar"><X size={20} /></button>
        </div>

        <div className="neg-estado">
          {aberto ? (
            <>
              <label className="neg-etapa">
                <span className="mini">Etapa</span>
                <select className="entrada" value={n.etapa_id} disabled={ocupado}
                  onChange={(e) => acao(() => api.post(`/funil/negocios/${n.id}/mover`, { etapa_id: Number(e.target.value) }), 'Etapa alterada')}>
                  {abertas.map((e) => <option key={e.id} value={e.id}>{e.nome} ({e.probabilidade}%)</option>)}
                </select>
              </label>
              <span className={`tag ${parado ? `tag-${parado}` : ''}`}>{n.dias_parado === 0 ? 'Mudou de etapa hoje' : `${n.dias_parado} dia${n.dias_parado === 1 ? '' : 's'} nesta etapa`}</span>
              <span className="neg-fechar">
                <button type="button" className="botao botao-sutil neg-ganho" onClick={() => { setFechar('ganho'); setObsFim('') }} disabled={ocupado}><ThumbsUp size={15} /> Ganho</button>
                <button type="button" className="botao botao-sutil neg-perda" onClick={() => { setFechar('perdido'); setMotivo(''); setObsFim('') }} disabled={ocupado}><ThumbsDown size={15} /> Perdido</button>
              </span>
            </>
          ) : (
            <>
              <span className={`tag tag-${n.situacao === 'ganho' ? 'verde' : 'vermelho'}`}>
                {n.situacao === 'ganho' ? 'Ganho' : 'Perdido'} em {dataBr(n.fechado_em)}
              </span>
              {n.motivo_perda && <span className="sub">Motivo: <b>{n.motivo_perda}</b>{n.motivo_perda_obs ? ` · ${n.motivo_perda_obs}` : ''}</span>}
              <button type="button" className="botao botao-sutil" disabled={ocupado}
                onClick={() => acao(() => api.post(`/funil/negocios/${n.id}/reabrir`, {}), 'Negócio reaberto')}><RotateCcw size={15} /> Reabrir</button>
            </>
          )}
        </div>

        {fechar && (
          <div className={`neg-fechamento ${fechar}`}>
            <b>{fechar === 'ganho' ? 'Marcar como ganho' : 'Por que perdemos?'}</b>
            {fechar === 'perdido' && (
              <div className="pilulas">
                {op.motivos_perda.map((m) => (
                  <button type="button" key={m} className={`pilula ${motivo === m ? 'ativa' : ''}`} aria-pressed={motivo === m} onClick={() => setMotivo(m)}>{m}</button>
                ))}
              </div>
            )}
            <textarea className="entrada area" rows={2} maxLength={1000} value={obsFim} onChange={(e) => setObsFim(e.target.value)}
              placeholder={fechar === 'ganho' ? 'Observação (opcional): nº do pedido, condições…' : motivo === 'Outro' ? 'Explique o motivo (obrigatório)' : 'Detalhe (opcional)'} />
            <div className="modal-botoes">
              <button type="button" className="botao botao-vidro" onClick={() => setFechar(null)} disabled={ocupado}>Voltar</button>
              <button type="button" className="botao botao-primario" disabled={ocupado || (fechar === 'perdido' && !motivo)}
                onClick={() => acao(() => api.post(`/funil/negocios/${n.id}/fechar`, { resultado: fechar, motivo: fechar === 'perdido' ? motivo : null, obs: obsFim.trim() || null }),
                  fechar === 'ganho' ? 'Negócio ganho' : 'Negócio marcado como perdido')}>
                {ocupado && <Loader2 size={16} className="girando" />} Confirmar
              </button>
            </div>
          </div>
        )}

        <div className="duas-colunas">
          <div className="campo largo-2">
            <label htmlFor="dn-tit">Título</label>
            <input id="dn-tit" className="entrada" value={edit.titulo} maxLength={150} onChange={(e) => setEdit({ ...edit, titulo: e.target.value })} />
          </div>
          <div className="campo">
            <label htmlFor="dn-valor">Valor (R$)</label>
            <input id="dn-valor" className="entrada num" inputMode="decimal" value={edit.valor} onChange={(e) => setEdit({ ...edit, valor: e.target.value })} />
          </div>
          <div className="campo">
            <label htmlFor="dn-prev">Previsão de fechamento</label>
            <input id="dn-prev" type="date" className="entrada" value={edit.previsao} onChange={(e) => setEdit({ ...edit, previsao: e.target.value })} />
            {n.previsao_vencida && <span className="mini texto-alerta">A previsão já passou.</span>}
          </div>
          <div className="campo">
            <label htmlFor="dn-prob">Probabilidade (%)</label>
            <input id="dn-prob" className="entrada num" inputMode="numeric" value={edit.probabilidade} maxLength={3}
              placeholder={`${op.etapas.find((e) => e.id === n.etapa_id)?.probabilidade ?? n.probabilidade} (da etapa)`}
              onChange={(e) => setEdit({ ...edit, probabilidade: e.target.value.replace(/\D/g, '') })} />
          </div>
          <div className="campo">
            <label htmlFor="dn-origem">Origem</label>
            <select id="dn-origem" className="entrada" value={edit.origem} onChange={(e) => setEdit({ ...edit, origem: e.target.value })}>
              <option value="">—</option>
              {op.origens.map((o) => <option key={o}>{o}</option>)}
            </select>
          </div>
          {op.gestor && (
            <div className="campo">
              <label htmlFor="dn-dono">Responsável</label>
              <select id="dn-dono" className="entrada" value={edit.dono} onChange={(e) => setEdit({ ...edit, dono: e.target.value })}>
                {!op.usuarios.some((u) => String(u.id) === edit.dono) && <option value={edit.dono}>{n.dono}</option>}
                {op.usuarios.map((u) => <option key={u.id} value={u.id}>{u.nome}</option>)}
              </select>
            </div>
          )}
          <div className="campo largo-2">
            <label htmlFor="dn-obs">Observações</label>
            <textarea id="dn-obs" className="entrada area" rows={3} maxLength={4000} value={edit.obs} onChange={(e) => setEdit({ ...edit, obs: e.target.value })} />
          </div>
        </div>

        {erro && <div className="erro-caixa" role="alert"><AlertCircle size={18} />{erro}</div>}
        <div className="modal-botoes neg-botoes">
          {confirmarExclusao ? (
            <span className="neg-excluir-confirma">
              <span className="mini">Excluir de vez? (se não vai acontecer, prefira “Perdido”)</span>
              <button type="button" className="botao botao-sutil perigo" disabled={ocupado}
                onClick={() => acao(async () => { await api.post(`/funil/negocios/${n.id}/excluir`, {}); onFechar() }, 'Negócio excluído')}>Excluir</button>
              <button type="button" className="botao botao-texto" onClick={() => setConfirmarExclusao(false)}>Não</button>
            </span>
          ) : (
            <button type="button" className="botao botao-texto botao-icone" title="Excluir negócio" aria-label="Excluir negócio" onClick={() => setConfirmarExclusao(true)}><Trash2 size={16} /></button>
          )}
          <button type="button" className="botao botao-vidro" onClick={onFechar} disabled={ocupado}>Fechar</button>
          <button className="botao botao-primario" disabled={ocupado || !mudou}>{ocupado && <Loader2 size={16} className="girando" />} Salvar</button>
        </div>

        {(n.historico?.length ?? 0) > 0 && (
          <details className="neg-historico">
            <summary>Histórico ({n.historico!.length})</summary>
            <ul>
              {n.historico!.map((h, i) => (
                <li key={i}><span className="mini">{new Date(h.em).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', year: '2-digit', hour: '2-digit', minute: '2-digit' })}</span>
                  {' '}<b>{h.autor}</b> · {EVENTOS[h.evento] ?? h.evento}{h.detalhe ? ` ${h.detalhe}` : ''}</li>
              ))}
            </ul>
          </details>
        )}
      </form>
    </div>
  )
}

/** Cartão "Negócios" na ficha do cliente / do lead. */
export function NegociosDaFicha({ alvo }: { alvo: Alvo }) {
  const [op, setOp] = useState<OpcoesFunil | null>(null)
  const [lista, setLista] = useState<Negocio[] | null>(null)
  const [novo, setNovo] = useState(false)
  const [aberto, setAberto] = useState<number | null>(null)
  const [versao, setVersao] = useState(0)
  useEffect(() => {
    let vivo = true
    const filtro = alvo.tipo === 'cliente' ? `cliente_codigo=${alvo.id}` : `lead_id=${alvo.id}`
    Promise.all([api.get<OpcoesFunil>('/funil/opcoes'), api.get<Negocio[]>(`/funil/negocios?situacao=todos&${filtro}`)])
      .then(([o, l]) => { if (vivo) { setOp(o); setLista(l) } })
      .catch(() => { if (vivo) { setOp(null); setLista(null) } })
    return () => { vivo = false }
  }, [alvo.tipo, alvo.id, versao])
  if (!op || !lista) return null   // sem a tela do funil (ou banco sem a migração 033): o cartão não aparece
  const abertos = lista.filter((n) => n.situacao === 'aberto')
  return (
    <section className="cartao vidro negocios-ficha">
      <div className="negocios-ficha-topo">
        <h2>Negócios</h2>
        <button type="button" className="botao botao-sutil" onClick={() => setNovo(true)}>Novo negócio</button>
      </div>
      {lista.length === 0 ? <p className="sub">Nenhum negócio ainda.</p> : (
        <ul className="negocios-ficha-lista">
          {lista.slice(0, 6).map((n) => (
            <li key={n.id}><button type="button" onClick={() => setAberto(n.id)}>
              <span><b>{n.titulo}</b><span className="mini"> · {n.situacao === 'aberto' ? n.etapa : n.situacao === 'ganho' ? 'Ganho' : `Perdido (${n.motivo_perda})`}{n.dono ? ` · ${n.dono}` : ''}</span></span>
              <b className="num">{moeda(Number(n.valor), true)}</b>
            </button></li>
          ))}
        </ul>
      )}
      {abertos.length > 0 && <p className="mini">{abertos.length} em aberto · {moeda(abertos.reduce((s, n) => s + Number(n.valor), 0), true)}</p>}
      {novo && <NovoNegocio op={op} alvo={alvo} onFechar={() => setNovo(false)} onCriado={() => { setNovo(false); setVersao((v) => v + 1) }} />}
      {aberto && <DetalheNegocio id={aberto} op={op} onFechar={() => setAberto(null)} onMudou={() => setVersao((v) => v + 1)} />}
    </section>
  )
}
