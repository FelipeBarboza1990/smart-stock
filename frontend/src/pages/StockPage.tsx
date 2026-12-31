import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'

import { api, download } from '../api/client'
import type { Page, StockRow, StockStatus } from '../api/types'
import { Badge, Empty, ErrorBox, PageHeader, Pagination, Spinner } from '../components/ui'
import { formatMoney, formatQty, STOCK_STATUS } from '../lib/format'
import { useCategories, useLocations } from '../lib/lookups'

const PAGE_SIZE = 25

export function StockPage() {
  const [q, setQ] = useState('')
  const [categoryId, setCategoryId] = useState('')
  const [status, setStatus] = useState('')
  const [page, setPage] = useState(1)
  const [exporting, setExporting] = useState<string | null>(null)
  const categories = useCategories()
  const locations = useLocations()
  const query = { q, category_id: categoryId, status }
  const { data, error, isPending, refetch } = useQuery({
    queryKey: ['stock', query, page],
    queryFn: () => api<Page<StockRow>>('/api/stock', { query: { ...query, page, page_size: PAGE_SIZE } }),
    placeholderData: keepPreviousData,
  })

  async function exportCsv() {
    setExporting('Gerando arquivo…')
    try {
      await download('/api/stock/export.csv', 'posicao-estoque.csv', query)
      setExporting(null)
    } catch (err) {
      setExporting(err instanceof Error ? err.message : 'Falha ao exportar.')
    }
  }

  const codes = locations.data?.map((l) => l.code) ?? []
  return (
    <>
      <PageHeader
        title="Posição de estoque"
        subtitle="Saldo por local, calculado a partir do razão de movimentos"
        actions={
          <button type="button" className="btn" onClick={() => void exportCsv()}>
            Exportar CSV
          </button>
        }
      />
      {exporting && <p className="muted small">{exporting}</p>}
      <section className="card filters" aria-label="Filtros">
        <input
          type="search"
          placeholder="Buscar por SKU ou nome"
          aria-label="Buscar"
          value={q}
          onChange={(e) => {
            setQ(e.target.value)
            setPage(1)
          }}
        />
        <select
          aria-label="Categoria"
          value={categoryId}
          onChange={(e) => {
            setCategoryId(e.target.value)
            setPage(1)
          }}
        >
          <option value="">Todas as categorias</option>
          {categories.data?.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
        <select
          aria-label="Situação"
          value={status}
          onChange={(e) => {
            setStatus(e.target.value)
            setPage(1)
          }}
        >
          <option value="">Qualquer situação</option>
          {(Object.keys(STOCK_STATUS) as StockStatus[]).map((s) => (
            <option key={s} value={s}>
              {STOCK_STATUS[s].label}
            </option>
          ))}
        </select>
      </section>
      {isPending ? (
        <Spinner />
      ) : error ? (
        <ErrorBox error={error} onRetry={() => void refetch()} />
      ) : data.items.length === 0 ? (
        <Empty>Nenhum item encontrado.</Empty>
      ) : (
        <section className="card">
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>SKU</th>
                  <th>Produto</th>
                  {codes.map((c) => (
                    <th key={c} className="num">
                      {c}
                    </th>
                  ))}
                  <th className="num">Total</th>
                  <th className="num">Mínimo</th>
                  <th className="num">Custo médio</th>
                  <th className="num">Valor</th>
                  <th>Situação</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((r) => (
                  <tr key={r.product_id}>
                    <td className="mono">{r.sku}</td>
                    <td>
                      <Link to={`/produtos/${r.product_id}`}>{r.name}</Link>
                    </td>
                    {codes.map((c) => (
                      <td key={c} className="num">
                        {formatQty(r.by_location[c] ?? 0)}
                      </td>
                    ))}
                    <td className="num strong">
                      {formatQty(r.on_hand)} {r.unit}
                    </td>
                    <td className="num">{formatQty(r.min_stock)}</td>
                    <td className="num">{formatMoney(r.avg_cost)}</td>
                    <td className="num">{formatMoney(r.stock_value)}</td>
                    <td>
                      <Badge tone={STOCK_STATUS[r.status].tone}>{STOCK_STATUS[r.status].label}</Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination page={page} pageSize={PAGE_SIZE} total={data.total} onChange={setPage} />
        </section>
      )}
    </>
  )
}
