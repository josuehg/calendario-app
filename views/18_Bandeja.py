import pandas as pd
import streamlit as st

import bandeja
import utils

st.title("Reclamos y notificaciones")
st.caption("Lo que llega a las sucursales (reclamos, notificaciones, actas, resoluciones) y sus "
           "plazos de respuesta, leído de la bandeja. Para registrar o responder, abre la bandeja.")

if not bandeja.configurada():
    st.info(
        "Falta conectar la bandeja. Agrega en Railway (Variables) estos tres valores y vuelve a desplegar:\n\n"
        "- `BANDEJA_SUPABASE_URL`: la URL del proyecto de la bandeja (Supabase → Project Settings → API).\n"
        "- `BANDEJA_SUPABASE_KEY`: su clave **service_role** (misma pantalla; es secreta, no la compartas).\n"
        "- `BANDEJA_APP_URL`: la dirección web de la bandeja (opcional, para el botón «Abrir la bandeja»)."
    )
    st.stop()

_url = bandeja.url_app()
c_btn, c_upd = st.columns([1, 1])
if _url:
    c_btn.link_button("Abrir la bandeja", _url, icon=":material/open_in_new:", width="stretch")
if c_upd.button("Actualizar", icon=":material/refresh:", width="stretch"):
    bandeja._leer.clear()
    st.rerun()

try:
    data = bandeja.cargar()
except Exception as err:  # clave mala, proyecto pausado, sin red...
    st.error(f"No se pudo leer la bandeja: {err}")
    st.stop()

hoy = utils.today_lima()
docs = bandeja.documentos_pendientes(data["records"], hoy)
incs = bandeja.incidentes_abiertos(data["incidentes"])

n_venc = sum(1 for d in docs if d["nivel"] == "vencido")
n_urg = sum(1 for d in docs if d["nivel"] == "urgente")
n_sin = sum(1 for d in docs if d["nivel"] == "sin_plazo")
n_inc = sum(1 for i in incs if i.get("estado") == "pendiente")
m1, m2, m3, m4 = st.columns(4)
m1.metric("Vencidos", n_venc)
m2.metric(f"Vencen en ≤{bandeja.URGENTE_DIAS} días hábiles", n_urg)
m3.metric("Sin clasificar", n_sin, help="Llegaron pero aún no tienen tipo ni fecha límite: fíjalos en la bandeja.")
m4.metric("Incidentes sin revisar", n_inc)

if n_venc:
    st.error(f"🚨 {n_venc} documento(s) con el plazo vencido. Respóndelos cuanto antes en la bandeja.")
elif n_urg:
    st.warning(f"⏰ {n_urg} documento(s) vencen en los próximos {bandeja.URGENTE_DIAS} días hábiles.")

tab_docs, tab_inc = st.tabs([f"Documentos y reclamos ({len(docs)})", f"Incidentes ({len(incs)})"])

_ICONO = {"vencido": "🔴", "urgente": "🟠", "ok": "🟢", "sin_plazo": "⚪"}

with tab_docs:
    if not docs:
        st.success("No hay documentos pendientes. 🎉")
    else:
        sucursales = sorted({d.get("sucursal_nombre") or "—" for d in docs})
        filtro = st.multiselect("Sucursal", sucursales, key="bdj_suc", placeholder="Todas")
        filas = [d for d in docs if not filtro or (d.get("sucursal_nombre") or "—") in filtro]
        st.dataframe(pd.DataFrame([{
            "Plazo": f"{_ICONO.get(d['nivel'], '')} {d['plazo_texto']}",
            "Fecha límite": utils.fmt_short(str(d["fecha_limite"])[:10]) if d.get("fecha_limite") else "—",
            "Sucursal": d.get("sucursal_nombre") or "—",
            "Tipo": bandeja.tipo_corto(d),
            "Institución": d.get("institucion") or "—",
            "Estado": bandeja.ESTADOS.get(bandeja.estado_de(d), d.get("estado") or ""),
            "Recibido": utils.fmt_short(str(d["fecha_recepcion"])[:10]) if d.get("fecha_recepcion") else "—",
            "Expediente": d.get("nro_expediente") or "",
        } for d in filas]), hide_index=True, width="stretch")
        st.caption("Plazos en días hábiles (sin fines de semana ni feriados), igual que en la bandeja.")

with tab_inc:
    if not incs:
        st.success("No hay incidentes abiertos. 🎉")
    else:
        st.dataframe(pd.DataFrame([{
            "Estado": ("🔴 " if i.get("estado") == "pendiente" else "🟠 ") + bandeja.ESTADOS_INC.get(i.get("estado"), i.get("estado") or ""),
            "Reportado": utils.fmt_short(str(i["created_at"])[:10]) if i.get("created_at") else "—",
            "Sucursal": i.get("sucursal_nombre") or "—",
            "Tipo": str(i.get("tipo") or "—").split(" (")[0],
            "Descripción": i.get("descripcion") or "",
            "Reportado por": i.get("reportado_por") or "",
        } for i in incs]), hide_index=True, width="stretch")
