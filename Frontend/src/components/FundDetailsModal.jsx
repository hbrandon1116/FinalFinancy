import { formatearMoneda, formatearFecha } from '../utils/format'

/**
 * FundDetailsModal
 *
 * Historial del fondo principal. No hay barra de progreso ni objetivo:
 * el fondo solo acumula aportes.
 */
function FundDetailsModal({ isOpen, onClose, fondo, onAportar }) {
  if (!isOpen || !fondo) return null

  const { nombre, saldo, cantidadAportes, aportes = [] } = fondo

  return (
    <div
      className="modal-overlay"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-labelledby="fund-details-title"
    >
      <div className="modal modal--details" onClick={(e) => e.stopPropagation()}>
        <div className="modal__header">
          <div className="goal-details__header-info">
            <span className="goal-card__badge goal-card__badge--en-progreso">
              Fondo principal
            </span>
            <h2 className="modal__title" id="fund-details-title">
              {nombre}
            </h2>
          </div>
          <button
            className="modal__close"
            type="button"
            onClick={onClose}
            aria-label="Cerrar detalles del fondo"
          >
            <svg
              width="20"
              height="20"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <line x1="18" y1="6" x2="6" y2="18" />
              <line x1="6" y1="6" x2="18" y2="18" />
            </svg>
          </button>
        </div>

        <div className="goal-details__body">
          <div className="goal-details__metrics-card">
            <div className="goal-details__metrics-row">
              <div className="goal-details__metric">
                <span className="goal-details__metric-label">Saldo actual</span>
                <span className="goal-details__metric-value goal-details__metric-value--saved">
                  {formatearMoneda(saldo)}
                </span>
              </div>
              <div className="goal-details__metric goal-details__metric--right">
                <span className="goal-details__metric-label">Aportes</span>
                <span className="goal-details__metric-value">
                  {cantidadAportes}
                </span>
              </div>
            </div>
            <p className="fund-details__note">
              Este fondo no tiene meta, fecha límite ni porcentaje de progreso.
              Su saldo es la suma de todos sus aportes.
            </p>
          </div>

          <div className="goal-details__history-section">
            <div className="goal-details__history-header">
              <h3 className="goal-details__history-title">
                Historial de aportes ({aportes.length})
              </h3>
              <button
                type="button"
                className="goal-details__add-btn"
                onClick={() => {
                  onClose()
                  onAportar()
                }}
              >
                <svg
                  width="14"
                  height="14"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2.5"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                >
                  <line x1="12" y1="5" x2="12" y2="19" />
                  <line x1="5" y1="12" x2="19" y2="12" />
                </svg>
                <span>Aportar</span>
              </button>
            </div>

            {aportes.length > 0 ? (
              <ul className="goal-details__history-list" role="list">
                {aportes.map((aporte) => (
                  <li key={aporte.id} className="goal-details__history-item">
                    <div className="goal-details__history-left">
                      <span
                        className="goal-details__history-icon"
                        aria-hidden="true"
                      >
                        <svg
                          width="14"
                          height="14"
                          viewBox="0 0 24 24"
                          fill="none"
                          stroke="currentColor"
                          strokeWidth="2.5"
                          strokeLinecap="round"
                          strokeLinejoin="round"
                        >
                          <polyline points="17 11 12 6 7 11" />
                          <line x1="12" y1="6" x2="12" y2="18" />
                        </svg>
                      </span>
                      <div className="goal-details__history-info">
                        <span className="goal-details__history-desc">
                          {aporte.descripcion || 'Aporte al fondo'}
                        </span>
                        <span className="goal-details__history-date">
                          {formatearFecha(aporte.fecha)}
                        </span>
                      </div>
                    </div>
                    <span className="goal-details__history-amount">
                      +{formatearMoneda(aporte.valor)}
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <div className="goal-details__history-empty">
                <p>Aún no has registrado aportes en el fondo principal.</p>
              </div>
            )}
          </div>
        </div>

        <div className="modal__actions">
          <button
            type="button"
            className="modal__btn modal__btn--secondary"
            onClick={onClose}
          >
            Cerrar
          </button>
        </div>
      </div>
    </div>
  )
}

export default FundDetailsModal
