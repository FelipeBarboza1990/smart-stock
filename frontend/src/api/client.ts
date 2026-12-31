import type { TokenPair, User } from './types'

/** URL da API. No GitHub Pages vem do build (VITE_API_URL apontando para o Render). */
export const API_URL = (import.meta.env.VITE_API_URL ?? 'http://localhost:8000').replace(/\/$/, '')

/** Depois desse tempo sem resposta, a tela avisa que o servidor gratuito está acordando. */
export const SLOW_REQUEST_MS = 2500

type Listener = () => void

export interface Store<T> {
  get: () => T
  set: (value: T) => void
  subscribe: (listener: Listener) => () => void
}

export function createStore<T>(initial: T): Store<T> {
  let value = initial
  const listeners = new Set<Listener>()
  return {
    get: () => value,
    set: (next) => {
      if (Object.is(next, value)) return
      value = next
      listeners.forEach((l) => l())
    },
    subscribe: (listener) => {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
  }
}

// --- sessão ----------------------------------------------------------------------------------------

export interface Session {
  accessToken: string
  refreshToken: string
  user: User
}

export type LogoutReason = 'logout' | 'expired'

const SESSION_KEY = 'smart-stock.session'

function readSession(): Session | null {
  try {
    const raw = localStorage.getItem(SESSION_KEY)
    return raw ? (JSON.parse(raw) as Session) : null
  } catch {
    return null
  }
}

export const sessionStore = createStore<Session | null>(readSession())
export const logoutReason = createStore<LogoutReason | null>(null)

export function saveSession(pair: TokenPair): Session {
  const session = { accessToken: pair.access_token, refreshToken: pair.refresh_token, user: pair.user }
  localStorage.setItem(SESSION_KEY, JSON.stringify(session))
  sessionStore.set(session)
  logoutReason.set(null)
  return session
}

export function clearSession(reason: LogoutReason): void {
  localStorage.removeItem(SESSION_KEY)
  sessionStore.set(null)
  logoutReason.set(reason)
}

// --- estado do servidor (cold start do Render) ------------------------------------------------------

export type ServerState = 'unknown' | 'waking' | 'ready' | 'unreachable'
export const serverState = createStore<ServerState>('unknown')

// --- requisições -----------------------------------------------------------------------------------

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

interface ValidationIssue {
  loc?: (string | number)[]
  msg?: string
}

async function toApiError(res: Response): Promise<ApiError> {
  let message = `Erro ${res.status}`
  try {
    const body = (await res.json()) as { detail?: string | ValidationIssue[] }
    if (typeof body.detail === 'string') message = body.detail
    else if (Array.isArray(body.detail) && body.detail.length > 0) {
      const issue = body.detail[0]
      const field = issue.loc?.filter((p) => p !== 'body').join('.')
      message = `Dados inválidos${field ? ` em "${field}"` : ''}: ${issue.msg ?? 'verifique os campos'}`
    }
  } catch {
    // corpo não é JSON: mantém a mensagem genérica
  }
  if (res.status === 429) message = message || 'Muitas tentativas. Aguarde alguns minutos.'
  return new ApiError(res.status, message)
}

async function send(path: string, init: RequestInit): Promise<Response> {
  const slow = setTimeout(() => {
    if (serverState.get() !== 'ready') serverState.set('waking')
  }, SLOW_REQUEST_MS)
  try {
    const res = await fetch(`${API_URL}${path}`, init)
    serverState.set('ready')
    return res
  } catch {
    serverState.set('unreachable')
    throw new ApiError(0, 'Não foi possível falar com o servidor. Verifique a conexão e tente de novo.')
  } finally {
    clearTimeout(slow)
  }
}

let refreshing: Promise<boolean> | null = null

/** Troca o token de renovação por um novo par. Chamadas simultâneas compartilham a mesma renovação. */
export function refreshSession(): Promise<boolean> {
  const session = sessionStore.get()
  if (!session) return Promise.resolve(false)
  refreshing ??= (async () => {
    try {
      const res = await send('/api/auth/refresh', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: session.refreshToken }),
      })
      if (!res.ok) return false
      saveSession((await res.json()) as TokenPair)
      return true
    } catch {
      return false
    }
  })().finally(() => {
    refreshing = null
  })
  return refreshing
}

type Query = Record<string, string | number | boolean | (string | number)[] | null | undefined>

export function buildQuery(query?: Query): string {
  if (!query) return ''
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === '') continue
    if (Array.isArray(value)) value.forEach((v) => params.append(key, String(v)))
    else params.append(key, String(value))
  }
  const text = params.toString()
  return text ? `?${text}` : ''
}

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  query?: Query
  auth?: boolean
}

async function authorized(path: string, options: RequestOptions, accept: string): Promise<Response> {
  const { method = 'GET', body, query, auth = true } = options
  const url = `${path}${buildQuery(query)}`
  const attempt = () => {
    const headers: Record<string, string> = { Accept: accept }
    if (body !== undefined) headers['Content-Type'] = 'application/json'
    const token = sessionStore.get()?.accessToken
    if (auth && token) headers.Authorization = `Bearer ${token}`
    return send(url, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) })
  }
  let res = await attempt()
  if (res.status === 401 && auth && sessionStore.get()) {
    // Token de acesso vencido: tenta renovar uma vez e repete a requisição.
    if (await refreshSession()) res = await attempt()
    if (res.status === 401) {
      clearSession('expired')
      throw new ApiError(401, 'Sua sessão expirou. Entre novamente.')
    }
  }
  if (!res.ok) throw await toApiError(res)
  return res
}

export async function api<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const res = await authorized(path, options, 'application/json')
  if (res.status === 204) return undefined as T
  return (await res.json()) as T
}

/** Baixa um arquivo autenticado (o token vai no cabeçalho, então não dá para usar um link simples). */
export async function download(path: string, filename: string, query?: Query): Promise<void> {
  const res = await authorized(path, { query }, 'text/csv')
  const url = URL.createObjectURL(await res.blob())
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}

function delay(ms: number): Promise<void> {
  const { promise, resolve } = Promise.withResolvers<void>()
  setTimeout(resolve, ms)
  return promise
}

/** Acorda a API (plano gratuito do Render hiberna): tenta /health até responder ou estourar o prazo. */
export async function wakeServer(timeoutMs = 120_000, intervalMs = 3000): Promise<boolean> {
  const deadline = Date.now() + timeoutMs
  while (Date.now() < deadline) {
    try {
      const res = await send('/health', { headers: { Accept: 'application/json' } })
      if (res.ok) return true
    } catch {
      // servidor ainda subindo: o proxy pode recusar a conexão
    }
    serverState.set('waking')
    await delay(intervalMs)
  }
  serverState.set('unreachable')
  return false
}
