import { Building2, CalendarCheck2, CalendarClock, Check, ChevronDown, Loader2, PhoneCall, Target } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, ErroApi } from '../api'
import { avisar } from './Aviso'

interface Tarefa {
  id: number; titulo: string; prazo: string | null; prioridade: 'Baixa' | 'Média' | 'Alta'; situacao: string
  cliente_codigo: number; cliente_nome: string; atrasada: boolean | null; hoje: boolean
}
interface Retorno {
  tipo: 'cliente' | 'lead'; id: number; nome: string; proximo: string; atrasado: boolean; hoje: boolean
  ultimo_resultado: string | null; ultimo_canal: string | null
}
interface Resposta { disponivel: boolean; hoje?: string; tarefas: Tarefa[]; retornos: Retorno[]; atrasados?: number; de_hoje?: number }

type Linha = { tipo: 'tarefa'; t: Tarefa; data: string | null } | { tipo: 'retorno'; r: Retorno; data: string }

const DIA = 86_400_000
const diaLocal = (iso: string) => new Date(`${iso}T12:00:00`)
/** Quando, dentro do grupo: atrasado há N dias, amanhã, dia da semana... ("Hoje" já é o nome do grupo). */
function quando(iso: string | null, hoje: string): { texto: string; tom: '' | 'vermelho' } {
  if (!iso) return { texto: '', tom: '' }
  const d = Math.round((diaLocal(iso).getTime() - diaLocal(hoje).getTime()) / DIA)
  if (d < 0) return { texto: d === -1 ? 'ontem' : `há ${-d} dias`, tom: 'vermelho' }
  if (d === 0) return { texto: '', tom: '' }
  if (d === 1) return { texto: 'amanhã', tom: '' }
  return { texto: diaLocal(iso).toLocaleDateString('pt-BR', { weekday: 'short', day: '2-digit', month: '2-digit' }).replace('.', ''), tom: '' }
}

const VISIVEIS = 8

/**
 * Agenda da Home: tarefas em que a pessoa é responsável e os retornos que ela agendou, em grupos
 * (Atrasados, Hoje, Próximos dias, Sem prazo). A tarefa se conclui aqui mesmo; o retorno leva à ficha.
 */
export function MinhasTarefas({ titulo = 'Agenda' }: { titulo?: string }) {
  const [r, setR] = useState<Resposta | null>(null)
  const [tudo, setTudo] = useState(false)
  const [concluindo, setConcluindo] = useState<number | null>(null)

  useEffect(() => {
    let vivo = true
    api.get<Resposta>('/minhas-tarefas?dias=7')
      .then((x) => { if (vivo) setR(x) })
      .catch(() => { if (vivo) setR({ disponivel: false, tarefas: [], retornos: [] }) })
    return () => { vivo = false }
  }, [])

  if (!r) {
    return (
      <section className="minhas-tarefas cartao vidro" aria-busy="true" aria-label={titulo}>
        <div className="minhas-tarefas-topo"><h2><CalendarClock size={18} /> {titulo}</h2></div>
        <div className="esqueleto-linhas" aria-hidden="true"><i /><i /><i /></div>
      </section>
    )
  }
  if (!r.disponivel) return null
  const hoje = r.hoje ?? ''   // o servidor sempre manda (data de Brasília)

  const concluir = async (t: Tarefa) => {
    setConcluindo(t.id)
    try {
      await api.post(`/clientes/${t.cliente_codigo}/atividades/${t.id}`, { situacao: 'Concluída' })
      setR((x) => x && { ...x, tarefas: x.tarefas.filter((y) => y.id !== t.id) })
      avisar('Tarefa concluída')
    } catch (e) {
      avisar(e instanceof ErroApi ? e.message : 'Não foi possível concluir.', true)
    } finally {
      setConcluindo(null)
    }
  }

  const linhas: Linha[] = [
    ...r.tarefas.map((t) => ({ tipo: 'tarefa' as const, t, data: t.prazo })),
    ...r.retornos.map((x) => ({ tipo: 'retorno' as const, r: x, data: x.proximo })),
  ].sort((a, b) => (a.data ?? '9999').localeCompare(b.data ?? '9999'))
  const mostrar = tudo ? linhas : linhas.slice(0, VISIVEIS)
  const grupos = [
    { nome: 'Atrasados', tom: 'vermelho', itens: mostrar.filter((l) => l.data && l.data < hoje) },
    { nome: 'Hoje', tom: 'forte', itens: mostrar.filter((l) => l.data === hoje) },
    { nome: 'Próximos dias', tom: '', itens: mostrar.filter((l) => l.data && l.data > hoje) },
    { nome: 'Sem prazo', tom: '', itens: mostrar.filter((l) => !l.data) },
  ].filter((g) => g.itens.length)
  const atrasados = linhas.filter((l) => l.data && l.data < hoje).length
  const deHoje = linhas.filter((l) => l.data === hoje).length

  const item = (l: Linha) => {
    const q = quando(l.data, hoje)
    if (l.tipo === 'tarefa') {
      const t = l.t
      return (
        <li key={`t${t.id}`}>
          <button type="button" className="mt-check" onClick={() => concluir(t)} disabled={concluindo === t.id}
            aria-label={`Concluir: ${t.titulo}`} title="Marcar como concluída">
            {concluindo === t.id ? <Loader2 size={13} className="girando" /> : <Check size={13} strokeWidth={2.5} />}
          </button>
          <span className="mt-texto">
            <b>{t.titulo}</b>
            <Link to={`/clientes/${t.cliente_codigo}`} className="mini mt-alvo"><Building2 size={12} /> {t.cliente_nome}</Link>
          </span>
          {t.prioridade === 'Alta' && <span className="tag tag-laranja">Alta</span>}
          {q.texto && <span className={`mt-quando ${q.tom}`}>{q.texto}</span>}
        </li>
      )
    }
    const x = l.r
    return (
      <li key={`r${x.tipo}${x.id}`}>
        <span className="mt-icone" aria-hidden="true"><PhoneCall size={12} /></span>
        <span className="mt-texto">
          <b>Retornar contato</b>
          <Link to={x.tipo === 'lead' ? `/leads/${x.id}` : `/clientes/${x.id}`} className="mini mt-alvo">
            {x.tipo === 'lead' ? <Target size={12} /> : <Building2 size={12} />} {x.nome}
            {x.ultimo_resultado ? ` · último: ${x.ultimo_resultado}${x.ultimo_canal ? ` (${x.ultimo_canal})` : ''}` : ''}
          </Link>
        </span>
        {q.texto && <span className={`mt-quando ${q.tom}`}>{q.texto}</span>}
      </li>
    )
  }

  return (
    <section className="minhas-tarefas cartao vidro" aria-labelledby="mt-titulo">
      <div className="minhas-tarefas-topo">
        <h2 id="mt-titulo"><CalendarClock size={18} /> {titulo}</h2>
        <span className="minhas-tarefas-resumo">
          {atrasados > 0 && <span className="tag tag-vermelho">{atrasados} {atrasados === 1 ? 'atrasado' : 'atrasados'}</span>}
          <span className="tag">{deHoje} hoje</span>
        </span>
      </div>
      {linhas.length === 0 ? (
        <div className="minhas-tarefas-vazio">
          <CalendarCheck2 size={28} strokeWidth={1.5} aria-hidden="true" />
          <b>Tudo em dia</b>
          <p className="sub">Nenhuma tarefa nem retorno para os próximos 7 dias.</p>
        </div>
      ) : (
        grupos.map((g) => (
          <div key={g.nome} className="mt-grupo">
            <h3 className={`mt-grupo-nome ${g.tom}`}>{g.nome}<span className="num">{g.itens.length}</span></h3>
            <ul className="minhas-tarefas-lista">{g.itens.map(item)}</ul>
          </div>
        ))
      )}
      {linhas.length > VISIVEIS && (
        <button type="button" className="botao botao-texto mt-mais" onClick={() => setTudo(!tudo)} aria-expanded={tudo}>
          <ChevronDown size={14} className={tudo ? 'girado-180' : ''} /> {tudo ? 'Mostrar menos' : `Ver todos (${linhas.length})`}
        </button>
      )}
    </section>
  )
}
