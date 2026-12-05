"""Reporte «Arqueo de cierre de caja por medio de pago» de Odoo."""
from datetime import date, datetime

import numpy as np
import pandas as pd

import arqueo

COLS = ["Cierre", "Tienda", "Sesión", "Cajero", "Medio de pago", "Apertura", "Efectivo ventas",
        "Sistema", "Declarado", "Diferencia", "Justificación", "Diferencia no justificada"]


def _reporte():
    noche = datetime(2026, 11, 5, 22, 0)
    madrugada = datetime(2026, 11, 7, 0, 30)  # turno del día 6
    filas = [
        # subtotales del reporte: sin sesión, no cuentan
        ["5 nov. 2026 (3)", None, None, None, None, 75, 100, 220, 215, -5, None, -5],
        ["    CALLE UNO 100-A (3)", None, None, None, None, 75, 100, 220, 215, -5, None, -5],
        # sistema 165 = fondo 75 + ventas 100 - gasto 10; declaró 160 (faltan 5)
        [noche, "CALLE UNO 100-A", "A/1", "ANA", "Efectivo", 75, 100, 165, 160, -5, "Sin justificar", -5],
        [noche, "CALLE UNO 100-A", "A/1", "ANA", "CULQI", 0, 0, 50, 55, 5, "Sin justificar", 5],
        [noche, "CALLE UNO 100-A", "A/1", "ANA", "YAPE AUX", 0, 0, 5, 5, 0, "Sin justificar", 0],
        [madrugada, "CALLE UNO 100-B", "B/1", "BETO", "Efectivo", 75, 200, 275, 283, 8, "Sin justificar", 8],
    ]
    return pd.DataFrame(filas, columns=COLS)


def _cierres():
    c = arqueo.leer_cierres(_reporte())
    c["local"] = "Sucursal 1"
    return c


def test_reconoce_el_reporte_y_no_el_de_pagos():
    assert arqueo.es_reporte_cierre(COLS)
    assert not arqueo.es_reporte_cierre(["Fecha", "Método de pago", "Importe", "Tienda"])


def test_leer_cierres_descarta_subtotales_y_calcula_movimientos():
    c = arqueo.leer_cierres(_reporte())
    assert len(c) == 4
    a = c.iloc[0]
    assert (a["metodo"], a["ventas"], a["movimientos"], a["diferencia"]) == ("Efectivo", 100.0, -10.0, -5.0)
    assert c.iloc[1]["metodo"] == "Culqi" and c.iloc[1]["ventas"] == 50.0 and c.iloc[1]["movimientos"] == 0
    assert c.iloc[2]["metodo"] == "Yape"


def test_cierre_de_madrugada_cuenta_como_el_dia_anterior():
    c = arqueo.leer_cierres(_reporte())
    assert c["fecha"].tolist() == [date(2026, 11, 5)] * 3 + [date(2026, 11, 6)]


def test_lee_el_excel_exportado(tmp_path):
    ruta = tmp_path / "cierres.xlsx"
    _reporte().to_excel(ruta, index=False)
    raw = arqueo.leer_crudo("cierres.xlsx", ruta.read_bytes())
    df = arqueo.con_encabezado(raw, arqueo.detectar_encabezado(raw))
    assert arqueo.es_reporte_cierre(df.columns)
    c = arqueo.leer_cierres(df)
    assert len(c) == 4 and c["ventas"].sum() == 355.0


def test_conciliacion_desde_cierres():
    odoo, efectivo, declarado = arqueo.fuentes_desde_cierres(_cierres())
    culqi = pd.DataFrame({"fecha": [date(2026, 11, 5)], "local": ["Sucursal 1"], "metodo": ["Yape"], "monto": [55.0]})
    det = arqueo.conciliar(odoo, culqi, None, efectivo, culqi_declarado=declarado).set_index("fecha")
    d5 = det.loc[date(2026, 11, 5)]
    assert d5["odoo_efectivo"] == 100.0 and d5["efectivo"] == 95.0 and d5["dif_efectivo"] == -5.0
    assert (d5["odoo_culqi"], d5["culqi_declarado"], d5["culqi"], d5["dif_culqi"]) == (50.0, 55.0, 55.0, 5.0)
    assert det.loc[date(2026, 11, 6)]["dif_efectivo"] == 8.0
    assert np.isnan(det.loc[date(2026, 11, 6)]["culqi_declarado"])


def test_tienda_ignorada_no_entra():
    c = _cierres()
    c.loc[c["tienda"] == "CALLE UNO 100-B", "local"] = None
    odoo, efectivo, _ = arqueo.fuentes_desde_cierres(c)
    assert odoo["monto"].sum() == 155.0 and len(efectivo) == 1


def test_resumen_de_cajas_no_compensa_faltantes_con_sobrantes():
    c = _cierres()
    c["cajero"] = "ANA"
    r = arqueo.resumen_cajas(c, "cajero").iloc[0]
    assert (r["sesiones"], r["faltantes"], r["sobrantes"], r["neto"], r["movimientos"]) == (2, -5.0, 8.0, 3.0, -10.0)
    assert arqueo.resumen_cajas(c[c["metodo"] == "Culqi"], "tienda").empty
