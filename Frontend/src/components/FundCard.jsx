import { formatearMoneda, formatearFecha } from '../utils/format'

/**
 * FundCard
 *
 * Tarjeta destacada del fondo principal de ahorro. A diferencia de una meta,
 * no muestra objetivo, fecha límite, progreso ni porcentaje: solo el saldo
 * acumulado y el historial de aportes.
 *
 * @param {object} props
 * @param {object} props.fondo
 * @param {() => void} props.onAportar
 * @param {() => void} props.onRetirar
 * @param {() => void} props.onVerHistorial
 */
function FundCard({ fondo, onAportar, onRetirar, onVerHistorial }) {
  const {
    nombre,
    saldo,
    cantidadAportes = 0,
    cantidadRetiros = 0,
    ultimoMovimiento,
  } = fondo
  const cantidadMovimientos = cantidadAportes + cantidadRetiros
  const sinSaldo = saldo <= 0

  return (
    <article className="fund-card" aria-labelledby="fund-card-title">
      <div className="fund-card__main">
        <div className="fund-card__heading">
          <span className="fund-card__icon" aria-hidden="true">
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
              <path d="M3 10h18" />
              <path d="M5 10V6a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v4" />
              <path d="M5 10v8a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-8" />
              <path d="M9 15h6" />
            </svg>
          </span>
          <div>
            <h2 className="fund-card__title" id="fund-card-title">
              {nombre}
            </h2>
            <p className="fund-card__subtitle">
              Ahorro libre, sin meta ni fecha límite. Independiente de tus metas.
            </p>
          </div>
        </div>

        <div className="fund-card__balance-block">
          <span className="fund-card__balance-label">Saldo acumulado</span>
          <span className="fund-card__balance">{formatearMoneda(saldo)}</span>
          <span className="fund-card__balance-note">
            Saldo = aportes - retiros. Se descuenta de tu dinero disponible,
            no de tus gastos.
          </span>
        </div>
      </div>

      <div className="fund-card__aside">
        <dl className="fund-card__stats">
          <div className="fund-card__stat">
            <dt className="fund-card__stat-label">Aportes</dt>
            <dd className="fund-card__stat-value">{cantidadAportes}</dd>
          </div>
          <div className="fund-card__stat">
            <dt className="fund-card__stat-label">Retiros</dt>
            <dd className="fund-card__stat-value">{cantidadRetiros}</dd>
          </div>
          <div className="fund-card__stat fund-card__stat--wide">
            <dt className="fund-card__stat-label">Último movimiento</dt>
            <dd className="fund-card__stat-value fund-card__stat-value--date">
              {ultimoMovimiento
                ? formatearFecha(ultimoMovimiento)
                : 'Sin movimientos'}
            </dd>
          </div>
        </dl>

        <div className="fund-card__actions">
          <button
            type="button"
            className="fund-card__btn fund-card__btn--details"
            onClick={onVerHistorial}
          >
            Historial
            {cantidadMovimientos > 0 && (
              <span className="fund-card__count">({cantidadMovimientos})</span>
            )}
          </button>
          <button
            type="button"
            className="fund-card__btn fund-card__btn--withdraw"
            onClick={onRetirar}
            disabled={sinSaldo}
            title={
              sinSaldo
                ? 'No hay saldo disponible para retirar.'
                : 'Retirar dinero del fondo'
            }
          >
            <svg
              width="15"
              height="15"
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
            className="fund-card__btn fund-card__btn--contribute"
            onClick={onAportar}
          >
            <svg
              width="15"
              height="15"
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
    </article>
  )
}

export default FundCard
