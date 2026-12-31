import { describe, expect, it } from 'vitest'

import { formatMoney, formatMoneyShort, formatMonth, formatQty } from './format'

describe('formatação pt-BR', () => {
  it('formata moeda, quantidade e mês', () => {
    expect(formatMoney(1234.5).replace(/\s/g, ' ')).toBe('R$ 1.234,50')
    expect(formatQty(12.5)).toBe('12,5')
    expect(formatMoneyShort(25300)).toBe('R$ 25,3 mil')
    expect(formatMonth('2026-03')).toMatch(/^mar/)
  })
})
