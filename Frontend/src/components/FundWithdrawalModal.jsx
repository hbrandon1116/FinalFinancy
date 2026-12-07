import { useState, useMemo } from 'react'
import { aFechaInput, formatearMoneda } from '../utils/format'

/**
 * Formulario interno para retirar dinero del fondo principal.
 *
 * El motivo es obligatorio: el retiro queda en el historial y debe poder
 * auditarse. El backend vuelve a validar el saldo antes de crearlo.
 */
function FundWithdrawalFormInner({ fondo, onSave, onClose }) {
  const [valor, setValor] = useState('')
  const [fecha, setFecha] = useState(() => aFechaInput(new Date()))
  const [descripcion, setDescripcion] = useState('')
  const [touched, setTouched] = useState({})
  const [submitIntentado, setSubmitIntentado] = useState(false)
  const [errorServidor, setErrorServidor] = useState(null)

  const errores = useMemo(() => {
    const errs = {}
    const numValor = Number(valor)
    if (valor === '' || valor === null || valor === undefined) {
      errs.valor = 'El monto del retiro es obligatorio.'
    } else if (Number.isNaN(numValor)) {
      errs.valor = 'Ingresa un número válido.'
    } else if (numValor <= 0) {
      errs.valor = 'El monto debe ser mayor a cero.'
    } else if (numValor > fondo.saldo) {
      errs.valor = `El monto supera el saldo disponible (${formatearMoneda(fondo.saldo)}).`
    }

    if (!fecha || !fecha.trim()) {
      errs.fecha = 'La fecha es obligatoria.'
    } else if (Number.isNaN(new Date(`${fecha}T12:00:00`).getTime())) {
      errs.fecha = 'Ingresa una fecha válida.'
    }

    const motivo = descripcion.trim()
    if (!motivo) {
      errs.descripcion = 'El motivo del retiro es obligatorio.'
    } else if (motivo.length < 2) {
      errs.descripcion = 'El motivo debe tener al menos 2 caracteres.'
    }

    return errs
  }, [valor, fecha, descripcion, fondo.saldo])

  const tieneErrores = Object.keys(errores).length > 0
  const mostrarError = (campo) =>
    (touched[campo] || submitIntentado) && errores[campo]

  const handleBlur = (campo) => {
    setTouched((prev) => ({ ...prev, [campo]: true }))
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setSubmitIntentado(true)
    setErrorServidor(null)
    if (tieneErrores) return

    const resultado = await onSave({
      valor: Number(valor),
      fecha,
      descripcion: descripcion.trim(),
    })
    if (resultado && resultado.ok === false) {
      setErrorServidor(resultado.error || 'No se pudo registrar el retiro.')
      return
    }
    onClose()
  }

  return (
    <form className="modal__form" onSubmit={handleSubmit} noValidate>
      <div className="fund-modal__preview fund-modal__preview--withdrawal">
        <div className="fund-modal__preview-info">
          <span className="fund-modal__preview-label">Saldo disponible</span>
          <strong className="fund-modal__preview-title">{fondo.nombre}</strong>
          <span className="fund-modal__preview-note">
            El retiro baja el saldo del fondo y vuelve a tu dinero disponible.
            No es un gasto ni un ingreso.
          </span>
        </div>
        <div className="fund-modal__preview-numbers">
          <span className="fund-modal__preview-balance">
            {formatearMoneda(fondo.saldo)}
          </span>
          <span className="fund-modal__preview-count">
            {fondo.cantidadAportes}{' '}
            {fondo.cantidadAportes === 1 ? 'aporte' : 'aportes'} ·{' '}
            {fondo.cantidadRetiros}{' '}
            {fondo.cantidadRetiros === 1 ? 'retiro' : 'retiros'}
          </span>
        </div>
      </div>

      {errorServidor && (
        <div
          className="login-form__alert login-form__alert--error"
          role="alert"
        >
          <span>{errorServidor}</span>
        </div>
      )}

      <div className="modal__row">
        <div className="modal__field modal__field--half">
          <label className="modal__label" htmlFor="fund-withdraw-valor">
            Monto a retirar ($ COP) <span className="modal__required">*</span>
          </label>
          <input
            id="fund-withdraw-valor"
            className={`modal__input ${mostrarError('valor') ? 'modal__input--error' : ''}`}
            type="number"
            min="0.01"
            max={fondo.saldo}
            step="0.01"
            placeholder="0"
            value={valor}
            onChange={(e) => {
              setValor(e.target.value)
              setErrorServidor(null)
            }}
            onBlur={() => handleBlur('valor')}
            aria-invalid={Boolean(mostrarError('valor'))}
            aria-describedby={
              mostrarError('valor') ? 'fund-withdraw-valor-error' : undefined
            }
            autoFocus
            required
          />
          {mostrarError('valor') && (
            <span className="modal__error" id="fund-withdraw-valor-error">
              {errores.valor}
            </span>
          )}
        </div>

        <div className="modal__field modal__field--half">
          <label className="modal__label" htmlFor="fund-withdraw-fecha">
            Fecha del retiro <span className="modal__required">*</span>
          </label>
          <input
            id="fund-withdraw-fecha"
            className={`modal__input ${mostrarError('fecha') ? 'modal__input--error' : ''}`}
            type="date"
            value={fecha}
            onChange={(e) => {
              setFecha(e.target.value)
              setErrorServidor(null)
            }}
            onBlur={() => handleBlur('fecha')}
            aria-invalid={Boolean(mostrarError('fecha'))}
            aria-describedby={
              mostrarError('fecha') ? 'fund-withdraw-fecha-error' : undefined
            }
            required
          />
          {mostrarError('fecha') && (
            <span className="modal__error" id="fund-withdraw-fecha-error">
              {errores.fecha}
            </span>
          )}
        </div>
      </div>

      <div className="modal__field">
        <label className="modal__label" htmlFor="fund-withdraw-desc">
          Motivo del retiro <span className="modal__required">*</span>
        </label>
        <textarea
          id="fund-withdraw-desc"
          className={`modal__input modal__textarea ${mostrarError('descripcion') ? 'modal__input--error' : ''}`}
          maxLength="255"
          rows="3"
          placeholder="Ej: Reparación de emergencia, pago de matrícula..."
          value={descripcion}
          onChange={(e) => {
            setDescripcion(e.target.value)
            setErrorServidor(null)
          }}
          onBlur={() => handleBlur('descripcion')}
          aria-invalid={Boolean(mostrarError('descripcion'))}
          aria-describedby={
            mostrarError('descripcion')
              ? 'fund-withdraw-desc-error'
              : undefined
          }
          required
        />
        {mostrarError('descripcion') && (
          <span className="modal__error" id="fund-withdraw-desc-error">
            {errores.descripcion}
          </span>
        )}
        <span className="modal__optional">
          Este motivo quedará visible en el historial del fondo.
        </span>
      </div>

      <div className="modal__actions">
        <button
          type="button"
          className="modal__btn modal__btn--secondary"
          onClick={onClose}
        >
          Cancelar
        </button>
        <button type="submit" className="modal__btn modal__btn--danger">
          Confirmar retiro
        </button>
      </div>
    </form>
  )
}

/**
 * FundWithdrawalModal
 *
 * Diálogo separado del aporte. El monto y el motivo son obligatorios y el
 * saldo se valida aquí y otra vez en el backend.
 */
function FundWithdrawalModal({ isOpen, onClose, onSave, fondo }) {
  if (!isOpen || !fondo) return null

  return (
    <div
      className="modal-overlay"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-labelledby="fund-withdrawal-modal-title"
    >
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal__header">
          <h2 className="modal__title" id="fund-withdrawal-modal-title">
            Retirar del fondo principal
          </h2>
          <button
            className="modal__close"
            type="button"
            onClick={onClose}
            aria-label="Cerrar modal de retiro del fondo"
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

        <FundWithdrawalFormInner
          key={`fund-withdraw-${fondo.id}-${fondo.saldo}`}
          fondo={fondo}
          onSave={onSave}
          onClose={onClose}
        />
      </div>
    </div>
  )
}

export default FundWithdrawalModal
