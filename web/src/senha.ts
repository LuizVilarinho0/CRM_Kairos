/** Regras da senha nova (as mesmas que o banco confere em crm._validar_senha). */
export function regrasSenha(nova: string, repetir: string) {
  return [
    { ok: nova.length >= 12, texto: 'Pelo menos 12 caracteres' },
    { ok: /[A-Za-zÀ-ÿ]/.test(nova) && /\d/.test(nova), texto: 'Letras e números' },
    { ok: nova.length > 0 && nova === repetir, texto: 'As duas senhas iguais' },
  ]
}
