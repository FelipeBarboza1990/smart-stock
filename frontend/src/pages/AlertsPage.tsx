import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'

import { api } from '../api/client'
import type { Abc, Alert } from '../api/types'
import { Badge, Empty, ErrorBox, PageHeader, Spinner } from '../components/ui'
import { formatDateTime, formatMoney, formatPercent, formatQty } from '../lib/format'

const ALERT_LABEL: Record<Alert['type'], { label: string; tone: string }> = {
  out_of_stock: { label: 'Sem estoque', tone: 'danger' },
  below_min: { label: 'Abaixo do mínimo', tone: 'warn' },
  no_movement: { label: 'Sem movimento', tone: 'neutral' },
}

export function AlertsPage() {
  const [days, setDays] = useState(60)
  const alerts = useQuery({
    queryKey: ['alerts', days],
    queryFn: () => api<Alert[]>('/api/alerts', { query: { inactive_days: days } }),
  })
  const abc = useQuery({ queryKey: ['abc'], queryFn: () => api<Abc>('/api/abc') })

  return (
    <>
      <PageHeader
        title="Alertas e curva ABC"
        subtitle="O que precisa de atenção agora e onde está o valor do estoque"
      />
      <section className="card">
        <div className="card-title-row">
          <h2>Alertas</h2>
          <label className="inline">
            Sem movimento há
            <select value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label="Dias sem movimento">
              {[30, 60, 90, 180].map((d) => (
                <option key={d} value={d}>
                  {d} dias
                </option>
              ))}
            </select>
          </label>
        </div>
        {alerts.isPending ? (
          <Spinner />
        ) : alerts.error ? (
          <ErrorBox error={alerts.error} onRetry={() => void alerts.refetch()} />
        ) : alerts.data.length === 0 ? (
          <Empty>Nenhum alerta. Tudo em ordem.</Empty>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Alerta</th>
                  <th>Produto</th>
                  <th className="num">Saldo</th>
                  <th className="num">Mínimo</th>
                  <th>Último movimento</th>
                  <th>Detalhe</th>
                </tr>
              </thead>
              <tbody>
                {alerts.data.map((a) => (
                  <tr key={`${a.type}-${a.product_id}`}>
                    <td>
                      <Badge tone={ALERT_LABEL[a.type].tone}>{ALERT_LABEL[a.type].label}</Badge>
                    </td>
                    <td>
                      <Link to={`/produtos/${a.product_id}`}>
                        <span className="mono">{a.sku}</span> {a.name}
                      </Link>
                    </td>
                    <td className="num">{formatQty(a.on_hand)}</td>
                    <td className="num">{formatQty(a.min_stock)}</td>
                    <td className="nowrap">{a.last_movement_at ? formatDateTime(a.last_movement_at) : '—'}</td>
                    <td>{a.message}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card">
        <h2>Curva ABC por valor de consumo (12 meses)</h2>
        <p className="muted small">
          Classe A: produtos que somam até 80% do valor consumido; B: até 95%; C: o restante. Itens A merecem contagem e
          revisão de compra mais frequentes.
        </p>
        {abc.isPending ? (
          <Spinner />
        ) : abc.error ? (
          <ErrorBox error={abc.error} />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Classe</th>
                  <th>Produto</th>
                  <th className="num">Consumo (R$)</th>
                  <th className="num">Participação</th>
                  <th className="num">Acumulado</th>
                </tr>
              </thead>
              <tbody>
                {abc.data.items.map((r) => (
                  <tr key={r.product_id}>
                    <td>
                      <Badge tone={r.abc_class === 'A' ? 'ok' : r.abc_class === 'B' ? 'warn' : 'neutral'}>
                        {r.abc_class}
                      </Badge>
                    </td>
                    <td>
                      <span className="mono">{r.sku}</span> {r.name}
                    </td>
                    <td className="num">{formatMoney(r.consumption_value)}</td>
                    <td className="num">{formatPercent(r.share)}</td>
                    <td className="num">{formatPercent(r.cumulative_share)}</td>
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
