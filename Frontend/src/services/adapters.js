/**
 * services/adapters.js
 *
 * Traducen los recursos de la API (inglés, montos como string "123.00")
 * al formato que ya consumen los componentes (español, números).
 * Los montos solo se convierten a número para mostrarlos; los cálculos
 * contables los hace siempre el backend.
 */

const num = (valor) => Number(valor) || 0

/**
 * Una fecha contable 'YYYY-MM-DD' se interpreta como fecha local. Evita el
 * desfase de un día que produce `new Date('YYYY-MM-DD')` (que asume UTC).
 */
export const fechaLocal = (yyyyMmDd) => `${yyyyMmDd}T00:00:00`

export const categoriaDesdeApi = (c) => ({
  id: c.id,
  nombre: c.name,
  tipo: c.kind === 'income' ? 'ingreso' : 'gasto',
  grupo: c.rule_503020_group,
})

export const movimientoDesdeApi = (m) => {
  const valor = num(m.amount)
  const esAporte = m.movement_type === 'savings_transfer'
  const esRetiro = m.movement_type === 'savings_withdrawal'
  // Los movimientos de ahorro no tienen categoría: se etiquetan con su meta
  // o con el fondo principal, según corresponda.
  const etiquetaAhorro = m.savings_goal
    ? `Ahorro · ${m.savings_goal.name}`
    : m.savings_fund
      ? `${esRetiro ? 'Retiro' : 'Ahorro'} · ${m.savings_fund.name}`
      : ''
  return {
    id: m.id,
    nombre: m.description,
    descripcion: m.description,
    valor,
    monto: valor,
    tipo:
      m.movement_type === 'income'
        ? 'ingreso'
        : esRetiro
          ? 'retiro'
          : esAporte
            ? 'aporte'
            : 'gasto',
    categoria: m.category?.name || etiquetaAhorro,
    categoriaId: m.category?.id || null,
    esAporte,
    esRetiro,
    fecha: fechaLocal(m.movement_date),
  }
}

export const aporteDesdeApi = (m) => ({
  id: m.id,
  valor: num(m.amount),
  fecha: fechaLocal(m.movement_date),
  descripcion: m.description,
})

/** Movimiento del fondo: aporte (anulable) o retiro (inmutable). */
export const movimientoFondoDesdeApi = (m) => {
  const esRetiro = m.movement_type === 'savings_withdrawal'
  return {
    id: m.id,
    valor: num(m.amount),
    fecha: fechaLocal(m.movement_date),
    descripcion: m.description,
    tipo: esRetiro ? 'retiro' : 'aporte',
    esAporte: !esRetiro,
    esRetiro,
    puedeEliminar: !esRetiro,
  }
}

/**
 * Fondo principal de ahorro. No tiene meta ni plazo: su saldo es la suma de
 * aportes menos retiros, calculada siempre en el backend.
 */
export const fondoDesdeApi = (f) => ({
  id: f?.id || null,
  inicializado: Boolean(f?.initialized),
  nombre: f?.name || 'Fondo principal de ahorro',
  saldo: num(f?.balance),
  totalAportado: num(f?.total_contributed),
  totalRetirado: num(f?.total_withdrawn),
  cantidadAportes: f?.contributions_count || 0,
  cantidadRetiros: f?.withdrawals_count || 0,
  ultimoAporte: f?.last_contribution_date
    ? fechaLocal(f.last_contribution_date)
    : null,
  ultimoRetiro: f?.last_withdrawal_date
    ? fechaLocal(f.last_withdrawal_date)
    : null,
  ultimoMovimiento: f?.last_movement_date
    ? fechaLocal(f.last_movement_date)
    : null,
})

const ESTADO_META = {
  in_progress: 'en-progreso',
  completed: 'completada',
  expired: 'vencida',
}

export const metaDesdeApi = (g, aportes = []) => ({
  id: g.id,
  nombre: g.name,
  descripcion: g.description || '',
  objetivo: num(g.target_amount),
  ahorrado: num(g.saved_amount),
  restante: num(g.remaining_amount),
  porcentaje: Math.round(g.progress_percent),
  estado: ESTADO_META[g.status] || 'en-progreso',
  fechaLimite: fechaLocal(g.deadline),
  cantidadAportes: g.contributions_count ?? aportes.length,
  aportes,
})

const ESTADO_PRESUPUESTO = {
  normal: 'normal',
  warning: 'alerta',
  exceeded: 'superado',
}

export const presupuestoDesdeApi = (b) => ({
  id: b.id,
  categoria: b.category.name,
  categoriaId: b.category.id,
  limite: num(b.limit_amount),
  mes: b.period,
  gastado: num(b.spent_amount),
  restante: num(b.remaining_amount),
  excedidoPor: num(b.exceeded_amount),
  porcentaje: Math.round(b.usage_percent),
  estado: ESTADO_PRESUPUESTO[b.status] || 'normal',
})

const ETIQUETA_REGLA = {
  needs: { id: 'necesidades', descripcion: 'Vivienda, alimentación, servicios, transporte, salud y educación' },
  wants: { id: 'deseos', descripcion: 'Entretenimiento, ocio y compras no esenciales' },
  savings: { id: 'ahorro', descripcion: 'Ahorro neto: aportes a metas y fondo menos retiros' },
}

/** Regla 50/30/20 para la tarjeta del Dashboard. */
export const reglaDashboardDesdeApi = (regla) =>
  regla.sections.map((s) => ({
    id: ETIQUETA_REGLA[s.key].id,
    nombre: s.label,
    porcentaje: s.percentage,
    gastado: num(s.actual_amount),
    limite: num(s.recommended_amount),
  }))

/** Análisis de la regla 50/30/20 para la pestaña de Reportes. */
export const reglaReportesDesdeApi = (regla) => ({
  baseCalculo: num(regla.base_income),
  noClasificado: num(regla.unclassified_expense),
  secciones: regla.sections.map((s) => ({
    id: ETIQUETA_REGLA[s.key].id,
    nombre: s.label,
    pctRecomendado: s.percentage,
    pctReal: s.actual_percent,
    valorReal: num(s.actual_amount),
    valorRecomendado: num(s.recommended_amount),
    diferenciaPct: s.difference_percent,
    diferenciaValor: num(s.difference_amount),
    descripcion: ETIQUETA_REGLA[s.key].descripcion,
  })),
})

const nombreMes = (periodo, opciones) => {
  const [anio, mes] = periodo.split('-').map(Number)
  return new Date(anio, mes - 1, 1).toLocaleDateString('es-CO', opciones)
}

/** Datos mensuales + evolución del balance para los gráficos de Reportes. */
export const mensualesDesdeApi = (monthly, evolution) => {
  const evolucionPorMes = new Map(evolution.map((e) => [e.period, e]))
  return monthly.map((m) => {
    const ev = evolucionPorMes.get(m.period)
    const nombre = nombreMes(m.period, { month: 'long' })
    return {
      clave: m.period,
      nombreMes: `${nombre.charAt(0).toUpperCase()}${nombre.slice(1)} ${m.period.slice(0, 4)}`,
      nombreCorto: nombreMes(m.period, { month: 'short' }),
      anio: Number(m.period.slice(0, 4)),
      ingresos: num(m.income_total),
      gastos: num(m.expense_total),
      balance: num(m.net_balance),
      balanceMes: num(ev?.net_balance ?? m.net_balance),
      balanceAcumulado: num(ev?.accumulated_net_balance ?? m.net_balance),
    }
  })
}

export const gastosPorCategoriaDesdeApi = (filas) =>
  filas.map((f) => ({
    nombre: f.category.name,
    valor: num(f.amount),
    porcentaje: Math.round(f.percentage),
  }))
