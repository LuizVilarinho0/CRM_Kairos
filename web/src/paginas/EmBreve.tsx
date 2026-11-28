import { Link } from 'react-router-dom'
import type { Tela } from '../telas'

/** Telas que ainda vão ser feitas na web (entram uma a uma, com aprovação). */
export function EmBreve({ tela }: { tela: Tela }) {
  return (
    <section className="em-breve vidro cartao aparecer">
      <span className="indicador-icone"><tela.icone size={26} /></span>
      <h1>{tela.nome}</h1>
      <p className="sub">Esta tela está sendo preparada para a versão web. Enquanto isso, use o Kairos no computador.</p>
      <Link to="/painel" className="botao botao-vidro">Voltar ao Dashboard</Link>
    </section>
  )
}
