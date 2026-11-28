/**
 * Avisos de mensagem no aparelho (Web Push): chegam mesmo com o Kairos fechado.
 *
 * - Android e computador: pelo navegador (Chrome, Edge, Firefox, Safari no Mac).
 * - iPhone/iPad: só com o Kairos instalado na Tela de Início (iOS 16.4 ou mais novo). Exigência da Apple.
 * - A pessoa autoriza com um toque (o navegador pergunta) e desliga quando quiser.
 * - Com o app fechado, os avisos continuam só no aparelho "guardado" (a pessoa marcou "Confiar neste dispositivo"
 *   ao entrar). Nos outros, param quando a sessão termina. "Sair" tira os avisos do aparelho; voltam no próximo login.
 * O aviso em si é mostrado pelo service worker (public/sw.js).
 */
import { api, ErroApi } from './api'

export type EstadoPush = 'sem-suporte' | 'instalar-iphone' | 'bloqueado' | 'desligado' | 'ligado'

const CHAVE_LOCAL = 'avisos-celular'
const CHAVE_GUARDADO = 'avisos-guardado'
const ios = () => /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1)
const instalado = () => window.matchMedia('(display-mode: standalone)').matches
  || (navigator as Navigator & { standalone?: boolean }).standalone === true

function suporta(): 'sim' | 'instalar-iphone' | 'nao' {
  const tem = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window
  if (ios() && !instalado()) return 'instalar-iphone'
  return tem ? 'sim' : 'nao'
}

export function lerEscolha(): 'sim' | 'nao' | null {
  try { const v = localStorage.getItem(CHAVE_LOCAL); return v === 'sim' || v === 'nao' ? v : null } catch { return null }
}
function gravarEscolha(v: 'sim' | 'nao') {
  try { localStorage.setItem(CHAVE_LOCAL, v) } catch { /* navegação privada: só não lembra */ }
}

/** Este aparelho recebe os avisos com o app fechado? (é confiável: "Confiar neste dispositivo" ao entrar) */
export function lerGuardado(): boolean {
  try { return localStorage.getItem(CHAVE_GUARDADO) === 'sim' } catch { return false }
}

async function registro(): Promise<ServiceWorkerRegistration | null> {
  const r = await navigator.serviceWorker.getRegistration()
  if (!r) return null
  return navigator.serviceWorker.ready
}

export async function estadoPush(): Promise<EstadoPush> {
  const s = suporta()
  if (s === 'instalar-iphone') return 'instalar-iphone'
  if (s === 'nao') return 'sem-suporte'
  if (Notification.permission === 'denied') return 'bloqueado'
  const r = await registro()
  if (!r) return 'sem-suporte'
  const sub = await r.pushManager.getSubscription()
  return sub && Notification.permission === 'granted' && lerEscolha() !== 'nao' ? 'ligado' : 'desligado'
}

function bytes(b64u: string): Uint8Array<ArrayBuffer> {
  const bin = atob(b64u.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - (b64u.length % 4)) % 4))
  return Uint8Array.from(bin, (c) => c.charCodeAt(0))
}

function nomeAparelho(): string {
  const ua = navigator.userAgent
  const sistema = /iPhone/.test(ua) ? 'iPhone' : /iPad/.test(ua) || ios() ? 'iPad' : /Android/.test(ua) ? 'Android'
    : /Windows/.test(ua) ? 'Windows' : /Mac/.test(ua) ? 'Mac' : 'Outro'
  const nav = /Edg\//.test(ua) ? 'Edge' : /Firefox\//.test(ua) ? 'Firefox' : /Chrome\//.test(ua) ? 'Chrome' : /Safari\//.test(ua) ? 'Safari' : ''
  return nav ? `${sistema} · ${nav}` : sistema
}

async function inscrever(r: ServiceWorkerRegistration, chave: string) {
  let sub = await r.pushManager.getSubscription()
  // autorizado com outra chave (o servidor trocou): começa de novo
  const atual = sub?.options.applicationServerKey
  if (sub && atual && btoa(String.fromCharCode(...new Uint8Array(atual))).replace(/=+$/, '') !== btoa(String.fromCharCode(...bytes(chave))).replace(/=+$/, '')) {
    await sub.unsubscribe()
    sub = null
  }
  sub ??= await r.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes(chave) })
  const j = sub.toJSON()
  // em /sessao: é o caminho que recebe o cookie do "confiar neste dispositivo"
  const r2 = await api.post<{ guardado?: boolean }>('/sessao/avisos',
    { endpoint: j.endpoint, p256dh: j.keys?.p256dh, auth: j.keys?.auth, aparelho: nomeAparelho() })
  try { localStorage.setItem(CHAVE_GUARDADO, r2.guardado ? 'sim' : 'nao') } catch { /* navegação privada */ }
}

/** Liga os avisos neste aparelho (pede a permissão do navegador). Erro = mensagem pronta para mostrar. */
export async function ligarPush() {
  const r = await registro()
  if (!r) throw new Error('Abra o Kairos pelo endereço publicado para ligar os avisos.')
  const { chave } = await api.get<{ chave: string | null }>('/chat/push')
  if (!chave) throw new Error('Os avisos no celular ainda não foram ligados no servidor. Fale com o administrador.')
  const p = await Notification.requestPermission()
  if (p !== 'granted') {
    throw new Error(p === 'denied'
      ? 'O navegador bloqueou os avisos. Libere nas configurações do navegador (ou do celular) e tente de novo.'
      : 'Você não autorizou os avisos.')
  }
  try {
    await inscrever(r, chave)
  } catch (e) {
    throw new Error(e instanceof ErroApi ? e.message : 'Não foi possível ligar os avisos neste aparelho.')
  }
  gravarEscolha('sim')
}

/** Desliga os avisos neste aparelho. */
export async function desligarPush() {
  gravarEscolha('nao')
  const r = await registro()
  const sub = await r?.pushManager.getSubscription()
  if (!sub) return
  await api.post('/chat/push/remover', { endpoint: sub.endpoint }).catch(() => undefined)
  await sub.unsubscribe().catch(() => undefined)
}

/** Botão "Sair": este aparelho para de receber os avisos (a escolha fica: no próximo login eles voltam sozinhos). */
export async function tirarAvisosAoSair() {
  try {
    const r = await navigator.serviceWorker?.getRegistration()
    const sub = await r?.pushManager.getSubscription()
    if (sub) await Promise.race([api.post('/chat/push/remover', { endpoint: sub.endpoint }), new Promise((ok) => setTimeout(ok, 3000))])
  } catch {
    /* sem internet: o servidor deixa de avisar quando a sessão acabar (aparelho não confiável) */
  }
}

/** A conversa foi lida: some com os avisos dela que ainda estão no celular. */
export function fecharAvisosDaConversa(conversa: number) {
  navigator.serviceWorker?.getRegistration()
    .then((r) => r?.getNotifications())
    .then((l) => l?.forEach((n) => { if ((n.data as { conversa?: number } | null)?.conversa === conversa) n.close() }))
    .catch(() => undefined)
}

/** Ao abrir o Kairos: quem ligou os avisos continua recebendo (e, se outra pessoa entrou neste aparelho, passa a
 *  ser ela quem recebe). Silencioso: se algo falhar, a pessoa liga de novo em Configurações. */
export async function sincronizarPush() {
  try {
    if (lerEscolha() !== 'sim' || suporta() !== 'sim' || Notification.permission !== 'granted') return
    const r = await registro()
    if (!r) return
    const { chave } = await api.get<{ chave: string | null }>('/chat/push')
    if (chave) await inscrever(r, chave)
  } catch {
    /* sem internet, servidor sem a migração 038... tenta na próxima abertura */
  }
}
