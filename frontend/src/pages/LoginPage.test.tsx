import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { sessionStore } from '../api/client'
import { jsonResponse, renderWithProviders } from '../test/utils'
import { LoginPage } from './LoginPage'

const demo = {
  enabled: true,
  password: 'demo1234',
  users: [
    { username: 'admin', role: 'admin' },
    { username: 'operador', role: 'operador' },
  ],
}

describe('LoginPage', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('mostra as credenciais de demonstração e entra com um clique', async () => {
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (url.endsWith('/api/auth/demo')) return jsonResponse(demo)
      if (url.endsWith('/api/auth/login')) {
        expect(JSON.parse(String(init?.body))).toEqual({ username: 'operador', password: 'demo1234' })
        return jsonResponse({
          access_token: 'a',
          refresh_token: 'r',
          token_type: 'bearer',
          expires_in: 1800,
          user: {
            id: 2,
            username: 'operador',
            full_name: 'Operador',
            role: 'operador',
            is_active: true,
            created_at: '',
          },
        })
      }
      return jsonResponse({}, 404)
    })
    vi.stubGlobal('fetch', fetchMock)
    renderWithProviders(<LoginPage />, '/login')

    await userEvent.click(await screen.findByRole('button', { name: /operador/i }))
    expect(screen.getByLabelText('Usuário')).toHaveValue('operador')
    await userEvent.click(screen.getByRole('button', { name: 'Entrar' }))
    await waitFor(() => expect(sessionStore.get()?.user.username).toBe('operador'))
  })

  it('exibe o erro do servidor e não grava sessão', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) =>
        url.endsWith('/api/auth/demo')
          ? jsonResponse({ enabled: false, password: null, users: [] })
          : jsonResponse({ detail: 'Usuário ou senha inválidos.' }, 401),
      ),
    )
    renderWithProviders(<LoginPage />, '/login')
    await userEvent.type(screen.getByLabelText('Usuário'), 'admin')
    await userEvent.type(screen.getByLabelText('Senha'), 'errada')
    await userEvent.click(screen.getByRole('button', { name: 'Entrar' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Usuário ou senha inválidos.')
    expect(screen.queryByText('Acesso de demonstração')).not.toBeInTheDocument()
    expect(sessionStore.get()).toBeNull()
  })
})
