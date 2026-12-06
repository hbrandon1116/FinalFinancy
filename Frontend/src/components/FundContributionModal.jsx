import { useState, useMemo } from 'react'
import { aFechaInput, formatearMoneda } from '../utils/format'

/**
 * Formulario interno para aportar al fondo principal.
 */
function FundContributionFormInner({ fondo, onSave, onClose }) {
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
      errs.valor = 'El monto del aporte es obligatorio.'
    } else if (Number.isNaN(numValor)) {
      errs.valor = 'Ingresa un número válido.'
    } else if (numValor <= 0) {
      errs.valor = 'El monto debe ser mayor a cero.'
    }

    if (!fecha || !fecha.trim()) {
      errs.fecha = 'La fecha es obligatoria.'
    } else if (Number.isNaN(new Date(`${fecha}T12:00:00`).getTime())) {
      errs.fecha = 'Ingresa una fecha válida.'
    }

    if (descripcion.trim() && descripcion.trim().length < 2) {
      errs.descripcion = 'La nota debe tener al menos 2 caracteres.'
    }
    return errs
  }, [valor, fecha, descripcion])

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
      setErrorServidor(resultado.error || 'No se pudo registrar el aporte.')
      return
    }
    onClose()
  }

  return (
    <form className="modal__form" onSubmit={handleSubmit} noValidate>
      <div className="fund-modal__preview">
        <div className="fund-modal__preview-info">
          <span className="fund-modal__preview-label">Fondo principal</span>
          <strong className="fund-modal__preview-title">{fondo.nombre}</strong>
          <span className="fund-modal__preview-note">
            Ahorro sin meta ni plazo, separado de tus metas.
          </span>
        </div>
        <div className="fund-modal__preview-numbers">
          <span className="fund-modal__preview-balance">
            {formatearMoneda(fondo.saldo)}
          </span>
          <span className="fund-modal__preview-count">
            {fondo.cantidadAportes}{' '}
            {fondo.cantidadAportes === 1 ? 'aporte' : 'aportes'}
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
          <label className="modal__label" htmlFor="fund-contrib-valor">
            Monto a aportar ($ COP) <span className="modal__required">*</span>
          </label>
          <input
            id="fund-contrib-valor"
            className={`modal__input ${mostrarError('valor') ? 'modal__input--error' : ''}`}
            type="number"
            min="1"
            step="any"
            placeholder="0"
            value={valor}
            onChange={(e) => {
              setValor(e.target.value)
              setErrorServidor(null)
            }}
            onBlur={() => handleBlur('valor')}
            aria-invalid={Boolean(mostrarError('valor'))}
            aria-describedby={
              mostrarError('valor') ? 'fund-contrib-valor-error' : undefined
            }
            autoFocus
            required
          />
          {mostrarError('valor') && (
            <span className="modal__error" id="fund-contrib-valor-error">
              {errores.valor}
            </span>
          )}
        </div>

        <div className="modal__field modal__field--half">
          <label className="modal__label" htmlFor="fund-contrib-fecha">
            Fecha del aporte <span className="modal__required">*</span>
          </label>
          <input
            id="fund-contrib-fecha"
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
              mostrarError('fecha') ? 'fund-contrib-fecha-error' : undefined
            }
            required
          />
          {mostrarError('fecha') && (
            <span className="modal__error" id="fund-contrib-fecha-error">
              {errores.fecha}
            </span>
          )}
        </div>
      </div>

      <div className="modal__field">
        <label className="modal__label" htmlFor="fund-contrib-desc">
          Nota o concepto <span className="modal__optional">(opcional)</span>
        </label>
        <input
          id="fund-contrib-desc"
          className={`modal__input ${mostrarError('descripcion') ? 'modal__input--error' : ''}`}
          type="text"
          maxLength="255"
          placeholder="Ej: Ahorro mensual, Bono, Venta..."
          value={descripcion}
          onChange={(e) => {
            setDescripcion(e.target.value)
            setErrorServidor(null)
          }}
          onBlur={() => handleBlur('descripcion')}
        />
        {mostrarError('descripcion') && (
          <span className="modal__error">{errores.descripcion}</span>
        )}
      </div>

      <div className="modal__actions">
        <button
          type="button"
          className="modal__btn modal__btn--secondary"
          onClick={onClose}
        >
          Cancelar
        </button>
        <button type="submit" className="modal__btn modal__btn--primary">
          Confirmar aporte
        </button>
      </div>
    </form>
  )
}

/**
 * FundContributionModal
 *
 * Diálogo para aportar al fondo principal. No muestra objetivo ni restante
 * porque el fondo no tiene meta.
 */
function FundContributionModal({ isOpen, onClose, onSave, fondo }) {
  if (!isOpen || !fondo) return null

  return (
    <div
      className="modal-overlay"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-labelledby="fund-contribution-modal-title"
    >
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal__header">
          <h2 className="modal__title" id="fund-contribution-modal-title">
            Aportar al fondo principal
          </h2>
          <button
            className="modal__close"
            type="button"
            onClick={onClose}
            aria-label="Cerrar modal de aporte al fondo"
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

        <FundContributionFormInner
          key={`fund-contrib-${fondo.id}-${fondo.saldo}`}
          fondo={fondo}
          onSave={onSave}
          onClose={onClose}
        />
      </div>
    </div>
  )
}

export default FundContributionModal
