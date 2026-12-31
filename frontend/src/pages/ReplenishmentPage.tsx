import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link } from 'react-router'

import { api } from '../api/client'
import type { Backtest, PurchaseOrder, Suggestion } from '../api/types'
import { Empty, ErrorBox, PageHeader, Spinner } from '../components/ui'
import { formatDecimal, formatMoney, formatPercent, formatQty } from '../lib/format'
import { groupBySupplier, type Selection } from '../lib/replenishment'
import { parseNumber } from '../lib/validation'

export function ReplenishmentPage() {
  const queryClient = useQueryClient()
  const suggestions = useQuery({
    queryKey: ['suggestions'],
    queryFn: () => api<Suggestion[]>('/api/replenishment/suggestions'),
  })
  const backtest = useQuery({
    queryKey: ['backtest'],
    queryFn: () => api<Backtest>('/api/replenishment/backtest'),
    staleTime: 10 * 60_000,
  })
  const [edits, setEdits] = useState<Record<number, Selection>>({})
  const [created, setCreated] = useState<PurchaseOrder[] | null>(null)

  // Itens com alerta (pico sazonal, histórico curto) começam desmarcados: o comprador decide.
  const selection = useMemo(() => {
    const base: Record<number, Selection> = {}
    for (const s of suggestions.data ?? []) {
      base[s.product_id] = edits[s.product_id] ?? { checked: !s.attention, quantity: String(s.suggested_quantity) }
    }
    return base
  }, [suggestions.data, edits])

  const generate = useMutation({
    mutationFn: (items: { product_id: number; quantity: number }[]) =>
      api<PurchaseOrder[]>('/api/replenishment/purchase-orders', { method: 'POST', body: { items } }),
    onSuccess: (orders) => {
      setCreated(orders)
      setEdits({})
      void queryClient.invalidateQueries({ queryKey: ['purchase-orders'] })
      void queryClient.invalidateQueries({ queryKey: ['dashboard'] })
    },
  })

  function update(productId: number, change: Partial<Selection>) {
    setEdits((prev) => ({ ...prev, [productId]: { ...selection[productId], ...change } }))
  }

  const data = suggestions.data ?? []
  const groups = groupBySupplier(data, selection)
  const chosen = data
    .filter((s) => selection[s.product_id]?.checked)
    .map((s) => ({ product_id: s.product_id, quantity: parseNumber(selection[s.product_id].quantity) }))
  const invalid = chosen.some((c) => !(c.quantity > 0))

  return (
    <>
      <PageHeader
        title="Reposição inteligente"
        subtitle="Previsão de demanda semanal → estoque de segurança → ponto de pedido → quantidade sugerida"
      />
      {created && (
        <div className="alert alert-ok" role="status">
          {created.length} pedido(s) em rascunho criado(s):{' '}
          {created.map((o, i) => (
            <span key={o.id}>
              {i > 0 && ', '}
              <Link to={`/pedidos/${o.id}`}>
                {o.number} ({o.supplier_name})
              </Link>
            </span>
          ))}
          . Revise e envie ao fornecedor.
        </div>
      )}
      {suggestions.isPending ? (
        <Spinner label="Calculando previsões…" />
      ) : suggestions.error ? (
        <ErrorBox error={suggestions.error} onRetry={() => void suggestions.refetch()} />
      ) : data.length === 0 ? (
        <Empty>Nenhum produto precisa de reposição agora. A posição (saldo + pedidos) cobre o ponto de pedido.</Empty>
      ) : (
        <section className="card">
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th aria-label="Selecionar" />
                  <th>Produto</th>
                  <th>Fornecedor</th>
                  <th className="num" title="Previsão de demanda para a próxima semana">
                    Previsão/sem.
                  </th>
                  <th className="num">Estoque seg.</th>
                  <th className="num">Ponto de pedido</th>
                  <th className="num">Saldo</th>
                  <th className="num">Em pedido</th>
                  <th className="num">Comprar</th>
                  <th className="num">Custo</th>
                </tr>
              </thead>
              <tbody>
                {data.map((s) => {
                  const sel = selection[s.product_id]
                  return (
                    <tr key={s.product_id} className={s.attention ? 'attention' : undefined}>
                      <td>
                        <input
                          type="checkbox"
                          aria-label={`Incluir ${s.sku}`}
                          checked={sel.checked}
                          onChange={(e) => update(s.product_id, { checked: e.target.checked })}
                        />
                      </td>
                      <td>
                        <Link to={`/produtos/${s.product_id}`}>
                          <span className="mono">{s.sku}</span> {s.name}
                        </Link>
                        <div className="muted small">{s.reason}</div>
                        {s.attention && <div className="warn-text small">⚠ {s.attention}</div>}
                      </td>
                      <td>{s.supplier_name ?? '—'}</td>
                      <td className="num">{formatDecimal(s.weekly_forecast)}</td>
                      <td className="num">{formatDecimal(s.safety_stock)}</td>
                      <td className="num">{formatDecimal(s.reorder_point)}</td>
                      <td className="num">{formatQty(s.on_hand)}</td>
                      <td className="num">{formatQty(s.on_order)}</td>
                      <td className="num">
                        <input
                          className="qty-input"
                          inputMode="decimal"
                          aria-label={`Quantidade de ${s.sku}`}
                          value={sel.quantity}
                          onChange={(e) => update(s.product_id, { quantity: e.target.value })}
                        />{' '}
                        {s.unit}
                      </td>
                      <td className="num">{formatMoney(s.unit_cost)}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          <div className="order-summary">
            <div>
              {groups.length === 0 ? (
                <span className="muted">Marque os itens que deseja comprar.</span>
              ) : (
                <ul>
                  {groups.map((g) => (
                    <li key={g.supplier}>
                      <strong>{g.supplier}</strong>: {g.items} item(ns) · {formatMoney(g.total)}
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <button
              type="button"
              className="btn btn-primary"
              disabled={chosen.length === 0 || invalid || generate.isPending}
              onClick={() => generate.mutate(chosen)}
            >
              {generate.isPending
                ? 'Gerando…'
                : `Gerar pedido de compra (${groups.length} fornecedor${groups.length === 1 ? '' : 'es'})`}
            </button>
          </div>
          {invalid && <p className="warn-text small">Há quantidade inválida entre os itens marcados.</p>}
          {generate.error && <ErrorBox error={generate.error} />}
        </section>
      )}

      <section className="card">
        <h2>Qualidade da previsão (backtest)</h2>
        {backtest.data ? (
          <>
            <p className="muted small">
              Origem móvel nas últimas {backtest.data.test_weeks} semanas, {backtest.data.products} produtos: cada
              modelo só enxerga o passado ao prever a semana seguinte. WAPE = erro absoluto total ÷ demanda total (menor
              é melhor). Modelo em uso: <strong>{backtest.data.selected_model}</strong>.
            </p>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Modelo</th>
                    <th className="num">WAPE</th>
                    <th className="num">MAPE</th>
                    <th className="num">Viés</th>
                    <th className="num">WAPE no prazo de entrega</th>
                  </tr>
                </thead>
                <tbody>
                  {[...backtest.data.models]
                    .sort((a, b) => a.wape - b.wape)
                    .map((m) => (
                      <tr key={m.model} className={m.model === backtest.data.selected_model ? 'selected' : undefined}>
                        <td>{m.description}</td>
                        <td className="num">{formatPercent(m.wape)}</td>
                        <td className="num">{formatPercent(m.mape)}</td>
                        <td className="num">{formatPercent(m.bias)}</td>
                        <td className="num">{formatPercent(m.wape_lead_time)}</td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
          </>
        ) : backtest.error ? (
          <ErrorBox error={backtest.error} />
        ) : (
          <Spinner />
        )}
      </section>
    </>
  )
}
