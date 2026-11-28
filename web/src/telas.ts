import {
  BarChart3, BriefcaseBusiness, Calculator, SquareKanban, ClipboardCheck, FileText, Inbox, Megaphone, ShieldCheck, ShoppingCart, Target, TrendingUp, Users,
  type LucideIcon,
} from 'lucide-react'

/** Telas do Kairos (mesmas chaves do banco). Quem vê cada uma vem do perfil da pessoa. */
export interface Tela {
  chave: string
  nome: string
  grupo: 'VENDAS' | 'CLIENTES' | 'GESTÃO' | 'FISCAL'
  icone: LucideIcon
  rota: string
  pronta: boolean
}

export const TELAS: Tela[] = [
  { chave: 'dashboard', nome: 'Dashboard', grupo: 'VENDAS', icone: BarChart3, rota: '/painel', pronta: true },
  { chave: 'relatorio', nome: 'Relatório de vendas', grupo: 'VENDAS', icone: FileText, rota: '/relatorio', pronta: true },
  { chave: 'ultimas', nome: 'Últimas vendas', grupo: 'VENDAS', icone: ShoppingCart, rota: '/ultimas', pronta: true },
  { chave: 'funil', nome: 'Funil de vendas', grupo: 'VENDAS', icone: SquareKanban, rota: '/funil', pronta: true },
  { chave: 'carteira', nome: 'Carteira', grupo: 'CLIENTES', icone: BriefcaseBusiness, rota: '/carteira', pronta: true },
  { chave: 'oportunidades', nome: 'Oportunidades', grupo: 'CLIENTES', icone: Target, rota: '/oportunidades', pronta: true },
  { chave: 'contatos', nome: 'Contatos', grupo: 'CLIENTES', icone: Inbox, rota: '/contatos', pronta: true },
  { chave: 'campanhas', nome: 'Campanhas', grupo: 'CLIENTES', icone: Megaphone, rota: '/campanhas', pronta: true },
  { chave: 'metas', nome: 'Metas', grupo: 'GESTÃO', icone: TrendingUp, rota: '/metas', pronta: true },
  { chave: 'usuarios', nome: 'Usuários e acessos', grupo: 'GESTÃO', icone: Users, rota: '/usuarios', pronta: true },
  { chave: 'spc', nome: 'Consultas SPC', grupo: 'GESTÃO', icone: ShieldCheck, rota: '/spc', pronta: true },
  // módulo fiscal (calculadora da Reforma Tributária): só na web
  { chave: 'fiscal_simulador', nome: 'Simulador fiscal', grupo: 'FISCAL', icone: Calculator, rota: '/fiscal/simulador', pronta: true },
  { chave: 'fiscal_classificacao', nome: 'Classificação fiscal', grupo: 'FISCAL', icone: ClipboardCheck, rota: '/fiscal/classificacao', pronta: true },
]
// "usuarios" é só da conta admin (o banco garante); na web o admin faz tudo o que faz no programa.

/** Telas de onde se abre a ficha de um cliente. */
export const TELAS_COM_CLIENTE = ['carteira', 'oportunidades', 'contatos', 'campanhas', 'ultimas', 'dashboard']

/** Ordem dos grupos no menu. */
export const GRUPOS = ['VENDAS', 'CLIENTES', 'GESTÃO', 'FISCAL'] as const

export const telasDo = (telas: string[]) => TELAS.filter((t) => telas.includes(t.chave))
