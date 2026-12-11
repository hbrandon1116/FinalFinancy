import { useEffect, useMemo, useState } from 'react'
import { useOutletContext } from 'react-router-dom'
import DashboardHeader from '../components/DashboardHeader'
import SummaryCard from '../components/SummaryCard'
import { suscripcionesApi } from '../services/finance'
import { mensajeDeError } from '../services/api'
import { formatearFecha, formatearMoneda } from '../utils/format'

const ESTADO_LABEL = { pending: 'Pendiente', active: 'Activa', expired: 'Vencida', suspended: 'Suspendida', canceled: 'Cancelada' }
const PAGO_LABEL = { pending: 'Pendiente', approved: 'Aprobado', rejected: 'Rechazado', voided: 'Anulado' }
const METODO_LABEL = { nequi: 'Nequi', cash: 'Efectivo' }

function badgeClass(status) {
  if (status === 'active' || status === 'approved') return 'status-pill status-pill--ok'
  if (status === 'pending') return 'status-pill status-pill--warn'
  return 'status-pill status-pill--bad'
}

export default function Suscripcion() {
  const { toggleSidebar } = useOutletContext()
  const [estado, setEstado] = useState(null)
  const [pagos, setPagos] = useState([])
  const [eventos, setEventos] = useState([])
  const [cargando, setCargando] = useState(true)
  const [error, setError] = useState('')
  const [enviando, setEnviando] = useState(false)
  const [mensaje, setMensaje] = useState('')
  const [form, setForm] = useState({ method: 'nequi', reference: '', note: '', reported_paid_at: '' })

  const cargar = async () => {
    setCargando(true)
    setError('')
    try {
      const [e, p, ev] = await Promise.all([
        suscripcionesApi.miEstado(),
        suscripcionesApi.misPagos(),
        suscripcionesApi.misEventos(),
      ])
      setEstado(e)
      setPagos(Array.isArray(p) ? p : (p.results || []))
      setEventos(Array.isArray(ev) ? ev : (ev.results || []))
    } catch (err) {
      setError(mensajeDeError(err, 'No se pudo cargar la informaci?n de suscripci?n.'))
    } finally {
      setCargando(false)
    }
  }

  useEffect(() => { cargar() }, [])

  const onSubmit = async (e) => {
    e.preventDefault()
    if (enviando) return
    setEnviando(true)
    setError('')
    setMensaje('')
    try {
      await suscripcionesApi.reportarPago({
        method: form.method,
        reference: form.reference,
        note: form.note,
        reported_paid_at: form.reported_paid_at || null,
      })
      setMensaje('Pago reportado correctamente. Queda pendiente de revisi?n administrativa.')
      setForm({ method: 'nequi', reference: '', note: '', reported_paid_at: '' })
      await cargar()
    } catch (err) {
      setError(mensajeDeError(err, 'No se pudo reportar el pago.'))
    } finally {
      setEnviando(false)
    }
  }

  const estadoActual = estado?.status
  const ayuda = useMemo(() => {
    switch (estadoActual) {
      case 'pending': return 'Tu suscripci?n est? pendiente. Registra tu pago para revisi?n administrativa. El acceso financiero se habilita solo cuando un administrador apruebe el pago.'
      case 'active': return 'Tu suscripci?n est? activa y vigente.'
      case 'expired': return 'Tu per?odo termin?. Puedes reportar un nuevo pago para renovaci?n (requiere aprobaci?n administrativa).'
      case 'suspended': return 'Tu suscripci?n est? suspendida. El pago no reactiva autom?ticamente la suscripci?n; la reactivaci?n requiere intervenci?n administrativa.'
      case 'canceled': return 'Tu suscripci?n est? cancelada. Un nuevo pago no la reactiva autom?ticamente.'
      default: return 'Consulta el estado de tu suscripci?n y reporta pagos manuales por Nequi o efectivo.'
    }
  }, [estadoActual])

  const puedeReportar = estado?.has_subscription && estadoActual !== 'canceled'

  return (
    <div className="dashboard">
      <DashboardHeader title="Suscripci?n" subtitle="Estado, pagos manuales e historial" onMenuClick={toggleSidebar} />
      {error && <div className="alert alert--error" role="alert">{error}</div>}
      {mensaje && <div className="alert alert--success" role="status">{mensaje}</div>}

      <section className="summary-cards">
        <SummaryCard label="Estado" value={ESTADO_LABEL[estadoActual] || (estado?.has_subscription ? 'Sin estado' : 'Sin suscripci?n')} variant={estadoActual === 'active' ? 'income' : 'expense'} />
        <SummaryCard label="Plan mensual" value={formatearMoneda(10000)} variant="balance" />
        <SummaryCard label="Fin de cobertura" value={estado?.coverage_end ? formatearFecha(estado.coverage_end) : '?'} variant="balance" />
        <SummaryCard label="D?as restantes" value={estado?.days_remaining ?? 0} variant="income" />
      </section>

      <section className="panel">
        <div className="panel__header">
          <div>
            <h2 className="panel__title">Estado actual</h2>
            <p className="panel__subtitle">{ayuda}</p>
          </div>
          <button className="btn btn--secondary" onClick={cargar} disabled={cargando}>{cargando ? 'Cargando...' : 'Actualizar'}</button>
        </div>
        <div className="panel__body">
          <div className="subscription-status-grid">
            <div><strong>Acceso financiero:</strong> {estado?.access_allowed ? 'Habilitado' : 'No habilitado'}</div>
            <div><strong>Estado de acceso:</strong> {estado?.access_state || '?'}</div>
            <div><strong>Inicio cobertura:</strong> {estado?.coverage_start ? formatearFecha(estado.coverage_start) : '?'}</div>
            <div><strong>Fin cobertura:</strong> {estado?.coverage_end ? formatearFecha(estado.coverage_end) : '?'}</div>
            <div><strong>Mensaje:</strong> {estado?.message || '?'}</div>
          </div>
        </div>
      </section>

      <section className="panel">
        <div className="panel__header">
          <div>
            <h2 className="panel__title">Reportar pago</h2>
            <p className="panel__subtitle">M?todos permitidos: Nequi o efectivo. El pago queda pendiente de revisi?n administrativa.</p>
          </div>
        </div>
        <div className="panel__body">
          {!estado?.has_subscription && <p>No tienes una suscripci?n registrada. Contacta al administrador.</p>}
          {estado?.has_subscription && (
            <form className="form-grid" onSubmit={onSubmit}>
              <label className="form-field">
                <span>M?todo</span>
                <select value={form.method} onChange={(e) => setForm({ ...form, method: e.target.value })} disabled={!puedeReportar || enviando}>
                  <option value="nequi">Nequi</option>
                  <option value="cash">Efectivo</option>
                </select>
              </label>
              <label className="form-field">
                <span>Referencia (opcional)</span>
                <input value={form.reference} onChange={(e) => setForm({ ...form, reference: e.target.value })} maxLength={80} disabled={!puedeReportar || enviando} />
              </label>
              <label className="form-field">
                <span>Fecha de pago (opcional)</span>
                <input type="date" value={form.reported_paid_at} onChange={(e) => setForm({ ...form, reported_paid_at: e.target.value })} disabled={!puedeReportar || enviando} />
              </label>
              <label className="form-field form-field--full">
                <span>Nota (opcional)</span>
                <textarea value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} maxLength={500} rows={3} disabled={!puedeReportar || enviando} />
              </label>
              <div className="form-actions">
                <button className="btn btn--primary" type="submit" disabled={!puedeReportar || enviando}>{enviando ? 'Enviando...' : 'Reportar pago'}</button>
              </div>
            </form>
          )}
        </div>
      </section>

      <section className="panel">
        <div className="panel__header"><div><h2 className="panel__title">Historial de pagos</h2><p className="panel__subtitle">Solo tus pagos.</p></div></div>
        <div className="panel__body table-wrap">
          <table className="data-table">
            <thead><tr><th>Fecha</th><th>M?todo</th><th>Valor</th><th>Estado</th><th>Per?odo</th><th>Referencia</th></tr></thead>
            <tbody>
              {pagos.length === 0 && <tr><td colSpan="6" className="empty-cell">No hay pagos registrados.</td></tr>}
              {pagos.map((p) => (
                <tr key={p.id}>
                  <td>{formatearFecha(p.created_at ? String(p.created_at).slice(0, 10) : p.reported_paid_at)}</td>
                  <td>{METODO_LABEL[p.method] || p.method}</td>
                  <td>{formatearMoneda(p.amount)}</td>
                  <td><span className={badgeClass(p.status)}>{PAGO_LABEL[p.status] || p.status}</span></td>
                  <td>{p.period_start ? `${formatearFecha(p.period_start)} - ${formatearFecha(p.period_end)}` : '?'}</td>
                  <td>{p.reference || '?'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="panel">
        <div className="panel__header"><div><h2 className="panel__title">Eventos</h2><p className="panel__subtitle">Eventos visibles de tu suscripci?n.</p></div></div>
        <div className="panel__body table-wrap">
          <table className="data-table">
            <thead><tr><th>Fecha</th><th>Tipo</th><th>Mensaje</th></tr></thead>
            <tbody>
              {eventos.length === 0 && <tr><td colSpan="3" className="empty-cell">No hay eventos.</td></tr>}
              {eventos.map((ev) => (
                <tr key={ev.id}>
                  <td>{formatearFecha(ev.created_at ? String(ev.created_at).slice(0, 10) : null)}</td>
                  <td>{ev.event_type}</td>
                  <td>{ev.message}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}
