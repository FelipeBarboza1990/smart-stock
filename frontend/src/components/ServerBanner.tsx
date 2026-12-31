import { useSyncExternalStore } from 'react'

import { serverState, wakeServer } from '../api/client'

/** Aviso de cold start: a API gratuita no Render hiberna e leva cerca de 50 s para voltar. */
export function ServerBanner() {
  const state = useSyncExternalStore(serverState.subscribe, serverState.get)
  if (state === 'waking') {
    return (
      <div className="server-banner" role="status" aria-live="polite">
        <span className="spinner" aria-hidden="true" />
        <div>
          <strong>Acordando o servidor…</strong>
          <span>
            A API roda no plano gratuito do Render, que hiberna sem uso. O primeiro acesso pode levar cerca de 50
            segundos; depois disso fica rápido.
          </span>
        </div>
      </div>
    )
  }
  if (state === 'unreachable') {
    return (
      <div className="server-banner server-banner-error" role="alert">
        <div>
          <strong>Servidor indisponível.</strong>
          <span>Não foi possível conectar à API.</span>
        </div>
        <button type="button" className="btn btn-small" onClick={() => void wakeServer()}>
          Tentar de novo
        </button>
      </div>
    )
  }
  return null
}
