import { useEffect, useState } from 'react'
import { useOutletContext } from 'react-router-dom'
import DashboardHeader from '../components/DashboardHeader'
import { useAuth } from '../hooks/useAuth'
import { suscripcionesApi } from '../services/finance'
import { mensajeDeError } from '../services/api'
import { formatearFecha, formatearMoneda } from '../utils/format'

const ESTADO_LABEL = { pending: 'Pendiente', active: 'Activa', expired: 'Vencida', suspended: 'Suspendida', canceled: 'Cancelada' }
const PAGO_LABEL = { pending: 'Pendiente', approved: 'Aprobado', rejected: 'Rechazado', voided: 'Anulado' }
const METODO_LABEL = { nequi: 'Nequi', cash: 'Efectivo' }
const FUENTE_LABEL = { user_report: 'Reporte usuario', admin_manual: 'Registro admin' }

function pill(status) {
  if (status === 'active' || status === 'approved') return 'status-pill status-pill--ok'
  if (status === 'pending') return 'status-pill status-pill--warn'
  return 'status-pill status-pill--bad'
}
function fmtDate(v) { return v ? formatearFecha(String(v).slice(0, 10)) : '?' }
function fmtDateTime(v) { return v ? new Date(v).toLocaleString('es-CO') : '?' }

const PAGO_INICIAL = { method: 'nequi', reference: '', note: '', review_note: '', amount: '10000.00', amount_override_reason: '', reported_paid_at: '' }

export default function AdminSuscripciones() {
  const { toggleSidebar } = useOutletContext()
  const { puedeGestionarSuscripciones } = useAuth()
  const esAdmin = Boolean(puedeGestionarSuscripciones)
  const [items, setItems] = useState([])
  const [filtro, setFiltro] = useState('')
  const [busqueda, setBusqueda] = useState('')
  const [busquedaAplicada, setBusquedaAplicada] = useState('')
  const [soloPendientes, setSoloPendientes] = useState(false)
  const [seleccionada, setSeleccionada] = useState(null)
  const [pagos, setPagos] = useState([])
  const [auditoria, setAuditoria] = useState([])
  const [error, setError] = useState('')
  const [msg, setMsg] = useState('')
  const [cargando, setCargando] = useState(false)
  const [busy, setBusy] = useState(false)
  const [accionPago, setAccionPago] = useState({ id: null, tipo: '', reason: '', review_note: '' })
  const [suspension, setSuspension] = useState({ reason: '', user_message: '' })
  const [reactivar, setReactivar] = useState({ reason: '' })
  const [extension, setExtension] = useState({ days: 5, reason: '' })
  const [nuevoPago, setNuevoPago] = useState(PAGO_INICIAL)
  const [mostrarRegistroPago, setMostrarRegistroPago] = useState(false)

  const cargar = async () => {
    setCargando(true); setError('')
    try {
      const params = {}
      if (filtro) params.status = filtro
      if (busquedaAplicada) params.search = busquedaAplicada
      if (soloPendientes) params.pending_payments = '1'
      const data = await suscripcionesApi.adminListar(params)
      setItems(Array.isArray(data) ? data : (data.results || []))
    } catch (err) { setError(mensajeDeError(err, 'No se pudo cargar el listado.')) }
    finally { setCargando(false) }
  }

  const cargarDetalle = async (id) => {
    setError(''); setMsg('')
    try {
      const [d, p, a] = await Promise.all([
        suscripcionesApi.adminDetalle(id),
        suscripcionesApi.adminPagos(id),
        suscripcionesApi.adminAuditoria(id),
      ])
      setSeleccionada(d)
      setPagos(Array.isArray(p) ? p : (p.results || []))
      setAuditoria(Array.isArray(a) ? a : (a.results || []))
    } catch (err) { setError(mensajeDeError(err, 'No se pudo cargar el detalle.')) }
  }

  useEffect(() => { if (esAdmin) cargar() }, [esAdmin, filtro, busquedaAplicada, soloPendientes]) // eslint-disable-line

  const run = async (fn, okMsg) => {
    if (busy) return
    setBusy(true); setError(''); setMsg('')
    try {
      await fn()
      setMsg(okMsg)
      await cargar()
      if (seleccionada) await cargarDetalle(seleccionada.id)
    } catch (err) {
      setError(mensajeDeError(err, 'La operaci?n no se pudo completar.'))
    } finally { setBusy(false) }
  }

  const submitAccionPago = async (e) => {
    e.preventDefault()
    if (busy || !accionPago.id) return
    const { id, tipo, reason, review_note } = accionPago
    if ((tipo === 'reject' || tipo === 'void') && reason.trim().length < 5) {
      setError('El motivo debe tener al menos 5 caracteres.')
      return
    }
    const ok = window.confirm('?Confirmas esta acci?n sobre el pago?')
    if (!ok) return
    await run(async () => {
      if (tipo === 'approve') return suscripcionesApi.adminAprobarPago(id, { review_note })
      if (tipo === 'reject') return suscripcionesApi.adminRechazarPago(id, { reason, review_note })
      if (tipo === 'void') return suscripcionesApi.adminAnularPago(id, { reason })
    }, 'Acci?n de pago aplicada.')
    setAccionPago({ id: null, tipo: '', reason: '', review_note: '' })
  }

  const submitRegistroPago = async (e) => {
    e.preventDefault()
    if (busy || !seleccionada) return
    const amount = String(nuevoPago.amount || '').trim()
    const payload = {
      method: nuevoPago.method,
      reference: nuevoPago.reference.trim(),
      note: nuevoPago.note.trim(),
      review_note: nuevoPago.review_note.trim(),
      reported_paid_at: nuevoPago.reported_paid_at || null,
    }
    if (amount && amount !== '10000.00') {
      payload.amount = amount
      if (nuevoPago.amount_override_reason.trim().length < 5) {
        setError('Si el monto difiere de $10.000 COP, debes indicar un motivo (m?nimo 5 caracteres).')
        return
      }
      payload.amount_override_reason = nuevoPago.amount_override_reason.trim()
    }
    if (!window.confirm('?Confirmas registrar este pago manual? Verifica usuario, monto y m?todo.')) return
    await run(() => suscripcionesApi.adminRegistrarPago(seleccionada.id, payload), 'Pago registrado correctamente.')
    setNuevoPago(PAGO_INICIAL)
    setMostrarRegistroPago(false)
  }

  if (!esAdmin) {
    return <div className="dashboard"><DashboardHeader title="Admin suscripciones" subtitle="Acceso restringido" onMenuClick={toggleSidebar} /><div className="alert alert--error">No tienes permisos para acceder a esta secci?n.</div></div>
  }

  return (
    <div className="dashboard">
      <DashboardHeader title="Admin suscripciones" subtitle="Gesti?n administrativa de suscripciones y pagos (sin datos financieros personales)" onMenuClick={toggleSidebar} />
      {error && <div className="alert alert--error" role="alert">{error}</div>}
      {msg && <div className="alert alert--success" role="status">{msg}</div>}

      <section className="panel">
        <div className="panel__header">
          <div><h2 className="panel__title">Suscripciones</h2><p className="panel__subtitle">Listado administrativo. Solo muestra datos de suscripci?n/pagos, no movimientos ni finanzas personales.</p></div>
          <div className="inline-actions">
            <button className="btn btn--secondary" onClick={cargar} disabled={cargando || busy}>{cargando ? 'Cargando...' : 'Actualizar'}</button>
          </div>
        </div>
        <div className="panel__body">
          <form className="form-grid" onSubmit={(e) => { e.preventDefault(); setBusquedaAplicada(busqueda.trim()) }} style={{ marginBottom: '1rem' }}>
            <label className="form-field">
              <span>Buscar usuario (nombre o correo)</span>
              <input value={busqueda} onChange={(e) => setBusqueda(e.target.value)} placeholder="Ej: nombre o correo" maxLength={120} />
            </label>
            <label className="form-field">
              <span>Estado</span>
              <select value={filtro} onChange={(e) => setFiltro(e.target.value)} aria-label="Filtrar por estado">
                <option value="">Todos</option>
                <option value="pending">Pendiente</option>
                <option value="active">Activa</option>
                <option value="expired">Vencida</option>
                <option value="suspended">Suspendida</option>
                <option value="canceled">Cancelada</option>
              </select>
            </label>
            <label className="form-field" style={{ alignSelf: 'end' }}>
              <span>Pagos pendientes</span>
              <div style={{ minHeight: 42, display: 'flex', alignItems: 'center', gap: '.5rem' }}>
                <input id="soloPendientes" type="checkbox" checked={soloPendientes} onChange={(e) => setSoloPendientes(e.target.checked)} />
                <label htmlFor="soloPendientes">Solo con pendientes</label>
              </div>
            </label>
            <div className="form-actions" style={{ alignSelf: 'end' }}>
              <button className="btn btn--primary" type="submit" disabled={cargando || busy}>Buscar</button>
              <button className="btn btn--secondary" type="button" disabled={cargando || busy} onClick={() => { setBusqueda(''); setBusquedaAplicada(''); setFiltro(''); setSoloPendientes(false) }}>Limpiar</button>
            </div>
          </form>

          <div className="table-wrap">
            <table className="data-table">
              <thead><tr><th>Usuario</th><th>Email</th><th>Estado</th><th>Plan</th><th>Inicio</th><th>Fin</th><th>Pendientes</th><th>Acci?n</th></tr></thead>
              <tbody>
                {cargando && <tr><td colSpan="8" className="empty-cell">Cargando suscripciones...</td></tr>}
                {!cargando && items.length === 0 && <tr><td colSpan="8" className="empty-cell">No hay suscripciones para los filtros seleccionados.</td></tr>}
                {!cargando && items.map((s) => (
                  <tr key={s.id}>
                    <td>{s.user_full_name}</td>
                    <td>{s.user_email}</td>
                    <td><span className={pill(s.status)}>{ESTADO_LABEL[s.status] || s.status}</span></td>
                    <td>{formatearMoneda(s.plan_amount || 10000)}</td>
                    <td>{fmtDate(s.coverage_start)}</td>
                    <td>{fmtDate(s.coverage_end)}</td>
                    <td>{Number(s.pending_payments_count || 0) > 0 ? <span className="status-pill status-pill--warn">{s.pending_payments_count} pendiente(s)</span> : <span style={{ color: 'var(--color-text-muted)' }}>0</span>}</td>
                    <td><button className="btn btn--secondary" onClick={() => cargarDetalle(s.id)} disabled={busy}>Ver detalle</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      {seleccionada && (
        <section className="panel">
          <div className="panel__header">
            <div><h2 className="panel__title">Detalle: {seleccionada.user_full_name}</h2><p className="panel__subtitle">{seleccionada.user_email} ? {ESTADO_LABEL[seleccionada.status] || seleccionada.status}</p></div>
            <button className="btn btn--secondary" onClick={() => cargarDetalle(seleccionada.id)} disabled={busy || cargando}>Actualizar detalle</button>
          </div>
          <div className="panel__body">
            <div className="subscription-status-grid">
              <div><strong>Estado:</strong> <span className={pill(seleccionada.status)}>{ESTADO_LABEL[seleccionada.status] || seleccionada.status}</span></div>
              <div><strong>Inicio cobertura:</strong> {fmtDate(seleccionada.coverage_start)}</div>
              <div><strong>Fin cobertura:</strong> {fmtDate(seleccionada.coverage_end)}</div>
              <div><strong>Plan:</strong> {formatearMoneda(seleccionada.plan_amount || 10000)} {seleccionada.plan_currency || 'COP'}</div>
              <div><strong>Pagos pendientes:</strong> {Number(seleccionada.pending_payments_count || 0)}</div>
            </div>

            <hr style={{ border: 'none', borderTop: '1px solid var(--color-border)', margin: '1rem 0' }} />
            <div className="panel__header" style={{ padding: 0, marginBottom: '.75rem' }}>
              <div><h3>Pagos</h3><p className="panel__subtitle">Reportes de usuario y registros manuales de administraci?n.</p></div>
              <button className="btn btn--primary" type="button" onClick={() => setMostrarRegistroPago((v) => !v)} disabled={busy}>{mostrarRegistroPago ? 'Cerrar registro' : 'Registrar pago manual'}</button>
            </div>

            {mostrarRegistroPago && (
              <form className="form-grid" onSubmit={submitRegistroPago} style={{ marginBottom: '1rem' }}>
                <div className="form-field form-field--full"><strong>Registrar pago recibido (admin)</strong> ? precio base $10.000 COP. No crea Movement.</div>
                <label className="form-field"><span>M?todo</span>
                  <select value={nuevoPago.method} onChange={(e) => setNuevoPago({ ...nuevoPago, method: e.target.value })}>
                    <option value="nequi">Nequi</option>
                    <option value="cash">Efectivo</option>
                  </select>
                </label>
                <label className="form-field"><span>Monto (COP)</span>
                  <input type="number" min="0" step="0.01" value={nuevoPago.amount} onChange={(e) => setNuevoPago({ ...nuevoPago, amount: e.target.value })} />
                </label>
                <label className="form-field"><span>Referencia (opcional)</span>
                  <input value={nuevoPago.reference} onChange={(e) => setNuevoPago({ ...nuevoPago, reference: e.target.value })} maxLength={80} />
                </label>
                <label className="form-field"><span>Fecha reporte/pago (opcional)</span>
                  <input type="date" value={nuevoPago.reported_paid_at} onChange={(e) => setNuevoPago({ ...nuevoPago, reported_paid_at: e.target.value })} />
                </label>
                <label className="form-field form-field--full"><span>Nota interna (opcional)</span>
                  <input value={nuevoPago.note} onChange={(e) => setNuevoPago({ ...nuevoPago, note: e.target.value })} maxLength={500} />
                </label>
                <label className="form-field form-field--full"><span>Nota de revisi?n (opcional)</span>
                  <input value={nuevoPago.review_note} onChange={(e) => setNuevoPago({ ...nuevoPago, review_note: e.target.value })} maxLength={500} />
                </label>
                {String(nuevoPago.amount || '') !== '10000.00' && (
                  <label className="form-field form-field--full"><span>Motivo de override de monto (obligatorio si difiere)</span>
                    <input value={nuevoPago.amount_override_reason} onChange={(e) => setNuevoPago({ ...nuevoPago, amount_override_reason: e.target.value })} minLength={5} maxLength={255} />
                  </label>
                )}
                <div className="form-actions">
                  <button className="btn btn--primary" type="submit" disabled={busy}>{busy ? 'Procesando...' : 'Confirmar registro de pago'}</button>
                  <button className="btn btn--secondary" type="button" disabled={busy} onClick={() => { setNuevoPago(PAGO_INICIAL); setMostrarRegistroPago(false) }}>Cancelar</button>
                </div>
              </form>
            )}

            <div className="table-wrap">
              <table className="data-table">
                <thead><tr><th>Fecha</th><th>Usuario</th><th>M?todo</th><th>Fuente</th><th>Monto</th><th>Estado</th><th>Referencia</th><th>Acciones</th></tr></thead>
                <tbody>
                  {pagos.length === 0 && <tr><td colSpan="8" className="empty-cell">Sin pagos registrados.</td></tr>}
                  {pagos.map((p) => (
                    <tr key={p.id}>
                      <td>{fmtDateTime(p.created_at)}</td>
                      <td>{p.user_email || seleccionada.user_email}</td>
                      <td>{METODO_LABEL[p.method] || p.method}</td>
                      <td>{FUENTE_LABEL[p.source] || p.source}</td>
                      <td>{formatearMoneda(p.amount)}</td>
                      <td><span className={pill(p.status)}>{PAGO_LABEL[p.status] || p.status}</span></td>
                      <td>{p.reference || '?'}</td>
                      <td>
                        <div className="inline-actions">
                          {p.status === 'pending' && <button className="btn btn--primary" disabled={busy} onClick={() => setAccionPago({ id: p.id, tipo: 'approve', reason: '', review_note: '' })}>Aprobar</button>}
                          {p.status === 'pending' && <button className="btn btn--danger" disabled={busy} onClick={() => setAccionPago({ id: p.id, tipo: 'reject', reason: '', review_note: '' })}>Rechazar</button>}
                          {p.status === 'approved' && <button className="btn btn--danger" disabled={busy} onClick={() => setAccionPago({ id: p.id, tipo: 'void', reason: '', review_note: '' })}>Anular</button>}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {accionPago.id && (
              <form className="form-grid" onSubmit={submitAccionPago} style={{ marginTop: '1rem' }}>
                <div className="form-field form-field--full"><strong>Acci?n de pago:</strong> {accionPago.tipo} (ID {accionPago.id})</div>
                {(accionPago.tipo === 'reject' || accionPago.tipo === 'void') && (
                  <label className="form-field"><span>Motivo (obligatorio, m?nimo 5 caracteres)</span><input value={accionPago.reason} onChange={(e) => setAccionPago({ ...accionPago, reason: e.target.value })} required minLength={5} maxLength={255} /></label>
                )}
                {(accionPago.tipo === 'approve' || accionPago.tipo === 'reject') && (
                  <label className="form-field"><span>Nota de revisi?n (opcional)</span><input value={accionPago.review_note} onChange={(e) => setAccionPago({ ...accionPago, review_note: e.target.value })} maxLength={500} /></label>
                )}
                <div className="form-actions">
                  <button className="btn btn--primary" type="submit" disabled={busy}>{busy ? 'Procesando...' : 'Confirmar acci?n'}</button>
                  <button className="btn btn--secondary" type="button" disabled={busy} onClick={() => setAccionPago({ id: null, tipo: '', reason: '', review_note: '' })}>Cancelar</button>
                </div>
              </form>
            )}

            <hr style={{ border: 'none', borderTop: '1px solid var(--color-border)', margin: '1rem 0' }} />
            <h3>Acciones de suscripci?n</h3>
            <p className="panel__subtitle" style={{ marginBottom: '.75rem' }}>Operaciones administrativas existentes. Usar con confirmaci?n y motivo cuando aplique.</p>
            <form className="form-grid" onSubmit={(e) => { e.preventDefault(); if (suspension.reason.trim().length < 5 || suspension.user_message.trim().length < 5) { setError('Motivo y mensaje visible deben tener al menos 5 caracteres.'); return } if (!window.confirm('?Confirmas suspender esta suscripci?n?')) return; run(() => suscripcionesApi.adminSuspender(seleccionada.id, { reason: suspension.reason, user_message: suspension.user_message }), 'Suscripci?n suspendida.') }}>
              <label className="form-field"><span>Motivo suspensi?n</span><input value={suspension.reason} onChange={(e) => setSuspension({ ...suspension, reason: e.target.value })} minLength={5} maxLength={1000} /></label>
              <label className="form-field"><span>Mensaje visible al usuario</span><input value={suspension.user_message} onChange={(e) => setSuspension({ ...suspension, user_message: e.target.value })} minLength={5} maxLength={500} /></label>
              <div className="form-actions"><button className="btn btn--danger" type="submit" disabled={busy}>Suspender</button></div>
            </form>

            <form className="form-grid" onSubmit={(e) => { e.preventDefault(); if (!window.confirm('?Confirmas reactivar esta suscripci?n?')) return; run(() => suscripcionesApi.adminReactivar(seleccionada.id, { reason: reactivar.reason }), 'Suscripci?n reactivada.') }} style={{ marginTop: '1rem' }}>
              <label className="form-field"><span>Motivo reactivaci?n (opcional)</span><input value={reactivar.reason} onChange={(e) => setReactivar({ ...reactivar, reason: e.target.value })} maxLength={500} /></label>
              <div className="form-actions"><button className="btn btn--primary" type="submit" disabled={busy}>Reactivar</button></div>
            </form>

            <form className="form-grid" onSubmit={(e) => { e.preventDefault(); const days = Number(extension.days); if (!Number.isInteger(days) || days === 0 || days < -365 || days > 365) { setError('D?as debe ser entero entre -365 y 365, distinto de 0.'); return } if (extension.reason.trim().length < 5) { setError('El motivo de extensi?n debe tener al menos 5 caracteres.'); return } if (!window.confirm('?Confirmas aplicar la extensi?n?')) return; run(() => suscripcionesApi.adminExtender(seleccionada.id, { days, reason: extension.reason }), 'Extensi?n aplicada.') }} style={{ marginTop: '1rem' }}>
              <label className="form-field"><span>D?as de extensi?n (+/-)</span><input type="number" value={extension.days} onChange={(e) => setExtension({ ...extension, days: e.target.value })} min={-365} max={365} /></label>
              <label className="form-field"><span>Motivo extensi?n</span><input value={extension.reason} onChange={(e) => setExtension({ ...extension, reason: e.target.value })} minLength={5} maxLength={500} /></label>
              <div className="form-actions"><button className="btn btn--secondary" type="submit" disabled={busy}>Aplicar extensi?n</button></div>
            </form>

            <hr style={{ border: 'none', borderTop: '1px solid var(--color-border)', margin: '1rem 0' }} />
            <h3>Auditor?a</h3>
            <div className="table-wrap">
              <table className="data-table">
                <thead><tr><th>Fecha</th><th>Acci?n</th><th>Actor</th><th>Motivo</th><th>Antes/Despu?s</th></tr></thead>
                <tbody>
                  {auditoria.length === 0 && <tr><td colSpan="5" className="empty-cell">Sin registros de auditor?a.</td></tr>}
                  {auditoria.map((a) => (
                    <tr key={a.id}>
                      <td>{fmtDateTime(a.created_at)}</td>
                      <td>{a.action}</td>
                      <td>{a.actor_id || 'Sistema'}</td>
                      <td>{a.reason || '?'}</td>
                      <td><details><summary>Ver</summary><pre style={{ whiteSpace: 'pre-wrap', fontSize: '.75rem' }}>{JSON.stringify({ before: a.before, after: a.after }, null, 2)}</pre></details></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p style={{ marginTop: '1rem', color: 'var(--color-text-muted)' }}>No se muestran datos financieros personales del usuario. Las auditor?as no son editables ni eliminables.</p>
          </div>
        </section>
      )}
    </div>
  )
}
