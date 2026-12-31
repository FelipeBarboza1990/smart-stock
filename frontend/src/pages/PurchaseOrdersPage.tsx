import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router'

import { api } from '../api/client'
import type { OrderStatus, Page, PurchaseOrder } from '../api/types'
import { Badge, Empty, ErrorBox, Modal, PageHeader, Pagination, Spinner } from '../components/ui'
import { formatDateTime, formatMoney, ORDER_STATUS } from '../lib/format'
import { useActiveProducts, useLocations, useSuppliers } from '../lib/lookups'
import { parseNumber } from '../lib/validation'

const PAGE_SIZE = 20

export function PurchaseOrdersPage() {
  const [status, setStatus] = useState('')
  const [page, setPage] = useState(1)
  const [creating, setCreating] = useState(false)
  const { data, error, isPending, refetch } = useQuery({
    queryKey: ['purchase-orders', status, page],
    queryFn: () => api<Page<PurchaseOrder>>('/api/purchase-orders', { query: { status, page, page_size: PAGE_SIZE } }),
    placeholderData: keepPreviousData,
  })
  return (
    <>
      <PageHeader
        title="Pedidos de compra"
        subtitle="Rascunho → enviado → recebido (parcial ou total) ou cancelado"
        actions={
          <button type="button" className="btn btn-primary" onClick={() => setCreating(true)}>
            Novo pedido
          </button>
        }
      />
      <section className="card filters" aria-label="Filtros">
        <select
          aria-label="Status"
          value={status}
          onChange={(e) => {
            setStatus(e.target.value)
            setPage(1)
          }}
        >
          <option value="">Todos os status</option>
          {(Object.keys(ORDER_STATUS) as OrderStatus[]).map((s) => (
            <option key={s} value={s}>
              {ORDER_STATUS[s].label}
            </option>
          ))}
        </select>
      </section>
      {isPending ? (
        <Spinner />
      ) : error ? (
        <ErrorBox error={error} onRetry={() => void refetch()} />
      ) : data.items.length === 0 ? (
        <Empty>Nenhum pedido encontrado.</Empty>
      ) : (
        <section className="card">
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Número</th>
                  <th>Fornecedor</th>
                  <th>Destino</th>
                  <th>Criado em</th>
                  <th className="num">Itens</th>
                  <th className="num">Total</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((o) => (
                  <tr key={o.id}>
                    <td>
                      <Link to={`/pedidos/${o.id}`} className="mono">
                        {o.number}
                      </Link>
                    </td>
                    <td>{o.supplier_name}</td>
                    <td>{o.location_code}</td>
                    <td className="nowrap">{formatDateTime(o.created_at)}</td>
                    <td className="num">{o.items.length}</td>
                    <td className="num">{formatMoney(o.total)}</td>
                    <td>
                      <Badge tone={ORDER_STATUS[o.status].tone}>{ORDER_STATUS[o.status].label}</Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination page={page} pageSize={PAGE_SIZE} total={data.total} onChange={setPage} />
        </section>
      )}
      <Modal title="Novo pedido de compra" open={creating} onClose={() => setCreating(false)} wide>
        {creating && <OrderForm onClose={() => setCreating(false)} />}
      </Modal>
    </>
  )
}

interface ItemRow {
  productId: string
  quantity: string
  unitCost: string
}

function OrderForm({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const suppliers = useSuppliers()
  const locations = useLocations()
  const products = useActiveProducts()
  const [supplierId, setSupplierId] = useState('')
  const [locationId, setLocationId] = useState('')
  const [notes, setNotes] = useState('')
  const [items, setItems] = useState<ItemRow[]>([{ productId: '', quantity: '', unitCost: '' }])
  const [formError, setFormError] = useState<string | null>(null)
  const create = useMutation({
    mutationFn: (body: unknown) => api<PurchaseOrder>('/api/purchase-orders', { method: 'POST', body }),
    onSuccess: (order) => {
      void queryClient.invalidateQueries({ queryKey: ['purchase-orders'] })
      onClose()
      navigate(`/pedidos/${order.id}`)
    },
  })

  const supplierProducts = products.data?.filter((p) => !supplierId || String(p.supplier_id) === supplierId) ?? []

  function setItem(index: number, change: Partial<ItemRow>) {
    setItems((rows) => rows.map((r, i) => (i === index ? { ...r, ...change } : r)))
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    const parsed = items.map((r) => ({
      product_id: Number(r.productId),
      quantity: parseNumber(r.quantity),
      unit_cost: parseNumber(r.unitCost),
    }))
    if (!supplierId || !locationId) return setFormError('Escolha fornecedor e local de destino.')
    if (parsed.some((i) => !i.product_id || !(i.quantity > 0) || !(i.unit_cost >= 0)))
      return setFormError('Cada item precisa de produto, quantidade maior que zero e custo.')
    if (new Set(parsed.map((i) => i.product_id)).size !== parsed.length)
      return setFormError('Cada produto pode aparecer só uma vez.')
    setFormError(null)
    create.mutate({
      supplier_id: Number(supplierId),
      location_id: Number(locationId),
      notes: notes || null,
      items: parsed,
    })
  }

  return (
    <form className="form-grid" onSubmit={submit} noValidate>
      <label className="span-2">
        Fornecedor
        <select value={supplierId} onChange={(e) => setSupplierId(e.target.value)}>
          <option value="">Escolha…</option>
          {suppliers.data
            ?.filter((s) => s.is_active)
            .map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
        </select>
      </label>
      <label>
        Entregar em
        <select value={locationId} onChange={(e) => setLocationId(e.target.value)}>
          <option value="">Escolha…</option>
          {locations.data
            ?.filter((l) => l.is_active)
            .map((l) => (
              <option key={l.id} value={l.id}>
                {l.code} · {l.name}
              </option>
            ))}
        </select>
      </label>
      <div className="span-3 items-editor">
        {items.map((row, index) => (
          <div className="item-row" key={index}>
            <select
              aria-label={`Produto do item ${index + 1}`}
              value={row.productId}
              onChange={(e) => {
                const product = products.data?.find((p) => String(p.id) === e.target.value)
                setItem(index, { productId: e.target.value, unitCost: product ? String(product.cost) : row.unitCost })
              }}
            >
              <option value="">Produto…</option>
              {supplierProducts.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.sku} · {p.name}
                </option>
              ))}
            </select>
            <input
              aria-label={`Quantidade do item ${index + 1}`}
              placeholder="Qtd."
              inputMode="decimal"
              value={row.quantity}
              onChange={(e) => setItem(index, { quantity: e.target.value })}
            />
            <input
              aria-label={`Custo do item ${index + 1}`}
              placeholder="Custo unit."
              inputMode="decimal"
              value={row.unitCost}
              onChange={(e) => setItem(index, { unitCost: e.target.value })}
            />
            <button
              type="button"
              className="btn-icon"
              aria-label="Remover item"
              disabled={items.length === 1}
              onClick={() => setItems((rows) => rows.filter((_, i) => i !== index))}
            >
              ×
            </button>
          </div>
        ))}
        <button
          type="button"
          className="btn btn-small"
          onClick={() => setItems((rows) => [...rows, { productId: '', quantity: '', unitCost: '' }])}
        >
          + Adicionar item
        </button>
      </div>
      <label className="span-3">
        Observações
        <input value={notes} maxLength={500} onChange={(e) => setNotes(e.target.value)} />
      </label>
      {(formError || create.error) && (
        <div className="alert alert-danger span-3" role="alert">
          {formError ?? create.error?.message}
        </div>
      )}
      <div className="form-actions span-3">
        <button type="button" className="btn" onClick={onClose}>
          Cancelar
        </button>
        <button type="submit" className="btn btn-primary" disabled={create.isPending}>
          {create.isPending ? 'Salvando…' : 'Criar rascunho'}
        </button>
      </div>
    </form>
  )
}
