import {
  ArrowRight, Check, CircleAlert, Clock3, PencilLine, Star, TrendingDown, TrendingUp,
} from 'lucide-react'
import { useEffect, useMemo, useRef, useState, type CSSProperties } from 'react'
import { Link } from 'react-router-dom'
import { api, ErroApi } from '../api'
import { avisar } from '../componentes/Aviso'
import { MinhasTarefas } from '../componentes/MinhasTarefas'
import { NumeroAnimado } from '../componentes/NumeroAnimado'
import { moeda, nomeMes, nomeProprio, pct } from '../formato'
import { linkAlvo, tomParado, type Negocio } from '../funil'
import { useSessao } from '../sessao'
import { telasDo, TELAS_COM_CLIENTE, type Tela } from '../telas'

/** O que a Home usa do /api/painel (o mesmo do Dashboard). */
interface Painel {
  mes: string; meta: number | null; realizado: number; projecao: number | null
  dias_uteis: number; dias_passados: number; por_dia_necessario: number | null
  pedidos_em_aberto: { qtd: number; valor: number }
}
type Carga<T> = T | 'carregando' | 'erro'

function saudacao(h: number) {
  return h < 12 ? 'Bom dia' : h < 18 ? 'Boa tarde' : 'Boa noite'
}

/**
 * Home "Meu dia": a tela de entrada. Em cima, a meta do mês (vendido × meta, com o ritmo esperado até hoje);
 * embaixo, a agenda (tarefas e retornos) e, ao lado, os negócios abertos que pedem atenção e o acesso rápido
 * às telas favoritas. Cada bloco só aparece para quem tem a tela de onde ele vem; o vendedor vê os números
 * dele e o gestor, os da equipe (quem decide é o banco). O logo do menu volta para cá.
 */
export function Inicio() {
  const { usuario } = useSessao()
  const telas = useMemo(() => usuario?.telas ?? [], [usuario?.telas])
  const tem = (k: string) => telas.includes(k)
  const gestor = usuario?.perfil === 'gestor'
  const [painel, setPainel] = useState<Carga<Painel>>('carregando')
  const [negocios, setNegocios] = useState<Carga<Negocio[]>>('carregando')

  useEffect(() => {
    let vivo = true
    if (telas.includes('dashboard')) {
      api.get<Painel>('/painel').then((x) => vivo && setPainel(x)).catch(() => vivo && setPainel('erro'))
    }
    if (telas.includes('funil')) {
      api.get<Negocio[]>('/funil/negocios?situacao=aberto').then((x) => vivo && setNegocios(x)).catch(() => vivo && setNegocios('erro'))
    }
    return () => { vivo = false }
  }, [telas])

  const [agora] = useState(() => new Date())
  const primeiroNome = usuario ? nomeProprio(usuario.nome).split(' ')[0] : ''
  const dataLonga = agora.toLocaleDateString('pt-BR', { weekday: 'long', day: 'numeric', month: 'long' })
  const p = typeof painel === 'object' ? painel : null
  const restam = p ? Math.max(0, p.dias_uteis - p.dias_passados) : null
  const comAgenda = telas.some((t) => TELAS_COM_CLIENTE.includes(t))

  return (
    <div className="inicio">
      <header className="inicio-topo">
        <p className="inicio-data">{dataLonga[0]!.toUpperCase() + dataLonga.slice(1)}</p>
        <h1>{saudacao(agora.getHours())}{primeiroNome ? `, ${primeiroNome}` : ''}</h1>
        <p className="sub">
          {restam == null ? 'Aqui está o seu dia.'
            : restam === 0 ? 'Último dia útil do mês.'
              : `${restam === 1 ? 'Falta 1 dia útil' : `Faltam ${restam} dias úteis`} para fechar ${nomeMes(p!.mes.slice(0, 7)).split(' ')[0]}.`}
        </p>
      </header>

      {tem('dashboard') && <CartaoMeta painel={painel} gestor={gestor} />}

      <div className={`inicio-grade ${comAgenda ? '' : 'sem-agenda'}`}>
        {comAgenda && <div className="inicio-principal"><MinhasTarefas /></div>}
        <div className="inicio-lado">
          {tem('funil') && <CartaoNegocios negocios={negocios} gestor={gestor} />}
          <AcessoRapido telas={telasDo(telas)} />
        </div>
      </div>
    </div>
  )
}

/* ================================================================ meta do mês */

function CartaoMeta({ painel, gestor }: { painel: Carga<Painel>; gestor: boolean }) {
  if (painel === 'erro') return null
  if (painel === 'carregando') {
    return <section className="cartao inicio-meta" aria-busy="true" aria-label="Meta do mês"><div className="esqueleto-meta" aria-hidden="true"><i /><i /><i /></div></section>
  }
  const p = painel
  const mes = nomeMes(p.mes.slice(0, 7)).split(' ')[0]
  const feito = p.meta ? (p.realizado / p.meta) * 100 : null
  const esperado = p.dias_uteis ? (Math.min(p.dias_passados, p.dias_uteis) / p.dias_uteis) * 100 : null
  const batida = feito != null && feito >= 100
  const noRitmo = feito != null && esperado != null && feito >= esperado
  const ritmo = feito == null ? null
    : batida ? { tom: 'verde', icone: <Check size={14} strokeWidth={2.5} />, texto: 'Meta batida' }
      : noRitmo ? { tom: 'verde', icone: <TrendingUp size={14} />, texto: 'No ritmo da meta' }
        : { tom: 'laranja', icone: <TrendingDown size={14} />, texto: 'Abaixo do ritmo' }
  const descricao = feito == null ? '' : `Vendido ${pct(feito)} da meta; esperado até hoje: ${pct(esperado)}.`

  return (
    <section className="cartao inicio-meta" aria-labelledby="meta-titulo">
      <div className="inicio-meta-principal">
        <div className="inicio-cartao-topo">
          <h2 id="meta-titulo">Meta de {mes}{gestor ? ' · equipe' : ''}</h2>
          <Link to="/painel" className="inicio-link">Dashboard <ArrowRight size={14} /></Link>
        </div>
        <p className="inicio-meta-rotulo">{gestor ? 'Vendido pela equipe' : 'Você vendeu'}</p>
        <p className="inicio-meta-valor"><NumeroAnimado valor={p.realizado} formatar={(v) => moeda(v)} /></p>
        {p.meta ? (
          <>
            <p className="sub inicio-meta-de">
              <span>de <b className="num">{moeda(p.meta)}</b> · <b className="num">{pct(feito)}</b> da meta</span>
              {ritmo && <span className={`inicio-ritmo ${ritmo.tom}`}>{ritmo.icone}{ritmo.texto}</span>}
            </p>
            <div className="meta-medidor" role="img" aria-label={descricao} title={descricao}>
              <span className="meta-medidor-trilho" />
              <span className="meta-medidor-feito" style={{ '--v': `${Math.min(feito!, 100)}%` } as CSSProperties} />
              {esperado != null && esperado > 0 && esperado < 100 && (
                <span className="meta-medidor-esperado" style={{ left: `${esperado}%` }} />
              )}
            </div>
            <p className="mini inicio-meta-legenda">
              <span className="legenda-esperado" aria-hidden="true" /> Esperado até hoje: <b className="num">{pct(esperado)}</b>
              <span className="inicio-meta-dias">{p.dias_passados} de {p.dias_uteis} dias úteis</span>
            </p>
          </>
        ) : (
          <p className="sub inicio-meta-de">
            Meta de {mes} ainda não definida.{gestor && <> <Link to="/metas">Definir metas</Link></>}
          </p>
        )}
      </div>

      <dl className="inicio-meta-numeros">
        <div>
          <dt>Projeção do mês</dt>
          <dd className="num">{moeda(p.projecao)}</dd>
          <span className="mini">no ritmo atual</span>
        </div>
        <div>
          <dt>{batida ? 'Acima da meta' : 'Falta por dia útil'}</dt>
          <dd className="num">{batida ? moeda(p.realizado - (p.meta ?? 0)) : moeda(p.por_dia_necessario)}</dd>
          <span className="mini">{batida ? 'até agora' : 'para bater a meta'}</span>
        </div>
        <div>
          <dt>Pedidos em aberto</dt>
          <dd className="num">{moeda(p.pedidos_em_aberto?.valor ?? 0)}</dd>
          <span className="mini">{p.pedidos_em_aberto?.qtd ?? 0} {p.pedidos_em_aberto?.qtd === 1 ? 'pedido' : 'pedidos'}</span>
        </div>
      </dl>
    </section>
  )
}

/* ================================================================ negócios abertos */

function CartaoNegocios({ negocios, gestor }: { negocios: Carga<Negocio[]>; gestor: boolean }) {
  if (negocios === 'erro') return null
  const lista = Array.isArray(negocios) ? negocios : []
  const total = lista.reduce((s, n) => s + (n.valor || 0), 0)
  const ponderado = lista.reduce((s, n) => s + ((n.valor || 0) * (n.probabilidade || 0)) / 100, 0)
  const atencao = lista
    .filter((n) => n.dias_parado >= 7 || n.previsao_vencida)
    .sort((a, b) => Number(b.previsao_vencida) - Number(a.previsao_vencida) || b.dias_parado - a.dias_parado)
    .slice(0, 4)

  return (
    <section className="cartao inicio-negocios" aria-labelledby="neg-titulo" aria-busy={negocios === 'carregando'}>
      <div className="inicio-cartao-topo">
        <h2 id="neg-titulo">{gestor ? 'Negócios da equipe' : 'Seus negócios'}</h2>
        <Link to="/funil" className="inicio-link">Funil <ArrowRight size={14} /></Link>
      </div>
      {negocios === 'carregando' ? <div className="esqueleto-linhas" aria-hidden="true"><i /><i /></div> : (
        <>
          <dl className="inicio-negocios-numeros">
            <div><dt>Abertos</dt><dd className="num">{lista.length}</dd></div>
            <div><dt>Em negociação</dt><dd className="num">{moeda(total)}</dd></div>
            <div><dt>Previsão ponderada</dt><dd className="num">{moeda(ponderado)}</dd></div>
          </dl>
          <h3 className="inicio-subtitulo">Pedem atenção</h3>
          {atencao.length === 0 ? (
            <p className="sub inicio-tudo-ok"><Check size={15} /> Nenhum negócio parado há 7 dias ou mais.</p>
          ) : (
            <ul className="inicio-atencao">
              {atencao.map((n) => {
                const para = linkAlvo(n)
                const tom = n.previsao_vencida ? 'vermelho' : tomParado(n.dias_parado)
                const corpo = (
                  <>
                    <span className="inicio-atencao-texto">
                      <b>{n.titulo}</b>
                      <span className="mini">{n.alvo_nome} · {n.etapa}</span>
                    </span>
                    <span className={`inicio-dias ${tom}`}>
                      {n.previsao_vencida ? <><CircleAlert size={13} /> Previsão vencida</> : <><Clock3 size={13} /> {n.dias_parado} dias</>}
                    </span>
                  </>
                )
                return <li key={n.id}>{para ? <Link to={para}>{corpo}</Link> : <div>{corpo}</div>}</li>
              })}
            </ul>
          )}
        </>
      )}
    </section>
  )
}

/* ================================================================ acesso rápido (favoritos, migração 027) */

function AcessoRapido({ telas }: { telas: Tela[] }) {
  const [favoritos, setFavoritos] = useState<string[]>([])
  const [podeFavoritar, setPodeFavoritar] = useState(false)
  const [editando, setEditando] = useState(false)
  const gravando = useRef(0)

  useEffect(() => {
    api.get<{ favoritos: string[]; disponivel: boolean }>('/sessao/atalhos')
      .then((r) => { setFavoritos(r.favoritos); setPodeFavoritar(r.disponivel) })
      .catch(() => setPodeFavoritar(false))
  }, [])

  const alternar = async (chave: string) => {
    const antes = favoritos
    const depois = antes.includes(chave) ? antes.filter((c) => c !== chave) : [...antes, chave]
    setFavoritos(depois)
    const vez = ++gravando.current
    try {
      const r = await api.post<{ favoritos: string[] }>('/sessao/atalhos', { telas: depois })
      if (vez === gravando.current) setFavoritos(r.favoritos)
    } catch (e) {
      if (vez === gravando.current) setFavoritos(antes)
      avisar(e instanceof ErroApi ? e.message : 'Não foi possível salvar o favorito.', true)
    }
  }

  if (!telas.length) {
    return (
      <section className="cartao inicio-atalhos">
        <h2>Sem telas liberadas</h2>
        <p className="sub">Seu perfil ainda não tem telas. Fale com o administrador.</p>
      </section>
    )
  }
  const favs = favoritos.map((c) => telas.find((t) => t.chave === c)).filter((t): t is Tela => !!t)
  const mostrar = editando ? telas : favs.length ? favs : telas.slice(0, 6)

  return (
    <section className="cartao inicio-atalhos" aria-labelledby="atalhos-titulo">
      <div className="inicio-cartao-topo">
        <h2 id="atalhos-titulo">{favs.length && !editando ? 'Favoritos' : 'Acesso rápido'}</h2>
        {podeFavoritar && (
          <button type="button" className="botao botao-fantasma botao-mini" onClick={() => setEditando(!editando)} aria-pressed={editando}>
            {editando ? <><Check size={14} /> Pronto</> : <><PencilLine size={14} /> Editar</>}
          </button>
        )}
      </div>
      {editando && <p className="mini inicio-dica">Marque a estrela das telas que quer ter sempre aqui.</p>}
      <ul className="inicio-atalhos-lista">
        {mostrar.map((t) => {
          const fav = favoritos.includes(t.chave)
          return (
            <li key={t.chave}>
              {editando ? (
                <button type="button" className="inicio-atalho" onClick={() => alternar(t.chave)} aria-pressed={fav}>
                  <span className="inicio-atalho-icone"><t.icone size={17} strokeWidth={1.8} /></span>
                  <span className="inicio-atalho-nome">{t.nome}</span>
                  <Star size={16} className={`inicio-estrela ${fav ? 'marcada' : ''}`} fill={fav ? 'currentColor' : 'none'} aria-hidden="true" />
                </button>
              ) : (
                <Link to={t.rota} className="inicio-atalho">
                  <span className="inicio-atalho-icone"><t.icone size={17} strokeWidth={1.8} /></span>
                  <span className="inicio-atalho-nome">{t.nome}</span>
                  <ArrowRight size={15} className="inicio-atalho-seta" aria-hidden="true" />
                </Link>
              )}
            </li>
          )
        })}
      </ul>
    </section>
  )
}
