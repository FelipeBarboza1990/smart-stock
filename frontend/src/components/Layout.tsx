import { useState } from 'react'
import { NavLink, Navigate, Outlet, useLocation } from 'react-router'

import { useAuth } from '../auth/AuthContext'

const NAV: { to: string; label: string; end?: boolean }[] = [
  { to: '/', label: 'Dashboard', end: true },
  { to: '/estoque', label: 'Posição de estoque' },
  { to: '/movimentos', label: 'Movimentos' },
  { to: '/produtos', label: 'Produtos' },
  { to: '/reposicao', label: 'Reposição inteligente' },
  { to: '/pedidos', label: 'Pedidos de compra' },
  { to: '/alertas', label: 'Alertas e curva ABC' },
  { to: '/cadastros', label: 'Cadastros' },
]
const ADMIN_NAV: typeof NAV = [
  { to: '/usuarios', label: 'Usuários' },
  { to: '/auditoria', label: 'Auditoria' },
]

export function RequireAuth() {
  const { user } = useAuth()
  const location = useLocation()
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />
  return <Layout />
}

export function RequireAdmin() {
  const { isAdmin } = useAuth()
  return isAdmin ? <Outlet /> : <Navigate to="/" replace />
}

function Layout() {
  const { user, isAdmin, logout } = useAuth()
  const [menuOpen, setMenuOpen] = useState(false)
  const links = isAdmin ? [...NAV, ...ADMIN_NAV] : NAV
  return (
    <div className="shell">
      <aside className={`sidebar${menuOpen ? ' open' : ''}`}>
        <div className="brand">
          <span className="brand-logo" aria-hidden="true" />
          <div>
            <strong>Smart Stock</strong>
            <small>Empório Vila Serena · demo</small>
          </div>
        </div>
        <nav aria-label="Menu principal">
          {links.map((link) => (
            <NavLink key={link.to} to={link.to} end={link.end} onClick={() => setMenuOpen(false)}>
              {link.label}
            </NavLink>
          ))}
        </nav>
        <p className="sidebar-note">Dados de demonstração fictícios.</p>
      </aside>
      <div className="main">
        <header className="topbar">
          <button
            type="button"
            className="btn-icon menu-toggle"
            aria-label="Abrir menu"
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen((v) => !v)}
          >
            ☰
          </button>
          <span className="topbar-spacer" />
          <span className="user-chip">
            {user?.full_name} <small>({user?.role === 'admin' ? 'administrador' : 'operador'})</small>
          </span>
          <button type="button" className="btn btn-small" onClick={logout}>
            Sair
          </button>
        </header>
        <main className="content">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
