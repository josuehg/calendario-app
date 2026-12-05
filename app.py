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

st.set_page_config(page_title="Control Compras", page_icon="🗓️", layout="wide")

# Las secciones viven en views/ (no en pages/) a propósito: si la carpeta se
# llama "pages", Streamlit arma solo un menú lateral con TODAS y lo muestra
# incluso en la pantalla de login. Con views/ el único menú es el de abajo,
# que se construye después de autenticar y según el rol.
auth = utils.authenticate()

if auth["role"] == "branch":
    # La sucursal registra documentos y ve su agenda de campañas y
    # capacitaciones. Menú arriba solo con esas dos: no ve las demás secciones.
    pages = [
        st.Page("views/1_Nueva_Factura.py", title="Registrar documento", icon="🧾", default=True),
        st.Page("views/17_Mi_Agenda.py", title="Mi agenda", icon="📅"),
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
    st.sidebar.success("Acceso de marketing")
    pages = [
        st.Page("views/15_Campanas.py", title="Campañas", icon="📣", default=True),
        st.Page("views/16_Capacitaciones.py", title="Capacitaciones", icon="🎓"),
    ]
    nav = st.navigation(pages)
elif auth["role"] == "admin":
    st.sidebar.success("Acceso de administrador")
    pages = [
        st.Page("views/0_Resumen.py", title="Resumen", icon="🗓️", default=True),
        st.Page("views/1_Nueva_Factura.py", title="Registrar documento", icon="🧾"),
        st.Page("views/2_Consolidado.py", title="Facturas", icon="📋"),
        st.Page("views/8_Validacion.py", title="Validación", icon="✅"),
        st.Page("views/3_Canjear_a_Letras.py", title="Letras", icon="🔁"),
        st.Page("views/4_Calendario.py", title="Calendario", icon="📅"),
        st.Page("views/5_Presupuesto.py", title="Presupuesto", icon="📊"),
        st.Page("views/12_Simulador.py", title="Simulador", icon="🧮"),
        st.Page("views/13_Compras.py", title="Compras del día", icon="🛒"),
        st.Page("views/11_Estado_Egresos.py", title="Estado de Egresos", icon="📑"),
        st.Page("views/10_Ingresos.py", title="Ingresos", icon="💵"),
        st.Page("views/14_Arqueo.py", title="Arqueo de pagos", icon="🧾"),
        st.Page("views/7_Gastos.py", title="Gastos", icon="💸"),
        st.Page("views/9_Deudas.py", title="Deudas", icon="💰"),
        st.Page("views/15_Campanas.py", title="Campañas", icon="📣"),
        st.Page("views/16_Capacitaciones.py", title="Capacitaciones", icon="🎓"),
        st.Page("views/6_Configuracion.py", title="Configuración", icon="⚙️"),
    ]
    nav = st.navigation(pages)
else:
    st.error("Acceso no reconocido. Vuelve a ingresar.")
    st.session_state.pop("auth_role", None)
    st.stop()

nav.run()
