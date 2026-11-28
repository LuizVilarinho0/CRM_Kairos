import { CheckCircle2, RefreshCw, Target, TriangleAlert, Users } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { dataCurta } from '../formato'
import { Avatar } from './Avatar'

interface Painel {
  total: number; com_vendedor: number
  oportunidades: { total: number; livres: number; com_contato: number }
  receita: { sugestoes: number; atualizados: number; sem_contato: number; irregulares: number }
  por_vendedor: { id: number; nome: string; clientes: number; revisar: number; sem_comprar_90: number; retorno_atrasado: number; oportunidades_marcadas: number }[]
  sync: { dados_simulados?: boolean; ultima_ok?: { concluida_em: string } | null }
}

/** Topo da tela Carteiras do gestor: números da empresa, Receita e a carteira de cada vendedor (clique filtra a lista). */
export function PainelGestor({ vendedor, aoEscolher }: { vendedor: string; aoEscolher: (id: string) => void }) {
  const [p, setP] = useState<Painel | null>(null)
  useEffect(() => { api.get<Painel>('/gestor/painel').then(setP).catch(() => setP(null)) }, [])
  if (!p) return null
  const maior = Math.max(1, ...p.por_vendedor.map((v) => v.clientes))
  const sync = p.sync?.ultima_ok?.concluida_em
  return (
    <section className="painel-gestor">
      <div className="resumo-carteira">
        <div className="resumo-item vidro"><span className="resumo-icone"><Users size={18} /></span>
          <span className="resumo-texto"><b className="num">{p.total.toLocaleString('pt-BR')}</b><span className="mini">clientes no total</span></span></div>
        <div className="resumo-item vidro"><span className="resumo-icone"><CheckCircle2 size={18} /></span>
          <span className="resumo-texto"><b className="num">{p.com_vendedor.toLocaleString('pt-BR')}</b><span className="mini">em carteira</span></span></div>
        <Link to="/oportunidades" className="resumo-item vidro"><span className="resumo-icone resumo-retorno"><Target size={18} /></span>
          <span className="resumo-texto"><b className="num">{p.oportunidades.total.toLocaleString('pt-BR')}</b>
            <span className="mini">oportunidades · {p.oportunidades.livres} livres, {p.oportunidades.com_contato} com contato</span></span></Link>
        <div className="resumo-item vidro"><span className="resumo-icone resumo-revisar"><TriangleAlert size={18} /></span>
          <span className="resumo-texto"><b className="num">{p.receita.sem_contato.toLocaleString('pt-BR')}</b><span className="mini">sem contato em nenhuma fonte</span></span></div>
      </div>
      <div className="linha-tags">
        <span className="tag tag-azul">{p.receita.sugestoes} sugestões de contato da Receita aguardando</span>
        <span className="tag tag-verde">{p.receita.atualizados} atualizados com a Receita</span>
        {p.receita.irregulares > 0 && <span className="tag tag-vermelho">{p.receita.irregulares} com situação irregular na Receita</span>}
        <span className="tag tag-cinza selo-sync"><RefreshCw size={12} />
          {sync ? `ERP sincronizado em ${dataCurta(sync)} às ${sync.slice(11, 16)}` : 'Ainda não sincronizado com o ERP'}
          {p.sync?.dados_simulados ? ' (dados de exemplo)' : ''}</span>
      </div>
      <div className="cartoes-vendedores">
        {p.por_vendedor.map((v) => (
          <button key={v.id} type="button" className={`cartao-vendedor vidro ${vendedor === String(v.id) ? 'ativo' : ''}`}
            onClick={() => aoEscolher(vendedor === String(v.id) ? '' : String(v.id))} aria-pressed={vendedor === String(v.id)}>
            <span className="linha"><Avatar nome={v.nome} tamanho={28} /><b>{v.nome}</b></span>
            <b className="num">{v.clientes.toLocaleString('pt-BR')}</b>
            <span className="medidor fino"><span style={{ width: `${(v.clientes / maior) * 100}%` }} /></span>
            <span className="mini">{v.retorno_atrasado} retornos atrasados · {v.sem_comprar_90} sem comprar 90+ dias</span>
            <span className="mini">{v.revisar} com contato a revisar · {v.oportunidades_marcadas} oportunidades marcadas</span>
          </button>
        ))}
      </div>
    </section>
  )
}
