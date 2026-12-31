import { describe, expect, it } from 'vitest'

import type { ProductInput } from '../api/types'
import { parseNumber, validateMovement, validateProduct, type MovementDraft } from './validation'

const draft = (overrides: Partial<MovementDraft> = {}): MovementDraft => ({
  type: 'saida',
  productId: '1',
  locationId: '1',
  toLocationId: '',
  quantity: '3',
  unitCost: '',
  reason: 'Venda balcão',
  ...overrides,
})

describe('parseNumber', () => {
  it('aceita formato brasileiro e com ponto', () => {
    expect(parseNumber('1.234,5')).toBe(1234.5)
    expect(parseNumber('12,75')).toBe(12.75)
    expect(parseNumber('12.75')).toBe(12.75)
  })

  it('rejeita texto e vazio', () => {
    expect(parseNumber('')).toBeNaN()
    expect(parseNumber('12a')).toBeNaN()
    expect(parseNumber('1,2,3')).toBeNaN()
  })
})

describe('validateMovement', () => {
  it('aceita uma saída válida', () => {
    expect(validateMovement(draft())).toEqual([])
  })

  it('exige quantidade positiva, exceto no ajuste (contagem pode ser zero)', () => {
    expect(validateMovement(draft({ quantity: '0' }))).toContain('Quantidade: informe um número maior que zero.')
    expect(validateMovement(draft({ type: 'ajuste', quantity: '0' }))).toEqual([])
  })

  it('exige custo na entrada e destino diferente na transferência', () => {
    expect(validateMovement(draft({ type: 'entrada', unitCost: '' }))).toHaveLength(1)
    expect(validateMovement(draft({ type: 'transferencia', toLocationId: '1' }))).toContain(
      'Origem e destino precisam ser diferentes.',
    )
  })

  it('exige motivo para a auditoria', () => {
    expect(validateMovement(draft({ reason: ' a ' }))).toHaveLength(1)
  })
})

describe('validateProduct', () => {
  const product: ProductInput = {
    sku: 'CAF-500',
    name: 'Café',
    description: null,
    category_id: null,
    supplier_id: null,
    unit: 'UN',
    cost: 10,
    price: 15,
    min_stock: 0,
    lead_time_days: 7,
    is_active: true,
  }

  it('segue as mesmas regras da API', () => {
    expect(validateProduct(product)).toEqual([])
    expect(validateProduct({ ...product, sku: 'com espaço' })).toHaveLength(1)
    expect(validateProduct({ ...product, price: Number.NaN, lead_time_days: 400 })).toHaveLength(2)
  })
})
