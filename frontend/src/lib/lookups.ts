import { useQuery } from '@tanstack/react-query'

import { api } from '../api/client'
import type { Category, Location, Page, Product, Supplier } from '../api/types'

/** Listas pequenas usadas em filtros e formulários; ficam em cache por alguns minutos. */
const STALE = 5 * 60_000

export function useCategories() {
  return useQuery({ queryKey: ['categories'], queryFn: () => api<Category[]>('/api/categories'), staleTime: STALE })
}

export function useSuppliers() {
  return useQuery({
    queryKey: ['suppliers', 'all'],
    queryFn: () => api<Page<Supplier>>('/api/suppliers', { query: { page_size: 200 } }),
    staleTime: STALE,
    select: (page) => page.items,
  })
}

export function useLocations() {
  return useQuery({ queryKey: ['locations'], queryFn: () => api<Location[]>('/api/locations'), staleTime: STALE })
}

export function useActiveProducts() {
  return useQuery({
    queryKey: ['products', 'active-all'],
    queryFn: () => api<Page<Product>>('/api/products', { query: { active: true, page_size: 200 } }),
    staleTime: 60_000,
    select: (page) => page.items,
  })
}
