import {
  AlertCircle, ArrowLeft, Building2, ChevronDown, FileText, Loader2, Mail,
  NotebookPen, Phone, RefreshCw, ShoppingBag, TriangleAlert,
} from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { api, ErroApi, type Ficha as DadosFicha } from '../api'
import { avisar } from '../componentes/Aviso'
import { CartaoSpc } from '../componentes/CartaoSpc'
import { NegociosDaFicha } from '../componentes/Negocio'
import { AnexosDaFicha, PessoasDaFicha } from '../componentes/PessoasAnexos'
import { IconeWhatsApp } from '../componentes/IconeWhatsApp'
import { IndicacoesOpenBot } from '../componentes/Leads'
import { LinhaDoTempo } from '../componentes/LinhaDoTempo'
import { RegistrarContato } from '../componentes/RegistrarContato'
import { diasTexto, linkWhatsApp, Prioridade, Tag } from '../componentes/Pecas'
import { dataCurta, moeda } from '../formato'
import { useSessao } from '../sessao'

const ORIGEM: Record<string, string> = { Vendedor: 'vendedor (no CRM)', Receita: 'Receita (OpenCNPJ)', SPC: 'SPC' }
const RAMOS: Record<string, string> = { geral: 'Geral', plastico: 'Indústria plástica', borracha: 'Indústria da borracha', alimenticio: 'Indústria alimentícia' }


export function Ficha() {
  const { codigo } = useParams()
  const navegar = useNavigate()
  const [f, setF] = useState<DadosFicha | null>(null)
  const [erro, setErro] = useState('')
  const [registrar, setRegistrar] = useState(false)
  const { usuario } = useSessao()
  const gestor = usuario?.perfil === 'gestor'

  const carregar = useCallback(() => {
    setErro('')
    api.get<DadosFicha>(`/clientes/${Number(codigo)}`)
      .then(setF)
      .catch((e) => setErro(e instanceof ErroApi ? e.message : 'Não foi possível abrir o cliente.'))
  }, [codigo])
  useEffect(() => { setF(null); carregar() }, [carregar])

  const voltar = () => (window.history.length > 1 ? navegar(-1) : navegar('/carteira'))

  if (erro) {
    return (
      <div className="aparecer">
        <button className="botao botao-texto" onClick={voltar}><ArrowLeft size={16} /> Voltar</button>
        <div className="cartao vidro estado-erro">
          <AlertCircle size={22} /><div><b>Não foi possível abrir o cliente</b><p className="sub">{erro}</p></div>
          <button className="botao botao-vidro" onClick={carregar}><RefreshCw size={16} /> Tentar de novo</button>
        </div>
      </div>
    )
  }
  if (!f) return <div className="vazio"><Loader2 className="girando" /></div>

  const c = f.cliente
  const zap = linkWhatsApp(c.telefone)
  return (
    <div className="ficha aparecer">
      <button className="botao botao-texto voltar" onClick={voltar}><ArrowLeft size={16} /> Voltar</button>

      <section className="cartao vidro ficha-topo">
        <div className="ficha-titulo">
          <h1>{c.nome}</h1>
          <p className="sub">
            Cód. ERP {c.codigo} · {c.tipo_doc} {c.documento || ''} · {c.vendedor ? `Vendedor: ${c.vendedor}` : 'Oportunidade (sem vendedor)'}
          </p>
          <div className="linha-tags">
            {c.retorno_vencido && <span className="tag tag-laranja">Retorno hoje</span>}
            {c.etiquetas.map((e) => <Tag key={e.texto} e={e} />)}
          </div>
          {gestor && (
            <label className="categoria-cliente mini">Ramo:
              <select className="entrada" value={c.categoria_manual ?? ''} aria-label="Ramo do cliente"
                onChange={async (e) => {
                  try {
                    await api.post(`/clientes/${c.codigo}/categoria`, { categoria: e.target.value || null })
                    avisar('Ramo do cliente alterado')
                    carregar()
                  } catch (err) { avisar(err instanceof ErroApi ? err.message : 'Não foi possível alterar.', true) }
                }}>
                <option value="">Automático ({RAMOS[c.categoria_auto ?? 'geral'] ?? 'Geral'}, pelo CNAE)</option>
                {Object.entries(RAMOS).map(([k, n]) => <option key={k} value={k}>{n}</option>)}
              </select>
            </label>
          )}
          <div className="acoes-rapidas">
            {c.telefone && <a className="botao botao-vidro" href={`tel:${c.telefone.replace(/[^\d+]/g, '')}`}><Phone size={16} /> Ligar</a>}
            {zap && <a className="botao botao-whatsapp" href={zap} target="_blank" rel="noopener noreferrer" title="Abrir a conversa no WhatsApp"><IconeWhatsApp size={17} /> WhatsApp</a>}
            {c.email && <a className="botao botao-vidro" href={`mailto:${c.email}`}><Mail size={16} /> E-mail</a>}
            {f.acesso.pode && (
              <button className="botao botao-primario" onClick={() => setRegistrar(true)}><NotebookPen size={16} /> Registrar contato</button>
            )}
          </div>
          {!f.acesso.pode && f.acesso.motivo && <div className="aviso-caixa"><AlertCircle size={18} />{f.acesso.motivo}</div>}
        </div>
        <div className="ficha-prioridade">
          <Prioridade valor={c.prioridade} motivo={c.motivo_prioridade} grande />
          <span className="rotulo">Prioridade</span>
          {c.motivo_prioridade && <span className="mini centro">{c.motivo_prioridade}</span>}
        </div>
      </section>

      <div className="ficha-grade">
        <div className="coluna-ficha">
          <IndicacoesOpenBot lista={f.indicacoes ?? []} />
          <section className="cartao vidro">
            <h2><Building2 size={18} /> Dados do cadastro</h2>
            <dl className="campos">
              <Campo nome="Telefone" valor={c.telefone} />
              <Campo nome="E-mail" valor={c.email} />
              <Campo nome="Status" valor={c.status} />
              <Campo nome="Cliente desde" valor={c.cadastrado_em ? dataCurta(c.cadastrado_em) + `/${c.cadastrado_em.slice(0, 4)}` : null} />
              <Campo nome="Última compra" valor={c.ultima_compra ? `${dataCurta(c.ultima_compra)}/${c.ultima_compra.slice(0, 4)} (${diasTexto(c.dias_sem_comprar)})` : 'nenhuma nos últimos 2 anos'} />
              <Campo nome="Comprou em 12 meses" valor={`${moeda(c.valor_12m)} em ${c.compras_12m} nota(s)`} />
              <Campo nome="Próximo contato" valor={c.proximo_contato ? dataCurta(c.proximo_contato) : null} />
              <Campo nome="Vendedor anterior" valor={c.vendedor_anterior} />
              <Campo nome="Contato alterado por" valor={ORIGEM[c.contato_origem ?? ''] ?? 'cadastro ERP'} />
            </dl>
            <p className="mini">Origem da carteira: {c.motivo_atribuicao || '—'}</p>
            {c.problemas.map((p) => <div key={p} className="alerta alerta-laranja"><TriangleAlert size={16} />{p}</div>)}
            {c.alertas.map((a) => (
              <div key={a} className={`alerta ${/recuperação|inválido/.test(a) ? 'alerta-vermelho' : 'alerta-cinza'}`}>
                <TriangleAlert size={16} />{a}
              </div>
            ))}
          </section>

          <PessoasDaFicha tipo="clientes" id={c.codigo} />

          <section className="cartao vidro">
            <h2><ShoppingBag size={18} /> Compras</h2>
            {f.em_aberto.length > 0 && (
              <>
                <span className="rotulo">Em aberto</span>
                <ul className="em-aberto">
                  {f.em_aberto.map((d) => (
                    <li key={d.id} className="vidro-sutil">
                      <FileText size={16} />
                      <span>{d.tipo === 'pedido' ? 'Pedido' : 'Orçamento'} <b>{d.numero}</b> · {dataCurta(d.emitido_em)}</span>
                      <b className="num">{moeda(d.valor_total, true)}</b>
                    </li>
                  ))}
                </ul>
              </>
            )}
            <span className="rotulo">Últimas compras</span>
            {f.compras.length === 0 ? <p className="sub">Nenhuma compra (nota faturada) nos últimos 2 anos.</p> : (
              <ul className="compras">
                {f.compras.map((d) => (
                  <li key={d.id}>
                    <details className="vidro-sutil">
                      <summary>
                        <span><b>{dataCurta(d.emitido_em)}/{d.emitido_em.slice(0, 4)}</b> · Nota {d.numero}</span>
                        <span className="linha"><b className="num">{moeda(d.valor_total, true)}</b><ChevronDown size={16} className="abre" /></span>
                      </summary>
                      <table className="tabela">
                        <thead><tr><th>Produto</th><th className="dir">Qtd.</th><th className="dir">Valor</th></tr></thead>
                        <tbody>
                          {d.itens.map((i, n) => (
                            <tr key={n}><td>{i.descricao}<span className="mini"> · {i.produto}</span></td>
                              <td className="dir num">{Number(i.quantidade).toLocaleString('pt-BR')}</td>
                              <td className="dir num">{moeda(i.valor_total, true)}</td></tr>
                          ))}
                        </tbody>
                      </table>
                    </details>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="cartao vidro cartao-linha-do-tempo">
            <LinhaDoTempo codigo={c.codigo} contatos={f.historico} acaoContato={f.acesso.pode
              ? <button className="botao botao-sutil" onClick={() => setRegistrar(true)}><NotebookPen size={15} /> Registrar contato</button>
              : null} />
          </section>
        </div>

        <div className="coluna-ficha">
          <NegociosDaFicha alvo={{ tipo: 'cliente', id: c.codigo, nome: c.nome }} />
          <AnexosDaFicha tipo="clientes" id={c.codigo} />
          {c.tipo_doc === 'CNPJ' && <CartaoReceita f={f} aoUsar={carregar} />}
          {(c.tipo_doc === 'CPF' || c.tipo_doc === 'CNPJ') && <CartaoSpc caminho={`/clientes/${c.codigo}/spc`} nome={c.nome} />}
        </div>
      </div>

      {registrar && (
        <RegistrarContato cliente={{ codigo: c.codigo, nome: c.nome, telefone: c.telefone, email: c.email }}
          marca={f.acesso.marca} campanhas={f.campanhas} onFechar={() => setRegistrar(false)}
          onSalvo={(msg) => { setRegistrar(false); avisar(msg); carregar() }} />
      )}
    </div>
  )
}

function Campo({ nome, valor }: { nome: string; valor: string | null }) {
  return <div><dt>{nome}</dt><dd>{valor || '—'}</dd></div>
}

function CartaoReceita({ f, aoUsar }: { f: DadosFicha; aoUsar: () => void }) {
  const c = f.cliente
  const [email, setEmail] = useState(true)
  const [tel, setTel] = useState(true)
  const [ocupado, setOcupado] = useState(false)
  const irregular = c.situacao_receita && c.situacao_receita.toLowerCase() !== 'ativa'
  const usar = async () => {
    setOcupado(true)
    try {
      await api.post(`/clientes/${c.codigo}/usar-receita`, { email: email && !!c.email_receita, telefone: tel && !!c.telefone_receita })
      avisar('Contato atualizado com os dados da Receita')
      aoUsar()
    } catch (e) {
      avisar(e instanceof ErroApi ? e.message : 'Não foi possível atualizar.', true)
    } finally {
      setOcupado(false)
    }
  }
  return (
    <section className="cartao vidro">
      <h2><Building2 size={18} /> Receita Federal</h2>
      {!c.situacao_receita && !c.cnae ? <p className="sub">Ainda não consultado na Receita.</p> : (
        <dl className="campos uma-coluna">
          <Campo nome="Situação cadastral" valor={c.situacao_receita} />
          <Campo nome="Atividade principal (CNAE)" valor={c.cnae} />
          <Campo nome="Cidade" valor={c.cidade_uf} />
        </dl>
      )}
      {irregular && <div className="alerta alerta-vermelho"><TriangleAlert size={16} />Situação irregular na Receita: confira antes de vender.</div>}
      {(c.socios?.length ?? 0) > 0 && (
        <div className="caixa-socios vidro-sutil">
          <span className="rotulo">{c.socios!.length === 1 ? 'Responsável' : 'Sócios'}</span>
          {c.socios!.map((s) => <span key={s.nome}><b>{s.nome}</b> <span className="mini">· {s.qualificacao}</span></span>)}
        </div>
      )}
      {(c.email_receita || c.telefone_receita) && (
        <div className="sugestao">
          <b>Contato diferente na Receita</b>
          <span className="mini">Confira e use se estiver certo: o cadastro do cliente é atualizado.</span>
          {c.telefone_receita && (
            <label className="marcar"><input type="checkbox" checked={tel} onChange={(e) => setTel(e.target.checked)} /> Telefone: <b>{c.telefone_receita}</b></label>
          )}
          {c.email_receita && (
            <label className="marcar"><input type="checkbox" checked={email} onChange={(e) => setEmail(e.target.checked)} /> E-mail: <b>{c.email_receita}</b></label>
          )}
          {f.acesso.pode && (
            <button className="botao botao-primario" disabled={ocupado || !((email && c.email_receita) || (tel && c.telefone_receita))} onClick={usar}>
              {ocupado ? <Loader2 size={16} className="girando" /> : null} Usar este contato
            </button>
          )}
        </div>
      )}
    </section>
  )
}
