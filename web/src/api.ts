/**
 * Chamadas à API. A sessão vai num cookie HttpOnly (o JavaScript não lê nem guarda o token).
 * Todo pedido que muda algo leva o cabeçalho X-Kairos: a API recusa pedidos sem ele (anti-CSRF).
 */
import type { Lead } from './leads'

export class ErroApi extends Error {
  status: number
  dados: unknown
  constructor(status: number, mensagem: string, dados: unknown = null) {
    super(mensagem)
    this.status = status
    this.dados = dados
  }
}

/** Avisado quando a sessão acaba (expirou, 1 h parado, desativado): o app volta para o login. */
export const eventos = new EventTarget()

async function pedir<T>(metodo: string, caminho: string, corpo?: unknown, arquivo?: Blob): Promise<T> {
  let resp: Response
  try {
    resp = await fetch(`/api${caminho}`, {
      method: metodo,
      credentials: 'same-origin',
      cache: 'no-store',
      headers: {
        Accept: 'application/json',
        ...(arquivo ? { 'Content-Type': 'application/octet-stream' } : corpo !== undefined ? { 'Content-Type': 'application/json' } : {}),
        ...(metodo !== 'GET' ? { 'X-Kairos': '1' } : {}),
      },
      body: arquivo ?? (corpo !== undefined ? JSON.stringify(corpo) : undefined),
    })
  } catch {
    throw new ErroApi(0, 'Sem conexão com o servidor. Verifique a internet e tente de novo.')
  }
  let dados: unknown = null
  try {
    dados = await resp.json()
  } catch {
    /* resposta sem corpo */
  }
  if (!resp.ok) {
    const msg = (dados as { detail?: unknown } | null)?.detail
    const texto = typeof msg === 'string' ? msg : 'Não foi possível concluir. Tente de novo.'
    if (resp.status === 401 && !caminho.startsWith('/sessao/entrar') && !caminho.startsWith('/sessao/codigo')) {
      eventos.dispatchEvent(new CustomEvent('sessao-expirada', { detail: texto }))
    }
    throw new ErroApi(resp.status, texto, dados)
  }
  return dados as T
}

/** Envia um arquivo mostrando o progresso (0 a 1). Usado nas Conversas (fotos, vídeos, voz...). */
function enviarComProgresso<T>(caminho: string, arquivo: Blob, aoProgresso: (p: number) => void): Promise<T> {
  return new Promise((ok, falha) => {
    const x = new XMLHttpRequest()
    x.open('POST', `/api${caminho}`)
    x.withCredentials = true
    x.setRequestHeader('Content-Type', 'application/octet-stream')
    x.setRequestHeader('Accept', 'application/json')
    x.setRequestHeader('X-Kairos', '1')
    x.upload.onprogress = (e) => { if (e.lengthComputable) aoProgresso(e.loaded / e.total) }
    x.onerror = () => falha(new ErroApi(0, 'Sem conexão com o servidor. Verifique a internet e tente de novo.'))
    x.onload = () => {
      let dados: unknown = null
      try { dados = JSON.parse(x.responseText) } catch { /* sem corpo */ }
      if (x.status >= 200 && x.status < 300) { ok(dados as T); return }
      const msg = (dados as { detail?: unknown } | null)?.detail
      const texto = typeof msg === 'string' ? msg : x.status === 413 ? 'Arquivo grande demais.' : 'Não foi possível enviar. Tente de novo.'
      if (x.status === 401) eventos.dispatchEvent(new CustomEvent('sessao-expirada', { detail: texto }))
      falha(new ErroApi(x.status, texto))
    }
    x.send(arquivo)
  })
}

export const api = {
  get: <T>(caminho: string) => pedir<T>('GET', caminho),
  post: <T>(caminho: string, corpo?: unknown) => pedir<T>('POST', caminho, corpo ?? {}),
  /** Envia um arquivo como corpo do pedido (anexos). */
  enviar: <T>(caminho: string, arquivo: Blob) => pedir<T>('POST', caminho, undefined, arquivo),
  enviarComProgresso,
}

// ---------------------------------------------------------------- tipos
export interface Usuario {
  id: number
  login: string
  nome: string
  perfil: 'gestor' | 'vendedor'
  telas: string[]
  nome_perfil: string
  cor_perfil?: string | null
  foto?: string | null
  trocar_senha?: boolean
  admin?: boolean
  /** visitante da demonstração (10 min, migração 047) */
  visitante?: boolean
}

export interface Etiqueta { texto: string; tom: 'cinza' | 'azul' | 'laranja' | 'roxo' | 'vermelho' | 'verde' }

export interface Cliente {
  codigo: number
  nome: string
  documento: string | null
  tipo_doc: 'CNPJ' | 'CPF' | 'INVÁLIDO'
  telefone: string | null
  email: string | null
  status: string
  cidade_uf: string | null
  responsavel: string | null
  cnae: string | null
  situacao_receita: string | null
  email_receita: string | null
  telefone_receita: string | null
  socios?: { nome: string; qualificacao: string }[]
  problemas: string[]
  alertas: string[]
  cadastrado_em: string | null
  ultima_compra: string | null
  dias_sem_comprar: number | null
  valor_12m: number
  compras_12m: number
  proximo_contato: string | null
  vendedor: string | null
  vendedor_anterior: string | null
  motivo_atribuicao: string | null
  contato_origem: string | null
  oportunidade: boolean
  prioridade: number
  motivo_prioridade: string
  etiquetas: Etiqueta[]
  retorno_vencido: boolean
  marcas: { novo: boolean; retorno: boolean; parado90: boolean; revisar: boolean; receita: boolean }
  // oportunidades / contatos
  valor_24m?: number
  categoria?: string
  categoria_manual?: string | null
  categoria_auto?: string | null
  contato_feito_por?: number | null
  contato_feito_por_nome?: string | null
  contato_feito_em?: string | null
  minha?: boolean
  ultimo_contato?: { em: string; canal: string; resultado: string; obs: string | null } | null
  orcamento?: { numero: string; emitido_em: string; valor_total: number } | null
}

export interface Ficha {
  cliente: Cliente
  acesso: { pode: boolean; marca: boolean; motivo: string | null }
  historico: { id: number; em: string; autor: string; canal: string; resultado: string; obs: string | null; campanha: string | null }[]
  compras: { id: number; numero: string; emitido_em: string; valor_total: number; vendedor: string | null
    itens: { produto: string; descricao: string; quantidade: number; valor_total: number }[] }[]
  em_aberto: { id: number; tipo: 'orcamento' | 'pedido'; numero: string; emitido_em: string; valor_total: number }[]
  campanhas: { id: number; nome: string }[]
  indicacoes?: Lead[]   // o OpenBot indicou este cliente (lead com o mesmo CNPJ)
}

export type RespostaEntrar =
  | { etapa: 'codigo'; nome: string }
  | { etapa: 'cadastrar'; nome: string; qr_svg: string; chave: string }
  | { etapa: 'pronto'; usuario: Usuario }   // dispositivo confiável: entrou sem o código

/** Até quando a sessão vai (fim do expediente ou da liberação do admin). null = sem limite. */
export interface Horario { agora?: string; encerra_em: string | null; aviso_minutos?: number }
