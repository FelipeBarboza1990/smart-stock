export type Role = 'admin' | 'operador'
export type StockStatus = 'ok' | 'below_min' | 'out_of_stock'
export type MovementType = 'entrada' | 'saida' | 'ajuste' | 'transferencia'
export type OrderStatus = 'draft' | 'sent' | 'partially_received' | 'received' | 'cancelled'

export interface Page<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}

export interface User {
  id: number
  username: string
  full_name: string
  role: Role
  is_active: boolean
  created_at: string
}

export interface TokenPair {
  access_token: string
  refresh_token: string
  token_type: string
  expires_in: number
  user: User
}

export interface DemoInfo {
  enabled: boolean
  password: string | null
  users: { username: string; role: Role }[]
}

export interface Category {
  id: number
  name: string
  description: string | null
  product_count: number
}

export interface Supplier {
  id: number
  name: string
  contact_name: string | null
  email: string | null
  phone: string | null
  is_active: boolean
  product_count: number
}

export interface Location {
  id: number
  code: string
  name: string
  is_active: boolean
}

export interface Product {
  id: number
  sku: string
  name: string
  description: string | null
  category_id: number | null
  category_name: string | null
  supplier_id: number | null
  supplier_name: string | null
  unit: string
  cost: number
  price: number
  avg_cost: number
  min_stock: number
  lead_time_days: number
  is_active: boolean
  on_hand: number
  stock_value: number
  status: StockStatus
}

export interface ProductDetail extends Product {
  balances: { location_id: number; location_code: string; location_name: string; quantity: number }[]
  on_order: number
}

export interface ProductInput {
  sku: string
  name: string
  description: string | null
  category_id: number | null
  supplier_id: number | null
  unit: string
  cost: number
  price: number
  min_stock: number
  lead_time_days: number
  is_active: boolean
}

export interface Movement {
  id: number
  type: MovementType
  product_id: number
  product_sku: string
  product_name: string
  location_id: number
  location_code: string
  quantity: number
  unit_cost: number
  reason: string
  reference: string | null
  purchase_order_id: number | null
  transfer_group: string | null
  user_id: number | null
  user_name: string | null
  created_at: string
}

export type MovementInput =
  | {
      type: 'entrada'
      product_id: number
      location_id: number
      quantity: number
      unit_cost: number
      reason: string
      reference?: string | null
    }
  | {
      type: 'saida'
      product_id: number
      location_id: number
      quantity: number
      reason: string
      reference?: string | null
    }
  | { type: 'ajuste'; product_id: number; location_id: number; counted_quantity: number; reason: string }
  | {
      type: 'transferencia'
      product_id: number
      from_location_id: number
      to_location_id: number
      quantity: number
      reason: string
    }

export interface StockRow {
  product_id: number
  sku: string
  name: string
  category_name: string | null
  unit: string
  min_stock: number
  avg_cost: number
  by_location: Record<string, number>
  on_hand: number
  stock_value: number
  status: StockStatus
}

export interface OrderItem {
  id: number
  product_id: number
  product_sku: string
  product_name: string
  unit: string
  quantity: number
  quantity_received: number
  unit_cost: number
  total: number
}

export interface PurchaseOrder {
  id: number
  number: string
  supplier_id: number
  supplier_name: string
  location_id: number
  location_code: string
  status: OrderStatus
  notes: string | null
  created_by: string | null
  created_at: string
  sent_at: string | null
  received_at: string | null
  cancelled_at: string | null
  total: number
  items: OrderItem[]
}

export interface Suggestion {
  product_id: number
  sku: string
  name: string
  unit: string
  supplier_id: number | null
  supplier_name: string | null
  lead_time_days: number
  weekly_forecast: number
  forecast_sigma: number
  safety_stock: number
  reorder_point: number
  order_up_to: number
  on_hand: number
  on_order: number
  min_stock: number
  suggested_quantity: number
  unit_cost: number
  needs_order: boolean
  reason: string
  attention: string | null
}

export interface ForecastPoint {
  week_start: string
  actual: number | null
  fitted: number | null
  forecast: number | null
}

export interface ProductForecast {
  product_id: number
  model: string
  alpha: number
  series: ForecastPoint[]
  suggestion: Suggestion
}

export interface ModelScore {
  model: string
  description: string
  wape: number
  mape: number
  bias: number
  wape_lead_time: number
}

export interface Backtest {
  weeks_history: number
  test_weeks: number
  products: number
  selected_model: string
  models: ModelScore[]
}

export interface AbcSummary {
  abc_class: 'A' | 'B' | 'C'
  products: number
  consumption_value: number
  share: number
}

export interface AbcRow {
  product_id: number
  sku: string
  name: string
  consumption_value: number
  share: number
  cumulative_share: number
  abc_class: 'A' | 'B' | 'C'
}

export interface Abc {
  days: number
  total_value: number
  summary: AbcSummary[]
  items: AbcRow[]
}

export interface Alert {
  type: 'out_of_stock' | 'below_min' | 'no_movement'
  product_id: number
  sku: string
  name: string
  on_hand: number
  min_stock: number
  last_movement_at: string | null
  message: string
}

export interface Dashboard {
  stock_value: number
  active_products: number
  below_min: number
  out_of_stock: number
  no_movement: number
  turnover: number | null
  coverage_days: number | null
  open_purchase_orders: number
  monthly_flow: { month: string; entries_value: number; exits_value: number }[]
  top_products: { product_id: number; sku: string; name: string; consumption_value: number; quantity: number }[]
  abc: AbcSummary[]
}

export interface AuditEvent {
  id: number
  user_name: string | null
  action: string
  entity: string
  entity_id: number | null
  details: Record<string, unknown> | null
  created_at: string
}
