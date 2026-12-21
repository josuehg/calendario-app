import calendar as cal
import html

import bandeja
from datetime import date
import streamlit as st
import db
import utils
import ventas

st.title("📅 Calendario de pagos")

_cal_msg = st.session_state.pop("cal_msg", None)
if _cal_msg:
    st.success(_cal_msg)

_CAL_ACTION_KEYS = ["_cal_pay_target", "_cal_edit_target", "_cal_del_target", "_cal_bulk_pay_targets"]


def _cerrar_dialogos_del_dia():
    """Cierra cualquier diálogo de detalle/acción de un día abierto. Necesario
    al cambiar de mes: el botón 'Cerrar' del diálogo limpia _cal_day, pero la
    X nativa de Streamlit para cerrarlo no corre nada de este código — así
    que sin esto, _cal_day queda pegado y el diálogo se reabre solo (mostrando
    el día viejo) en el siguiente rerun, como el de 'Anterior'/'Siguiente'."""
    st.session_state["_cal_day"] = None
    st.session_state["_cal_ventas"] = None
    for k in _CAL_ACTION_KEYS:
        st.session_state[k] = None

db.ensure_expense_instances()
invoices = db.list_invoices()
letras = db.list_letras()
canje_facturas = db.list_canje_facturas()
expenses = db.list_expenses()
settings = db.get_settings()
track_contado = settings.get("track_contado", True)
events = utils.get_payment_events(
    invoices, letras, canje_facturas, track_contado, expenses,
    letra_dias_pago_tipico=settings.get("letra_dias_pago_tipico", 8),
    letra_dias_gracia_max=settings.get("letra_dias_gracia_max", 10),
)

TIPOS_CAL = ["Todos", "Facturas a crédito", "Contado", "Letras", "Gastos fijos", "Gastos variables"]
fc1, fc2, fc3 = st.columns([1.2, 1.2, 1])
f_tipo_cal = fc1.selectbox("Tipo", TIPOS_CAL, key="cal_f_tipo")
categorias_cal = ["Todas"] + [c["name"] for c in db.list_expense_categories()]
f_cat_cal = fc2.selectbox("Categoría (solo gastos)", categorias_cal, key="cal_f_categoria")
fc3.write("")
mostrar_pagados = fc3.checkbox("Mostrar pagados", key="cal_f_pagados")
mostrar_ventas = fc3.checkbox(
    "Mostrar ventas", key="cal_f_ventas",
    help="Ventas registradas de los locales y los ingresos fijos que ya llegaron (comisiones BCP...). "
         "Se ven en verde y nunca se suman a los pagos.",
)


def _cal_matches(e):
    if f_tipo_cal == "Facturas a crédito" and not (e["kind"] == "invoice" and e.get("doc_type") == "credito"):
        return False
    if f_tipo_cal == "Contado" and not (e["kind"] == "invoice" and e.get("doc_type") == "contado"):
        return False
    if f_tipo_cal == "Letras" and e["kind"] != "letra":
        return False
    if f_tipo_cal == "Gastos fijos" and not (e["kind"] == "expense" and e.get("expense_kind") == "fijo"):
        return False
    if f_tipo_cal == "Gastos variables" and not (e["kind"] == "expense" and e.get("expense_kind") == "variable"):
        return False
    if f_cat_cal != "Todas" and e.get("category") != f_cat_cal:
        return False
    return True


_eventos_todos = events  # sin filtros: la proyección es de toda la caja
events = [e for e in events if _cal_matches(e)]

# Historial de ya pagados, solo si el toggle está activo — se muestra aparte
# (marca propia en cada día + sección de solo lectura en el diálogo), nunca
# sumado a by_date['amount']/['count'] ni a las métricas del mes, que son
# siempre sobre lo pendiente.
paid_events = utils.get_paid_events(invoices, letras, expenses) if mostrar_pagados else []
paid_events = [e for e in paid_events if _cal_matches(e)]
paid_by_date = {}
for e in paid_events:
    paid_by_date.setdefault(e["date"], []).append(e)

today = date.today()
if "cal_year" not in st.session_state:
    st.session_state["cal_year"] = today.year
    st.session_state["cal_month"] = today.month

by_date = {}
for e in events:
    by_date.setdefault(e["date"], {"amount": 0.0, "count": 0, "items": []})
    by_date[e["date"]]["count"] += 1
    by_date[e["date"]]["items"].append(e)
for _info in by_date.values():
    _info["amount"] = utils.dsum(i["amount"] for i in _info["items"])

# Marca aparte (sin montos) de la "ventana de pago" de cada letra pendiente:
# el día de su vencimiento real y el día límite (vencimiento + plazo máximo
# de gracia). No se suma a info['amount']/['count'] de ningún día — solo es
# una referencia visual de cuándo arranca y hasta cuándo se puede pagar.
_dias_gracia_max = settings.get("letra_dias_gracia_max", 10)
ventana_marcas = {}
for e in events:
    if e["kind"] != "letra":
        continue
    venc = e["vencimiento_real"]
    limite = utils.add_days(venc, _dias_gracia_max)
    detalle = f"{e['vendor']} · {e['label'].split(' (')[0]} · {utils.money(e['amount'])}"
    ventana_marcas.setdefault(venc, []).append(("vence", f"Vence: {detalle}"))
    # Con plazo máximo = típico, el límite cae el mismo día en que la letra
    # ya aparece con su monto: una marca ahí no diría nada nuevo.
    if limite != venc and limite != e["date"]:
        ventana_marcas.setdefault(limite, []).append(("limite", f"Límite de pago: {detalle}"))


# Plata que ENTRA, siempre en verde y nunca sumada a los pagos del día:
# - ingresos fijos esperados (comisiones BCP...), en el último día de su ventana;
# - con "Mostrar ventas": lo ya recibido de ingresos fijos (en el día real en
#   que llegó) y las ventas registradas de los locales.
branches = db.get_branches()
incomes = db.list_incomes()
fixed_receipts = db.list_fixed_income_receipts()
ingresos_esperados = utils.fixed_income_expected(db.list_fixed_incomes(), fixed_receipts)
ingresos_por_fecha = {}
for _ie in ingresos_esperados:
    ingresos_por_fecha.setdefault(_ie["date"], []).append(_ie)
recibidos_por_fecha = {}
ventas_por_fecha = {}
if mostrar_ventas:
    for _r in fixed_receipts:
        recibidos_por_fecha.setdefault(_r["date"], []).append(_r)
    for _v in incomes:
        ventas_por_fecha.setdefault(_v["date"], []).append(_v)


# Plazos de respuesta de la bandeja de reclamos (si está conectada). Si no se
# puede leer, el Calendario sale igual, sin esas marcas.
_bdj = bandeja.cargar_seguro()
reclamos_por_fecha = bandeja.plazos_por_fecha(_bdj["records"]) if _bdj else {}


def _reclamos_html(ds):
    regs = reclamos_por_fecha.get(ds)
    if not regs:
        return ""
    detalle = " · ".join(
        f"{r.get('sucursal_nombre') or '—'}: {bandeja.tipo_corto(r)} ({r.get('institucion') or '—'})" for r in regs)
    return (f"<div style='font-size:10px;color:#6a1b9a;font-weight:700;cursor:help' "
            f"title='{html.escape(detalle, quote=True)}'>⚖️ {len(regs)} reclamo(s) vence(n)</div>")


def _ventas_dia(ds):
    """(total, n° de locales con registro) de las ventas de ese día."""
    regs = ventas_por_fecha.get(ds, [])
    return utils.dsum(float(r["amount"]) for r in regs), len({r["branch"] for r in regs})


def _ingresos_html(ds):
    partes = []
    for i in ingresos_por_fecha.get(ds, []):
        ventana = "Llega entre el " + utils.fmt_short(i["date_from"]) + " y el " + utils.fmt_short(i["date"])
        partes.append(
            f"<div style='font-size:10px;color:#2e7d4f;cursor:help' title='{html.escape(ventana, quote=True)}'>"
            f"💵 {html.escape(i['name'])} ~{utils.money(i['amount'])}</div>"
        )
    for r in recibidos_por_fecha.get(ds, []):
        partes.append(
            "<div style='font-size:10px;color:#2e7d4f;font-weight:600'>"
            f"💵✅ {html.escape(r['name'])} {utils.money(r['amount'])} recibido</div>"
        )
    if ds in ventas_por_fecha:
        total, n = _ventas_dia(ds)
        detalle = " · ".join(f"{r['branch']}: {utils.money(r['amount'])}" for r in ventas_por_fecha[ds])
        partes.append(
            f"<div style='font-size:10px;color:#2e7d4f;cursor:help' title='{html.escape(detalle, quote=True)}'>"
            f"💰 Ventas {utils.money(total)} · {n}/{len(branches)} locales</div>"
        )
    return "".join(partes)


def _marcas_html(marcas):
    """Un ícono por letra, cada uno con su propio detalle (proveedor, número,
    monto) al pasar el mouse, más el conteo en texto para que se entienda sin
    leyenda y sin mouse (en celular no hay hover)."""
    vencen = sum(1 for tipo, _ in marcas if tipo == "vence")
    limites = sum(1 for tipo, _ in marcas if tipo == "limite")
    partes = []
    if vencen:
        # En rojo y negrita: que salte a la vista el día en que vence una letra.
        partes.append(
            "<b style='color:#c62828'>" + ("1 letra vence" if vencen == 1 else f"{vencen} letras vencen") + "</b>"
        )
    if limites:
        partes.append("1 límite de pago" if limites == 1 else f"{limites} límites de pago")
    iconos = "".join(
        f"<span style='font-size:13px;cursor:help' title='{html.escape(t, quote=True)}'>{'🧾' if tipo == 'vence' else '⏰'}</span>"
        for tipo, t in marcas
    )
    return f"<div style='font-size:10px;color:#5d6b74'>{iconos} {' · '.join(partes)}</div>"


def _proyeccion_plan():
    """La proyección del Simulador con el plan activo (⭐), o None si falla."""
    try:
        _hoy = utils.today_str()
        _deudas = utils.simulator_debts(db.list_debts(active_only=True), db.list_fixed_expenses())
        _activo = utils.active_scenario(db.list_sim_scenarios(), settings)
        _caja = None
        if settings.get("caja_saldo_inicial_fecha"):
            _caja = utils.compute_cash_balance(
                invoices, letras, expenses, incomes,
                saldo_inicial=settings.get("caja_saldo_inicial") or 0.0,
                saldo_inicial_fecha=settings.get("caja_saldo_inicial_fecha"),
                fixed_receipts=fixed_receipts,
            )["saldo_actual"]
            _caja = utils.dsum([_caja, -float(settings.get("caja_credito_incluido") or 0)])
        _esperados = utils.fixed_income_expected(db.list_fixed_incomes(), fixed_receipts, months_ahead=8)
        r = utils.plan_projection(_eventos_todos, incomes, _esperados, _deudas,
                                  (_activo or {}).get("data") or {}, _caja or 0.0, _hoy)
        r["plan"] = _activo["name"] if _activo else None
        r["con_caja"] = _caja is not None
        return r
    except Exception:
        return None


c1, c2, c3 = st.columns([1, 2, 1])
if c1.button("← Anterior"):
    m = st.session_state["cal_month"] - 1
    y = st.session_state["cal_year"]
    if m < 1:
        m, y = 12, y - 1
    st.session_state["cal_month"], st.session_state["cal_year"] = m, y
    _cerrar_dialogos_del_dia()
    st.rerun()
if c3.button("Siguiente →"):
    m = st.session_state["cal_month"] + 1
    y = st.session_state["cal_year"]
    if m > 12:
        m, y = 1, y + 1
    st.session_state["cal_month"], st.session_state["cal_year"] = m, y
    _cerrar_dialogos_del_dia()
    st.rerun()

y, m = st.session_state["cal_year"], st.session_state["cal_month"]
c2.markdown(f"<h3 style='text-align:center'>{utils.MONTHS_ES[m-1].capitalize()} {y}</h3>", unsafe_allow_html=True)

today_str = today.isoformat()
month_prefix = f"{y:04d}-{m:02d}"
month_items = [e for ds, info in by_date.items() if ds.startswith(month_prefix) for e in info["items"]]
mc1, mc2, mc3, mc4 = st.columns(4)
mc1.metric("Total del mes", utils.money(utils.dsum(e["amount"] for e in month_items)))
mc2.metric("Vencido del mes", utils.money(utils.dsum(e["amount"] for e in month_items if e["date"] < today_str)))
mc3.metric("Por vencer del mes", utils.money(utils.dsum(e["amount"] for e in month_items if e["date"] >= today_str)))
mc4.metric("N° de pagos", len(month_items))

# Ingresos fijos del mes: lo que se espera y aún no llega + lo que ya llegó.
_fijos_mes = utils.dsum(
    [i["amount"] for i in ingresos_esperados if i["date"].startswith(month_prefix)]
    + [float(r["amount"]) for r in fixed_receipts if r["date"].startswith(month_prefix)]
)
_total_pagos_mes = utils.dsum(e["amount"] for e in month_items)
mi1, mi2, mi3, _mi4 = st.columns(4)
mi1.metric(
    "💵 Ingresos fijos del mes", utils.money(_fijos_mes),
    help="Comisiones BCP y otros ingresos fijos: esperados + ya recibidos.",
)
mi2.metric(
    "Neto del mes", utils.money(utils.dsum([_total_pagos_mes, -_fijos_mes])),
    help="Total de pagos del mes menos los ingresos fijos del mes. No resta las ventas de los locales.",
)
# Neto proyectado: el mismo cálculo del Simulador con el plan activo (⭐),
# al día (venta por día del mes, caja real, compras nuevas del plan, deudas
# que cancela). Sin filtros: es la caja de todo el negocio.
_proy = _proyeccion_plan()
_fila = next((s for s in _proy["serie"] if s["mes"] == month_prefix), None) if _proy else None
if _fila:
    _entra = utils.dsum([_fila["ventas"], _fila["fijos"], _fila["inversiones"]])
    _sale = utils.dsum([_fila["proveedores"], _fila["otros"], _fila["cuotas_deudas"]])
    _neto_proy = utils.dsum([_sale, -_entra])
    _plan_nom = _proy["plan"]
    mi3.metric(
        "📈 Neto proyectado", utils.money(abs(_neto_proy)),
        "falta cubrir con caja" if _neto_proy > 0 else "alcanza y sobra",
        delta_color="inverse" if _neto_proy > 0 else "normal",
        delta_arrow="off",
        help=(
            "Sale del Simulador" + (f" con el plan activo ⭐ {_plan_nom}" if _plan_nom else " (sin plan activo)")
            + ": lo que se paga ese mes menos lo que entra. Ventas = venta por día del mes en curso × días que "
            "faltan; proveedores = lo registrado + las compras nuevas del plan; las cuotas de las deudas bajan "
            "si el plan las cancela. El mes en curso incluye lo atrasado. No usa los filtros de arriba."
        ),
    )
    _dias_txt = round(_fila["ventas"] / _proy["venta_dia"]) if _proy["venta_dia"] else 0
    mi3.caption(
        (f"Según ⭐ {_plan_nom}. " if _plan_nom else "Sin plan activo: solo lo registrado. ")
        + f"Ventas {utils.money(_fila['ventas'])} ({utils.money(_proy['venta_dia'])} por día, promedio hasta ayer, × {_dias_txt} días)"
        + (f" + fijos {utils.money(_fila['fijos'])}" if _fila["fijos"] else "")
        + (f" + inversiones {utils.money(_fila['inversiones'])}" if _fila["inversiones"] > 0 else "")
        + f" − proveedores {utils.money(_fila['proveedores'])}"
        + (f" (nuevas del plan {utils.money(_fila['prov_nuevas'])})" if _fila["prov_nuevas"] else "")
        + f" − otros pagos {utils.money(_fila['otros'])}"
        + (f" − cuotas de deudas {utils.money(_fila['cuotas_deudas'])}" if _fila["cuotas_deudas"] else "")
        + (f" − inversiones {utils.money(-_fila['inversiones'])}" if _fila["inversiones"] < 0 else "")
        + (f" · **caja a fin de mes {utils.money(_fila['caja_fin'])}**" if _proy["con_caja"] else "")
    )
elif _proy is None:
    mi3.metric("📈 Neto proyectado", "—", help="No se pudo calcular la proyección del Simulador.")
elif month_prefix < today_str[:7]:
    mi3.metric("📈 Neto proyectado", "—", help="Mes pasado: ya no hay nada que proyectar.")
else:
    mi3.metric("📈 Neto proyectado", "—", help="El Simulador proyecta solo los próximos 7 meses.")
if mostrar_ventas:
    _ventas_mes = [v for v in incomes if v["date"].startswith(month_prefix)]
    _mi4.metric("💰 Ventas registradas del mes", utils.money(utils.dsum(float(v["amount"]) for v in _ventas_mes)))

# Todo lo atrasado, no solo del mes que se está viendo (respeta los filtros).
atrasados = sorted((e for e in events if e["overdue"]), key=lambda e: -e["dias_atraso"])
if atrasados:
    with st.expander(f"⚠️ :red[Atrasados: {len(atrasados)} · {utils.money(utils.dsum(e['amount'] for e in atrasados))}]"):
        for e in atrasados:
            ac1, ac2, ac3 = st.columns([3, 1.4, 1])
            ac1.markdown(f"**{e['vendor']}**")
            ac1.caption(f"{e['label']} · {e['branch']}")
            ac2.markdown(f"🔴 {utils.fmt_atraso(e['dias_atraso'])}")
            ac3.markdown(f"**{utils.money(e['amount'])}**")

st.divider()

vc1, vc2 = st.columns([3, 1])
vista = vc1.radio("Vista", ["📅 Mes", "📋 Lista"], horizontal=True, key="cal_vista")
if vc2.button("💰 Registrar ventas", width="stretch"):
    _cerrar_dialogos_del_dia()
    st.session_state["_cal_ventas"] = today.isoformat()
    st.rerun()

weeks = cal.Calendar(firstweekday=0).monthdayscalendar(y, m)
DOW_ES = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]


def _day_color(ds):
    return "#b33f3f" if ds < today_str else ("#99660f" if (date.fromisoformat(ds) - today).days <= 7 else "#1b242b")


def _contenido_dia(ds):
    """Lo que se ve al abrir un día: sus pagos (con Pagado/Editar/Eliminar),
    la selección para pagar varias y lo ya pagado ese día."""
    day_events = by_date.get(ds, {"items": []})["items"]
    day_paid = paid_by_date.get(ds, [])
    seleccionadas = []
    for e in day_events:
        with st.container(border=True):
            cb_col, info_col = st.columns([0.4, 4.6])
            marcada = cb_col.checkbox(
                "sel", key=f"cal_sel_{e['kind']}_{e['ref_id']}", label_visibility="collapsed",
            )
            if marcada:
                seleccionadas.append(e)
            with info_col:
                if e["kind"] == "expense":
                    st.write(f"**{e['vendor']}** · {e['label']} · {e['branch']} · {utils.money(e['amount'])}")
                else:
                    st.write(f"**{e['vendor']}** · Fact. {e['invoice_number']} · {e['branch']} · {e['label']} · {utils.money(e['amount'])}")
                if e["kind"] == "letra":
                    _limite = utils.add_days(e["vencimiento_real"], _dias_gracia_max)
                    _aviso_limite = f" · Límite de pago: {utils.fmt_short(_limite)}" if _limite != e["date"] else ""
                    st.caption(f"Vence: {utils.fmt_short(e['vencimiento_real'])}{_aviso_limite}")
                if e["overdue"]:
                    st.caption(f"🔴 {utils.fmt_atraso(e['dias_atraso'])}")
            bc1, bc2, bc3 = st.columns(3)
            if bc1.button("Pagado", key=f"cal_pay_{e['kind']}_{e['ref_id']}", width="stretch"):
                st.session_state["_cal_day"] = ds
                st.session_state["_cal_pay_target"] = e
                st.rerun()
            if bc2.button("Editar", key=f"cal_edit_{e['kind']}_{e['ref_id']}", width="stretch"):
                st.session_state["_cal_day"] = ds
                st.session_state["_cal_edit_target"] = e
                st.rerun()
            if bc3.button("Eliminar", key=f"cal_del_{e['kind']}_{e['ref_id']}", width="stretch"):
                st.session_state["_cal_day"] = ds
                st.session_state["_cal_del_target"] = e
                st.rerun()

    if len(day_events) > 1:
        st.divider()
        n = len(seleccionadas)
        if st.button(
            f"✅ Marcar {n} seleccionada(s) como pagadas" if n else "✅ Marcar seleccionadas como pagadas",
            type="primary", width="stretch", disabled=n == 0,
        ):
            st.session_state["_cal_day"] = ds
            st.session_state["_cal_bulk_pay_targets"] = seleccionadas
            st.rerun()

    st.divider()
    if st.button("💰 Ventas de este día", width="stretch", key="cal_day_ventas"):
        _cerrar_dialogos_del_dia()
        st.session_state["_cal_ventas"] = ds
        st.rerun()

    if day_paid:
        st.divider()
        st.markdown("**✅ Ya pagados ese día**")
        for e in day_paid:
            ref = (
                f" · Fact. {e['invoice_number']}"
                if e.get("invoice_number") not in (None, "", "—") and e["kind"] != "expense"
                else ""
            )
            quien = f" · pagó {e['paid_by']}" if e.get("paid_by") else ""
            st.caption(f"{e['vendor']}{ref} · {e['label']} · {e['branch']} · {utils.money(e['amount'])}{quien}")


def _abrir_dia(ds):
    """Abre el día al instante: el diálogo sale en la misma recarga del clic
    (antes eran dos) y cerrarlo con la X no recarga la página (no cambió nada).
    Marcar casillas dentro del diálogo solo recarga el diálogo."""
    st.dialog(f"Pagos del {utils.fmt_long(ds)}", on_dismiss="ignore")(_contenido_dia)(ds)


if vista == "📅 Mes":
    dow_cols = st.columns(7)
    for i, d in enumerate(DOW_ES):
        dow_cols[i].markdown(f"<div style='text-align:center;font-size:12px;color:#5d6b74;font-weight:600'>{d}</div>", unsafe_allow_html=True)

    # Todas las cajas del mes con el mismo alto: el del día más cargado de ESTE
    # mes. En la vista normal quedan compactas; si se activan ventas o pagados,
    # crecen todas juntas. Alto aproximado por línea (px), según su letra.
    def _alto_dia(ds):
        alto = 14 + 17  # padding + borde, y el número del día
        if by_date.get(ds):
            alto += 18 + 15  # monto y "N pago(s)"
        if ventana_marcas.get(ds):
            alto += 18  # 🧾 letra vence / ⏰ límite de pago
        alto += 15 * len(ingresos_por_fecha.get(ds, []))
        alto += 28 * len(recibidos_por_fecha.get(ds, []))  # texto largo: suele ocupar 2 líneas
        if ds in ventas_por_fecha:
            alto += 15
        if paid_by_date.get(ds):
            alto += 15
        if reclamos_por_fecha.get(ds):
            alto += 15
        return alto

    _dias_mes = [f"{y:04d}-{m:02d}-{d:02d}" for w in weeks for d in w if d]
    _alto = max([70] + [_alto_dia(ds) for ds in _dias_mes]) + 4  # +4 de holgura
    _CAJA = ("background:#fff;border-radius:8px;padding:6px;box-sizing:border-box;"
             f"height:{_alto}px;overflow-y:auto")
    _ALTO_BOTON = "2.5rem"
    for week in weeks:
        cols = st.columns(7)
        for i, day in enumerate(week):
            with cols[i]:
                if day == 0:
                    st.write("")
                    continue
                ds = f"{y:04d}-{m:02d}-{day:02d}"
                info = by_date.get(ds)
                paid_info = paid_by_date.get(ds)
                is_today = ds == today_str
                border = "2px solid #0b5d68" if is_today else "1px solid #d7dee1"
                marcas = ventana_marcas.get(ds)
                marcas_html = (_marcas_html(marcas) if marcas else "") + _reclamos_html(ds) + _ingresos_html(ds)
                paid_html = (
                    f"<div style='font-size:10px;color:#2e9e5b'>✅ {len(paid_info)} pagado(s) · "
                    f"{utils.money(utils.dsum(p['amount'] for p in paid_info))}</div>"
                ) if paid_info else ""
                if info:
                    st.markdown(
                        f"<div style='{_CAJA};border:{border}'>"
                        f"<div style='font-size:12px;color:#5d6b74'>{day}</div>"
                        f"<div style='font-family:monospace;font-size:12.5px;font-weight:600;color:{_day_color(ds)}'>{utils.money(info['amount'])}</div>"
                        f"<div style='font-size:11px;color:#5d6b74'>{info['count']} pago(s)</div>"
                        f"{marcas_html}{paid_html}"
                        f"</div>", unsafe_allow_html=True)
                    if st.button("👁", key=f"day_{ds}"):
                        _abrir_dia(ds)
                elif paid_info:
                    st.markdown(
                        f"<div style='{_CAJA};border:{border}'>"
                        f"<div style='font-size:12px;color:#5d6b74'>{day}</div>{marcas_html}{paid_html}</div>", unsafe_allow_html=True)
                    if st.button("👁", key=f"day_{ds}"):
                        _abrir_dia(ds)
                else:
                    st.markdown(
                        f"<div style='{_CAJA};border:{border}'>"
                        f"<div style='font-size:12px;color:#5d6b74'>{day}</div>{marcas_html}</div>", unsafe_allow_html=True)
                    # Mismo alto que el botón 👁 de los otros días: así todas las filas quedan parejas.
                    st.markdown(f"<div style='height:{_ALTO_BOTON}'></div>", unsafe_allow_html=True)

    st.divider()
    _leyenda = "🔴 Vencido &nbsp;&nbsp; 🟠 Próximos 7 días &nbsp;&nbsp; ⚫ Más adelante"
    if ventana_marcas:
        _leyenda += (
            " &nbsp;&nbsp;&nbsp; 🧾 Letra que vence ese día (pasa el mouse para ver cuál): "
            "su monto se suma días después, no en el total de ese día"
        )
    if paid_by_date:
        _leyenda += " &nbsp;&nbsp;&nbsp; ✅ Ya pagado ese día (tampoco cuenta en el total)"
    if ingresos_por_fecha:
        _leyenda += " &nbsp;&nbsp;&nbsp; 💵 Ingreso fijo esperado (entra plata, no es un pago)"
    if reclamos_por_fecha:
        _leyenda += " &nbsp;&nbsp;&nbsp; ⚖️ Vence el plazo para responder un reclamo o notificación (ver «Reclamos y notificaciones»)"
    if mostrar_ventas:
        _leyenda += (
            " &nbsp;&nbsp;&nbsp; 💵✅ Ingreso fijo recibido &nbsp;&nbsp; "
            "💰 Ventas de los locales (pasa el mouse para ver el detalle)"
        )
    st.markdown(_leyenda)

    st.divider()
    st.subheader("Resumen semanal")
    for week in weeks:
        days_in_week = [d for d in week if d != 0]
        if not days_in_week:
            continue
        ds_list = [f"{y:04d}-{m:02d}-{d:02d}" for d in days_in_week]
        week_items = [e for ds in ds_list for e in by_date.get(ds, {"items": []})["items"]]
        wc1, wc2, wc3 = st.columns([3, 1, 1])
        wc1.write(f"**{days_in_week[0]:02d} – {days_in_week[-1]:02d} de {utils.MONTHS_ES[m-1]}**")
        wc2.write(f"{len(week_items)} pago(s)")
        wc3.write(f"**{utils.money(utils.dsum(e['amount'] for e in week_items))}**")
else:
    # Vista de lista: un renglón por día con pagos, más cómoda en celular o
    # cuando hay mucho que revisar en un mes (en vez de un grid apretado).
    days_in_month = cal.monthrange(y, m)[1]
    hubo_algun_dia = False
    for day in range(1, days_in_month + 1):
        ds = f"{y:04d}-{m:02d}-{day:02d}"
        info = by_date.get(ds)
        paid_info = paid_by_date.get(ds)
        ingresos_dia = ingresos_por_fecha.get(ds)
        recibidos_dia = recibidos_por_fecha.get(ds)
        reclamos_dia = reclamos_por_fecha.get(ds)
        if not (info or paid_info or ingresos_dia or recibidos_dia or reclamos_dia or ds in ventas_por_fecha):
            continue
        hubo_algun_dia = True
        dow_label = DOW_ES[date.fromisoformat(ds).weekday()]
        with st.container(border=True):
            lc1, lc2, lc3, lc4 = st.columns([2.2, 1.3, 1, 1])
            tag = " 🟢" if ds == today_str else ""
            lc1.markdown(f"**{dow_label} {day:02d} de {utils.MONTHS_ES[m-1]}**{tag}")
            if info:
                lc2.markdown(
                    f"<span style='font-family:monospace;font-weight:600;color:{_day_color(ds)}'>{utils.money(info['amount'])}</span>",
                    unsafe_allow_html=True,
                )
                lc3.write(f"{info['count']} pago(s)")
            if (info or paid_info) and lc4.button("Ver", key=f"list_day_{ds}", width="stretch"):
                _abrir_dia(ds)
            if paid_info:
                st.caption(f"✅ {len(paid_info)} pagado(s) · {utils.money(utils.dsum(p['amount'] for p in paid_info))}")
            for _i in ingresos_dia or []:
                st.caption(f"💵 Ingreso esperado: {_i['name']} ~{utils.money(_i['amount'])} (llega entre el {utils.fmt_short(_i['date_from'])} y el {utils.fmt_short(_i['date'])})")
            for _r in recibidos_dia or []:
                st.caption(f"💵✅ Recibido: {_r['name']} {utils.money(_r['amount'])}")
            for _rc in reclamos_dia or []:
                st.caption(f"⚖️ Vence el plazo: {_rc.get('sucursal_nombre') or '—'} · {bandeja.tipo_corto(_rc)} · {_rc.get('institucion') or '—'}")
            if ds in ventas_por_fecha:
                _tv, _nv = _ventas_dia(ds)
                st.caption(f"💰 Ventas: {utils.money(_tv)} · {_nv}/{len(branches)} locales")
    if not hubo_algun_dia:
        st.caption("No hay pagos este mes con estos filtros.")
    st.divider()
    _leyenda_lista = "🔴 Vencido &nbsp;&nbsp; 🟠 Próximos 7 días &nbsp;&nbsp; ⚫ Más adelante"
    if paid_by_date:
        _leyenda_lista += " &nbsp;&nbsp;&nbsp; ✅ Ya pagado ese día (no cuenta en el total)"
    st.markdown(_leyenda_lista)

# Un solo diálogo a la vez: mientras se paga/edita/elimina algo, se cierra el del día.
# Este camino (con _cal_day guardado) es para VOLVER al día después de cancelar
# una acción; el 👁 abre el diálogo directo, sin pasar por aquí.
if st.session_state.get("_cal_day") and not any(st.session_state.get(k) for k in _CAL_ACTION_KEYS):
    st.dialog(f"Pagos del {utils.fmt_long(st.session_state['_cal_day'])}",
              on_dismiss=_cerrar_dialogos_del_dia)(_contenido_dia)(st.session_state["_cal_day"])

# ---------- diálogo: marcar varias como pagadas de una sola vez ----------
if st.session_state.get("_cal_bulk_pay_targets"):
    _targets = st.session_state["_cal_bulk_pay_targets"]

    def _cerrar_bulk_pay():
        st.session_state["_cal_bulk_pay_targets"] = None

    @st.dialog("Marcar varias como pagadas", on_dismiss=_cerrar_bulk_pay)
    def _cal_bulk_pay_dialog():
        st.write(f"Se marcarán **{len(_targets)}** pago(s) como pagados, con la misma fecha:")
        for t in _targets:
            st.caption(f"· {t['vendor']} · {t['label']} · {utils.money(t['amount'])}")
        st.markdown(f"**Total: {utils.money(utils.dsum(t['amount'] for t in _targets))}**")
        fecha = st.date_input("Fecha de pago (se aplica a todas)", value=None, key="cal_bulk_pay_fecha")
        c1, c2 = st.columns(2)
        if c1.button("Cancelar", width="stretch"):
            st.session_state["_cal_bulk_pay_targets"] = None
            st.rerun()
        if c2.button(f"Confirmar pago de {len(_targets)}", type="primary", width="stretch"):
            fecha_str = (fecha or date.today()).isoformat()
            actor = utils.current_actor()
            for t in _targets:
                if t["kind"] == "letra":
                    db.mark_letra_paid(t["ref_id"], fecha_str, paid_by=actor)
                elif t["kind"] == "expense":
                    db.set_expense_status(t["ref_id"], "pagado", paid_at=fecha_str, paid_by=actor)
                else:
                    db.mark_invoice_paid(t["ref_id"], fecha_str, paid_by=actor)
                st.session_state.pop(f"cal_sel_{t['kind']}_{t['ref_id']}", None)
            st.session_state["_cal_bulk_pay_targets"] = None
            st.rerun()

    _cal_bulk_pay_dialog()

# ---------- diálogo: confirmar pago (se puede abrir desde el del día) ----------
if st.session_state.get("_cal_pay_target"):
    _pe = st.session_state["_cal_pay_target"]

    def _cerrar_cal_pay():
        st.session_state["_cal_pay_target"] = None

    @st.dialog("Marcar como pagado", on_dismiss=_cerrar_cal_pay)
    def _cal_pay_dialog():
        st.write(f"**{_pe['vendor']}** · {_pe['label']} · {utils.money(_pe['amount'])}")
        fecha = st.date_input("Fecha de pago", value=None, key="cal_pay_fecha")
        col_a, col_b = st.columns(2)
        if col_a.button("Cancelar", width="stretch"):
            st.session_state["_cal_pay_target"] = None
            st.rerun()
        if col_b.button("Confirmar pago", type="primary", width="stretch"):
            fecha_str = (fecha or date.today()).isoformat()
            actor = utils.current_actor()
            if _pe["kind"] == "letra":
                db.mark_letra_paid(_pe["ref_id"], fecha_str, paid_by=actor)
            elif _pe["kind"] == "expense":
                db.set_expense_status(_pe["ref_id"], "pagado", paid_at=fecha_str, paid_by=actor)
            else:
                db.mark_invoice_paid(_pe["ref_id"], fecha_str, paid_by=actor)
            st.session_state["_cal_pay_target"] = None
            st.rerun()

    _cal_pay_dialog()

# ---------- diálogo: editar monto/fecha rápido ----------
if st.session_state.get("_cal_edit_target"):
    _ee = st.session_state["_cal_edit_target"]

    def _cerrar_cal_edit():
        st.session_state["_cal_edit_target"] = None

    @st.dialog("Editar", on_dismiss=_cerrar_cal_edit)
    def _cal_edit_dialog():
        st.caption(f"{_ee['vendor']} · {_ee['label']}")
        st.caption(
            "Aquí solo se ajusta monto y fecha. Para cambiar otros datos "
            "(proveedor, categoría, etc.) ve a la pantalla correspondiente."
        )
        monto = st.number_input(
            "Monto (S/)", min_value=0.0, step=0.01, format="%.2f",
            value=float(_ee["amount"]), key="cal_edit_monto",
        )
        # Para letras, "date" es la fecha esperada de pago (vencimiento +
        # plazo típico), no el vencimiento contractual real — si se editara
        # esa fecha se guardaría por error como el vencimiento. Se edita
        # siempre el vencimiento real (vencimiento_real), que es el que
        # manda en la base de datos.
        fecha_actual = _ee.get("vencimiento_real") if _ee["kind"] == "letra" else _ee["date"]
        label_fecha = "Vencimiento" if _ee["kind"] == "letra" else "Fecha"
        fecha = st.date_input(label_fecha, value=date.fromisoformat(fecha_actual), key="cal_edit_fecha")
        c1, c2 = st.columns(2)
        if c1.button("Cancelar", width="stretch"):
            st.session_state["_cal_edit_target"] = None
            st.rerun()
        if c2.button("Guardar", type="primary", width="stretch"):
            monto_r = utils.round2(monto)
            fecha_str = fecha.isoformat()
            if _ee["kind"] == "invoice":
                db.update_invoice(_ee["ref_id"], {"amount": monto_r, "due_date": fecha_str})
            elif _ee["kind"] == "letra":
                db.update_letra(_ee["ref_id"], {"monto": monto_r, "fecha_vencimiento": fecha_str})
            else:
                db.update_expense(_ee["ref_id"], {"amount": monto_r, "due_date": fecha_str})
            st.session_state["_cal_edit_target"] = None
            st.rerun()

    _cal_edit_dialog()

# ---------- diálogo: eliminar con confirmación ----------
if st.session_state.get("_cal_del_target"):
    _de = st.session_state["_cal_del_target"]
    # Algunos gastos fijos antiguos pueden no tener fixed_expense_id guardado
    # (p. ej. creados antes de que ese enlace existiera); sin él no hay cómo
    # ubicar "los futuros", así que en ese caso se cae al flujo simple.
    _es_gasto_fijo = (
        _de["kind"] == "expense" and _de.get("expense_kind") == "fijo" and _de.get("fixed_expense_id")
    )

    def _cerrar_cal_del():
        st.session_state["_cal_del_target"] = None

    @st.dialog("Eliminar", on_dismiss=_cerrar_cal_del)
    def _cal_del_dialog():
        st.warning(
            f"¿Eliminar **{_de['vendor']}** · {_de['label']} · {utils.money(_de['amount'])}? "
            "Esta acción no se puede deshacer."
        )
        if _es_gasto_fijo:
            st.caption(
                "Es un gasto fijo recurrente. «Solo este mes» lo marca como omitido (si se "
                "borrara, el sistema lo volvería a crear solo); «Este y los futuros» deja de "
                "generarlo de aquí en adelante."
            )
            e1, e2, e3 = st.columns(3)
            if e1.button("Solo este mes", width="stretch"):
                # Omitir, no borrar: el generador de gastos fijos rellena los meses
                # que faltan, así que una cuota borrada reaparecía al recargar.
                db.set_expense_status(_de["ref_id"], "omitido")
                st.session_state["_cal_del_target"] = None
                st.rerun()
            if e2.button("Este y los futuros", type="primary", width="stretch"):
                db.delete_future_fixed_expenses(_de["fixed_expense_id"], _de["date"])
                st.session_state["_cal_del_target"] = None
                st.rerun()
            if e3.button("Cancelar", width="stretch"):
                st.session_state["_cal_del_target"] = None
                st.rerun()
        else:
            c1, c2 = st.columns(2)
            if c1.button("No, cancelar", width="stretch"):
                st.session_state["_cal_del_target"] = None
                st.rerun()
            if c2.button("Sí, eliminar", type="primary", width="stretch"):
                if _de["kind"] == "invoice":
                    db.delete_invoice(_de["ref_id"])
                elif _de["kind"] == "letra":
                    db.delete_letra(_de["ref_id"])
                else:
                    db.delete_expense(_de["ref_id"])
                st.session_state["_cal_del_target"] = None
                st.rerun()

    _cal_del_dialog()


# ---------- diálogo: registrar ventas de los locales ----------
_hay_otro_dialogo = st.session_state.get("_cal_day") or any(st.session_state.get(k) for k in _CAL_ACTION_KEYS)
if st.session_state.get("_cal_ventas") and not _hay_otro_dialogo:
    def _cerrar_cal_ventas():
        st.session_state["_cal_ventas"] = None

    @st.dialog("Registrar ventas", width="large", on_dismiss=_cerrar_cal_ventas)
    def _cal_ventas_dialog():
        fecha = st.date_input("Fecha", value=date.fromisoformat(st.session_state["_cal_ventas"]), key="calv_fecha")
        ventas.formulario_ventas(branches, incomes, fecha.isoformat(), "calv", "cal_msg", al_guardar=_cerrar_cal_ventas)

    _cal_ventas_dialog()
