import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { Suggestion } from '../api/types'
import { jsonResponse, renderWithProviders } from '../test/utils'
import { ReplenishmentPage } from './ReplenishmentPage'

const base: Omit<Suggestion, 'product_id' | 'sku' | 'name' | 'supplier_name' | 'attention'> = {
  unit: 'UN',
  supplier_id: 1,
  lead_time_days: 7,
  weekly_forecast: 10,
  forecast_sigma: 2,
  safety_stock: 3.3,
  reorder_point: 13.3,
  order_up_to: 24.6,
  on_hand: 5,
  on_order: 0,
  min_stock: 5,
  suggested_quantity: 20,
  unit_cost: 2,
  needs_order: true,
  reason: 'Posição 5 ≤ gatilho 13,3',
}

const suggestions: Suggestion[] = [
  { ...base, product_id: 1, sku: 'ARR-1', name: 'Arroz', supplier_name: 'Serra Alimentos', attention: null },
  { ...base, product_id: 2, sku: 'SAB-1', name: 'Sabonete', supplier_name: 'Bem-Estar', attention: null },
  {
    ...base,
    product_id: 3,
    sku: 'PAN-1',
    name: 'Panetone',
    supplier_name: 'Serra Alimentos',
    attention: 'Demanda recente 3.0x a média do ano: pode ser pico sazonal',
  },
]

describe('ReplenishmentPage', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('gera pedidos só com os itens marcados e as quantidades editadas', async () => {
    let posted: unknown = null
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url.endsWith('/api/replenishment/suggestions')) return jsonResponse(suggestions)
        if (url.endsWith('/api/replenishment/backtest'))
          return jsonResponse({ weeks_history: 52, test_weeks: 12, products: 3, selected_model: 'holt', models: [] })
        if (url.endsWith('/api/replenishment/purchase-orders')) {
          posted = JSON.parse(String(init?.body))
          return jsonResponse(
            [
              { id: 7, number: 'PC-00007', supplier_name: 'Serra Alimentos', items: [] },
              { id: 8, number: 'PC-00008', supplier_name: 'Bem-Estar', items: [] },
            ],
            201,
          )
        }
        return jsonResponse({}, 404)
      }),
    )
    renderWithProviders(<ReplenishmentPage />)

    // O item com alerta de pico sazonal começa desmarcado.
    expect(await screen.findByLabelText('Incluir PAN-1')).not.toBeChecked()
    expect(screen.getByLabelText('Incluir ARR-1')).toBeChecked()
    expect(screen.getByText(/pode ser pico sazonal/)).toBeInTheDocument()

    const qty = screen.getByLabelText('Quantidade de ARR-1')
    await userEvent.clear(qty)
    await userEvent.type(qty, '35')
    const button = screen.getByRole('button', { name: /Gerar pedido de compra \(2 fornecedores\)/ })
    await userEvent.click(button)

    await waitFor(() =>
      expect(posted).toEqual({
        items: [
          { product_id: 1, quantity: 35 },
          { product_id: 2, quantity: 20 },
        ],
      }),
    )
    const status = await screen.findByRole('status')
    expect(within(status).getByRole('link', { name: /PC-00007/ })).toHaveAttribute('href', '/pedidos/7')
  })

  it('bloqueia a geração com quantidade inválida', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) =>
        url.endsWith('/suggestions') ? jsonResponse(suggestions.slice(0, 1)) : jsonResponse({}, 500),
      ),
    )
    renderWithProviders(<ReplenishmentPage />)
    const qty = await screen.findByLabelText('Quantidade de ARR-1')
    await userEvent.clear(qty)
    await userEvent.type(qty, 'abc')
    expect(screen.getByRole('button', { name: /Gerar pedido de compra/ })).toBeDisabled()
    expect(screen.getByText('Há quantidade inválida entre os itens marcados.')).toBeInTheDocument()
  })
})
