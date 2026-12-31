import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'

import { api } from '../api/client'
import type { AuditEvent, Page, Role, User } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { Badge, ErrorBox, PageHeader, Pagination, Spinner } from '../components/ui'
import { formatDateTime } from '../lib/format'

export function UsersPage() {
  const { user: me } = useAuth()
  const queryClient = useQueryClient()
  const users = useQuery({ queryKey: ['users'], queryFn: () => api<User[]>('/api/users') })
  const [form, setForm] = useState({ username: '', full_name: '', role: 'operador' as Role, password: '' })
  const [formError, setFormError] = useState<string | null>(null)
  const invalidate = () => void queryClient.invalidateQueries({ queryKey: ['users'] })
  const create = useMutation({
    mutationFn: (body: typeof form) => api<User>('/api/users', { method: 'POST', body }),
    onSuccess: () => {
      setForm({ username: '', full_name: '', role: 'operador', password: '' })
      invalidate()
    },
  })
  const update = useMutation({
    mutationFn: ({ id, body }: { id: number; body: Partial<User> }) =>
      api<User>(`/api/users/${id}`, { method: 'PATCH', body }),
    onSuccess: invalidate,
  })

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!/^[a-zA-Z0-9._-]{3,50}$/.test(form.username))
      return setFormError('Login: 3 a 50 letras, números, ponto ou hífen.')
    if (form.full_name.trim().length < 2) return setFormError('Informe o nome completo.')
    if (form.password.length < 8) return setFormError('A senha precisa ter pelo menos 8 caracteres.')
    setFormError(null)
    create.mutate({ ...form, full_name: form.full_name.trim() })
  }

  return (
    <>
      <PageHeader
        title="Usuários"
        subtitle="Perfis: administrador (gestão de usuários, locais e exclusões) e operador"
      />
      <section className="card">
        <form className="inline-form" onSubmit={submit} noValidate>
          <input
            placeholder="Login"
            aria-label="Login"
            value={form.username}
            onChange={(e) => setForm({ ...form, username: e.target.value })}
          />
          <input
            placeholder="Nome completo"
            aria-label="Nome completo"
            value={form.full_name}
            onChange={(e) => setForm({ ...form, full_name: e.target.value })}
          />
          <select
            aria-label="Perfil"
            value={form.role}
            onChange={(e) => setForm({ ...form, role: e.target.value as Role })}
          >
            <option value="operador">Operador</option>
            <option value="admin">Administrador</option>
          </select>
          <input
            placeholder="Senha (mín. 8)"
            aria-label="Senha"
            type="password"
            autoComplete="new-password"
            value={form.password}
            onChange={(e) => setForm({ ...form, password: e.target.value })}
          />
          <button type="submit" className="btn btn-primary" disabled={create.isPending}>
            Criar usuário
          </button>
        </form>
        {(formError || create.error) && <ErrorBox error={new Error(formError ?? create.error?.message)} />}
        {update.error && <ErrorBox error={update.error} />}
        {users.isPending ? (
          <Spinner />
        ) : users.error ? (
          <ErrorBox error={users.error} />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Login</th>
                  <th>Nome</th>
                  <th>Perfil</th>
                  <th>Situação</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {users.data.map((u) => (
                  <tr key={u.id} className={u.is_active ? undefined : 'inactive'}>
                    <td className="mono">{u.username}</td>
                    <td>{u.full_name}</td>
                    <td>{u.role === 'admin' ? 'Administrador' : 'Operador'}</td>
                    <td>
                      <Badge tone={u.is_active ? 'ok' : 'neutral'}>{u.is_active ? 'Ativo' : 'Inativo'}</Badge>
                    </td>
                    <td className="nowrap">
                      {u.id !== me?.id && (
                        <>
                          <button
                            type="button"
                            className="btn btn-small"
                            onClick={() =>
                              update.mutate({ id: u.id, body: { role: u.role === 'admin' ? 'operador' : 'admin' } })
                            }
                          >
                            {u.role === 'admin' ? 'Tornar operador' : 'Tornar admin'}
                          </button>{' '}
                          <button
                            type="button"
                            className="btn btn-small"
                            onClick={() => update.mutate({ id: u.id, body: { is_active: !u.is_active } })}
                          >
                            {u.is_active ? 'Desativar' : 'Reativar'}
                          </button>
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  )
}

const ACTIONS: Record<string, string> = {
  create: 'criou',
  update: 'alterou',
  delete: 'excluiu',
  send: 'enviou',
  receive: 'recebeu',
  cancel: 'cancelou',
}
const ENTITIES: Record<string, string> = {
  product: 'produto',
  category: 'categoria',
  supplier: 'fornecedor',
  location: 'local',
  user: 'usuário',
  purchase_order: 'pedido de compra',
}

export function AuditPage() {
  const [page, setPage] = useState(1)
  const [entity, setEntity] = useState('')
  const audit = useQuery({
    queryKey: ['audit', entity, page],
    queryFn: () => api<Page<AuditEvent>>('/api/audit', { query: { entity, page, page_size: 30 } }),
    placeholderData: keepPreviousData,
  })
  return (
    <>
      <PageHeader
        title="Auditoria"
        subtitle="Alterações em cadastros, usuários e pedidos. Movimentos de estoque têm o próprio histórico."
      />
      <section className="card filters">
        <select
          aria-label="Entidade"
          value={entity}
          onChange={(e) => {
            setEntity(e.target.value)
            setPage(1)
          }}
        >
          <option value="">Todas as entidades</option>
          {Object.entries(ENTITIES).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </select>
      </section>
      {audit.isPending ? (
        <Spinner />
      ) : audit.error ? (
        <ErrorBox error={audit.error} />
      ) : (
        <section className="card">
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Quando</th>
                  <th>Quem</th>
                  <th>O quê</th>
                  <th>Detalhes</th>
                </tr>
              </thead>
              <tbody>
                {audit.data.items.map((e) => (
                  <tr key={e.id}>
                    <td className="nowrap">{formatDateTime(e.created_at)}</td>
                    <td>{e.user_name ?? 'sistema'}</td>
                    <td>
                      {ACTIONS[e.action] ?? e.action} {ENTITIES[e.entity] ?? e.entity} #{e.entity_id}
                    </td>
                    <td className="mono small">{e.details ? JSON.stringify(e.details) : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination page={page} pageSize={30} total={audit.data.total} onChange={setPage} />
        </section>
      )}
    </>
  )
}
