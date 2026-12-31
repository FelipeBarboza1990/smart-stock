import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router'

import { api } from '../api/client'
import type { PurchaseOrder } from '../api/types'
import { Badge, ErrorBox, PageHeader, Spinner } from '../components/ui'
import { formatDateTime, formatMoney, formatQty, ORDER_STATUS } from '../lib/format'
import { parseNumber } from '../lib/validation'
import { STOCK_QUERIES } from '../lib/queries'

export function PurchaseOrderDetailPage() {
  const id = Number(useParams().id)
  const queryClient = useQueryClient()
  const order = useQuery({
    queryKey: ['purchase-orders', 'detail', id],
    queryFn: () => api<PurchaseOrder>(`/api/purchase-orders/${id}`),
  })
  const [receiving, setReceiving] = useState<Record<number, string>>({})
  const [note, setNote] = useState('')

  const action = useMutation({
    mutationFn: ({ path, body }: { path: string; body?: unknown }) =>
      api<PurchaseOrder>(`/api/purchase-orders/${id}/${path}`, { method: 'POST', body }),
    onSuccess: (updated, vars) => {
      queryClient.setQueryData(['purchase-orders', 'detail', id], updated)
      void queryClient.invalidateQueries({ queryKey: ['purchase-orders'] })
      if (vars.path === 'receive')
        STOCK_QUERIES.forEach((key) => void queryClient.invalidateQueries({ queryKey: [key] }))
      setReceiving({})
      setNote('')
    },
  })

  if (order.isPending) return <Spinner />
  if (order.error) return <ErrorBox error={order.error} onRetry={() => void order.refetch()} />
  const o = order.data
  const canReceive = o.status === 'sent' || o.status === 'partially_received'
  const receiveItems = o.items
    .map((i) => ({ item_id: i.id, quantity: parseNumber(receiving[i.id] ?? '') }))
    .filter((i) => i.quantity > 0)
  const overReceive = o.items.some((i) => parseNumber(receiving[i.id] ?? '') > i.quantity - i.quantity_received)

  return (
    <>
      <PageHeader
        title={`Pedido ${o.number}`}
        subtitle={`${o.supplier_name} · entrega em ${o.location_code}${o.created_by ? ` · criado por ${o.created_by}` : ''}`}
        actions={
          <>
            {o.status === 'draft' && (
              <button
                type="button"
                className="btn btn-primary"
                disabled={action.isPending}
                onClick={() => action.mutate({ path: 'send' })}
              >
                Enviar ao fornecedor
              </button>
            )}
            {(o.status === 'draft' || o.status === 'sent') && (
              <button
                type="button"
                className="btn btn-danger"
                disabled={action.isPending}
                onClick={() => {
                  if (window.confirm(`Cancelar o pedido ${o.number}?`)) action.mutate({ path: 'cancel' })
                }}
              >
                Cancelar pedido
              </button>
            )}
          </>
        }
      />
      <section className="card order-meta">
        <Badge tone={ORDER_STATUS[o.status].tone}>{ORDER_STATUS[o.status].label}</Badge>
        <span>Criado: {formatDateTime(o.created_at)}</span>
        {o.sent_at && <span>Enviado: {formatDateTime(o.sent_at)}</span>}
        {o.received_at && <span>Recebido: {formatDateTime(o.received_at)}</span>}
        {o.cancelled_at && <span>Cancelado: {formatDateTime(o.cancelled_at)}</span>}
        <strong>Total {formatMoney(o.total)}</strong>
        {o.notes && <p className="muted">{o.notes}</p>}
      </section>
      {action.error && <ErrorBox error={action.error} />}
      <section className="card">
        <h2>Itens</h2>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Produto</th>
                <th className="num">Pedido</th>
                <th className="num">Recebido</th>
                <th className="num">Custo unit.</th>
                <th className="num">Total</th>
                {canReceive && <th className="num">Receber agora</th>}
              </tr>
            </thead>
            <tbody>
              {o.items.map((i) => {
                const pending = i.quantity - i.quantity_received
                return (
                  <tr key={i.id}>
                    <td>
                      <Link to={`/produtos/${i.product_id}`}>
                        <span className="mono">{i.product_sku}</span> {i.product_name}
                      </Link>
                    </td>
                    <td className="num">
                      {formatQty(i.quantity)} {i.unit}
                    </td>
                    <td className="num">{formatQty(i.quantity_received)}</td>
                    <td className="num">{formatMoney(i.unit_cost)}</td>
                    <td className="num">{formatMoney(i.total)}</td>
                    {canReceive && (
                      <td className="num">
                        {pending > 0 ? (
                          <span className="nowrap">
                            <input
                              className="qty-input"
                              inputMode="decimal"
                              aria-label={`Receber ${i.product_sku}`}
                              placeholder={formatQty(pending)}
                              value={receiving[i.id] ?? ''}
                              onChange={(e) => setReceiving((r) => ({ ...r, [i.id]: e.target.value }))}
                            />
                            <button
                              type="button"
                              className="btn btn-small"
                              onClick={() => setReceiving((r) => ({ ...r, [i.id]: String(pending) }))}
                            >
                              tudo
                            </button>
                          </span>
                        ) : (
                          'completo'
                        )}
                      </td>
                    )}
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        {canReceive && (
          <div className="receive-bar">
            <input
              placeholder="Nota fiscal ou observação do recebimento (opcional)"
              aria-label="Observação do recebimento"
              maxLength={200}
              value={note}
              onChange={(e) => setNote(e.target.value)}
            />
            <button
              type="button"
              className="btn btn-primary"
              disabled={receiveItems.length === 0 || overReceive || action.isPending}
              onClick={() => action.mutate({ path: 'receive', body: { items: receiveItems, note: note || null } })}
            >
              Registrar recebimento
            </button>
          </div>
        )}
        {overReceive && <p className="warn-text small">A quantidade a receber passa do pendente.</p>}
        {canReceive && (
          <p className="muted small">
            O recebimento gera entradas no estoque de {o.location_code} e recalcula o custo médio dos produtos.
          </p>
        )}
      </section>
      <Link to="/pedidos">← Voltar aos pedidos</Link>
    </>
  )
}
