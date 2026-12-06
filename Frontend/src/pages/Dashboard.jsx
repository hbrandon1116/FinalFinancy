import { useEffect, useState } from 'react'
import { useOutletContext } from 'react-router-dom'

import DashboardHeader from '../components/DashboardHeader'
import SummaryCard from '../components/SummaryCard'
import RecentMovements from '../components/RecentMovements'
import BudgetRule from '../components/BudgetRule'
import NewMovementModal from '../components/NewMovementModal'

import { useMovimientos } from '../hooks/useMovimientos'
import { analiticaApi } from '../services/finance'
import { mensajeDeError } from '../services/api'
import { movimientoDesdeApi, reglaDashboardDesdeApi } from '../services/adapters'

/**
 * Dashboard
 *
 * Página principal de la aplicación: resumen financiero del mes.
 * Los totales, la regla 50/30/20 y los movimientos recientes los calcula el
 * backend (GET /dashboard/summary/); se recargan cuando cambian los movimientos.
 */
function Dashboard() {
  const [modalAbierto, setModalAbierto] = useState(false)
  const { toggleSidebar } = useOutletContext()
  const { agregarMovimiento, version } = useMovimientos()
  const [datos, setDatos] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    let activo = true
    analiticaApi
      .dashboard({ recent_limit: 5 })
      .then((respuesta) => {
        if (!activo) return
        setDatos(respuesta)
        setError(null)
      })
      .catch((e) => {
        if (activo) setError(mensajeDeError(e, 'No se pudo cargar el resumen.'))
      })
    return () => {
      activo = false
    }
  }, [version])

  const ingresos = Number(datos?.summary.income_total) || 0
  const gastos = Number(datos?.summary.expense_total) || 0
  const balance = Number(datos?.summary.net_balance) || 0
  const disponible = Number(datos?.summary.available_money) || 0
  const regla503020 = datos ? reglaDashboardDesdeApi(datos.rule_503020) : []
  const recientes = datos ? datos.recent_movements.map(movimientoDesdeApi) : []

  return (
    <>
      <DashboardHeader
        titulo="Dashboard"
        onNuevoMovimiento={() => setModalAbierto(true)}
        onToggleSidebar={toggleSidebar}
      />

      <div className="dashboard">
        {error && (
          <div className="login-form__alert login-form__alert--error" role="alert">
            <span>{error}</span>
          </div>
        )}

        {/* Tarjetas de resumen */}
        <section className="dashboard__summary" aria-label="Resumen financiero del mes">
          <SummaryCard
            titulo="Ingresos"
            subtitulo="(del mes)"
            monto={ingresos}
            tendencia="positivo"
          />
          <SummaryCard
            titulo="Gastos"
            subtitulo="(del mes)"
            monto={gastos}
            tendencia="negativo"
          />
          <SummaryCard
            titulo="Balance"
            subtitulo="(del mes)"
            monto={balance}
            tendencia={balance >= 0 ? 'positivo' : 'negativo'}
          />
          <SummaryCard
            titulo="Disponible"
            subtitulo="(después del ahorro)"
            monto={disponible}
            tendencia={disponible >= 0 ? 'neutro' : 'negativo'}
          />
        </section>

        {/* Contenido inferior: regla 50/30/20 y movimientos recientes */}
        <div className="dashboard__bottom">
          <BudgetRule categorias={regla503020} />
          <RecentMovements movimientos={recientes} />
        </div>
      </div>

      <NewMovementModal
        isOpen={modalAbierto}
        onClose={() => setModalAbierto(false)}
        onSave={agregarMovimiento}
      />
    </>
  )
}

export default Dashboard
