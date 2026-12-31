import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router'

import { api } from '../api/client'
import type { Page, Product, ProductInput, StockStatus } from '../api/types'
import { Badge, Empty, ErrorBox, Modal, PageHeader, Pagination, Spinner } from '../components/ui'
import { formatMoney, formatQty, STOCK_STATUS, UNITS } from '../lib/format'
import { useCategories, useSuppliers } from '../lib/lookups'
import { validateProduct } from '../lib/validation'

const PAGE_SIZE = 15

export function ProductsPage() {
  const [params, setParams] = useSearchParams()
  const [editing, setEditing] = useState<Product | 'new' | null>(null)
  const page = Number(params.get('page') ?? 1)
  const filters = {
    q: params.get('q') ?? '',
    category_id: params.get('category_id') ?? '',
    supplier_id: params.get('supplier_id') ?? '',
    stock: params.get('stock') ?? '',
    active: params.get('active') ?? 'true',
  }
  const categories = useCategories()
  const suppliers = useSuppliers()
  const { data, error, isPending, refetch } = useQuery({
    queryKey: ['products', filters, page],
    queryFn: () => api<Page<Product>>('/api/products', { query: { ...filters, page, page_size: PAGE_SIZE } }),
    placeholderData: keepPreviousData,
  })

  function setFilter(key: string, value: string) {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    next.delete('page')
    setParams(next, { replace: true })
  }

  return (
    <>
      <PageHeader
        title="Produtos"
        subtitle="Cadastro com SKU, custo, preço, estoque mínimo e prazo de entrega"
        actions={
          <button type="button" className="btn btn-primary" onClick={() => setEditing('new')}>
            Novo produto
          </button>
        }
      />
      <section className="card filters" aria-label="Filtros">
        <input
          type="search"
          placeholder="Buscar por SKU ou nome"
          aria-label="Buscar"
          defaultValue={filters.q}
          onChange={(e) => setFilter('q', e.target.value)}
        />
        <select
          aria-label="Categoria"
          value={filters.category_id}
          onChange={(e) => setFilter('category_id', e.target.value)}
        >
          <option value="">Todas as categorias</option>
          {categories.data?.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
        <select
          aria-label="Fornecedor"
          value={filters.supplier_id}
          onChange={(e) => setFilter('supplier_id', e.target.value)}
        >
          <option value="">Todos os fornecedores</option>
          {suppliers.data?.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </select>
        <select
          aria-label="Situação do estoque"
          value={filters.stock}
          onChange={(e) => setFilter('stock', e.target.value)}
        >
          <option value="">Qualquer situação</option>
          {(Object.keys(STOCK_STATUS) as StockStatus[]).map((s) => (
            <option key={s} value={s}>
              {STOCK_STATUS[s].label}
            </option>
          ))}
        </select>
        <select aria-label="Ativos" value={filters.active} onChange={(e) => setFilter('active', e.target.value)}>
          <option value="true">Ativos</option>
          <option value="false">Inativos</option>
          <option value="">Todos</option>
        </select>
      </section>

      {isPending ? (
        <Spinner />
      ) : error ? (
        <ErrorBox error={error} onRetry={() => void refetch()} />
      ) : data.items.length === 0 ? (
        <Empty>Nenhum produto encontrado com esses filtros.</Empty>
      ) : (
        <section className="card">
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>SKU</th>
                  <th>Produto</th>
                  <th>Categoria</th>
                  <th className="num">Saldo</th>
                  <th className="num">Mínimo</th>
                  <th className="num">Custo médio</th>
                  <th className="num">Preço</th>
                  <th>Situação</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {data.items.map((p) => (
                  <tr key={p.id} className={p.is_active ? undefined : 'inactive'}>
                    <td className="mono">{p.sku}</td>
                    <td>
                      <Link to={`/produtos/${p.id}`}>{p.name}</Link>
                    </td>
                    <td>{p.category_name ?? '—'}</td>
                    <td className="num">
                      {formatQty(p.on_hand)} {p.unit}
                    </td>
                    <td className="num">{formatQty(p.min_stock)}</td>
                    <td className="num">{formatMoney(p.avg_cost)}</td>
                    <td className="num">{formatMoney(p.price)}</td>
                    <td>
                      <Badge tone={STOCK_STATUS[p.status].tone}>{STOCK_STATUS[p.status].label}</Badge>
                    </td>
                    <td>
                      <button type="button" className="btn btn-small" onClick={() => setEditing(p)}>
                        Editar
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination
            page={page}
            pageSize={PAGE_SIZE}
            total={data.total}
            onChange={(p) => {
              const next = new URLSearchParams(params)
              next.set('page', String(p))
              setParams(next)
            }}
          />
        </section>
      )}
      <Modal
        title={editing === 'new' ? 'Novo produto' : 'Editar produto'}
        open={editing !== null}
        onClose={() => setEditing(null)}
        wide
      >
        {editing !== null && (
          <ProductForm product={editing === 'new' ? null : editing} onDone={() => setEditing(null)} />
        )}
      </Modal>
    </>
  )
}

function toInput(product: Product | null): ProductInput {
  return {
    sku: product?.sku ?? '',
    name: product?.name ?? '',
    description: product?.description ?? null,
    category_id: product?.category_id ?? null,
    supplier_id: product?.supplier_id ?? null,
    unit: product?.unit ?? 'UN',
    cost: product?.cost ?? 0,
    price: product?.price ?? 0,
    min_stock: product?.min_stock ?? 0,
    lead_time_days: product?.lead_time_days ?? 7,
    is_active: product?.is_active ?? true,
  }
}

function ProductForm({ product, onDone }: { product: Product | null; onDone: () => void }) {
  const queryClient = useQueryClient()
  const categories = useCategories()
  const suppliers = useSuppliers()
  const [form, setForm] = useState<ProductInput>(() => toInput(product))
  const [errors, setErrors] = useState<string[]>([])
  const save = useMutation({
    mutationFn: (input: ProductInput) =>
      product
        ? api<Product>(`/api/products/${product.id}`, { method: 'PATCH', body: input })
        : api<Product>('/api/products', { method: 'POST', body: input }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['products'] })
      void queryClient.invalidateQueries({ queryKey: ['product'] })
      onDone()
    },
  })

  function set<K extends keyof ProductInput>(key: K, value: ProductInput[K]) {
    setForm((f) => ({ ...f, [key]: value }))
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    const found = validateProduct(form)
    setErrors(found)
    if (found.length === 0) save.mutate({ ...form, sku: form.sku.trim(), name: form.name.trim() })
  }

  return (
    <form className="form-grid" onSubmit={submit} noValidate>
      <label>
        SKU
        <input value={form.sku} onChange={(e) => set('sku', e.target.value)} required maxLength={40} />
      </label>
      <label className="span-2">
        Nome
        <input value={form.name} onChange={(e) => set('name', e.target.value)} required maxLength={120} />
      </label>
      <label>
        Categoria
        <select
          value={form.category_id ?? ''}
          onChange={(e) => set('category_id', e.target.value ? Number(e.target.value) : null)}
        >
          <option value="">Sem categoria</option>
          {categories.data?.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
      </label>
      <label>
        Fornecedor principal
        <select
          value={form.supplier_id ?? ''}
          onChange={(e) => set('supplier_id', e.target.value ? Number(e.target.value) : null)}
        >
          <option value="">Sem fornecedor</option>
          {suppliers.data?.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </select>
      </label>
      <label>
        Unidade
        <select value={form.unit} onChange={(e) => set('unit', e.target.value)}>
          {UNITS.map((u) => (
            <option key={u}>{u}</option>
          ))}
        </select>
      </label>
      <label>
        Custo de referência (R$)
        <input
          type="number"
          min={0}
          step="0.01"
          value={form.cost}
          onChange={(e) => set('cost', e.target.valueAsNumber)}
        />
      </label>
      <label>
        Preço de venda (R$)
        <input
          type="number"
          min={0}
          step="0.01"
          value={form.price}
          onChange={(e) => set('price', e.target.valueAsNumber)}
        />
      </label>
      <label>
        Estoque mínimo
        <input
          type="number"
          min={0}
          step="any"
          value={form.min_stock}
          onChange={(e) => set('min_stock', e.target.valueAsNumber)}
        />
      </label>
      <label>
        Prazo de entrega (dias)
        <input
          type="number"
          min={0}
          max={365}
          step={1}
          value={form.lead_time_days}
          onChange={(e) => set('lead_time_days', e.target.valueAsNumber)}
        />
      </label>
      <label className="checkbox">
        <input type="checkbox" checked={form.is_active} onChange={(e) => set('is_active', e.target.checked)} />
        Ativo
      </label>
      <label className="span-3">
        Descrição
        <textarea
          rows={2}
          maxLength={500}
          value={form.description ?? ''}
          onChange={(e) => set('description', e.target.value || null)}
        />
      </label>
      {(errors.length > 0 || save.error) && (
        <div className="alert alert-danger span-3" role="alert">
          {errors.length > 0 ? (
            <ul>
              {errors.map((e) => (
                <li key={e}>{e}</li>
              ))}
            </ul>
          ) : (
            save.error?.message
          )}
        </div>
      )}
      <div className="form-actions span-3">
        <button type="button" className="btn" onClick={onDone}>
          Cancelar
        </button>
        <button type="submit" className="btn btn-primary" disabled={save.isPending}>
          {save.isPending ? 'Salvando…' : 'Salvar'}
        </button>
      </div>
    </form>
  )
}
