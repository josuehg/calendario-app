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
    # La sucursal solo registra documentos de compra: una sola página y sin
    # menú lateral, así no ve los nombres de las demás secciones.
    pages = [
        st.Page("views/1_Nueva_Factura.py", title="Registrar documento", icon="🧾", default=True),
    ]
    nav = st.navigation(pages, position="hidden")
elif auth["role"] == "validador":
    # Rol de solo validación (un PIN para todas las sucursales): confirma que
    # lo que llega de los proveedores ya esté registrado aquí, sin poder
    # editar, pagar ni eliminar nada.
    pages = [
        st.Page("views/8_Validacion.py", title="Validación", icon="✅", default=True),
    ]
    nav = st.navigation(pages, position="hidden")
else:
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
        st.Page("views/6_Configuracion.py", title="Configuración", icon="⚙️"),
    ]
    nav = st.navigation(pages)

nav.run()
