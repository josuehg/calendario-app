"""Piezas de interfaz comunes a las páginas de Campañas y Capacitaciones."""
from datetime import date, timedelta

import pandas as pd
import plotly.express as px
import streamlit as st

import db
import estrategia as es
import utils

ALL_BRANCHES = "Todas las sucursales"
_STATUS_COLORS = {
    "⚪ Planificada": "#9aa5ad", "⚪ Programada": "#9aa5ad",
    "🟡 En preparación": "#d99a1e", "🟡 Reprogramada": "#d99a1e",
    "🔵 En ejecución": "#2a6fdb",
    "🟢 Finalizada": "#2e8b57", "🟢 Realizada": "#2e8b57",
    "🔴 Atrasada": "#c0392b",
    "⚫ Cancelada": "#4a4a4a",
}


def load(*readers):
    """Corre las lecturas; si aún no existen las tablas, explica qué falta en
    vez de mostrar un error de base de datos."""
    try:
        return [reader() for reader in readers]
    except Exception as exc:
        text = str(exc)
        if "Faltan SUPABASE" in text:
            st.warning("Falta conectar la base de datos: configura SUPABASE_URL y SUPABASE_SERVICE_KEY (ver README).")
            st.stop()
        if "PGRST205" in text or "42P01" in text or "Could not find the table" in text:
            st.warning(
                "Falta crear las tablas de este módulo. En Supabase > SQL Editor ejecuta "
                "una sola vez el archivo **migracion_2026-12_estrategia.sql** y recarga."
            )
            st.stop()
        raise


def year_picker(key):
    today = utils.today_lima()
    years = list(range(today.year - 1, today.year + 3))
    # En noviembre y diciembre ya se está programando el año que viene.
    default = today.year + 1 if today.month >= 11 else today.year
    return st.selectbox("Año del plan", years, index=years.index(default), key=key)


def branches_text(branches):
    return ", ".join(branches) if branches else ALL_BRANCHES


def warn_unknown_branches(rows, branches):
    """Si se renombra una sucursal en Configuración, lo asignado al nombre
    anterior deja de verse en ese local: hay que avisarlo."""
    unknown = sorted({b for r in rows for b in r.get("branches") or []} - set(branches))
    if unknown:
        st.warning(
            f"Hay actividades asignadas a sucursales que ya no existen: {', '.join(unknown)}. "
            "Ábrelas y vuelve a elegir la sucursal."
        )


def pct(value):
    return "—" if value is None else f"{value:.0f}%"


def flash(message):
    st.session_state["_estrategia_msg"] = message


def show_flash():
    message = st.session_state.pop("_estrategia_msg", None)
    if message:
        st.success(message)


def gantt(rows, year):
    """rows: [{label, start (date), end (date), status (texto con emoji)}] y
    opcionalmente "dates" si el texto de fechas no es el de la barra."""
    if not rows:
        st.caption("Nada programado en este año todavía.")
        return
    df = pd.DataFrame([
        {
            "Actividad": r["label"], "Inicio": pd.Timestamp(r["start"]),
            # El fin es inclusivo: se suma un día para que la barra lo cubra.
            "Fin": pd.Timestamp(r["end"] + timedelta(days=1)),
            "Estado": r["status"],
            "Fechas": r.get("dates")
            or f"{utils.fmt_short(r['start'].isoformat())} – {utils.fmt_short(r['end'].isoformat())}",
        }
        for r in sorted(rows, key=lambda r: (r["start"], r["label"]))
    ])
    fig = px.timeline(
        df, x_start="Inicio", x_end="Fin", y="Actividad", color="Estado",
        color_discrete_map=_STATUS_COLORS, hover_data={"Fechas": True, "Inicio": False, "Fin": False},
    )
    fig.update_yaxes(autorange="reversed", title=None, categoryorder="array",
                     categoryarray=list(dict.fromkeys(df["Actividad"])))
    fig.update_xaxes(
        title=None, showgrid=True,
        tickvals=[date(year, m, 1) for m in range(1, 13)],
        ticktext=[utils.MONTHS_ES[m - 1][:3].capitalize() for m in range(1, 13)],
        range=[date(year, 1, 1), date(year, 12, 31) + timedelta(days=1)],
    )
    today = utils.today_lima()
    if today.year == year:
        fig.add_shape(type="line", x0=today, x1=today, y0=0, y1=1, yref="paper",
                      line={"color": "#c0392b", "dash": "dot"})
    fig.update_layout(height=110 + 28 * df["Actividad"].nunique(), margin={"l": 0, "r": 0, "t": 10, "b": 0},
                      legend={"orientation": "h", "title": None, "y": -0.08})
    st.plotly_chart(fig, width="stretch")


def download_excel(label, sheets, file_name, key):
    st.download_button(
        label, data=utils.dict_list_to_xlsx_bytes(sheets), file_name=file_name, key=key,
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


# ---------- bitácora ----------

def log_tab(area, items, year, entries):
    """items: {id: nombre visible} de TODAS las actividades del área, con
    items_year marcando las del año elegido."""
    all_items, year_ids = items["all"], items["year_ids"]
    today = utils.today_lima()
    branches = db.get_branches()

    with st.expander("➕ Registrar en la bitácora", expanded=False):
        with st.form(f"log_form_{area}", clear_on_submit=True):
            options = [None] + [i for i in all_items if i in year_ids]
            ref_id = st.selectbox(
                "Sobre", options, key=f"log_ref_{area}",
                format_func=lambda i: "General (sin actividad específica)" if i is None else all_items[i],
            )
            c1, c2, c3 = st.columns(3)
            entry_date = c1.date_input("Fecha", value=today, key=f"log_date_{area}", format="DD/MM/YYYY")
            branch = c2.selectbox("Sucursal", [ALL_BRANCHES] + branches, key=f"log_branch_{area}")
            entry_type = c3.selectbox("Tipo", list(es.LOG_TYPES), format_func=es.LOG_TYPES.get, key=f"log_type_{area}")
            author = st.text_input("Registrado por", key=f"log_author_{area}")
            detail = st.text_area("Detalle", key=f"log_detail_{area}",
                                  placeholder="Qué pasó, qué se acordó, quién hace qué…")
            follow_up = st.checkbox("Queda pendiente de seguimiento", key=f"log_follow_{area}")
            if st.form_submit_button("Guardar en bitácora", type="primary"):
                if not detail.strip() or not author.strip():
                    st.error("Escribe el detalle y quién lo registra.")
                else:
                    db.create_log_entry({
                        "area": area, "ref_id": ref_id, "ref_name": all_items.get(ref_id),
                        "entry_date": entry_date.isoformat(),
                        "branch": None if branch == ALL_BRANCHES else branch,
                        "author": author.strip(), "entry_type": entry_type,
                        "detail": detail.strip(), "follow_up": follow_up,
                    })
                    flash("Registrado en la bitácora.")
                    st.rerun()

    # Una entrada pertenece al año de su actividad (la preparación se anota el
    # año anterior); las generales o huérfanas, al año de su fecha.
    mine = []
    for e in entries:
        if e["area"] != area:
            continue
        if e.get("ref_id") in all_items:
            if e["ref_id"] in year_ids:
                mine.append(e)
        elif e["entry_date"][:4] == str(year):
            mine.append(e)
    mine.sort(key=lambda e: (e["entry_date"], str(e.get("created_at") or "")), reverse=True)

    f1, f2, f3 = st.columns([2, 1.5, 1])
    search = f1.text_input("Buscar", key=f"log_search_{area}", placeholder="🔎 Texto, actividad, persona o sucursal",
                           label_visibility="collapsed")
    types = f2.multiselect("Tipos", list(es.LOG_TYPES), format_func=es.LOG_TYPES.get, key=f"log_types_{area}",
                           label_visibility="collapsed", placeholder="Todos los tipos")
    only_pending = f3.toggle("Solo pendientes", key=f"log_pending_{area}")

    def _name(e):
        return all_items.get(e.get("ref_id")) or e.get("ref_name") or "General"

    needle = search.strip().lower()
    shown = [
        e for e in mine
        if (not types or e["entry_type"] in types)
        and (not only_pending or e.get("follow_up"))
        and (not needle or needle in " ".join(
            str(x or "") for x in (e["detail"], e.get("author"), e.get("branch"), _name(e))).lower())
    ]
    pending = sum(1 for e in mine if e.get("follow_up"))
    st.caption(f"{len(shown)} registro(s) · {pending} pendiente(s) de seguimiento")

    for e in shown:
        with st.container(border=True):
            c1, c2 = st.columns([5, 1])
            with c1:
                flag = "  · ⏳ **pendiente**" if e.get("follow_up") else ""
                st.markdown(f"**{es.LOG_TYPES.get(e['entry_type'], e['entry_type'])}** · {_name(e)}{flag}")
                st.write(e["detail"])
                st.caption(f"{utils.fmt_short(e['entry_date'])} · {e.get('branch') or ALL_BRANCHES} · {e.get('author') or '—'}")
            with c2:
                if e.get("follow_up") and st.button("Resolver", key=f"log_done_{e['id']}", width="stretch"):
                    db.update_log_entry(e["id"], {"follow_up": False})
                    st.rerun()
                with st.popover("🗑️", width="stretch"):
                    st.caption("Se borra definitivamente.")
                    if st.button("Eliminar registro", key=f"log_del_{e['id']}"):
                        db.delete_log_entry(e["id"])
                        st.rerun()

    if mine:
        download_excel(
            "⬇️ Descargar bitácora (Excel)",
            {"bitacora": [
                {"Fecha": e["entry_date"], "Actividad": _name(e), "Tipo": es.LOG_TYPES.get(e["entry_type"], e["entry_type"]),
                 "Sucursal": e.get("branch") or ALL_BRANCHES, "Registrado por": e.get("author"),
                 "Detalle": e["detail"], "Pendiente": "Sí" if e.get("follow_up") else "No"}
                for e in mine
            ]},
            f"bitacora_{area}_{year}.xlsx", key=f"log_xlsx_{area}",
        )


# ---------- metas ----------

def goals_tab(area, year, kpis, goals):
    mine = [g for g in goals if g["area"] == area and g["year"] == year]
    suggested = es.suggested_goals(area, year, goals)
    if suggested and st.button(f"⚡ Cargar {len(suggested)} meta(s) sugerida(s) para {year}", key=f"goal_seed_{area}"):
        for g in suggested:
            db.create_goal(g)
        flash("Metas sugeridas cargadas. Ajusta los valores a tu realidad.")
        st.rerun()

    if mine:
        met = sum(1 for g in mine if es.goal_progress(g, kpis)[2])
        st.markdown(f"**{met} de {len(mine)} metas cumplidas**")
    else:
        st.caption("Aún no hay metas para este año.")

    for g in mine:
        value, ratio, ok = es.goal_progress(g, kpis)
        unit = g.get("unit") or ""

        def _fmt(v):
            if v is None:
                return "sin datos"
            if unit == "S/":
                return utils.money(v)
            return f"{v:,.0f}%" if unit == "%" else f"{round(float(v), 1):g} {unit}".strip()

        with st.container(border=True):
            c1, c2 = st.columns([5, 1])
            with c1:
                icon = "✅" if ok else ("➖" if value is None else "🎯")
                sense = "máximo" if g.get("lower_is_better") else "meta"
                manual = " · se actualiza a mano" if g["indicator"] == "manual" else ""
                st.markdown(f"{icon} **{g['name']}**")
                st.progress(ratio)
                st.caption(f"Actual: {_fmt(value)} · {sense}: {_fmt(float(g['target']))}{manual}")
            with c2:
                with st.popover("Editar", width="stretch"):
                    target = st.number_input("Meta", min_value=0.0, value=float(g["target"]), key=f"goal_t_{g['id']}")
                    manual_value = g.get("manual_value")
                    if g["indicator"] == "manual":
                        manual_value = st.number_input(
                            "Valor actual", min_value=0.0, key=f"goal_v_{g['id']}",
                            value=None if manual_value is None else float(manual_value),
                        )
                    if st.button("Guardar", key=f"goal_save_{g['id']}", type="primary"):
                        db.update_goal(g["id"], {"target": target, "manual_value": manual_value})
                        st.rerun()
                    if st.button("🗑️ Eliminar meta", key=f"goal_del_{g['id']}"):
                        db.delete_goal(g["id"])
                        st.rerun()

    with st.expander("➕ Nueva meta"):
        with st.form(f"goal_form_{area}", clear_on_submit=True):
            auto = es.AUTO_INDICATORS[area]
            indicator = st.selectbox(
                "Indicador", list(auto) + ["manual"], key=f"goal_ind_{area}",
                format_func=lambda k: "Meta propia (valor a mano)" if k == "manual" else f"{auto[k][0]} (automático)",
            )
            name = st.text_input("Nombre (obligatorio si es meta propia)", key=f"goal_name_{area}")
            c1, c2 = st.columns(2)
            target = c1.number_input("Meta", min_value=0.0, key=f"goal_target_{area}")
            unit = c2.text_input("Unidad (solo meta propia)", key=f"goal_unit_{area}")
            lower = st.checkbox("Es un máximo (menos es mejor)", key=f"goal_lower_{area}")
            if st.form_submit_button("Agregar meta", type="primary"):
                is_manual = indicator == "manual"
                if (is_manual and not name.strip()) or (target <= 0 and not lower):
                    st.error("Pon el nombre (si es propia) y un valor de meta mayor a cero.")
                else:
                    db.create_goal({
                        "year": year, "area": area, "indicator": indicator,
                        "name": name.strip() or auto[indicator][0],
                        "unit": unit.strip() if is_manual else auto[indicator][1],
                        "target": target, "manual_value": None, "lower_is_better": lower,
                    })
                    flash("Meta agregada.")
                    st.rerun()
