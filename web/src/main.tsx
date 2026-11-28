import '@fontsource-variable/inter'
import './instalar'   // app instalável: service worker + convite de instalação (antes de tudo)
import './toque'      // celular: rolar fecha o teclado; janela aberta trava a página de trás
import './estilos/global.css'
import './estilos/layout.css'
import './estilos/casca.css'
import './estilos/painel.css'
import './estilos/clientes.css'
import './estilos/vendas.css'
import './estilos/atividades.css'
import './estilos/tema.css'
import './estilos/admin.css'
import './estilos/leads.css'
import './estilos/fiscal.css'
import './estilos/hoje.css'
import './estilos/funil.css'
import './estilos/ia.css'
import './estilos/configuracoes.css'
import './estilos/inicio.css'
import './estilos/conversas.css'
import './estilos/conversas-anexos.css'

import { StrictMode, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { Loader2 } from 'lucide-react'
import { Avisos } from './componentes/Aviso'
import { Casca } from './componentes/Casca'
import { Configuracoes } from './paginas/Configuracoes'
import { Conversas } from './paginas/Conversas'
import { ProvedorConversas } from './conversas'
import { iniciarPreferencias } from './preferencias'
import { CampanhaDetalhe } from './paginas/CampanhaDetalhe'
import { Campanhas } from './paginas/Campanhas'
import { Carteira } from './paginas/Carteira'
import { Metas } from './paginas/Metas'
import { Contatos } from './paginas/Contatos'
import { Oportunidades } from './paginas/Oportunidades'
import { Ficha } from './paginas/Ficha'
import { FichaLead } from './paginas/FichaLead'
import { Inicio } from './paginas/Inicio'
import { Entrar } from './paginas/Entrar'
import { EmBreve } from './paginas/EmBreve'
import { Painel } from './paginas/Painel'
import { Relatorio } from './paginas/Relatorio'
import { Spc } from './paginas/Spc'
import { FiscalClassificacao } from './paginas/FiscalClassificacao'
import { Funil } from './paginas/Funil'
import { ConectarIA } from './paginas/AssistentesIA'
import { FiscalSimulador } from './paginas/FiscalSimulador'
import { UltimasVendas } from './paginas/UltimasVendas'
import { Usuarios } from './paginas/Usuarios'
import { ProvedorSessao, useSessao } from './sessao'
import { TELAS_COM_CLIENTE, telasDo } from './telas'

iniciarPreferencias()   // tema, tamanho do texto, densidade... (Configurações) antes de desenhar a página

const PAGINAS: Record<string, ReactNode> = {
  dashboard: <Painel />, carteira: <Carteira />, oportunidades: <Oportunidades />, contatos: <Contatos />,
  relatorio: <Relatorio />, ultimas: <UltimasVendas />, campanhas: <Campanhas />, metas: <Metas />,
  usuarios: <Usuarios />, spc: <Spc />,
  funil: <Funil />, fiscal_simulador: <FiscalSimulador />, fiscal_classificacao: <FiscalClassificacao />,
}

function App() {
  const { usuario, carregando } = useSessao()
  if (carregando) {
    return <div className="carregando-tela"><Loader2 className="girando" size={28} aria-label="Carregando" /></div>
  }
  if (!usuario) return <Entrar />
  // aprovação do conector de IA (OAuth): tela própria, sem o menu (/conectar-claude: endereço antigo)
  if (['/conectar-ia', '/conectar-claude'].includes(window.location.pathname)) return <ConectarIA />
  const telas = telasDo(usuario.telas)
  return (
    <ProvedorConversas>
    <Casca>
      <Routes>
        {/* Home: tela de entrada, com os atalhos (o logo do menu volta para cá) */}
        <Route path="/" element={<Inicio />} />
        {telas.map((t) => (
          <Route key={t.chave} path={t.rota} element={PAGINAS[t.chave] ?? <EmBreve tela={t} />} />
        ))}
        {telas.some((t) => TELAS_COM_CLIENTE.includes(t.chave)) && <Route path="/clientes/:codigo" element={<Ficha />} />}
        {usuario.telas.includes('oportunidades') && <Route path="/leads/:id" element={<FichaLead />} />}
        {usuario.telas.includes('campanhas') && <Route path="/campanhas/:id" element={<CampanhaDetalhe />} />}
        {/* Conectar uma IA fica em Configurações (endereços antigos continuam valendo) */}
        <Route path="/assistentes-ia" element={<Navigate to="/configuracoes?aba=ia" replace />} />
        <Route path="/claude" element={<Navigate to="/configuracoes?aba=ia" replace />} />
        <Route path="/configuracoes" element={<Configuracoes />} />
        {/* conversas (chat interno): todo mundo que entra no Kairos */}
        <Route path="/conversas" element={<Conversas />} />
        <Route path="/conversas/:id" element={<Conversas />} />
        <Route path="/sem-acesso" element={
          <section className="em-breve vidro cartao"><h1>Sem telas liberadas</h1>
            <p className="sub">Seu perfil ainda não tem telas na versão web. Fale com o administrador.</p></section>
        } />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Casca>
    </ProvedorConversas>
  )
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <ProvedorSessao>
        <App />
      </ProvedorSessao>
      <Avisos />
    </BrowserRouter>
  </StrictMode>,
)
