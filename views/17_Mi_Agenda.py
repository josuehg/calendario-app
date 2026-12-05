"""Lo que ve una sucursal: su agenda y su bitácora. Sin presupuestos ni ventas,
y sin poder editar ni borrar."""
from datetime import date, timedelta

import streamlit as st

import db
import estrategia as es
import estrategia_ui as ui
import utils

campaigns, trainings, entries = ui.load(db.list_campaigns, db.list_trainings, db.list_log_entries)
me = st.session_state.get("auth_branch")
if me not in db.get_branches():
    st.error("Esta sucursal ya no existe. Cierra sesión y vuelve a entrar.")
    st.stop()

today = utils.today_lima()
horizon = today + timedelta(days=90)


def _mine(row):
    return row["status"] != "cancelada" and (not row["branches"] or me in row["branches"])


my_campaigns = [c for c in campaigns if _mine(c)]
my_trainings = [t for t in trainings if _mine(t)]

st.title(f"🏪 {me}")
ui.show_flash()
tab_agenda, tab_log = st.tabs(["📅 Mi agenda", "📓 Bitácora"], key="branch_tabs", on_change="rerun")

with tab_agenda:
    st.subheader("Campañas en curso y próximas (90 días)")
    upcoming = [c for c in my_campaigns
                if date.fromisoformat(c["end_date"]) >= today and date.fromisoformat(c["start_date"]) <= horizon]
    if not upcoming:
        st.caption("No hay campañas en los próximos 90 días.")
    for c in upcoming:
        with st.container(border=True):
            running = date.fromisoformat(c["start_date"]) <= today
            st.markdown(f"**{c['name']}** · {'🔵 En curso' if running else '⚪ Próxima'}")
            st.caption(f"{utils.fmt_short(c['start_date'])} – {utils.fmt_short(c['end_date'])}")
            for label, field in (("Objetivo", "objective"), ("Mecánica", "mechanic"), ("Productos", "products")):
                if c.get(field):
                    st.write(f"{label}: {c[field]}")
            for promo in es.active_promotions(c.get("promotions")):
                st.write(f"🏷️ {promo['type']}: {promo.get('detail') or 'ver con administración'}")

    st.subheader("Capacitaciones próximas")
    sessions = [t for t in my_trainings
                if t["status"] in ("programada", "reprogramada") and today <= date.fromisoformat(t["date"]) <= horizon]
    if not sessions:
        st.caption("No hay capacitaciones en los próximos 90 días.")
    for t in sessions:
        with st.container(border=True):
            st.markdown(f"**{t['topic']}**")
            st.caption(
                f"{utils.fmt_short(t['date'])} · {float(t['hours']):g} h · {t.get('mode')} · "
                f"{t.get('audience') or '—'} · capacitador: {t.get('trainer') or 'por confirmar'}"
            )

with tab_log:
    area = st.radio("Sobre", ["campanas", "capacitaciones"], horizontal=True, key="branch_area",
                    format_func={"campanas": "Campañas", "capacitaciones": "Capacitaciones"}.get)
    # Actividades recientes y próximas: lo que la sucursal puede estar reportando.
    first, last = today - timedelta(days=60), horizon
    if area == "campanas":
        names = {c["id"]: c["name"] for c in my_campaigns
                 if date.fromisoformat(c["end_date"]) >= first and date.fromisoformat(c["start_date"]) <= last}
    else:
        names = {t["id"]: f"{t['topic']} ({utils.fmt_short(t['date'])})" for t in my_trainings
                 if first <= date.fromisoformat(t["date"]) <= last}

    with st.form("branch_log", clear_on_submit=True):
        ref_id = st.selectbox("Actividad", [None] + list(names), key=f"branch_ref_{area}",
                              format_func=lambda i: "General" if i is None else names[i])
        entry_type = st.selectbox("Tipo", list(es.LOG_TYPES), format_func=es.LOG_TYPES.get, key="branch_type")
        author = st.text_input("Tu nombre", key="branch_author")
        detail = st.text_area("Detalle", key="branch_detail")
        follow_up = st.checkbox("Necesita seguimiento", key="branch_follow")
        if st.form_submit_button("Guardar en bitácora", type="primary"):
            if not detail.strip() or not author.strip():
                st.error("Escribe tu nombre y el detalle.")
            else:
                db.create_log_entry({
                    "area": area, "ref_id": ref_id, "ref_name": names.get(ref_id),
                    "entry_date": today.isoformat(), "branch": me, "author": author.strip(),
                    "entry_type": entry_type, "detail": detail.strip(), "follow_up": follow_up,
                })
                ui.flash("Registrado en la bitácora.")
                st.rerun()

    mine = sorted((e for e in entries if e.get("branch") == me),
                  key=lambda e: (e["entry_date"], str(e.get("created_at") or "")), reverse=True)
    st.caption(f"{len(mine)} registro(s) de tu sucursal")
    for e in mine[:30]:
        with st.container(border=True):
            flag = "  · ⏳ pendiente" if e.get("follow_up") else ""
            st.markdown(f"**{es.LOG_TYPES.get(e['entry_type'], e['entry_type'])}** · {e.get('ref_name') or 'General'}{flag}")
            st.write(e["detail"])
            st.caption(f"{utils.fmt_short(e['entry_date'])} · {e.get('author') or '—'}")
