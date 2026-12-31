import { describe, expect, it } from 'vitest'

import type { Suggestion } from '../api/types'
import { groupBySupplier } from './replenishment'

const suggestion = (id: number, supplier: string | null, unitCost: number): Suggestion => ({
  product_id: id,
  sku: `SKU-${id}`,
  name: `Produto ${id}`,
  unit: 'UN',
  supplier_id: supplier ? 1 : null,
  supplier_name: supplier,
  lead_time_days: 7,
  weekly_forecast: 10,
  forecast_sigma: 2,
  safety_stock: 3.3,
  reorder_point: 13.3,
  order_up_to: 24.7,
  on_hand: 4,
  on_order: 0,
  min_stock: 5,
  suggested_quantity: 21,
  unit_cost: unitCost,
  needs_order: true,
  reason: '',
  attention: null,
})

describe('groupBySupplier', () => {
  it('soma itens marcados por fornecedor e ignora desmarcados ou quantidade inválida', () => {
    const list = [
      suggestion(1, 'Alfa', 2),
      suggestion(2, 'Alfa', 10),
      suggestion(3, 'Beta', 5),
      suggestion(4, 'Beta', 1),
    ]
    const groups = groupBySupplier(list, {
      1: { checked: true, quantity: '10' },
      2: { checked: true, quantity: '1,5' },
      3: { checked: false, quantity: '7' },
      4: { checked: true, quantity: 'abc' },
    })
    expect(groups).toEqual([{ supplier: 'Alfa', items: 2, total: 35 }])
  })
})
