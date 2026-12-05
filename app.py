import os
import time

# Hora de Perú para TODA la app: el servidor (Railway) corre en UTC, y desde las
# 7 pm de Perú date.today() ya daba el día siguiente (pagos marcados con fecha
# de mañana, el formulario de ventas abriendo en mañana, etc.). "<-05>5" es
# UTC-5 fijo, sin horario de verano; no depende de que el servidor tenga la
# base de zonas horarias instalada.
os.environ["TZ"] = "<-05>5"
if hasattr(time, "tzset"):  # no existe en Windows (solo para correr la app local)
    time.tzset()

import streamlit as st  # noqa: E402
import utils  # noqa: E402

APP_NAME = "FarmaRetCtrl"
st.set_page_config(page_title=APP_NAME, page_icon="assets/icono.svg", layout="wide")
# Logo arriba del menú lateral (y en la barra cuando el menú está cerrado).
st.logo("assets/logo.svg", icon_image="assets/icono.svg")

# Las secciones viven en views/ (no en pages/) a propósito: si la carpeta se
# llama "pages", Streamlit arma solo un menú lateral con TODAS y lo muestra
# incluso en la pantalla de login. Con views/ el único menú es el de abajo,
# que se construye después de autenticar y según el rol.
auth = utils.authenticate()

if auth["role"] == "branch":
    # La sucursal registra documentos y ve su agenda de campañas y
    # capacitaciones. Menú arriba solo con esas dos: no ve las demás secciones.
    pages = [
        st.Page("views/1_Nueva_Factura.py", title="Registrar documento", icon=":material/note_add:", default=True),
        st.Page("views/17_Mi_Agenda.py", title="Mi agenda", icon=":material/event:"),
    ]
    nav = st.navigation(pages, position="top")
elif auth["role"] == "validador":
    # Rol de solo validación (un PIN para todas las sucursales): confirma que
    # lo que llega de los proveedores ya esté registrado aquí, sin poder
    # editar, pagar ni eliminar nada.
    pages = [
        st.Page("views/8_Validacion.py", title="Validación", icon="✅", default=True),
    ]
    nav = st.navigation(pages, position="hidden")
elif auth["role"] == "marketing":
    # Un PIN propio para quien maneja campañas: nada de finanzas.
    st.sidebar.caption("👤 Marketing")
    pages = [
        st.Page("views/15_Campanas.py", title="Campañas", icon=":material/campaign:", default=True),
        st.Page("views/16_Capacitaciones.py", title="Capacitaciones", icon=":material/school:"),
    ]
    nav = st.navigation(pages)
elif auth["role"] == "admin":
    st.sidebar.caption("👤 Administrador")
    # Menú por áreas (cada sección con su título en el menú lateral).
    pages = {
        "Inicio": [
            st.Page("views/0_Resumen.py", title="Resumen", icon=":material/dashboard:", default=True),
        ],
        "Compras": [
            st.Page("views/1_Nueva_Factura.py", title="Registrar documento", icon=":material/note_add:"),
            st.Page("views/2_Consolidado.py", title="Facturas", icon=":material/receipt_long:"),
            st.Page("views/8_Validacion.py", title="Validación", icon=":material/fact_check:"),
            st.Page("views/3_Canjear_a_Letras.py", title="Letras", icon=":material/swap_horiz:"),
            st.Page("views/13_Compras.py", title="Compras del día", icon=":material/shopping_cart:"),
        ],
        "Caja y pagos": [
            st.Page("views/4_Calendario.py", title="Calendario", icon=":material/calendar_month:"),
            st.Page("views/5_Presupuesto.py", title="Presupuesto", icon=":material/account_balance_wallet:"),
            st.Page("views/10_Ingresos.py", title="Ventas e ingresos", icon=":material/point_of_sale:"),
            st.Page("views/14_Arqueo.py", title="Arqueo de pagos", icon=":material/rule:"),
            st.Page("views/7_Gastos.py", title="Gastos", icon=":material/payments:"),
            st.Page("views/9_Deudas.py", title="Deudas", icon=":material/credit_card:"),
        ],
        "Finanzas": [
            st.Page("views/12_Simulador.py", title="Simulador", icon=":material/trending_up:"),
            st.Page("views/11_Estado_Egresos.py", title="Estado de Egresos", icon=":material/summarize:"),
        ],
        "Sucursales": [
            st.Page("views/18_Bandeja.py", title="Reclamos y notificaciones", icon=":material/gavel:"),
        ],
        "Equipo y marketing": [
            st.Page("views/15_Campanas.py", title="Campañas", icon=":material/campaign:"),
            st.Page("views/16_Capacitaciones.py", title="Capacitaciones", icon=":material/school:"),
        ],
        "Ajustes": [
            st.Page("views/6_Configuracion.py", title="Configuración", icon=":material/settings:"),
        ],
    }
    nav = st.navigation(pages)
else:
    st.error("Acceso no reconocido. Vuelve a ingresar.")
    st.session_state.pop("auth_role", None)
    st.stop()

nav.run()
