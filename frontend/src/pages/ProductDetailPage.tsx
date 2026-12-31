import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router'
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

import { api } from '../api/client'
import type { Movement, Page, ProductDetail, ProductForecast } from '../api/types'
import { Badge, ErrorBox, Kpi, PageHeader, Spinner } from '../components/ui'
import {
  formatDate,
  formatDateTime,
  formatDecimal,
  formatMoney,
  formatQty,
  MOVEMENT_TYPES,
  STOCK_STATUS,
} from '../lib/format'

export function ProductDetailPage() {
  const id = Number(useParams().id)
  const product = useQuery({ queryKey: ['product', id], queryFn: () => api<ProductDetail>(`/api/products/${id}`) })
  const forecast = useQuery({
    queryKey: ['forecast', id],
    queryFn: () => api<ProductForecast>(`/api/replenishment/products/${id}`),
  })
  const movements = useQuery({
    queryKey: ['movements', { product_id: id }],
    queryFn: () => api<Page<Movement>>('/api/movements', { query: { product_id: id, page_size: 10 } }),
  })

  if (product.isPending) return <Spinner />
  if (product.error) return <ErrorBox error={product.error} onRetry={() => void product.refetch()} />
  const p = product.data
  const s = forecast.data?.suggestion
  const chart = forecast.data?.series.map((pt) => ({
    week: formatDate(pt.week_start),
    Vendas: pt.actual,
    Ajuste: pt.fitted,
    Previsão: pt.forecast,
  }))

  return (
    <>
      <PageHeader
        title={`${p.sku} · ${p.name}`}
        subtitle={`${p.category_name ?? 'Sem categoria'} · fornecedor: ${p.supplier_name ?? 'não definido'} · prazo ${p.lead_time_days} dias`}
        actions={
          <Link className="btn btn-primary" to={`/movimentos?novo=1&produto=${p.id}`}>
            Registrar movimento
          </Link>
        }
      />
      <section className="kpis">
        <Kpi
          label="Saldo total"
          value={`${formatQty(p.on_hand)} ${p.unit}`}
          tone={STOCK_STATUS[p.status].tone}
          hint={STOCK_STATUS[p.status].label}
        />
        {p.balances.map((b) => (
          <Kpi key={b.location_id} label={b.location_name} value={formatQty(b.quantity)} hint={b.location_code} />
        ))}
        <Kpi label="Em pedidos abertos" value={formatQty(p.on_order)} />
        <Kpi
          label="Custo médio"
          value={formatMoney(p.avg_cost)}
          hint={`valor em estoque ${formatMoney(p.stock_value)}`}
        />
      </section>

      <section className="card">
        <h2>Demanda semanal e previsão</h2>
        {forecast.isPending ? (
          <Spinner />
        ) : forecast.error ? (
          <ErrorBox error={forecast.error} />
        ) : (
          <>
            <div className="chart">
              <ResponsiveContainer width="100%" height={280}>
                <LineChart data={chart} margin={{ left: 0, right: 16 }}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} />
                  <XAxis dataKey="week" fontSize={11} minTickGap={24} />
                  <YAxis fontSize={12} width={48} />
                  <Tooltip formatter={(v) => (v === null ? '—' : formatDecimal(Number(v)))} />
                  <Legend />
                  <Line type="monotone" dataKey="Vendas" stroke="#0f766e" dot={false} strokeWidth={2} />
                  <Line type="monotone" dataKey="Ajuste" stroke="#94a3b8" dot={false} strokeDasharray="4 3" />
                  <Line type="monotone" dataKey="Previsão" stroke="#f97316" strokeWidth={2} />
                </LineChart>
              </ResponsiveContainer>
            </div>
            {s && (
              <dl className="facts">
                <div>
                  <dt>Previsão semanal</dt>
                  <dd>{formatDecimal(s.weekly_forecast)}</dd>
                </div>
                <div>
                  <dt>Desvio do erro (σ)</dt>
                  <dd>{formatDecimal(s.forecast_sigma)}</dd>
                </div>
                <div>
                  <dt>Estoque de segurança</dt>
                  <dd>{formatDecimal(s.safety_stock)}</dd>
                </div>
                <div>
                  <dt>Ponto de pedido</dt>
                  <dd>{formatDecimal(s.reorder_point)}</dd>
                </div>
                <div>
                  <dt>Nível máximo</dt>
                  <dd>{formatDecimal(s.order_up_to)}</dd>
                </div>
                <div>
                  <dt>Sugestão de compra</dt>
                  <dd>{s.needs_order ? `${formatQty(s.suggested_quantity)} ${p.unit}` : 'não precisa'}</dd>
                </div>
              </dl>
            )}
            {s?.attention && <p className="alert alert-warn">{s.attention}</p>}
            <p className="muted small">
              Modelo: {forecast.data.model === 'holt' ? 'Holt com tendência amortecida' : forecast.data.model} · a linha
              tracejada mostra o que o modelo previa para cada semana já vendida.
            </p>
          </>
        )}
      </section>

      <section className="card">
        <h2>Últimos movimentos</h2>
        {movements.data && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Data</th>
                  <th>Tipo</th>
                  <th>Local</th>
                  <th className="num">Qtd.</th>
                  <th>Motivo</th>
                  <th>Usuário</th>
                </tr>
              </thead>
              <tbody>
                {movements.data.items.map((m) => (
                  <tr key={m.id}>
                    <td>{formatDateTime(m.created_at)}</td>
                    <td>
                      <Badge tone="neutral">{MOVEMENT_TYPES[m.type]}</Badge>
                    </td>
                    <td>{m.location_code}</td>
                    <td className={`num ${m.quantity < 0 ? 'neg' : 'pos'}`}>{formatQty(m.quantity)}</td>
                    <td>{m.reason}</td>
                    <td>{m.user_name ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <Link to={`/movimentos?produto=${p.id}`}>Ver histórico completo →</Link>
      </section>
    </>
  )
}
