"""La página de arqueo de punta a punta, con archivos subidos (inventados).

AppTest no sube archivos, así que se reemplaza st.file_uploader por uno que
entrega los archivos preparados en session_state."""
import io

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from tests.conftest import ROOT


def _app():
    import io
    import runpy

    import streamlit as st

    class Subido(io.BytesIO):
        def __init__(self, nombre, datos, fid):
            super().__init__(datos)
            self.name, self.file_id = nombre, fid

    def falso(label, *args, key=None, **kwargs):
        return [Subido(n, d, f"{key}_{n}") for n, d in st.session_state["_archivos"].get(key, [])]

    original = st.file_uploader
    st.file_uploader = falso
    try:
        runpy.run_path(st.session_state["_vista"], run_name="__main__")
    finally:
        st.file_uploader = original


def _xlsx(df):
    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    return buf.getvalue()


def _culqi():
    return _xlsx(pd.DataFrame({
        "Comercio": ["Sucursal 1", "Sucursal 1"],
        "Fecha de la transaccion": ["2026-11-05", "2026-11-05"],
        "Monto VENTA": [40, 15],
        "Estado": ["abonada", "aprobada"],
        "Marca QR": ["Yape", "-"],
    }))


def _cierres():
    cols = ["Cierre", "Tienda", "Sesión", "Cajero", "Medio de pago", "Apertura", "Efectivo ventas",
            "Sistema", "Declarado", "Diferencia", "Justificación", "Diferencia no justificada"]
    filas = []
    for dia in (4, 5):  # el 4 no está en Culqi: queda fuera del periodo por defecto
        cierre = pd.Timestamp(2026, 11, dia, 22)
        filas.append([cierre, "Sucursal 1", f"S/{dia}", "ANA", "Efectivo", 75, 100, 165, 160, -5, "Sin justificar", -5])
        filas.append([cierre, "Sucursal 1", f"S/{dia}", "ANA", "CULQI", 0, 0, 50, 55, 5, "Sin justificar", 5])
    return _xlsx(pd.DataFrame(filas, columns=cols))


def _pagos():
    return _xlsx(pd.DataFrame({
        "Fecha": ["2026-11-05 10:00:00"] * 2,
        "Método de pago": ["Efectivo", "CULQI"],
        "Importe": [100, 55],
        "Tienda": ["Sucursal 1"] * 2,
    }))


@pytest.mark.parametrize("odoo", [_cierres, _pagos], ids=["cierres", "pagos"])
def test_arqueo_con_archivos(db, odoo):
    at = AppTest.from_function(_app, default_timeout=30)
    at.session_state["_vista"] = str(ROOT / "views" / "14_Arqueo.py")
    at.session_state["_archivos"] = {
        "arq_odoo_up": [("odoo.xlsx", odoo())],
        "arq_culqi_up": [("culqi.xlsx", _culqi())],
    }
    at.run()
    assert not at.exception, at.exception
    metricas = {m.label: m.value for m in at.metric}
    assert metricas["Culqi"] == "S/ 0.00" or metricas["Culqi"] == "S/ 5.00"
    assert str(at.date_input[0].value[0]) == "2026-11-05"
    if odoo is _cierres:
        assert metricas["Culqi"] == "S/ 5.00"  # Culqi 55 contra 50 de Odoo
        assert metricas["Efectivo"] == "S/ -5.00"
        assert any("Cajas" in s.value for s in at.subheader)
    else:
        assert metricas["Culqi"] == "S/ 0.00"
        assert metricas["Efectivo"] == "—"
