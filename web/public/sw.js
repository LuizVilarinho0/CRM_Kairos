/*
 * Kairos: service worker do app instalável (PWA).
 * - Nunca guarda nada da API (/api/...): dados do CRM vêm sempre do servidor, na hora.
 * - Guarda os arquivos do site com nome único por versão (/assets/...), para o app abrir mais rápido.
 * - Sem internet, a abertura de qualquer tela mostra offline.html.
 * - Avisos de mensagem das Conversas (Web Push): mostra o aviso e, ao tocar, abre a conversa.
 * Mudou algo aqui? Troque VERSAO, para os celulares pegarem a versão nova.
 */
const VERSAO = 'kairos-3'
const BASICOS = ['/offline.html', '/offline.css', '/icones/icone-192.png', '/favicon.svg']
const MAX_ARQUIVOS = 80

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(VERSAO).then((c) => c.addAll(BASICOS)).then(() => self.skipWaiting()))
})

self.addEventListener('activate', (e) => {
  e.waitUntil(
    caches.keys()
      .then((nomes) => Promise.all(nomes.filter((n) => n !== VERSAO).map((n) => caches.delete(n))))
      .then(() => self.clients.claim()),
  )
})

async function podar(cache) {
  const chaves = (await cache.keys()).filter((k) => new URL(k.url).pathname.startsWith('/assets/'))   // os BASICOS ficam
  for (const k of chaves.slice(0, Math.max(0, chaves.length - MAX_ARQUIVOS))) await cache.delete(k)
}

self.addEventListener('fetch', (e) => {
  const req = e.request
  if (req.method !== 'GET') return
  const url = new URL(req.url)
  if (url.origin !== self.location.origin || url.pathname.startsWith('/api/')) return   // API: sempre a rede

  if (req.mode === 'navigate') {
    e.respondWith(fetch(req).catch(() => caches.match('/offline.html')))
    return
  }
  if (BASICOS.includes(url.pathname)) {   // o que a tela "sem internet" usa: rede primeiro, guardado se cair
    e.respondWith(fetch(req).catch(() => caches.match(url.pathname)))
    return
  }
  if (url.pathname.startsWith('/assets/')) {   // nome muda a cada versão: pode guardar para sempre
    e.respondWith(
      caches.open(VERSAO).then(async (cache) => {
        const guardado = await cache.match(req)
        if (guardado) return guardado
        const resp = await fetch(req)
        if (resp.ok) { await cache.put(req, resp.clone()); podar(cache) }
        return resp
      }),
    )
  }
})

// ---------------------------------------------------------------- avisos de mensagem (Web Push)
// O conteúdo chega cifrado e só o aparelho lê: { titulo, texto, url, conversa, tag }.
// Cada mensagem tem a sua etiqueta (tag): cada uma vira um aviso, com som/vibração, sem substituir o anterior.
const IOS = /iPhone|iPad|iPod/.test(self.navigator.userAgent)
// a tela que cada janela está mostrando: o site troca de tela sem recarregar, e aí o endereço que o navegador
// informa aqui (client.url) continua o de quando a página abriu. O site manda a tela atual (conversas.tsx).
const telas = new Map()
self.addEventListener('message', (e) => {
  const d = e.data
  if (d && d.tipo === 'tela' && typeof d.caminho === 'string' && e.source && e.source.id) telas.set(e.source.id, d.caminho)
})
self.addEventListener('push', (e) => {
  let d = {}
  try { d = e.data ? e.data.json() : {} } catch { d = { texto: e.data ? e.data.text() : '' } }
  const tag = d.tag || `kairos-${Date.now()}`
  const url = d.url || '/conversas'
  e.waitUntil((async () => {
    // o navegador exige mostrar um aviso para cada push (senão o iPhone corta os avisos)
    await self.registration.showNotification(d.titulo || 'Kairos', {
      body: d.texto || 'Mensagem nova', tag, icon: '/icones/icone-192.png',
      data: { url, conversa: d.conversa ?? null },
    })
    // a pessoa já está OLHANDO essa conversa: o aviso fecha. No iPhone, não: lá o app em segundo plano às vezes
    // parece "na frente", e o aviso sumiria.
    if (IOS) return
    const janelas = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
    const olhando = (c) => (telas.get(c.id) || new URL(c.url).pathname) === url
    if (janelas.some((c) => c.focused && c.visibilityState === 'visible' && olhando(c))) {
      for (const n of await self.registration.getNotifications({ tag })) n.close()
    }
  })())
})

// tocar no aviso: abre a conversa (na janela do Kairos que já estiver aberta, ou numa nova)
self.addEventListener('notificationclick', (e) => {
  e.notification.close()
  const url = new URL((e.notification.data && e.notification.data.url) || '/conversas', self.location.origin)
  e.waitUntil((async () => {
    const janelas = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
    const j = janelas.find((c) => new URL(c.url).origin === self.location.origin)
    if (j) {
      await j.focus()
      j.postMessage({ tipo: 'abrir', caminho: url.pathname })
      return
    }
    await self.clients.openWindow(url.href)
  })())
})

// o navegador trocou o endereço dos avisos: autoriza de novo (se a sessão ainda valer; senão, na próxima abertura)
self.addEventListener('pushsubscriptionchange', (e) => {
  e.waitUntil((async () => {
    const r = await fetch('/api/chat/push', { credentials: 'same-origin' })
    const { chave } = await r.json()
    if (!chave) return
    const bin = atob(chave.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - (chave.length % 4)) % 4))
    const sub = await self.registration.pushManager.subscribe({
      userVisibleOnly: true, applicationServerKey: Uint8Array.from(bin, (c) => c.charCodeAt(0)),
    })
    const j = sub.toJSON()
    await fetch('/api/sessao/avisos', {
      method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-Kairos': '1' },
      body: JSON.stringify({ endpoint: j.endpoint, p256dh: j.keys.p256dh, auth: j.keys.auth }),
    })
  })().catch(() => undefined))
})
