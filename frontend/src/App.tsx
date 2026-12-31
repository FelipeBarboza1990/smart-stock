import { lazy, Suspense, useEffect } from 'react'
import { Link, Route, Routes } from 'react-router'

import { wakeServer } from './api/client'
import { RequireAdmin, RequireAuth } from './components/Layout'
import { ServerBanner } from './components/ServerBanner'
import { Spinner } from './components/ui'
import { AuditPage, UsersPage } from './pages/AdminPages'
import { AlertsPage } from './pages/AlertsPage'
import { LoginPage } from './pages/LoginPage'
import { MovementsPage } from './pages/MovementsPage'
import { ProductsPage } from './pages/ProductsPage'
import { PurchaseOrderDetailPage } from './pages/PurchaseOrderDetailPage'
import { PurchaseOrdersPage } from './pages/PurchaseOrdersPage'
import { RegistryPage } from './pages/RegistryPage'
import { ReplenishmentPage } from './pages/ReplenishmentPage'
import { StockPage } from './pages/StockPage'

// Telas com gráficos (Recharts) carregam sob demanda: o login abre sem baixar a biblioteca de gráficos.
const DashboardPage = lazy(() => import('./pages/DashboardPage').then((m) => ({ default: m.DashboardPage })))
const ProductDetailPage = lazy(() =>
  import('./pages/ProductDetailPage').then((m) => ({ default: m.ProductDetailPage })),
)

export function App() {
  useEffect(() => {
    // Começa a acordar a API assim que a página abre, antes do usuário digitar a senha.
    void wakeServer()
  }, [])

  return (
    <>
      <ServerBanner />
      <Suspense fallback={<Spinner />}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route element={<RequireAuth />}>
            <Route index element={<DashboardPage />} />
            <Route path="estoque" element={<StockPage />} />
            <Route path="movimentos" element={<MovementsPage />} />
            <Route path="produtos" element={<ProductsPage />} />
            <Route path="produtos/:id" element={<ProductDetailPage />} />
            <Route path="reposicao" element={<ReplenishmentPage />} />
            <Route path="pedidos" element={<PurchaseOrdersPage />} />
            <Route path="pedidos/:id" element={<PurchaseOrderDetailPage />} />
            <Route path="alertas" element={<AlertsPage />} />
            <Route path="cadastros" element={<RegistryPage />} />
            <Route element={<RequireAdmin />}>
              <Route path="usuarios" element={<UsersPage />} />
              <Route path="auditoria" element={<AuditPage />} />
            </Route>
            <Route
              path="*"
              element={
                <p className="empty">
                  Página não encontrada. <Link to="/">Voltar ao dashboard</Link>
                </p>
              }
            />
          </Route>
        </Routes>
      </Suspense>
    </>
  )
}
