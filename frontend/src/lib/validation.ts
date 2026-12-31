import type { MovementType, ProductInput } from '../api/types'

/** Validação no navegador com as mesmas regras da API (a API valida de novo). */
export function validateProduct(input: ProductInput): string[] {
  const errors: string[] = []
  if (!/^[A-Za-z0-9._-]{3,40}$/.test(input.sku.trim()))
    errors.push('SKU: 3 a 40 caracteres (letras, números, ponto, hífen ou sublinhado).')
  if (input.name.trim().length < 2) errors.push('Nome: informe pelo menos 2 caracteres.')
  if (!(input.cost >= 0)) errors.push('Custo: informe um valor maior ou igual a zero.')
  if (!(input.price >= 0)) errors.push('Preço: informe um valor maior ou igual a zero.')
  if (!(input.min_stock >= 0)) errors.push('Estoque mínimo: informe um valor maior ou igual a zero.')
  if (!Number.isInteger(input.lead_time_days) || input.lead_time_days < 0 || input.lead_time_days > 365)
    errors.push('Prazo de entrega: número inteiro de 0 a 365 dias.')
  return errors
}

export interface MovementDraft {
  type: MovementType
  productId: string
  locationId: string
  toLocationId: string
  quantity: string
  unitCost: string
  reason: string
}

/** Converte "1.234,5" ou "1234.5" em número. Vazio ou inválido vira NaN. */
export function parseNumber(text: string): number {
  const clean = text.trim()
  if (!clean) return Number.NaN
  const normalized = clean.includes(',') ? clean.replace(/\./g, '').replace(',', '.') : clean
  return /^-?\d+(\.\d+)?$/.test(normalized) ? Number(normalized) : Number.NaN
}

export function validateMovement(draft: MovementDraft): string[] {
  const errors: string[] = []
  if (!draft.productId) errors.push('Escolha o produto.')
  if (!draft.locationId) errors.push(draft.type === 'transferencia' ? 'Escolha o local de origem.' : 'Escolha o local.')
  const qty = parseNumber(draft.quantity)
  if (draft.type === 'ajuste') {
    if (!(qty >= 0)) errors.push('Quantidade contada: informe um número maior ou igual a zero.')
  } else if (!(qty > 0)) {
    errors.push('Quantidade: informe um número maior que zero.')
  }
  if (draft.type === 'entrada' && !(parseNumber(draft.unitCost) >= 0))
    errors.push('Custo unitário: informe um valor maior ou igual a zero.')
  if (draft.type === 'transferencia') {
    if (!draft.toLocationId) errors.push('Escolha o local de destino.')
    else if (draft.toLocationId === draft.locationId) errors.push('Origem e destino precisam ser diferentes.')
  }
  if (draft.reason.trim().length < 3) errors.push('Motivo: descreva em pelo menos 3 caracteres (fica na auditoria).')
  return errors
}
