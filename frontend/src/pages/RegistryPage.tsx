import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'

import { api } from '../api/client'
import type { Category, Location, Supplier } from '../api/types'
import { useAuth } from '../auth/AuthContext'
import { Badge, ErrorBox, PageHeader, Spinner } from '../components/ui'
import { useCategories, useLocations, useSuppliers } from '../lib/lookups'

type Tab = 'categorias' | 'fornecedores' | 'locais'

export function RegistryPage() {
  const [tab, setTab] = useState<Tab>('categorias')
  return (
    <>
      <PageHeader title="Cadastros" subtitle="Categorias, fornecedores e locais de estoque" />
      <div className="tabs" role="tablist">
        {(['categorias', 'fornecedores', 'locais'] as Tab[]).map((t) => (
          <button
            key={t}
            type="button"
            role="tab"
            aria-selected={tab === t}
            className={tab === t ? 'active' : undefined}
            onClick={() => setTab(t)}
          >
            {t[0].toUpperCase() + t.slice(1)}
          </button>
        ))}
      </div>
      {tab === 'categorias' && <Categories />}
      {tab === 'fornecedores' && <Suppliers />}
      {tab === 'locais' && <Locations />}
    </>
  )
}

function useSave<T>(path: string, keys: string[][]) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ id, body, method }: { id?: number; body?: unknown; method: 'POST' | 'PATCH' | 'DELETE' }) =>
      api<T>(id ? `${path}/${id}` : path, { method, body }),
    onSuccess: () => keys.forEach((queryKey) => void queryClient.invalidateQueries({ queryKey })),
  })
}

function Categories() {
  const { isAdmin } = useAuth()
  const categories = useCategories()
  const save = useSave<Category>('/api/categories', [['categories']])
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')

  function submit(event: FormEvent) {
    event.preventDefault()
    if (name.trim().length < 2) return
    save.mutate(
      { method: 'POST', body: { name: name.trim(), description: description.trim() || null } },
      {
        onSuccess: () => {
          setName('')
          setDescription('')
        },
      },
    )
  }

  if (categories.isPending) return <Spinner />
  if (categories.error) return <ErrorBox error={categories.error} />
  return (
    <section className="card">
      <form className="inline-form" onSubmit={submit}>
        <input
          placeholder="Nova categoria"
          aria-label="Nome da categoria"
          value={name}
          maxLength={80}
          onChange={(e) => setName(e.target.value)}
        />
        <input
          placeholder="Descrição (opcional)"
          aria-label="Descrição"
          value={description}
          maxLength={255}
          onChange={(e) => setDescription(e.target.value)}
        />
        <button type="submit" className="btn btn-primary" disabled={save.isPending || name.trim().length < 2}>
          Adicionar
        </button>
      </form>
      {save.error && <ErrorBox error={save.error} />}
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Categoria</th>
              <th>Descrição</th>
              <th className="num">Produtos</th>
              {isAdmin && <th />}
            </tr>
          </thead>
          <tbody>
            {categories.data.map((c) => (
              <tr key={c.id}>
                <td>{c.name}</td>
                <td>{c.description ?? '—'}</td>
                <td className="num">{c.product_count}</td>
                {isAdmin && (
                  <td>
                    <button
                      type="button"
                      className="btn btn-small"
                      disabled={c.product_count > 0}
                      title={c.product_count > 0 ? 'Categoria em uso' : undefined}
                      onClick={() => save.mutate({ id: c.id, method: 'DELETE' })}
                    >
                      Excluir
                    </button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

const EMPTY_SUPPLIER = { name: '', contact_name: '', email: '', phone: '' }

function Suppliers() {
  const suppliers = useSuppliers()
  const save = useSave<Supplier>('/api/suppliers', [['suppliers']])
  const [form, setForm] = useState(EMPTY_SUPPLIER)

  function submit(event: FormEvent) {
    event.preventDefault()
    if (form.name.trim().length < 2) return
    const body = {
      name: form.name.trim(),
      contact_name: form.contact_name.trim() || null,
      email: form.email.trim() || null,
      phone: form.phone.trim() || null,
    }
    save.mutate({ method: 'POST', body }, { onSuccess: () => setForm(EMPTY_SUPPLIER) })
  }

  if (suppliers.isPending) return <Spinner />
  if (suppliers.error) return <ErrorBox error={suppliers.error} />
  return (
    <section className="card">
      <form className="inline-form" onSubmit={submit}>
        <input
          placeholder="Razão social"
          aria-label="Nome do fornecedor"
          value={form.name}
          maxLength={120}
          onChange={(e) => setForm({ ...form, name: e.target.value })}
        />
        <input
          placeholder="Contato"
          aria-label="Contato"
          value={form.contact_name}
          maxLength={120}
          onChange={(e) => setForm({ ...form, contact_name: e.target.value })}
        />
        <input
          placeholder="E-mail"
          aria-label="E-mail"
          type="email"
          value={form.email}
          onChange={(e) => setForm({ ...form, email: e.target.value })}
        />
        <input
          placeholder="Telefone"
          aria-label="Telefone"
          value={form.phone}
          maxLength={30}
          onChange={(e) => setForm({ ...form, phone: e.target.value })}
        />
        <button type="submit" className="btn btn-primary" disabled={save.isPending || form.name.trim().length < 2}>
          Adicionar
        </button>
      </form>
      {save.error && <ErrorBox error={save.error} />}
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Fornecedor</th>
              <th>Contato</th>
              <th>E-mail</th>
              <th>Telefone</th>
              <th className="num">Produtos</th>
              <th>Situação</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {suppliers.data.map((s) => (
              <tr key={s.id} className={s.is_active ? undefined : 'inactive'}>
                <td>{s.name}</td>
                <td>{s.contact_name ?? '—'}</td>
                <td>{s.email ?? '—'}</td>
                <td className="nowrap">{s.phone ?? '—'}</td>
                <td className="num">{s.product_count}</td>
                <td>
                  <Badge tone={s.is_active ? 'ok' : 'neutral'}>{s.is_active ? 'Ativo' : 'Inativo'}</Badge>
                </td>
                <td>
                  <button
                    type="button"
                    className="btn btn-small"
                    onClick={() => save.mutate({ id: s.id, method: 'PATCH', body: { is_active: !s.is_active } })}
                  >
                    {s.is_active ? 'Desativar' : 'Reativar'}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

function Locations() {
  const { isAdmin } = useAuth()
  const locations = useLocations()
  const save = useSave<Location>('/api/locations', [['locations']])
  const [code, setCode] = useState('')
  const [name, setName] = useState('')

  function submit(event: FormEvent) {
    event.preventDefault()
    save.mutate(
      { method: 'POST', body: { code: code.trim().toUpperCase(), name: name.trim() } },
      {
        onSuccess: () => {
          setCode('')
          setName('')
        },
      },
    )
  }

  if (locations.isPending) return <Spinner />
  if (locations.error) return <ErrorBox error={locations.error} />
  return (
    <section className="card">
      {isAdmin ? (
        <form className="inline-form" onSubmit={submit}>
          <input
            placeholder="Código (ex.: LOJA2)"
            aria-label="Código do local"
            value={code}
            maxLength={20}
            onChange={(e) => setCode(e.target.value)}
          />
          <input
            placeholder="Nome"
            aria-label="Nome do local"
            value={name}
            maxLength={80}
            onChange={(e) => setName(e.target.value)}
          />
          <button
            type="submit"
            className="btn btn-primary"
            disabled={save.isPending || code.trim().length < 2 || name.trim().length < 2}
          >
            Adicionar
          </button>
        </form>
      ) : (
        <p className="muted small">Somente administradores cadastram locais.</p>
      )}
      {save.error && <ErrorBox error={save.error} />}
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Código</th>
              <th>Nome</th>
              <th>Situação</th>
            </tr>
          </thead>
          <tbody>
            {locations.data.map((l) => (
              <tr key={l.id}>
                <td className="mono">{l.code}</td>
                <td>{l.name}</td>
                <td>
                  <Badge tone={l.is_active ? 'ok' : 'neutral'}>{l.is_active ? 'Ativo' : 'Inativo'}</Badge>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
