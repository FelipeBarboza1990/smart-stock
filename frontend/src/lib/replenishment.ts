import type { Suggestion } from '../api/types'
import { parseNumber } from './validation'

export interface Selection {
  checked: boolean
  quantity: string
}

/** Agrupa os itens marcados por fornecedor, como os pedidos que serão gerados (um por fornecedor). */
export function groupBySupplier(suggestions: Suggestion[], selection: Record<number, Selection>) {
  const groups = new Map<string, { items: number; total: number }>()
  for (const s of suggestions) {
    const sel = selection[s.product_id]
    const qty = sel ? parseNumber(sel.quantity) : Number.NaN
    if (!sel?.checked || !(qty > 0)) continue
    const key = s.supplier_name ?? 'Sem fornecedor'
    const group = groups.get(key) ?? { items: 0, total: 0 }
    group.items += 1
    group.total += qty * s.unit_cost
    groups.set(key, group)
  }
  return [...groups.entries()].map(([supplier, g]) => ({ supplier, ...g }))
}
