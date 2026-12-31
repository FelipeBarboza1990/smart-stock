import type { MovementType, OrderStatus, StockStatus } from '../api/types'

const brl = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' })
const qty = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 3 })
const one = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 1 })
const pct = new Intl.NumberFormat('pt-BR', { style: 'percent', maximumFractionDigits: 1 })
const dateTime = new Intl.DateTimeFormat('pt-BR', { dateStyle: 'short', timeStyle: 'short' })
const dateOnly = new Intl.DateTimeFormat('pt-BR', { dateStyle: 'short', timeZone: 'UTC' })
const monthName = new Intl.DateTimeFormat('pt-BR', { month: 'short', year: '2-digit', timeZone: 'UTC' })

export const formatMoney = (value: number) => brl.format(value)
export const formatQty = (value: number) => qty.format(value)
export const formatDecimal = (value: number) => one.format(value)
export const formatPercent = (value: number) => pct.format(value)
export const formatDateTime = (iso: string) => dateTime.format(new Date(iso))
export const formatDate = (iso: string) => dateOnly.format(new Date(iso.length === 10 ? `${iso}T00:00:00Z` : iso))

/** "2026-03" -> "mar. de 26" */
export function formatMonth(key: string): string {
  const [year, month] = key.split('-').map(Number)
  return monthName.format(new Date(Date.UTC(year, month - 1, 1)))
}

/** Valor compacto para eixos de gráfico: R$ 12 mil */
export function formatMoneyShort(value: number): string {
  if (Math.abs(value) >= 1000) return `R$ ${one.format(value / 1000)} mil`
  return brl.format(value)
}

export const STOCK_STATUS: Record<StockStatus, { label: string; tone: 'ok' | 'warn' | 'danger' }> = {
  ok: { label: 'Normal', tone: 'ok' },
  below_min: { label: 'Abaixo do mínimo', tone: 'warn' },
  out_of_stock: { label: 'Sem estoque', tone: 'danger' },
}

export const MOVEMENT_TYPES: Record<MovementType, string> = {
  entrada: 'Entrada',
  saida: 'Saída',
  ajuste: 'Ajuste',
  transferencia: 'Transferência',
}

export const ORDER_STATUS: Record<OrderStatus, { label: string; tone: 'neutral' | 'info' | 'warn' | 'ok' | 'danger' }> =
  {
    draft: { label: 'Rascunho', tone: 'neutral' },
    sent: { label: 'Enviado', tone: 'info' },
    partially_received: { label: 'Recebido parcialmente', tone: 'warn' },
    received: { label: 'Recebido', tone: 'ok' },
    cancelled: { label: 'Cancelado', tone: 'danger' },
  }

export const UNITS = ['UN', 'CX', 'PCT', 'FD', 'KG', 'L', 'M'] as const
