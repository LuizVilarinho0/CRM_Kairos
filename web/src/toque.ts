/**
 * Celular e tablet (tela de toque). Vale para todas as janelas e telas, sem nada em cada componente.
 *
 * 1. Teclado: arrastar o dedo para rolar fecha o teclado (o campo perde o foco), como nos apps.
 *    Não fecha se o arrasto começou dentro do próprio campo (ex.: rolar o texto de uma observação longa).
 * 2. Fundo travado: com uma janela (.modal-fundo) ou a folha Mais (.mais-fundo) aberto, a página de trás não rola.
 *    No computador o CSS já resolve (html:has(.modal-fundo) em layout.css); o Safari do iPhone ignora esse
 *    overflow no toque, então aqui a página é "presa" no lugar e volta para o mesmo ponto ao fechar.
 */
const ehToque = () => window.matchMedia?.('(hover: none), (pointer: coarse)').matches ?? false

const SEM_TECLADO = new Set(['button', 'checkbox', 'radio', 'range', 'color', 'file', 'submit', 'reset', 'image', 'hidden'])
const abreTeclado = (el: Element | null): el is HTMLElement =>
  el instanceof HTMLTextAreaElement ||
  (el instanceof HTMLInputElement && !SEM_TECLADO.has(el.type)) ||
  (el instanceof HTMLElement && el.isContentEditable)

if (typeof window !== 'undefined') {
  // ---------------------------------------------------------------- 1. teclado
  let inicio: { y: number; alvo: EventTarget | null } | null = null
  document.addEventListener('touchstart', (e) => {
    inicio = e.touches.length === 1 ? { y: e.touches[0].clientY, alvo: e.target } : null
  }, { passive: true, capture: true })
  document.addEventListener('touchmove', (e) => {
    if (!inicio || e.touches.length !== 1) return
    const campo = document.activeElement
    if (!abreTeclado(campo)) return
    if (inicio.alvo instanceof Node && campo.contains(inicio.alvo)) return   // rolando dentro do próprio campo
    if (Math.abs(e.touches[0].clientY - inicio.y) < 10) return              // toque parado, não é rolagem
    campo.blur()
    inicio = null
  }, { passive: true, capture: true })

  // ---------------------------------------------------------------- 2. fundo travado
  let travadoEm: number | null = null
  const corpo = () => document.body.style
  const atualizar = () => {
    const aberto = !!document.querySelector('.modal-fundo, .mais-fundo')
    if (aberto && travadoEm == null && ehToque()) {
      travadoEm = window.scrollY
      Object.assign(corpo(), { position: 'fixed', top: `-${travadoEm}px`, left: '0', right: '0', width: '100%' })
    } else if (!aberto && travadoEm != null) {
      const voltar = travadoEm
      travadoEm = null
      Object.assign(corpo(), { position: '', top: '', left: '', right: '', width: '' })
      window.scrollTo({ top: voltar, behavior: 'instant' })
    }
  }
  let agendado = false
  const observar = () => {
    new MutationObserver(() => {
      if (agendado) return
      agendado = true
      requestAnimationFrame(() => { agendado = false; atualizar() })
    }).observe(document.body, { childList: true, subtree: true })
  }
  if (document.body) observar()
  else document.addEventListener('DOMContentLoaded', observar)
}

export {}
