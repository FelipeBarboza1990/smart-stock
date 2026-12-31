import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { useSearchParams } from 'react-router'

import { api } from '../api/client'
import type { Movement, MovementInput, MovementType, Page } from '../api/types'
import { Badge, Empty, ErrorBox, Modal, PageHeader, Pagination, Spinner } from '../components/ui'
import { formatDateTime, formatMoney, formatQty, MOVEMENT_TYPES } from '../lib/format'
import { useActiveProducts, useLocations } from '../lib/lookups'
import { STOCK_QUERIES } from '../lib/queries'
import { parseNumber, validateMovement, type MovementDraft } from '../lib/validation'

const PAGE_SIZE = 25

export function MovementsPage() {
  const [params, setParams] = useSearchParams()
  const page = Number(params.get('page') ?? 1)
  const filters = {
    product_id: params.get('produto') ?? '',
    location_id: params.get('local') ?? '',
    type: params.get('tipo') ?? '',
  }
  const products = useActiveProducts()
  const locations = useLocations()
  const { data, error, isPending, refetch } = useQuery({
    queryKey: ['movements', filters, page],
    queryFn: () => api<Page<Movement>>('/api/movements', { query: { ...filters, page, page_size: PAGE_SIZE } }),
    placeholderData: keepPreviousData,
  })
  const formOpen = params.get('novo') === '1'

  function update(changes: Record<string, string | null>) {
    const next = new URLSearchParams(params)
    for (const [key, value] of Object.entries(changes)) {
      if (value) next.set(key, value)
      else next.delete(key)
    }
    setParams(next, { replace: true })
  }

  return (
    <>
      <PageHeader
        title="Movimentos de estoque"
        subtitle="Razão completo: cada entrada, saída, ajuste e transferência com usuário, data e motivo"
        actions={
          <button type="button" className="btn btn-primary" onClick={() => update({ novo: '1' })}>
            Novo movimento
          </button>
        }
      />
      <section className="card filters" aria-label="Filtros">
        <select
          aria-label="Produto"
          value={filters.product_id}
          onChange={(e) => update({ produto: e.target.value, page: null })}
        >
          <option value="">Todos os produtos</option>
          {products.data?.map((p) => (
            <option key={p.id} value={p.id}>
              {p.sku} · {p.name}
            </option>
          ))}
        </select>
        <select
          aria-label="Local"
          value={filters.location_id}
          onChange={(e) => update({ local: e.target.value, page: null })}
        >
          <option value="">Todos os locais</option>
          {locations.data?.map((l) => (
            <option key={l.id} value={l.id}>
              {l.code} · {l.name}
            </option>
          ))}
        </select>
        <select aria-label="Tipo" value={filters.type} onChange={(e) => update({ tipo: e.target.value, page: null })}>
          <option value="">Todos os tipos</option>
          {(Object.keys(MOVEMENT_TYPES) as MovementType[]).map((t) => (
            <option key={t} value={t}>
              {MOVEMENT_TYPES[t]}
            </option>
          ))}
        </select>
      </section>

      {isPending ? (
        <Spinner />
      ) : error ? (
        <ErrorBox error={error} onRetry={() => void refetch()} />
      ) : data.items.length === 0 ? (
        <Empty>Nenhum movimento encontrado.</Empty>
      ) : (
        <section className="card">
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Data</th>
                  <th>Tipo</th>
                  <th>Produto</th>
                  <th>Local</th>
                  <th className="num">Qtd.</th>
                  <th className="num">Custo unit.</th>
                  <th>Motivo</th>
                  <th>Referência</th>
                  <th>Usuário</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((m) => (
                  <tr key={m.id}>
                    <td className="nowrap">{formatDateTime(m.created_at)}</td>
                    <td>
                      <Badge tone={m.type === 'entrada' ? 'ok' : m.type === 'saida' ? 'info' : 'neutral'}>
                        {MOVEMENT_TYPES[m.type]}
                      </Badge>
                    </td>
                    <td>
                      <span className="mono">{m.product_sku}</span> {m.product_name}
                    </td>
                    <td>{m.location_code}</td>
                    <td className={`num ${m.quantity < 0 ? 'neg' : 'pos'}`}>{formatQty(m.quantity)}</td>
                    <td className="num">{formatMoney(m.unit_cost)}</td>
                    <td>{m.reason}</td>
                    <td>{m.reference ?? '—'}</td>
                    <td>{m.user_name ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination
            page={page}
            pageSize={PAGE_SIZE}
            total={data.total}
            onChange={(p) => update({ page: String(p) })}
          />
        </section>
      )}
      <Modal title="Novo movimento" open={formOpen} onClose={() => update({ novo: null })} wide>
        {formOpen && (
          <MovementForm initialProductId={params.get('produto') ?? ''} onDone={() => update({ novo: null })} />
        )}
      </Modal>
    </>
  )
}

function toInput(d: MovementDraft): MovementInput {
  const base = { product_id: Number(d.productId), reason: d.reason.trim() }
  const quantity = parseNumber(d.quantity)
  switch (d.type) {
    case 'entrada':
      return {
        ...base,
        type: 'entrada',
        location_id: Number(d.locationId),
        quantity,
        unit_cost: parseNumber(d.unitCost),
      }
    case 'saida':
      return { ...base, type: 'saida', location_id: Number(d.locationId), quantity }
    case 'ajuste':
      return { ...base, type: 'ajuste', location_id: Number(d.locationId), counted_quantity: quantity }
    case 'transferencia':
      return {
        ...base,
        type: 'transferencia',
        from_location_id: Number(d.locationId),
        to_location_id: Number(d.toLocationId),
        quantity,
      }
  }
}

export function MovementForm({ initialProductId = '', onDone }: { initialProductId?: string; onDone: () => void }) {
  const queryClient = useQueryClient()
  const products = useActiveProducts()
  const locations = useLocations()
  const [draft, setDraft] = useState<MovementDraft>({
    type: 'saida',
    productId: initialProductId,
    locationId: '',
    toLocationId: '',
    quantity: '',
    unitCost: '',
    reason: '',
  })
  const [errors, setErrors] = useState<string[]>([])
  const save = useMutation({
    mutationFn: (input: MovementInput) => api<Movement[]>('/api/movements', { method: 'POST', body: input }),
    onSuccess: () => {
      STOCK_QUERIES.forEach((key) => void queryClient.invalidateQueries({ queryKey: [key] }))
      onDone()
    },
  })
  const product = products.data?.find((p) => String(p.id) === draft.productId)

  function set<K extends keyof MovementDraft>(key: K, value: MovementDraft[K]) {
    setDraft((d) => ({ ...d, [key]: value }))
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    const found = validateMovement(draft)
    setErrors(found)
    if (found.length === 0) save.mutate(toInput(draft))
  }

  const activeLocations = locations.data?.filter((l) => l.is_active) ?? []
  return (
    <form className="form-grid" onSubmit={submit} noValidate>
      <fieldset className="span-3 segmented" aria-label="Tipo de movimento">
        {(Object.keys(MOVEMENT_TYPES) as MovementType[]).map((t) => (
          <label key={t} className={draft.type === t ? 'active' : undefined}>
            <input type="radio" name="type" value={t} checked={draft.type === t} onChange={() => set('type', t)} />
            {MOVEMENT_TYPES[t]}
          </label>
        ))}
      </fieldset>
      <label className="span-2">
        Produto
        <select
          value={draft.productId}
          onChange={(e) => {
            const chosen = products.data?.find((p) => String(p.id) === e.target.value)
            setDraft((d) => ({ ...d, productId: e.target.value, unitCost: chosen ? String(chosen.cost) : d.unitCost }))
          }}
        >
          <option value="">Escolha…</option>
          {products.data?.map((p) => (
            <option key={p.id} value={p.id}>
              {p.sku} · {p.name} (saldo {formatQty(p.on_hand)})
            </option>
          ))}
        </select>
      </label>
      <label>
        {draft.type === 'transferencia' ? 'Origem' : 'Local'}
        <select value={draft.locationId} onChange={(e) => set('locationId', e.target.value)}>
          <option value="">Escolha…</option>
          {activeLocations.map((l) => (
            <option key={l.id} value={l.id}>
              {l.code} · {l.name}
            </option>
          ))}
        </select>
      </label>
      {draft.type === 'transferencia' && (
        <label>
          Destino
          <select value={draft.toLocationId} onChange={(e) => set('toLocationId', e.target.value)}>
            <option value="">Escolha…</option>
            {activeLocations.map((l) => (
              <option key={l.id} value={l.id}>
                {l.code} · {l.name}
              </option>
            ))}
          </select>
        </label>
      )}
      <label>
        {draft.type === 'ajuste' ? 'Quantidade contada' : 'Quantidade'}
        {product ? ` (${product.unit})` : ''}
        <input inputMode="decimal" value={draft.quantity} onChange={(e) => set('quantity', e.target.value)} />
      </label>
      {draft.type === 'entrada' && (
        <label>
          Custo unitário (R$)
          <input inputMode="decimal" value={draft.unitCost} onChange={(e) => set('unitCost', e.target.value)} />
        </label>
      )}
      <label className="span-3">
        Motivo
        <input
          value={draft.reason}
          maxLength={255}
          placeholder={draft.type === 'ajuste' ? 'Ex.: inventário mensal, avaria' : 'Ex.: venda balcão, NF 1234'}
          onChange={(e) => set('reason', e.target.value)}
        />
      </label>
      {draft.type === 'ajuste' && (
        <p className="muted small span-3">
          Informe a quantidade encontrada na contagem física. O sistema lança a diferença em relação ao saldo atual.
        </p>
      )}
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
          {save.isPending ? 'Registrando…' : 'Registrar movimento'}
        </button>
      </div>
    </form>
  )
}
