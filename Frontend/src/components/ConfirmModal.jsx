import { formatearMoneda, formatearFecha, formatearNombreMes } from '../utils/format'

const ETIQUETA_MOVIMIENTO = {
  ingreso: 'Ingreso',
  gasto: 'Gasto',
  aporte: 'Aporte',
  retiro: 'Retiro',
}

/**
 * ConfirmModal
 *
 * Diálogo accesible de confirmación para acciones destructivas
 * (como eliminar un movimiento, un presupuesto o una meta de ahorro).
 *
 * @param {object} props
 * @param {boolean} props.isOpen
 * @param {string} [props.title]
 * @param {string} props.message
 * @param {object} [props.movement] - Movimiento a eliminar para mostrar contexto.
 * @param {object} [props.budget] - Presupuesto a eliminar para mostrar contexto.
 * @param {object} [props.goal] - Meta de ahorro a eliminar para mostrar contexto.
 * @param {object} [props.fundContribution] - Aporte al fondo que se anulará.
 * @param {string} [props.confirmLabel] - Texto del botón de confirmación.
 * @param {() => void} props.onConfirm
 * @param {() => void} props.onCancel
 */
function ConfirmModal({
  isOpen,
  title = 'Confirmar acción',
  message,
  movement = null,
  budget = null,
  goal = null,
  fundContribution = null,
  confirmLabel = 'Eliminar',
  onConfirm,
  onCancel,
}) {
  if (!isOpen) return null

  return (
    <div
      className="modal-overlay"
      onClick={onCancel}
      role="dialog"
      aria-modal="true"
      aria-labelledby="confirm-modal-title"
    >
      <div
        className="modal modal--confirm"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="modal__header">
          <div className="confirm-modal__icon-wrapper" aria-hidden="true">
            <svg
              width="24"
              height="24"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" />
              <line x1="12" y1="9" x2="12" y2="13" />
              <line x1="12" y1="17" x2="12.01" y2="17" />
            </svg>
          </div>
          <h2 className="modal__title" id="confirm-modal-title">
            {title}
          </h2>
          <button
            className="modal__close"
            type="button"
            onClick={onCancel}
            aria-label="Cerrar ventana de confirmación"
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

        <div className="confirm-modal__body">
          <p className="confirm-modal__message">{message}</p>

          {/* Previsualización si es un Movimiento */}
          {movement && (
            <div className="confirm-modal__preview">
              <span className={`confirm-modal__preview-badge confirm-modal__preview-badge--${movement.tipo}`}>
                {ETIQUETA_MOVIMIENTO[movement.tipo] || 'Gasto'}
              </span>
              <div className="confirm-modal__preview-info">
                <strong className="confirm-modal__preview-desc">
                  {movement.descripcion || movement.nombre}
                </strong>
                <span className="confirm-modal__preview-meta">
                  {movement.categoria} · {formatearFecha(movement.fecha)}
                </span>
              </div>
              <span className={`confirm-modal__preview-monto confirm-modal__preview-monto--${movement.tipo}`}>
                {movement.tipo === 'ingreso' ? '+' : '-'}
                {formatearMoneda(movement.valor || movement.monto)}
              </span>
            </div>
          )}

          {/* Previsualización de un aporte al fondo que se anulará */}
          {fundContribution && (
            <div className="confirm-modal__preview">
              <span className="confirm-modal__preview-badge confirm-modal__preview-badge--aporte">
                Aporte al fondo
              </span>
              <div className="confirm-modal__preview-info">
                <strong className="confirm-modal__preview-desc">
                  {fundContribution.descripcion || 'Aporte al fondo principal'}
                </strong>
                <span className="confirm-modal__preview-meta">
                  {formatearFecha(fundContribution.fecha)} · Se anulará del
                  historial
                </span>
              </div>
              <span className="confirm-modal__preview-monto confirm-modal__preview-monto--gasto">
                -{formatearMoneda(fundContribution.valor)}
              </span>
            </div>
          )}

          {/* Previsualización si es un Presupuesto */}
          {budget && (
            <div className="confirm-modal__preview">
              <span className="confirm-modal__preview-badge confirm-modal__preview-badge--budget">
                Presupuesto
              </span>
              <div className="confirm-modal__preview-info">
                <strong className="confirm-modal__preview-desc">
                  {budget.categoria}
                </strong>
                <span className="confirm-modal__preview-meta">
                  {formatearNombreMes(budget.mes)}
                </span>
              </div>
              <span className="confirm-modal__preview-monto">
                {formatearMoneda(budget.limite)}
              </span>
            </div>
          )}

          {/* Previsualización si es una Meta de Ahorro */}
          {goal && (
            <div className="confirm-modal__preview">
              <span className="confirm-modal__preview-badge confirm-modal__preview-badge--goal">
                Meta de ahorro
              </span>
              <div className="confirm-modal__preview-info">
                <strong className="confirm-modal__preview-desc">
                  {goal.nombre}
                </strong>
                <span className="confirm-modal__preview-meta">
                  Ahorrado: {formatearMoneda(goal.ahorrado)} · Límite: {formatearFecha(goal.fechaLimite)}
                </span>
              </div>
              <span className="confirm-modal__preview-monto">
                {formatearMoneda(goal.objetivo)}
              </span>
            </div>
          )}
        </div>

        <div className="modal__actions">
          <button
            type="button"
            className="modal__btn modal__btn--secondary"
            onClick={onCancel}
          >
            Cancelar
          </button>
          <button
            type="button"
            className="modal__btn modal__btn--danger"
            onClick={onConfirm}
          >
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>
  )
}

export default ConfirmModal
