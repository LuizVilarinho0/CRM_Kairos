import { AlertCircle, CalendarDays, ChevronRight, Loader2, Megaphone, Plus, RefreshCw, Target } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, ErroApi } from '../api'
import { EditorCampanha } from '../componentes/EditorCampanha'
import { dataCurta, moeda, pct } from '../formato'
import { useSessao } from '../sessao'

export interface CampanhaResumo {
  id: number; nome: string; descricao: string | null; inicio: string; fim: string; meta_valor: number | null
  produtos: string[]; grupos: string[]; categorias: string[]; sem_compra_dias: number | null
  incluir_oportunidades: boolean; ativa: boolean
  situacao: 'vigente' | 'futura' | 'encerrada' | 'cancelada'
  realizado: number; meu_realizado: number | null; dias_restantes: number
}

export const SITUACAO: Record<CampanhaResumo['situacao'], { nome: string; tom: string }> = {
  vigente: { nome: 'Em andamento', tom: 'verde' }, futura: { nome: 'Programada', tom: 'azul' },
  encerrada: { nome: 'Encerrada', tom: 'cinza' }, cancelada: { nome: 'Cancelada', tom: 'vermelho' },
}
export const periodoTexto = (c: { inicio: string; fim: string }) =>
  `${dataCurta(c.inicio)}/${c.inicio.slice(0, 4)} a ${dataCurta(c.fim)}/${c.fim.slice(0, 4)}`

export function Campanhas() {
  const { usuario } = useSessao()
  const gestor = usuario?.perfil === 'gestor'
  const navegar = useNavigate()
  const [lista, setLista] = useState<CampanhaResumo[] | null>(null)
  const [erro, setErro] = useState('')
  const [nova, setNova] = useState(false)

  const carregar = useCallback(() => {
    setErro('')
    api.get<CampanhaResumo[]>('/campanhas').then(setLista)
      .catch((e) => setErro(e instanceof ErroApi ? e.message : 'Não foi possível carregar.'))
  }, [])
  useEffect(carregar, [carregar])

  return (
    <div className="aparecer">
      <div className="pagina-cabecalho">
        <div className="pagina-titulo">
          <h1>Campanhas</h1>
        </div>
        {gestor && <button className="botao botao-primario" onClick={() => setNova(true)}><Plus size={17} /> Nova campanha</button>}
      </div>
      {erro && (
        <div className="cartao vidro estado-erro">
          <AlertCircle size={22} /><div><b>Não foi possível carregar</b><p className="sub">{erro}</p></div>
          <button className="botao botao-vidro" onClick={carregar}><RefreshCw size={16} /> Tentar de novo</button>
        </div>
      )}
      {!lista && !erro && <div className="vazio"><Loader2 className="girando" /></div>}
      {lista && lista.length === 0 && (
        <div className="cartao vidro vazio"><Megaphone size={26} /><b>Nenhuma campanha</b>
          <span className="sub">{gestor ? 'Crie a primeira em "Nova campanha".' : 'Quando o gestor criar uma campanha, ela aparece aqui.'}</span></div>
      )}
      <div className="grade-campanhas">
        {lista?.map((c) => {
          const s = SITUACAO[c.situacao]
          const meta = c.meta_valor ? Number(c.meta_valor) : null
          const p = meta ? (Number(c.realizado) / meta) * 100 : null
          return (
            <Link key={c.id} to={`/campanhas/${c.id}`} className={`cartao vidro campanha ${c.situacao}`}>
              <div className="linha campanha-topo">
                <span className={`tag tag-${s.tom}`}>{s.nome}</span>
                {c.situacao === 'vigente' && <span className="mini">{c.dias_restantes} dia(s) restantes</span>}
                <ChevronRight size={18} className="seta" />
              </div>
              <h2>{c.nome}</h2>
              {c.descricao && <p className="sub campanha-desc">{c.descricao}</p>}
              <span className="mini linha"><CalendarDays size={14} /> {periodoTexto(c)}</span>
              <div className="campanha-numeros">
                <div><span className="mini">Vendido</span><b className="num">{moeda(Number(c.realizado))}</b></div>
                {meta && <div><span className="mini">Meta</span><b className="num">{moeda(meta)}</b></div>}
                {c.meu_realizado != null && <div><span className="mini">Você</span><b className="num">{moeda(Number(c.meu_realizado))}</b></div>}
              </div>
              {p != null && (
                <>
                  <div className="medidor fino"><span style={{ width: `${Math.min(p, 100)}%` }} data-batida={p >= 100} /></div>
                  <span className="mini linha"><Target size={14} /> {pct(p)} da meta</span>
                </>
              )}
            </Link>
          )
        })}
      </div>
      {nova && <EditorCampanha onFechar={() => setNova(false)} onSalva={(id) => { setNova(false); navegar(`/campanhas/${id}`) }} />}
    </div>
  )
}
