import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { jsonResponse, renderWithProviders } from '../test/utils'
import { MovementForm } from './MovementsPage'

const products = {
  items: [{ id: 5, sku: 'ARR-1', name: 'Arroz', unit: 'UN', cost: 21.5, on_hand: 12 }],
  total: 1,
  page: 1,
  page_size: 200,
}
const locations = [
  { id: 1, code: 'CD', name: 'Depósito Central', is_active: true },
  { id: 2, code: 'LOJA', name: 'Loja Centro', is_active: true },
]

function mockApi(onPost: (body: unknown) => Response) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      if (url.includes('/api/products')) return jsonResponse(products)
      if (url.endsWith('/api/locations')) return jsonResponse(locations)
      if (url.endsWith('/api/movements') && init?.method === 'POST') return onPost(JSON.parse(String(init.body)))
      return jsonResponse({}, 404)
    }),
  )
}

describe('MovementForm', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('valida no navegador antes de chamar a API', async () => {
    const onPost = vi.fn(() => jsonResponse([], 201))
    mockApi(onPost)
    renderWithProviders(<MovementForm onDone={() => {}} />)
    await userEvent.click(screen.getByRole('button', { name: 'Registrar movimento' }))
    expect(screen.getByRole('alert')).toHaveTextContent('Escolha o produto.')
    expect(onPost).not.toHaveBeenCalled()
  })

  it('envia a transferência com origem e destino', async () => {
    const onPost = vi.fn(() => jsonResponse([], 201))
    const onDone = vi.fn()
    mockApi(onPost)
    renderWithProviders(<MovementForm initialProductId="5" onDone={onDone} />)
    await screen.findByRole('option', { name: /ARR-1/ })

    await userEvent.click(screen.getByLabelText('Transferência'))
    await userEvent.selectOptions(screen.getByLabelText('Origem'), '1')
    await userEvent.selectOptions(screen.getByLabelText('Destino'), '2')
    await userEvent.type(screen.getByLabelText(/^Quantidade/), '4,5')
    await userEvent.type(screen.getByLabelText('Motivo'), 'Reposição da loja')
    await userEvent.click(screen.getByRole('button', { name: 'Registrar movimento' }))

    await waitFor(() => expect(onDone).toHaveBeenCalled())
    expect(onPost).toHaveBeenCalledWith({
      type: 'transferencia',
      product_id: 5,
      from_location_id: 1,
      to_location_id: 2,
      quantity: 4.5,
      reason: 'Reposição da loja',
    })
  })

  it('mostra a mensagem de saldo insuficiente vinda da API', async () => {
    mockApi(() => jsonResponse({ detail: 'Saldo insuficiente de ARR-1 em CD: disponível 3, solicitado 9.' }, 409))
    renderWithProviders(<MovementForm initialProductId="5" onDone={() => {}} />)
    await screen.findByRole('option', { name: /ARR-1/ })
    await userEvent.selectOptions(screen.getByLabelText('Local'), '1')
    await userEvent.type(screen.getByLabelText(/^Quantidade/), '9')
    await userEvent.type(screen.getByLabelText('Motivo'), 'Venda balcão')
    await userEvent.click(screen.getByRole('button', { name: 'Registrar movimento' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Saldo insuficiente de ARR-1 em CD')
  })
})
