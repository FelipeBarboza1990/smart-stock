import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

import { api } from '../api/client'
import type { Dashboard } from '../api/types'
import { ErrorBox, Kpi, PageHeader, Spinner } from '../components/ui'
import { formatDecimal, formatMoney, formatMoneyShort, formatMonth, formatPercent } from '../lib/format'

const ABC_COLORS = { A: '#0f766e', B: '#f59e0b', C: '#94a3b8' }

export function DashboardPage() {
  const { data, error, isPending, refetch } = useQuery({
    queryKey: ['dashboard'],
    queryFn: () => api<Dashboard>('/api/dashboard'),
  })
  if (isPending) return <Spinner />
  if (error) return <ErrorBox error={error} onRetry={() => void refetch()} />

  const flow = data.monthly_flow.map((m) => ({
    month: formatMonth(m.month),
    Entradas: m.entries_value,
    Saídas: m.exits_value,
  }))
  const top = data.top_products.map((p) => ({ name: p.sku, label: p.name, value: p.consumption_value }))

  return (
    <>
      <PageHeader title="Dashboard" subtitle="Visão geral do estoque · valores a custo médio · últimos 12 meses" />
      <section className="kpis">
        <Kpi
          label="Valor em estoque"
          value={formatMoney(data.stock_value)}
          hint={`${data.active_products} produtos ativos`}
        />
        <Kpi
          label="Abaixo do mínimo"
          value={data.below_min}
          tone={data.below_min ? 'warn' : 'ok'}
          hint="produtos com saldo menor que o mínimo"
        />
        <Kpi label="Sem estoque" value={data.out_of_stock} tone={data.out_of_stock ? 'danger' : 'ok'} hint="ruptura" />
        <Kpi
          label="Giro anual"
          value={data.turnover === null ? '—' : `${formatDecimal(data.turnover)}x`}
          hint="CMV 12 meses ÷ estoque médio"
        />
        <Kpi
          label="Cobertura"
          value={data.coverage_days === null ? '—' : `${formatDecimal(data.coverage_days)} dias`}
          hint="estoque ÷ consumo médio diário (90 dias)"
        />
        <Kpi
          label="Pedidos em aberto"
          value={data.open_purchase_orders}
          hint={`${data.no_movement} produto(s) parado(s) há 60+ dias`}
        />
      </section>

      <div className="grid-2">
        <section className="card">
          <h2>Entradas × saídas por mês (R$)</h2>
          <div className="chart">
            <ResponsiveContainer width="100%" height={280}>
              <BarChart data={flow} margin={{ left: 8, right: 8 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="month" fontSize={12} />
                <YAxis tickFormatter={formatMoneyShort} fontSize={12} width={80} />
                <Tooltip formatter={(v) => formatMoney(Number(v))} />
                <Legend />
                <Bar dataKey="Entradas" fill="#0f766e" radius={[3, 3, 0, 0]} />
                <Bar dataKey="Saídas" fill="#f97316" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>

        <section className="card">
          <h2>Curva ABC (valor de consumo)</h2>
          <div className="chart chart-abc">
            <ResponsiveContainer width="100%" height={240}>
              <PieChart>
                <Pie data={data.abc} dataKey="consumption_value" nameKey="abc_class" innerRadius={55} outerRadius={95}>
                  {data.abc.map((s) => (
                    <Cell key={s.abc_class} fill={ABC_COLORS[s.abc_class]} />
                  ))}
                </Pie>
                <Tooltip formatter={(v, name) => [formatMoney(Number(v)), `Classe ${name}`]} />
              </PieChart>
            </ResponsiveContainer>
            <ul className="abc-legend">
              {data.abc.map((s) => (
                <li key={s.abc_class}>
                  <span className="dot" style={{ background: ABC_COLORS[s.abc_class] }} />
                  <strong>Classe {s.abc_class}</strong>: {s.products} produtos · {formatPercent(s.share)} do consumo
                </li>
              ))}
            </ul>
          </div>
          <Link to="/alertas">Ver curva ABC completa e alertas →</Link>
        </section>
      </div>

      <section className="card">
        <h2>Top 10 produtos por consumo (R$ a custo, 12 meses)</h2>
        <div className="chart">
          <ResponsiveContainer width="100%" height={320}>
            <BarChart data={top} layout="vertical" margin={{ left: 16, right: 24 }}>
              <CartesianGrid strokeDasharray="3 3" horizontal={false} />
              <XAxis type="number" tickFormatter={formatMoneyShort} fontSize={12} />
              <YAxis type="category" dataKey="name" width={80} fontSize={12} />
              <Tooltip
                formatter={(v) => formatMoney(Number(v))}
                labelFormatter={(_, payload) => payload?.[0]?.payload?.label ?? ''}
              />
              <Bar dataKey="value" name="Consumo" fill="#0f766e" radius={[0, 3, 3, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </section>
    </>
  )
}
