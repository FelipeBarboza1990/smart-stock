import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'

import { logoutReason, serverState, sessionStore } from '../api/client'

afterEach(() => {
  cleanup()
  localStorage.clear()
  sessionStore.set(null)
  logoutReason.set(null)
  serverState.set('unknown')
})
