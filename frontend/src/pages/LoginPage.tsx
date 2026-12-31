import { useQuery } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router'

import { api } from '../api/client'
import type { DemoInfo } from '../api/types'
import { useAuth } from '../auth/AuthContext'

export function LoginPage() {
  const { user, login, reason } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const from = (location.state as { from?: string } | null)?.from ?? '/'
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const demo = useQuery({
    queryKey: ['demo-info'],
    queryFn: () => api<DemoInfo>('/api/auth/demo', { auth: false }),
    staleTime: Infinity,
    retry: 3,
  })

  if (user) return <Navigate to={from} replace />

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!username.trim() || !password) {
      setError('Informe usuário e senha.')
      return
    }
    setSubmitting(true)
    setError(null)
    try {
      await login(username, password)
      navigate(from, { replace: true })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Falha no login.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="login-page">
      <section className="login-card">
        <div className="brand brand-large">
          <span className="brand-logo" aria-hidden="true" />
          <div>
            <strong>Smart Stock</strong>
            <small>Gestão de estoque com reposição inteligente</small>
          </div>
        </div>
        {reason === 'expired' && (
          <div className="alert alert-warn" role="status">
            Sua sessão expirou. Entre novamente para continuar.
          </div>
        )}
        <form onSubmit={submit} noValidate>
          <label>
            Usuário
            <input
              name="username"
              autoComplete="username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              autoFocus
            />
          </label>
          <label>
            Senha
            <input
              name="password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
          {error && (
            <div className="alert alert-danger" role="alert">
              {error}
            </div>
          )}
          <button type="submit" className="btn btn-primary btn-block" disabled={submitting}>
            {submitting ? 'Entrando…' : 'Entrar'}
          </button>
        </form>
        {demo.data?.enabled && (
          <div className="demo-box" aria-label="Acesso de demonstração">
            <strong>Acesso de demonstração</strong>
            <p>
              Senha <code>{demo.data.password}</code> para os usuários abaixo. Os dados são fictícios e o banco é
              recriado quando o servidor reinicia.
            </p>
            <div className="demo-users">
              {demo.data.users.map((u) => (
                <button
                  key={u.username}
                  type="button"
                  className="btn btn-small"
                  onClick={() => {
                    setUsername(u.username)
                    setPassword(demo.data?.password ?? '')
                  }}
                >
                  Usar <code>{u.username}</code> ({u.role === 'admin' ? 'administrador' : 'operador'})
                </button>
              ))}
            </div>
          </div>
        )}
      </section>
      <p className="login-footer">
        Projeto de portfólio de Felipe Barboza ·{' '}
        <a href="https://github.com/FelipeBarboza1990/smart-stock" target="_blank" rel="noreferrer">
          código no GitHub
        </a>
      </p>
    </div>
  )
}
