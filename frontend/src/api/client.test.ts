import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { jsonResponse } from '../test/utils'
import { api, ApiError, logoutReason, saveSession, serverState, sessionStore, SLOW_REQUEST_MS } from './client'
import type { TokenPair } from './types'

const user = { id: 1, username: 'admin', full_name: 'Admin', role: 'admin' as const, is_active: true, created_at: '' }
const pair = (n: number): TokenPair => ({
  access_token: `access-${n}`,
  refresh_token: `refresh-${n}`,
  token_type: 'bearer',
  expires_in: 1800,
  user,
})

function authHeader(init?: RequestInit): string | undefined {
  return (init?.headers as Record<string, string> | undefined)?.Authorization
}

describe('api client', () => {
  beforeEach(() => {
    saveSession(pair(1))
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    vi.useRealTimers()
  })

  it('envia o token Bearer e renova a sessão uma vez quando recebe 401', async () => {
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url.endsWith('/api/auth/refresh')) {
        expect(JSON.parse(String(init?.body))).toEqual({ refresh_token: 'refresh-1' })
        return jsonResponse(pair(2))
      }
      return authHeader(init) === 'Bearer access-2' ? jsonResponse({ ok: true }) : jsonResponse({ detail: 'x' }, 401)
    })
    vi.stubGlobal('fetch', fetchMock)

    await expect(api('/api/dashboard')).resolves.toEqual({ ok: true })
    expect(sessionStore.get()?.accessToken).toBe('access-2')
    expect(fetchMock).toHaveBeenCalledTimes(3) // original (401), refresh, repetição
  })

  it('requisições simultâneas compartilham a mesma renovação', async () => {
    let refreshCalls = 0
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url.endsWith('/api/auth/refresh')) {
          refreshCalls += 1
          return jsonResponse(pair(2))
        }
        return authHeader(init) === 'Bearer access-2' ? jsonResponse([]) : jsonResponse({}, 401)
      }),
    )
    await Promise.all([api('/api/a'), api('/api/b'), api('/api/c')])
    expect(refreshCalls).toBe(1)
  })

  it('encerra a sessão como expirada quando a renovação falha', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => jsonResponse({ detail: 'Sessão expirada. Entre novamente.' }, 401)),
    )
    await expect(api('/api/products')).rejects.toMatchObject({ status: 401 })
    expect(sessionStore.get()).toBeNull()
    expect(logoutReason.get()).toBe('expired')
    expect(localStorage.getItem('smart-stock.session')).toBeNull()
  })

  it('converte erros da API em mensagens legíveis', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        jsonResponse({ detail: [{ loc: ['body', 'quantity'], msg: 'Input should be greater than 0' }] }, 422),
      ),
    )
    const error = await api('/api/movements', { method: 'POST', body: {} }).catch((e: unknown) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).message).toBe('Dados inválidos em "quantity": Input should be greater than 0')
  })

  it('marca o servidor como "acordando" quando a resposta demora (cold start do Render)', async () => {
    vi.useFakeTimers()
    serverState.set('unknown')
    const { promise, resolve } = Promise.withResolvers<Response>()
    vi.stubGlobal(
      'fetch',
      vi.fn(() => promise),
    )
    const request = api('/api/dashboard')
    await vi.advanceTimersByTimeAsync(SLOW_REQUEST_MS + 10)
    expect(serverState.get()).toBe('waking')
    resolve(jsonResponse({}))
    await request
    expect(serverState.get()).toBe('ready')
  })
})
