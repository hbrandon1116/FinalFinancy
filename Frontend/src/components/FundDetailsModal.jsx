import { formatearMoneda, formatearFecha } from '../utils/format'

/**
 * FundDetailsModal
 *
 * Historial combinado del fondo principal: aportes y retiros. Los aportes se
 * pueden anular (corrección de un registro erróneo); los retiros son
 * inmutables y no muestran acción de eliminación.
 */
function FundDetailsModal({
  isOpen,
  onClose,
  fondo,
  onAportar,
  onRetirar,
  onEliminarAporte,
}) {
  if (!isOpen || !fondo) return null

  const {
    nombre,
    saldo,
    cantidadAportes = 0,
    cantidadRetiros = 0,
    totalAportado = 0,
    totalRetirado = 0,
    movimientos = [],
  } = fondo
  const sinSaldo = saldo <= 0
  const totalMovimientos = movimientos.length || cantidadAportes + cantidadRetiros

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
            <div className="fund-details__metrics">
              <div className="goal-details__metric">
                <span className="goal-details__metric-label">Saldo actual</span>
                <span className="goal-details__metric-value goal-details__metric-value--saved">
                  {formatearMoneda(saldo)}
                </span>
              </div>
              <div className="goal-details__metric">
                <span className="goal-details__metric-label">Aportado</span>
                <span className="goal-details__metric-value">
                  {formatearMoneda(totalAportado)}
                </span>
              </div>
              <div className="goal-details__metric">
                <span className="goal-details__metric-label">Retirado</span>
                <span className="goal-details__metric-value fund-details__metric--withdrawn">
                  {formatearMoneda(totalRetirado)}
                </span>
              </div>
            </div>
            <p className="fund-details__note">
              El saldo es la suma de los aportes menos los retiros. Un retiro
              devuelve dinero a tu disponible y no se registra como gasto ni
              como ingreso. Los retiros no se pueden anular.
            </p>
          </div>

          <div className="goal-details__history-section">
            <div className="goal-details__history-header">
              <h3 className="goal-details__history-title">
                Historial de movimientos ({totalMovimientos})
              </h3>
              <div className="goal-details__history-actions">
                <button
                  type="button"
                  className="goal-details__withdraw-btn"
                  onClick={() => {
                    onClose()
                    onRetirar()
                  }}
                  disabled={sinSaldo}
                  title={
                    sinSaldo
                      ? 'No hay saldo disponible para retirar.'
                      : 'Retirar dinero del fondo'
                  }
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
                    <line x1="5" y1="12" x2="19" y2="12" />
                  </svg>
                  <span>Retirar</span>
                </button>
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
            </div>

            <p className="fund-details__history-summary">
              {cantidadAportes} {cantidadAportes === 1 ? 'aporte' : 'aportes'} ·{' '}
              {cantidadRetiros} {cantidadRetiros === 1 ? 'retiro' : 'retiros'}
            </p>

            {movimientos.length > 0 ? (
              <ul className="goal-details__history-list" role="list">
                {movimientos.map((movimiento) => {
                  const esRetiro = movimiento.esRetiro
                  return (
                    <li
                      key={movimiento.id}
                      className={`goal-details__history-item ${
                        esRetiro ? 'goal-details__history-item--retiro' : ''
                      }`}
                    >
                      <div className="goal-details__history-left">
                        <span
                          className={`goal-details__history-icon ${
                            esRetiro
                              ? 'goal-details__history-icon--retiro'
                              : ''
                          }`}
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
                            {esRetiro ? (
                              <>
                                <line x1="12" y1="5" x2="12" y2="19" />
                                <polyline points="19 12 12 19 5 12" />
                              </>
                            ) : (
                              <>
                                <polyline points="17 11 12 6 7 11" />
                                <line x1="12" y1="6" x2="12" y2="18" />
                              </>
                            )}
                          </svg>
                        </span>
                        <div className="goal-details__history-info">
                          <span
                            className={`fund-details__movement-kind ${
                              esRetiro
                                ? 'fund-details__movement-kind--retiro'
                                : ''
                            }`}
                          >
                            {esRetiro ? 'Retiro' : 'Aporte'}
                          </span>
                          <span className="goal-details__history-desc">
                            {movimiento.descripcion ||
                              (esRetiro ? 'Retiro del fondo' : 'Aporte al fondo')}
                          </span>
                          <span className="goal-details__history-date">
                            {formatearFecha(movimiento.fecha)}
                          </span>
                        </div>
                      </div>
                      <div className="goal-details__history-right">
                        <span
                          className={`goal-details__history-amount ${
                            esRetiro
                              ? 'goal-details__history-amount--retiro'
                              : ''
                          }`}
                        >
                          {esRetiro ? '-' : '+'}
                          {formatearMoneda(movimiento.valor)}
                        </span>
                        {movimiento.puedeEliminar && (
                          <button
                            type="button"
                            className="fund-details__delete-btn"
                            onClick={() => onEliminarAporte(movimiento)}
                            aria-label={`Anular aporte de ${formatearMoneda(
                              movimiento.valor,
                            )} del ${formatearFecha(movimiento.fecha)}`}
                            title="Anular este aporte por registro erróneo"
                          >
                            <svg
                              width="14"
                              height="14"
                              viewBox="0 0 24 24"
                              fill="none"
                              stroke="currentColor"
                              strokeWidth="2"
                              strokeLinecap="round"
                              strokeLinejoin="round"
                              aria-hidden="true"
                            >
                              <polyline points="3 6 5 6 21 6" />
                              <path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" />
                              <path d="M10 11v6" />
                              <path d="M14 11v6" />
                              <path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2" />
                            </svg>
                          </button>
                        )}
                      </div>
                    </li>
                  )
                })}
              </ul>
            ) : (
              <div className="goal-details__history-empty">
                <p>Aún no has registrado aportes ni retiros en el fondo principal.</p>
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
