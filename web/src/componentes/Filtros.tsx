import { SlidersHorizontal } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Folha } from './Folha'

export interface OpcaoFiltro { chave: string; nome: string; n?: number | string; dica?: string }

/** Um grupo de opções dentro da janela de Filtros (uma escolhida por vez). */
export function GrupoFiltro({ titulo, opcoes, valor, aoMudar }: {
  titulo?: string; opcoes: readonly OpcaoFiltro[]; valor: string; aoMudar: (chave: string) => void
}) {
  return (
    <section className="filtros-grupo" aria-label={titulo ?? 'Filtro'}>
      {titulo && <h3>{titulo}</h3>}
      <div className="pilulas" role="radiogroup" aria-label={titulo ?? 'Filtro'}>
        {opcoes.map((o) => (
          <button key={o.chave} type="button" role="radio" aria-checked={valor === o.chave}
            className={`pilula ${valor === o.chave ? 'ativa' : ''}`} title={o.dica} onClick={() => aoMudar(o.chave)}>
            {o.nome}{o.n !== undefined && o.n !== '' && <span className="num">{typeof o.n === 'number' ? o.n.toLocaleString('pt-BR') : o.n}</span>}
          </button>
        ))}
      </div>
    </section>
  )
}

/**
 * Botão "Filtros" (com quantos estão ligados) que abre a janela de Filtros: de lado no computador, de baixo
 * no celular. As escolhas valem na hora; "Limpar" volta tudo ao padrão e "Pronto" fecha.
 */
export function BotaoFiltros({ ligados, aoLimpar, children }: { ligados: number; aoLimpar: () => void; children: ReactNode }) {
  const [aberto, setAberto] = useState(false)
  return (
    <>
      <button type="button" className={`botao botao-vidro botao-filtros ${ligados ? 'com-filtro' : ''}`} onClick={() => setAberto(true)}
        aria-haspopup="dialog" aria-expanded={aberto} aria-label={ligados ? `Filtros, ${ligados} ligado${ligados > 1 ? 's' : ''}` : 'Filtros'}>
        <SlidersHorizontal size={17} aria-hidden="true" />
        <span>Filtros</span>
        {ligados > 0 && <span className="botao-filtros-n" aria-hidden="true">{ligados}</span>}
      </button>
      {aberto && (
        <Folha titulo="Filtros" classe="filtros-folha" onFechar={() => setAberto(false)}
          rodape={(fechar) => (
            <>
              <button type="button" className="botao botao-vidro" onClick={aoLimpar} disabled={!ligados}>Limpar</button>
              <button type="button" className="botao botao-primario" onClick={fechar}>Pronto</button>
            </>
          )}>
          {children}
        </Folha>
      )}
    </>
  )
}
