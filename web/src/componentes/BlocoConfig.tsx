import type { ReactNode } from 'react'

/** Bloco das Configurações: título e explicação à esquerda, controles à direita (estilos/configuracoes.css). */
export function BlocoConfig({ titulo, texto, icone, children }: { titulo: string; texto?: ReactNode; icone?: ReactNode; children: ReactNode }) {
  return (
    <section className="config-bloco" aria-label={titulo}>
      <header className="config-bloco-titulo">
        <h2>{icone}{titulo}</h2>
        {texto && <p className="sub">{texto}</p>}
      </header>
      <div className="config-bloco-conteudo">{children}</div>
    </section>
  )
}
