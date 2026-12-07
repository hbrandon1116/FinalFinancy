import { useEffect, useState, useMemo } from 'react'
import { useOutletContext } from 'react-router-dom'

import DashboardHeader from '../components/DashboardHeader'
import SummaryCard from '../components/SummaryCard'
import FundCard from '../components/FundCard'
import FundContributionModal from '../components/FundContributionModal'
import FundDetailsModal from '../components/FundDetailsModal'
import FundWithdrawalModal from '../components/FundWithdrawalModal'
import GoalCard from '../components/GoalCard'
import GoalModal from '../components/GoalModal'
import ContributionModal from '../components/ContributionModal'
import GoalDetailsModal from '../components/GoalDetailsModal'
import ConfirmModal from '../components/ConfirmModal'

import { useAhorro } from '../hooks/useAhorro'
import { formatearMoneda } from '../utils/format'

/**
 * Ahorro
 *
 * Página de ahorro personal de FinalFinancy. El fondo principal (ahorro libre,
 * sin meta) se muestra separado de las metas con objetivo y fecha límite.
 * Permite crear metas, aportar y retirar del fondo, anular aportes erróneos y
 * revisar el historial combinado.
 */
function Ahorro() {
  const { toggleSidebar } = useOutletContext()
  const {
    metas,
    resumenMetas,
    fondo,
    crearMeta,
    editarMeta,
    eliminarMeta,
    registrarAporte,
    registrarAporteFondo,
    registrarRetiroFondo,
    anularAporteFondo,
    cargarAportesMeta,
    cargarMovimientosFondo,
    versionAportes,
  } = useAhorro()

  // Estados de control de modales
  const [modalNuevaMetaAbierto, setModalNuevaMetaAbierto] = useState(false)
  const [metaAEditar, setMetaAEditar] = useState(null)
  const [metaAEliminar, setMetaAEliminar] = useState(null)
  const [metaParaAporte, setMetaParaAporte] = useState(null)
  const [metaParaDetalles, setMetaParaDetalles] = useState(null)
  const [modalAporteFondoAbierto, setModalAporteFondoAbierto] = useState(false)
  const [modalRetiroFondoAbierto, setModalRetiroFondoAbierto] = useState(false)
  const [modalDetallesFondoAbierto, setModalDetallesFondoAbierto] =
    useState(false)
  const [aporteFondoAEliminar, setAporteFondoAEliminar] = useState(null)

  // El historial de aportes se pide solo al abrir el detalle (y se vuelve a
  // pedir tras registrar un aporte nuevo).
  const metaDetallesId = metaParaDetalles?.id
  useEffect(() => {
    if (metaDetallesId) cargarAportesMeta(metaDetallesId)
  }, [metaDetallesId, versionAportes, cargarAportesMeta])

  useEffect(() => {
    if (modalDetallesFondoAbierto) cargarMovimientosFondo()
  }, [modalDetallesFondoAbierto, versionAportes, cargarMovimientosFondo])

  // Filtro por estado
  const [filtroEstado, setFiltroEstado] = useState('todas')

  // Metas filtradas por el tab de estado seleccionado
  const metasFiltradas = useMemo(() => {
    if (filtroEstado === 'todas') return metas
    return metas.filter((m) => m.estado === filtroEstado)
  }, [metas, filtroEstado])

  // Mantener sincronizada la meta seleccionada en detalles si cambia
  const metaDetallesActualizada = useMemo(() => {
    if (!metaParaDetalles) return null
    return metas.find((m) => m.id === metaParaDetalles.id) || null
  }, [metas, metaParaDetalles])

  // Manejador para crear meta
  const handleGuardarNueva = (datos) => {
    return crearMeta(datos)
  }

  // Manejador para actualizar meta editada
  const handleActualizarMeta = async (datos) => {
    if (metaAEditar) {
      const res = await editarMeta(metaAEditar.id, datos)
      if (res.ok) {
        setMetaAEditar(null)
      }
      return res
    }
  }

  // Manejador para registrar aporte
  const handleGuardarAporte = async (datos) => {
    if (metaParaAporte) {
      const res = await registrarAporte(metaParaAporte.id, datos)
      if (res.ok) {
        setMetaParaAporte(null)
      }
      return res
    }
  }

  // Manejador para aportar al fondo principal
  const handleGuardarAporteFondo = async (datos) => {
    const res = await registrarAporteFondo(datos)
    if (res.ok) {
      setModalAporteFondoAbierto(false)
    }
    return res
  }

  // Manejador para retirar del fondo principal
  const handleGuardarRetiroFondo = async (datos) => {
    const res = await registrarRetiroFondo(datos)
    if (res.ok) {
      setModalRetiroFondoAbierto(false)
    }
    return res
  }

  // Manejador para confirmar eliminación
  const handleConfirmarEliminar = async () => {
    if (!metaAEliminar) return
    const res = await eliminarMeta(metaAEliminar.id)
    if (!res.ok) window.alert(res.error)
    setMetaAEliminar(null)
  }

  // Anular un aporte al fondo registrado por error (no es un retiro).
  const handleConfirmarAnularAporte = async () => {
    if (!aporteFondoAEliminar) return
    const res = await anularAporteFondo(aporteFondoAEliminar.id)
    if (!res.ok) window.alert(res.error)
    setAporteFondoAEliminar(null)
  }

  return (
    <>
      <DashboardHeader
        titulo="Ahorro"
        onNuevoMovimiento={() => setModalNuevaMetaAbierto(true)}
        onToggleSidebar={toggleSidebar}
      />

      <div className="goals-page">
        {/* Fondo principal: ahorro independiente de las metas */}
        <section
          className="savings-fund-section"
          aria-labelledby="savings-fund-title"
        >
          <div className="savings-fund-section__header">
            <div>
              <h2
                className="savings-fund-section__title"
                id="savings-fund-title"
              >
                Fondo principal de ahorro
              </h2>
              <p className="savings-fund-section__subtitle">
                Tu colchón de ahorro libre. No tiene meta, plazo ni progreso:
                registra aportes y retiros, y su saldo es la diferencia.
              </p>
            </div>
            <span className="savings-fund-section__badge">
              Independiente de las metas
            </span>
          </div>
          <FundCard
            fondo={fondo}
            onAportar={() => setModalAporteFondoAbierto(true)}
            onRetirar={() => setModalRetiroFondoAbierto(true)}
            onVerHistorial={() => setModalDetallesFondoAbierto(true)}
          />
        </section>

        {/* Métricas de resumen general de las metas */}
        <div className="goals-section-heading">
          <div>
            <h2 className="goals-section-heading__title">Metas de ahorro</h2>
            <p className="goals-section-heading__subtitle">
              Objetivos con monto y fecha límite, separados del fondo principal.
            </p>
          </div>
        </div>

        <section
          className="dashboard__summary goals-page__summary"
          aria-label="Resumen general de metas de ahorro"
        >
          <SummaryCard
            titulo="Total acumulado"
            subtitulo="(en todas las metas)"
            monto={resumenMetas.totalAcumulado}
            tendencia="positivo"
          />
          <SummaryCard
            titulo="Metas activas"
            subtitulo={`(${resumenMetas.metasActivas} en progreso)`}
            monto={resumenMetas.metasActivas}
            tendencia="neutro"
          />
          <SummaryCard
            titulo="Metas completadas"
            subtitulo={`(${resumenMetas.metasCompletadas} logradas)`}
            monto={resumenMetas.metasCompletadas}
            tendencia="positivo"
            className="summary-card--balance"
          />
        </section>

        {/* Barra de herramientas y filtros de estado */}
        <section className="goals-toolbar" aria-label="Filtro y acciones de metas">
          <div className="goals-toolbar__tabs" role="tablist" aria-label="Filtrar por estado">
            <button
              type="button"
              role="tab"
              aria-selected={filtroEstado === 'todas'}
              className={`goals-toolbar__tab ${filtroEstado === 'todas' ? 'goals-toolbar__tab--active' : ''}`}
              onClick={() => setFiltroEstado('todas')}
            >
              Todas ({metas.length})
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={filtroEstado === 'en-progreso'}
              className={`goals-toolbar__tab ${filtroEstado === 'en-progreso' ? 'goals-toolbar__tab--active' : ''}`}
              onClick={() => setFiltroEstado('en-progreso')}
            >
              En progreso ({resumenMetas.metasActivas})
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={filtroEstado === 'completada'}
              className={`goals-toolbar__tab ${filtroEstado === 'completada' ? 'goals-toolbar__tab--active' : ''}`}
              onClick={() => setFiltroEstado('completada')}
            >
              Completadas ({resumenMetas.metasCompletadas})
            </button>
            {resumenMetas.metasVencidas > 0 && (
              <button
                type="button"
                role="tab"
                aria-selected={filtroEstado === 'vencida'}
                className={`goals-toolbar__tab goals-toolbar__tab--vencida ${filtroEstado === 'vencida' ? 'goals-toolbar__tab--active' : ''}`}
                onClick={() => setFiltroEstado('vencida')}
              >
                Vencidas ({resumenMetas.metasVencidas})
              </button>
            )}
          </div>

          <button
            type="button"
            className="goals-toolbar__create-btn"
            onClick={() => setModalNuevaMetaAbierto(true)}
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <line x1="12" y1="5" x2="12" y2="19" />
              <line x1="5" y1="12" x2="19" y2="12" />
            </svg>
            <span>Nueva meta</span>
          </button>
        </section>

        {/* Listado de Metas de Ahorro */}
        <section className="goals-list-section" aria-label="Metas de ahorro">
          {metasFiltradas.length > 0 ? (
            <div className="goals-grid">
              {metasFiltradas.map((meta) => (
                <GoalCard
                  key={meta.id}
                  meta={meta}
                  onAportar={(m) => setMetaParaAporte(m)}
                  onVerDetalles={(m) => setMetaParaDetalles(m)}
                  onEditar={(m) => setMetaAEditar(m)}
                  onEliminar={(m) => setMetaAEliminar(m)}
                />
              ))}
            </div>
          ) : (
            <div className="movements-empty">
              <div className="movements-empty__icon" aria-hidden="true">
                <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5">
                  <path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z" />
                </svg>
              </div>
              <h3 className="movements-empty__title">
                {filtroEstado === 'todas'
                  ? 'Aún no tienes metas de ahorro registradas'
                  : `No tienes metas en estado "${filtroEstado}"`}
              </h3>
              <p className="movements-empty__text">
                {filtroEstado === 'todas'
                  ? 'Establece objetivos claros con plazos definidos y haz seguimiento continuo a tus aportes.'
                  : 'Prueba cambiando de filtro o crea una nueva meta para este propósito.'}
              </p>
              <button
                type="button"
                className="movements-empty__btn"
                onClick={() => setModalNuevaMetaAbierto(true)}
              >
                Crear primera meta de ahorro
              </button>
            </div>
          )}
        </section>
      </div>

      {/* Modal para Crear Meta */}
      <GoalModal
        isOpen={modalNuevaMetaAbierto}
        onClose={() => setModalNuevaMetaAbierto(false)}
        onSave={handleGuardarNueva}
      />

      {/* Modal para Editar Meta */}
      <GoalModal
        isOpen={Boolean(metaAEditar)}
        onClose={() => setMetaAEditar(null)}
        onSave={handleActualizarMeta}
        metaAEditar={metaAEditar}
      />

      {/* Modal para Registrar Aporte */}
      <ContributionModal
        isOpen={Boolean(metaParaAporte)}
        onClose={() => setMetaParaAporte(null)}
        onSave={handleGuardarAporte}
        meta={metaParaAporte}
      />

      {/* Modal para Consultar Detalles e Historial de Aportes */}
      <GoalDetailsModal
        isOpen={Boolean(metaDetallesActualizada)}
        onClose={() => setMetaParaDetalles(null)}
        meta={metaDetallesActualizada}
        onAportar={() => {
          setMetaParaAporte(metaDetallesActualizada)
        }}
      />

      {/* Modales del fondo principal, separados de las metas */}
      <FundContributionModal
        isOpen={modalAporteFondoAbierto}
        onClose={() => setModalAporteFondoAbierto(false)}
        onSave={handleGuardarAporteFondo}
        fondo={fondo}
      />

      <FundDetailsModal
        isOpen={modalDetallesFondoAbierto}
        onClose={() => setModalDetallesFondoAbierto(false)}
        fondo={fondo}
        onAportar={() => setModalAporteFondoAbierto(true)}
        onRetirar={() => setModalRetiroFondoAbierto(true)}
        onEliminarAporte={setAporteFondoAEliminar}
      />

      <FundWithdrawalModal
        isOpen={modalRetiroFondoAbierto}
        onClose={() => setModalRetiroFondoAbierto(false)}
        onSave={handleGuardarRetiroFondo}
        fondo={fondo}
      />

      {/* Confirmación para anular un aporte al fondo registrado por error */}
      <ConfirmModal
        isOpen={Boolean(aporteFondoAEliminar)}
        title="¿Anular aporte al fondo?"
        message={
          aporteFondoAEliminar
            ? `Vas a anular un aporte de ${formatearMoneda(
                aporteFondoAEliminar.valor,
              )} porque fue un registro erróneo. Se descontará del saldo del fondo y el importe volverá a figurar como dinero disponible. No es un retiro: no se crea un movimiento nuevo ni afecta tus gastos, presupuestos o metas.`
            : ''
        }
        fundContribution={aporteFondoAEliminar}
        confirmLabel="Anular aporte"
        onConfirm={handleConfirmarAnularAporte}
        onCancel={() => setAporteFondoAEliminar(null)}
      />

      {/* Modal de Confirmación para Eliminar Meta */}
      <ConfirmModal
        isOpen={Boolean(metaAEliminar)}
        title="¿Archivar meta de ahorro?"
        message="La meta se archivará y dejará de aparecer en el listado activo. Sus aportes y su historial se conservan y siguen contando en el ahorro acumulado."
        goal={metaAEliminar}
        confirmLabel="Archivar meta"
        onConfirm={handleConfirmarEliminar}
        onCancel={() => setMetaAEliminar(null)}
      />
    </>
  )
}

export default Ahorro
