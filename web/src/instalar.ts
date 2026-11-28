/**
 * App instalável (PWA): registra o service worker (public/sw.js) e guarda o convite de instalação.
 * - Android/Chrome/Edge: o navegador avisa que dá para instalar (beforeinstallprompt); o botão
 *   "Instalar app" do menu abre o convite do próprio navegador.
 * - iPhone/iPad: não há convite; o botão mostra o passo a passo do Safari (Compartilhar > Tela de Início).
 * Importado bem no começo (main.tsx), porque o aviso do navegador pode chegar antes do React montar.
 */
import { useEffect, useState } from 'react'

interface ConviteInstalar extends Event {
  prompt: () => Promise<void>
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>
}

let convite: ConviteInstalar | null = null
const mudou = new EventTarget()

if (typeof window !== 'undefined') {
  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault()   // sem a faixa automática do navegador: quem decide é o botão do menu
    convite = e as ConviteInstalar
    mudou.dispatchEvent(new Event('x'))
  })
  window.addEventListener('appinstalled', () => {
    convite = null
    mudou.dispatchEvent(new Event('x'))
  })
  // só no site compilado: no "npm run dev" o service worker atrapalharia o recarregar automático
  if (import.meta.env.PROD && 'serviceWorker' in navigator) {
    window.addEventListener('load', () => { navigator.serviceWorker.register('/sw.js').catch(() => { /* sem app instalável */ }) })
  }
}

/** Já está aberto como app (ícone na tela inicial)? */
export const abertoComoApp = () =>
  window.matchMedia?.('(display-mode: standalone)').matches || (navigator as { standalone?: boolean }).standalone === true

export const ehIos = () =>
  /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1)

/** O que o botão "Instalar app" pode fazer agora: abrir o convite, mostrar o passo a passo do iPhone ou nada. */
export function useInstalar() {
  const [tem, setTem] = useState(() => !!convite)
  useEffect(() => {
    const f = () => setTem(!!convite)
    mudou.addEventListener('x', f)
    return () => mudou.removeEventListener('x', f)
  }, [])
  const modo: 'convite' | 'ios' | null = abertoComoApp() ? null : tem ? 'convite' : ehIos() ? 'ios' : null
  const abrirConvite = async () => {
    if (!convite) return
    await convite.prompt()
    await convite.userChoice.catch(() => null)
    convite = null
    setTem(false)
  }
  return { modo, abrirConvite }
}
