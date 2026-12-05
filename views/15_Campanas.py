from datetime import date, timedelta

import pandas as pd
import streamlit as st

import db
import estrategia as es
import estrategia_ui as ui
import utils

st.title("📣 Campañas")
st.caption("Programación anual de campañas de la botica, con checklist, bitácora y metas.")

head1, _ = st.columns([1, 3])
with head1:
    year = ui.year_picker("camp_year")

campaigns, entries, goals = ui.load(db.list_campaigns, db.list_log_entries, db.list_goals)
today = utils.today_lima()
of_year = es.of_year(campaigns, "start_date", year)
branches = db.get_branches()
# Las ventas del local son dato financiero: solo las ve el administrador.
incomes = db.list_incomes() if st.session_state.get("auth_role") == "admin" else None
ui.show_flash()
ui.warn_unknown_branches(of_year, branches)


def _status_label(c):
    return "🔴 Atrasada" if es.campaign_is_overdue(c, today) else es.CAMPAIGN_STATUS[c["status"]]


def _open_dialog(campaign_id=None):
    nonce = st.session_state.get("_camp_nonce", 0) + 1
    st.session_state["_camp_nonce"] = nonce
    st.session_state["_camp_dialog"] = {"id": campaign_id, "nonce": nonce}
    st.rerun()


missing = es.missing_from_template(es.campaign_template(year), campaigns, "name", "start_date")
if not of_year:
    st.info(
        f"Todavía no hay campañas en {year}. Puedes cargar el calendario base "
        f"({len(missing)} campañas con fechas y checklist) y luego ajustarlo."
    )

actions = st.container(horizontal=True)  # no recorta en pantallas angostas
if actions.button("➕ Nueva campaña", type="primary"):
    _open_dialog()
if missing and actions.button(f"⚡ Programar plan anual base {year} ({len(missing)})"):
    for row in missing:
        db.create_campaign(row)
    ui.flash(f"Se programaron {len(missing)} campañas para {year}. Completa presupuesto, meta de venta y responsable.")
    st.rerun()

with st.expander("📏 Reglas mínimas de promociones"):
    st.dataframe(pd.DataFrame([
        {"Tipo de campaña": kind, "Promociones": r["promos"], "Tipos distintos": r["types"],
         "Productos": r["products"], "Obligatoria": r["required"] or "—",
         "Mover stock lento": "Sí" if r["slow"] else "No"}
        for kind, r in es.PROMO_RULES.items()
    ]), hide_index=True, width="stretch")
    st.markdown("\n".join(f"- {rule}" for rule in es.GENERAL_RULES))

tab_cal, tab_list, tab_log, tab_goals = st.tabs(["📅 Cronograma anual", "📋 Programación", "📓 Bitácora", "🎯 Metas"],
    key="camp_tabs", on_change="rerun")  # recuerda la pestaña al guardar
kpis = es.campaign_kpis(of_year, today)

# ---------- cronograma ----------
with tab_cal:
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Campañas", kpis["total"], f"{kpis['finished']} finalizadas", delta_color="off", delta_arrow="off")
    m2.metric("Cumplimiento del plan", ui.pct(kpis["plan_compliance"]))
    m3.metric("Presupuesto", utils.money(kpis["budget"]), f"gastado {utils.money(kpis['spent'])}", delta_color="off", delta_arrow="off")
    m4.metric("Venta registrada", utils.money(kpis["sales"]), f"meta anual {utils.money(kpis['sales_target'])}",
              delta_color="off", delta_arrow="off")

    tasks = es.pending_tasks(campaigns, today)
    overdue = [c for c in campaigns if es.campaign_is_overdue(c, today)]
    if tasks or overdue:
        late = sum(1 for t in tasks if t["late"])
        with st.expander(f"⏰ Por atender: {late} tarea(s) vencida(s), {len(tasks) - late} en los próximos 14 días, "
                         f"{len(overdue)} campaña(s) sin cerrar", expanded=bool(late or overdue)):
            for c in overdue:
                st.markdown(f"🔴 **{c['name']}** terminó el {utils.fmt_short(c['end_date'])} y no está cerrada.")
            for t in tasks[:15]:
                icon = "🔴" if t["late"] else "🟡"
                st.markdown(f"{icon} {utils.fmt_short(t['due'].isoformat())} · **{t['campaign']}** — {t['task']}")
            if len(tasks) > 15:
                st.caption(f"…y {len(tasks) - 15} tarea(s) más.")

    ui.gantt(
        [{"label": c["name"], "start": date.fromisoformat(c["start_date"]),
          "end": date.fromisoformat(c["end_date"]), "status": _status_label(c)} for c in of_year],
        year,
    )

    if of_year:
        with st.expander("🏪 Por sucursal"):
            rows = []
            for b in branches:
                mine = [c for c in of_year if c["status"] != "cancelada" and (not c["branches"] or b in c["branches"])]
                rows.append({"Sucursal": b, "Campañas": len(mine),
                             "Finalizadas": sum(1 for c in mine if c["status"] == "finalizada")})
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

        schedule = [
            {"Campaña": c["name"], "Tipo": c["campaign_type"], "Inicio": c["start_date"], "Fin": c["end_date"],
             "Estado": es.CAMPAIGN_STATUS[c["status"]], "Sucursales": ui.branches_text(c["branches"]),
             "Responsable": c.get("owner"), "Objetivo": c.get("objective"), "Mecánica": c.get("mechanic"),
             "Productos": c.get("products"), "Presupuesto": c.get("budget"), "Gasto real": c.get("actual_cost"),
             "Meta de venta": c.get("sales_target"), "Venta real": c.get("actual_sales")}
            for c in of_year
        ]
        checklist = [
            {"Campaña": c["name"], "Tarea": t["task"], "Fecha límite": t.get("due"), "Hecha": "Sí" if t.get("done") else "No"}
            for c in of_year for t in c.get("tasks") or []
        ]
        promos = [
            {"Campaña": c["name"], "Tipo de promoción": p["type"], "Detalle": p.get("detail"),
             "Productos": p.get("products"), "Stock lento": "Sí" if p.get("slow") else "No"}
            for c in of_year for p in es.active_promotions(c.get("promotions"))
        ]
        ui.download_excel("⬇️ Descargar cronograma, promociones y checklist (Excel)",
                          {"cronograma": schedule, "promociones": promos, "checklist": checklist},
                          f"campanas_{year}.xlsx", key="camp_xlsx")

# ---------- programación ----------
with tab_list:
    f1, f2, f3 = st.columns(3)
    month = f1.selectbox("Mes", [0] + list(range(1, 13)), key="camp_month",
                         format_func=lambda m: "Todo el año" if m == 0 else utils.MONTHS_ES[m - 1].capitalize())
    status = f2.selectbox("Estado", [None] + list(es.CAMPAIGN_STATUS), key="camp_status",
                          format_func=lambda s: "Todos" if s is None else es.CAMPAIGN_STATUS[s])
    kind = f3.selectbox("Tipo", [None] + es.CAMPAIGN_TYPES, key="camp_kind", format_func=lambda k: k or "Todos")

    shown = of_year
    if month:
        first = date(year, month, 1)
        last = date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)
        shown = [c for c in shown if c["start_date"] <= last.isoformat() and c["end_date"] >= first.isoformat()]
    if status:
        shown = [c for c in shown if c["status"] == status]
    if kind:
        shown = [c for c in shown if c["campaign_type"] == kind]

    if not shown:
        st.caption("No hay campañas con ese criterio.")
    for c in shown:
        done, total = es.task_progress(c)
        with st.container(border=True):
            c1, c2, c3 = st.columns([4, 1.5, 1])
            with c1:
                st.markdown(f"**{c['name']}** · {c['campaign_type']} · {_status_label(c)}")
                st.caption(
                    f"{utils.fmt_short(c['start_date'])} – {utils.fmt_short(c['end_date'])} · "
                    f"{ui.branches_text(c['branches'])} · resp.: {c.get('owner') or 'sin asignar'}"
                )
                if c.get("objective"):
                    st.caption(f"🎯 {c['objective']}")
                gaps = es.check_rules(c["campaign_type"], c.get("promotions"))
                st.caption(f"⚠️ Reglas mínimas, falta → {'; '.join(gaps)}" if gaps else "✅ Cumple las reglas mínimas")
                if incomes is not None and c["start_date"] <= today.isoformat():
                    total_sales, days = es.sales_during(incomes, c)
                    st.caption(
                        f"💵 Venta total del local en esas fechas (no solo la promoción): "
                        f"{utils.money(total_sales)} · {days} día(s) con registro"
                    )
            with c2:
                st.progress(done / total if total else 0.0, text=f"Checklist {done}/{total}")
                if c.get("actual_sales") is not None:
                    st.caption(f"Venta {utils.money(c['actual_sales'])} de {utils.money(c.get('sales_target') or 0)}")
            with c3:
                if st.button("Abrir", key=f"camp_open_{c['id']}", width="stretch"):
                    _open_dialog(c["id"])

# ---------- bitácora y metas ----------
with tab_log:
    ui.log_tab(
        "campanas",
        {"all": {c["id"]: f"{c['name']} ({c['start_date'][:4]})" for c in campaigns},
         "year_ids": {c["id"] for c in of_year}},
        year, entries,
    )
with tab_goals:
    ui.goals_tab("campanas", year, kpis, goals)

# ---------- dialog: nueva / editar campaña ----------
state = st.session_state.get("_camp_dialog")
if state:
    editing = next((c for c in campaigns if c["id"] == state["id"]), None)
    n = state["nonce"]

    def _close():
        st.session_state["_camp_dialog"] = None

    @st.dialog("Editar campaña" if editing else "Nueva campaña", width="large", on_dismiss=_close)
    def _dialog():
        cur = editing or {}
        name = st.text_input("Nombre", value=cur.get("name") or "", key=f"cd_name_{n}")
        c1, c2 = st.columns(2)
        kinds = es.CAMPAIGN_TYPES
        campaign_type = c1.selectbox("Tipo", kinds, key=f"cd_type_{n}",
                                     index=kinds.index(cur["campaign_type"]) if cur.get("campaign_type") in kinds else 0)
        statuses = list(es.CAMPAIGN_STATUS)
        new_status = c2.selectbox("Estado", statuses, format_func=es.CAMPAIGN_STATUS.get, key=f"cd_status_{n}",
                                  index=statuses.index(cur.get("status", "planificada")))
        d1, d2 = st.columns(2)
        default_start = date.fromisoformat(cur["start_date"]) if cur else max(today, date(year, 1, 1))
        default_end = date.fromisoformat(cur["end_date"]) if cur else default_start + timedelta(days=14)
        start = d1.date_input("Inicio", value=default_start, key=f"cd_start_{n}", format="DD/MM/YYYY")
        end = d2.date_input("Fin", value=default_end, key=f"cd_end_{n}", format="DD/MM/YYYY")
        sel_branches = st.multiselect(
            "Sucursales (vacío = todas)", list(dict.fromkeys(branches + (cur.get("branches") or []))),
            default=cur.get("branches") or [], key=f"cd_branches_{n}", placeholder="Todas las sucursales",
        )
        owner = st.text_input("Responsable", value=cur.get("owner") or "", key=f"cd_owner_{n}")
        objective = st.text_input("Objetivo", value=cur.get("objective") or "", key=f"cd_obj_{n}")
        mechanic = st.text_area("Mecánica / promoción", value=cur.get("mechanic") or "", key=f"cd_mech_{n}",
                                placeholder="Ej.: 2da unidad al 50 %, pack, obsequio, tamizaje gratis…")
        products = st.text_input("Productos / categorías", value=cur.get("products") or "", key=f"cd_prod_{n}")

        def _money_input(col, label, field, default):
            value = cur.get(field, default)
            return col.number_input(label, min_value=0.0, step=50.0, format="%.2f", key=f"cd_{field}_{n}",
                                    value=None if value is None else float(value))

        p1, p2 = st.columns(2)
        budget = _money_input(p1, "Presupuesto (S/)", "budget", 0.0)
        sales_target = _money_input(p2, "Meta de venta (S/)", "sales_target", 0.0)
        r1, r2 = st.columns(2)
        actual_cost = _money_input(r1, "Gasto real (S/)", "actual_cost", None)
        actual_sales = _money_input(r2, "Venta real (S/)", "actual_sales", None)

        st.markdown("**Promociones**")
        rule = es.PROMO_RULES[campaign_type]
        st.caption(
            f"Mínimo para «{campaign_type}»: {rule['promos']} promociones, {rule['types']} tipos, "
            f"{rule['products']} productos"
            + (f", incluir «{rule['required']}»" if rule["required"] else "")
            + (", al menos una con stock lento." if rule["slow"] else ".")
        )
        saved = cur["promotions"] if cur.get("promotions") else es.default_promotions(campaign_type)
        promo_frame = pd.DataFrame({
            "type": pd.Series([p.get("type") for p in saved], dtype="object"),
            "detail": pd.Series([p.get("detail") or "" for p in saved], dtype="object"),
            "products": pd.Series([int(p.get("products") or 0) for p in saved], dtype="int"),
            "slow": pd.Series([bool(p.get("slow")) for p in saved], dtype="bool"),
        })
        # Una campaña nueva cambia sus filas sugeridas al cambiar de tipo.
        promo_key = f"cd_promos_{n}" if cur.get("promotions") else f"cd_promos_{n}_{campaign_type}"
        promo_edit = st.data_editor(
            promo_frame, num_rows="dynamic", hide_index=True, width="stretch", key=promo_key,
            column_config={
                "type": st.column_config.SelectboxColumn("Tipo", options=es.PROMO_TYPES, required=True),
                "detail": st.column_config.TextColumn("Detalle (qué se ofrece)", width="large"),
                "products": st.column_config.NumberColumn("N.º productos", min_value=0, step=1, default=0),
                "slow": st.column_config.CheckboxColumn("Stock lento", default=False),
            },
        )
        promotions = [
            {"type": r["type"], "detail": str(r["detail"]).strip() if pd.notna(r["detail"]) else "",
             "products": int(r["products"]) if pd.notna(r["products"]) else 0,
             "slow": bool(r["slow"]) if pd.notna(r["slow"]) else False}
            for r in promo_edit.to_dict("records") if pd.notna(r["type"]) and r["type"]
        ]
        gaps = es.check_rules(campaign_type, promotions)
        if gaps:
            st.warning("Falta para cumplir las reglas: " + "; ".join(gaps))
        else:
            st.success("Cumple las reglas mínimas.")

        original = cur.get("tasks") or []
        edited = None
        if editing:
            st.markdown("**Checklist**")
            frame = pd.DataFrame({
                "done": pd.Series([bool(t.get("done")) for t in original], dtype="bool"),
                "task": pd.Series([t.get("task") for t in original], dtype="object"),
                "due": pd.Series([date.fromisoformat(t["due"]) if t.get("due") else None for t in original],
                                 dtype="object"),
            })
            edited = st.data_editor(
                frame, num_rows="dynamic", hide_index=True, width="stretch", key=f"cd_tasks_{n}",
                column_config={
                    "done": st.column_config.CheckboxColumn("Hecha", default=False, width="small"),
                    "task": st.column_config.TextColumn("Tarea", width="large"),
                    "due": st.column_config.DateColumn("Fecha límite", format="DD/MM/YYYY"),
                },
            )
        else:
            st.caption("Al guardar se crea el checklist estándar con fechas según el inicio; luego lo puedes editar.")

        s1, s2 = st.columns(2)
        if s1.button("Guardar", type="primary", width="stretch", key=f"cd_save_{n}"):
            if not name.strip():
                st.error("Pon el nombre de la campaña.")
            elif not start or not end or end < start:
                st.error("La fecha de fin no puede ser anterior al inicio.")
            else:
                if editing:
                    tasks = [
                        {"task": str(r["task"]).strip(), "done": bool(r["done"]) if pd.notna(r["done"]) else False,
                         "due": pd.Timestamp(r["due"]).date().isoformat() if pd.notna(r["due"]) else None}
                        for r in edited.to_dict("records") if pd.notna(r["task"]) and str(r["task"]).strip()
                    ]
                    if start.isoformat() != cur["start_date"]:
                        # Solo se mueven las fechas que no se cambiaron a mano ahora.
                        untouched = {(t["task"], t.get("due")) for t in original}
                        tasks = [
                            es.shift_tasks([t], cur["start_date"], start)[0] if (t["task"], t["due"]) in untouched else t
                            for t in tasks
                        ]
                else:
                    tasks = es.default_tasks(start, end)
                payload = {
                    "name": name.strip(), "campaign_type": campaign_type, "status": new_status,
                    "start_date": start.isoformat(), "end_date": end.isoformat(), "branches": sel_branches,
                    "owner": owner.strip() or None, "objective": objective.strip() or None,
                    "mechanic": mechanic.strip() or None, "products": products.strip() or None,
                    "budget": budget or 0.0, "sales_target": sales_target or 0.0,
                    "actual_cost": actual_cost, "actual_sales": actual_sales, "tasks": tasks,
                    "promotions": promotions,
                }
                if editing:
                    db.update_campaign(editing["id"], payload)
                else:
                    db.create_campaign(payload)
                _close()
                ui.flash(f"Campaña «{payload['name']}» guardada ({start.year}).")
                st.rerun()
        if s2.button("Cancelar", width="stretch", key=f"cd_cancel_{n}"):
            _close()
            st.rerun()

        if editing:
            with st.expander("🗑️ Eliminar campaña"):
                st.caption("No se puede deshacer. Su bitácora se conserva. Si solo no se hará, usa el estado «Cancelada».")
                if st.button("Sí, eliminar", key=f"cd_del_{n}"):
                    db.delete_campaign(editing["id"])
                    _close()
                    ui.flash("Campaña eliminada.")
                    st.rerun()

    _dialog()
