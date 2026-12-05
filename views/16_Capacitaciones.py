from datetime import date

import pandas as pd
import streamlit as st

import db
import estrategia as es
import estrategia_ui as ui
import utils

st.title("🎓 Capacitaciones")
st.caption("Plan anual de capacitación del personal, con asistencia, bitácora y metas.")

head1, _ = st.columns([1, 3])
with head1:
    year = ui.year_picker("train_year")

trainings, campaigns, entries, goals = ui.load(
    db.list_trainings, db.list_campaigns, db.list_log_entries, db.list_goals)
today = utils.today_lima()
of_year = es.of_year(trainings, "date", year)
branches = db.get_branches()
campaign_names = {c["id"]: f"{c['name']} ({c['start_date'][:4]})" for c in campaigns}
ui.show_flash()
ui.warn_unknown_branches(of_year, branches)


def _status_label(t):
    return "🔴 Atrasada" if es.training_is_overdue(t, today) else es.TRAINING_STATUS[t["status"]]


def _open_dialog(training_id=None):
    nonce = st.session_state.get("_train_nonce", 0) + 1
    st.session_state["_train_nonce"] = nonce
    st.session_state["_train_dialog"] = {"id": training_id, "nonce": nonce}
    st.rerun()


missing = es.missing_from_template(es.training_template(year), trainings, "topic", "date")
if not of_year:
    st.info(
        f"Todavía no hay capacitaciones en {year}. Puedes cargar el plan base "
        f"({len(missing)} temas repartidos en el año) y luego ajustarlo."
    )

actions = st.container(horizontal=True)  # no recorta en pantallas angostas
if actions.button("➕ Nueva capacitación", type="primary"):
    _open_dialog()
if missing and actions.button(f"⚡ Programar plan anual base {year} ({len(missing)})"):
    for row in missing:
        db.create_training(row)
    ui.flash(f"Se programaron {len(missing)} capacitaciones para {year}. Asigna capacitador y convocados.")
    st.rerun()

tab_cal, tab_list, tab_log, tab_goals = st.tabs(["📅 Cronograma anual", "📋 Programación", "📓 Bitácora", "🎯 Metas"],
    key="train_tabs", on_change="rerun")  # recuerda la pestaña al guardar
kpis = es.training_kpis(of_year, today)

# ---------- cronograma ----------
with tab_cal:
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Capacitaciones", kpis["total"], f"{kpis['done']} realizadas", delta_color="off", delta_arrow="off")
    m2.metric("Cumplimiento del plan", ui.pct(kpis["plan_compliance"]))
    m3.metric("Horas-persona", f"{kpis['person_hours']:g}", f"{kpis['hours']:g} h dictadas", delta_color="off", delta_arrow="off")
    score = "—" if kpis["avg_score"] is None else f"{kpis['avg_score']:.1f}"
    m4.metric("Nota promedio", score,
              f"asistencia {ui.pct(kpis['attendance'])} · aprob. {ui.pct(kpis['approval'])}", delta_color="off", delta_arrow="off")

    overdue = [t for t in trainings if es.training_is_overdue(t, today)]
    soon = [t for t in trainings
            if t["status"] in ("programada", "reprogramada") and 0 <= (date.fromisoformat(t["date"]) - today).days <= 14]
    if overdue or soon:
        with st.expander(f"⏰ Por atender: {len(overdue)} sin registrar, {len(soon)} en los próximos 14 días",
                         expanded=True):
            for t in overdue:
                st.markdown(f"🔴 {utils.fmt_short(t['date'])} · **{t['topic']}** — registra asistencia o reprográmala.")
            for t in soon:
                st.markdown(f"🟡 {utils.fmt_short(t['date'])} · **{t['topic']}** · {t.get('trainer') or 'sin capacitador'}")

    ui.gantt(
        [{"label": t["topic"], "start": date.fromisoformat(t["date"]),
          # Una sesión dura un día; se ensancha para que se vea en la vista anual.
          "end": date.fromordinal(date.fromisoformat(t["date"]).toordinal() + 4), "status": _status_label(t), "dates": utils.fmt_short(t["date"])}
         for t in of_year],
        year,
    )

    if of_year:
        with st.expander("🏪 Por sucursal"):
            rows = []
            for b in branches:
                mine = [t for t in of_year if t["status"] != "cancelada" and (not t["branches"] or b in t["branches"])]
                done = [t for t in mine if t["status"] == "realizada"]
                rows.append({"Sucursal": b, "Programadas": len(mine), "Realizadas": len(done),
                             "Horas realizadas": sum(float(t["hours"]) for t in done)})
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

        schedule = [
            {"Fecha": t["date"], "Tema": t["topic"], "Categoría": t["category"], "Horas": t["hours"],
             "Modalidad": t.get("mode"), "Capacitador": t.get("trainer"), "Dirigido a": t.get("audience"),
             "Sucursales": ui.branches_text(t["branches"]), "Estado": es.TRAINING_STATUS[t["status"]],
             "Campaña vinculada": campaign_names.get(t.get("campaign_id")), "Convocados": t.get("invited"),
             "Asistentes": t.get("attended"), "Aprobados": t.get("passed"), "Nota promedio": t.get("avg_score")}
            for t in of_year
        ]
        ui.download_excel("⬇️ Descargar plan de capacitación (Excel)", {"capacitaciones": schedule},
                          f"capacitaciones_{year}.xlsx", key="train_xlsx")

# ---------- programación ----------
with tab_list:
    f1, f2, f3 = st.columns(3)
    month = f1.selectbox("Mes", [0] + list(range(1, 13)), key="train_month",
                         format_func=lambda m: "Todo el año" if m == 0 else utils.MONTHS_ES[m - 1].capitalize())
    status = f2.selectbox("Estado", [None] + list(es.TRAINING_STATUS), key="train_status",
                          format_func=lambda s: "Todos" if s is None else es.TRAINING_STATUS[s])
    category = f3.selectbox("Categoría", [None] + es.TRAINING_CATEGORIES, key="train_cat",
                            format_func=lambda c: c or "Todas")

    shown = of_year
    if month:
        shown = [t for t in shown if int(t["date"][5:7]) == month]
    if status:
        shown = [t for t in shown if t["status"] == status]
    if category:
        shown = [t for t in shown if t["category"] == category]

    if not shown:
        st.caption("No hay capacitaciones con ese criterio.")
    for t in shown:
        with st.container(border=True):
            c1, c2, c3 = st.columns([4, 1.5, 1])
            with c1:
                st.markdown(f"**{t['topic']}** · {_status_label(t)}")
                st.caption(
                    f"{utils.fmt_short(t['date'])} · {float(t['hours']):g} h · {t.get('mode')} · "
                    f"{t.get('audience') or '—'} · {ui.branches_text(t['branches'])} · "
                    f"capacitador: {t.get('trainer') or 'sin asignar'}"
                )
                if t.get("campaign_id") in campaign_names:
                    st.caption(f"📣 Prepara: {campaign_names[t['campaign_id']]}")
            with c2:
                if t.get("attended") is not None:
                    st.caption(f"Asistieron {t['attended']} de {t.get('invited') or '—'}")
                    if t.get("avg_score") is not None:
                        st.caption(f"Nota {float(t['avg_score']):.1f} · aprobados {t.get('passed') if t.get('passed') is not None else '—'}")
            with c3:
                if st.button("Abrir", key=f"train_open_{t['id']}", width="stretch"):
                    _open_dialog(t["id"])

# ---------- bitácora y metas ----------
with tab_log:
    ui.log_tab(
        "capacitaciones",
        {"all": {t["id"]: f"{t['topic']} ({utils.fmt_short(t['date'])})" for t in trainings},
         "year_ids": {t["id"] for t in of_year}},
        year, entries,
    )
with tab_goals:
    ui.goals_tab("capacitaciones", year, kpis, goals)

# ---------- dialog: nueva / editar capacitación ----------
state = st.session_state.get("_train_dialog")
if state:
    editing = next((t for t in trainings if t["id"] == state["id"]), None)
    n = state["nonce"]

    def _close():
        st.session_state["_train_dialog"] = None

    @st.dialog("Editar capacitación" if editing else "Nueva capacitación", width="large", on_dismiss=_close)
    def _dialog():
        cur = editing or {}

        def _select(col, label, options, field, key, **kwargs):
            value = cur.get(field)
            options = options if value in options or value is None else options + [value]
            return col.selectbox(label, options, index=options.index(value) if value in options else 0,
                                 key=f"td_{key}_{n}", **kwargs)

        topic = st.text_input("Tema", value=cur.get("topic") or "", key=f"td_topic_{n}")
        c1, c2 = st.columns(2)
        category = _select(c1, "Categoría", es.TRAINING_CATEGORIES, "category", "category")
        new_status = _select(c2, "Estado", list(es.TRAINING_STATUS), "status", "status",
                             format_func=es.TRAINING_STATUS.get)
        d1, d2, d3 = st.columns(3)
        day = d1.date_input("Fecha", key=f"td_date_{n}", format="DD/MM/YYYY",
                            value=date.fromisoformat(cur["date"]) if cur else max(today, date(year, 1, 1)))
        hours = d2.number_input("Horas", min_value=0.5, max_value=40.0, step=0.5, key=f"td_hours_{n}",
                                value=float(cur.get("hours") or 2.0))
        mode = _select(d3, "Modalidad", es.TRAINING_MODES, "mode", "mode")
        e1, e2 = st.columns(2)
        audience = _select(e1, "Dirigido a", es.TRAINING_AUDIENCES, "audience", "audience")
        trainer = e2.text_input("Capacitador", value=cur.get("trainer") or "", key=f"td_trainer_{n}")
        sel_branches = st.multiselect(
            "Sucursales (vacío = todas)", list(dict.fromkeys(branches + (cur.get("branches") or []))),
            default=cur.get("branches") or [], key=f"td_branches_{n}", placeholder="Todas las sucursales",
        )
        linked = cur.get("campaign_id") if cur.get("campaign_id") in campaign_names else None
        campaign_options = [None] + [c["id"] for c in campaigns
                                     if c["start_date"][:4] == str(year) or c["id"] == linked]
        campaign_id = st.selectbox(
            "Campaña que prepara (opcional)", campaign_options, index=campaign_options.index(linked),
            format_func=lambda i: "Ninguna" if i is None else campaign_names[i], key=f"td_campaign_{n}",
        )
        objective = st.text_input("Objetivo de aprendizaje", value=cur.get("objective") or "", key=f"td_obj_{n}")

        st.markdown("**Resultados**")

        def _int_input(col, label, field):
            value = cur.get(field)
            return col.number_input(label, min_value=0, step=1, key=f"td_{field}_{n}",
                                    value=None if value is None else int(value))

        r1, r2, r3, r4 = st.columns(4)
        invited = _int_input(r1, "Convocados", "invited")
        attended = _int_input(r2, "Asistentes", "attended")
        passed = _int_input(r3, "Aprobados", "passed")
        avg_score = r4.number_input(
            "Nota promedio", min_value=0.0, max_value=20.0, step=0.5, key=f"td_score_{n}",
            value=None if cur.get("avg_score") is None else float(cur["avg_score"]),
            help=f"Escala 0 a 20. Aprobado desde {es.PASSING_SCORE}.",
        )

        s1, s2 = st.columns(2)
        if s1.button("Guardar", type="primary", width="stretch", key=f"td_save_{n}"):
            if not topic.strip() or not day:
                st.error("Pon el tema y la fecha.")
            elif new_status == "realizada" and attended is None:
                st.error("Para marcarla como realizada registra cuántos asistieron.")
            elif passed is not None and passed > (attended or 0):
                st.error("Los aprobados no pueden ser más que los asistentes.")
            else:
                payload = {
                    "topic": topic.strip(), "category": category, "status": new_status, "date": day.isoformat(),
                    "hours": hours, "mode": mode, "audience": audience, "trainer": trainer.strip() or None,
                    "branches": sel_branches, "campaign_id": campaign_id, "objective": objective.strip() or None,
                    "invited": invited or 0, "attended": attended, "passed": passed, "avg_score": avg_score,
                }
                if editing:
                    db.update_training(editing["id"], payload)
                else:
                    db.create_training(payload)
                _close()
                ui.flash(f"Capacitación «{payload['topic']}» guardada ({day.year}).")
                st.rerun()
        if s2.button("Cancelar", width="stretch", key=f"td_cancel_{n}"):
            _close()
            st.rerun()

        if editing:
            with st.expander("🗑️ Eliminar capacitación"):
                st.caption("No se puede deshacer. Su bitácora se conserva. Si solo no se hará, usa el estado «Cancelada».")
                if st.button("Sí, eliminar", key=f"td_del_{n}"):
                    db.delete_training(editing["id"])
                    _close()
                    ui.flash("Capacitación eliminada.")
                    st.rerun()

    _dialog()
