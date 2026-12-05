"""Lógica del arqueo: lectura de archivos, limpieza de valores y conciliación."""
from datetime import date

import numpy as np
import pandas as pd
import pytest

import arqueo

SUC = ["Sucursal 1", "Sucursal 2", "Sucursal 3"]


def d(dia):
    return date(2026, 11, dia)


# ---------- valores ----------

@pytest.mark.parametrize("texto,esperado", [
    ("S/ 1,234.50", 1234.50),
    ("1.234,50", 1234.50),
    ("1234,5", 1234.5),
    ("1,234", 1234.0),
    ("(25.00)", -25.0),
    ("-10.5", -10.5),
    ("1.234.567", 1234567.0),
    (15, 15.0),
    (12.5, 12.5),
])
def test_a_monto(texto, esperado):
    assert arqueo.a_monto(texto) == esperado


@pytest.mark.parametrize("texto", ["", "abc", None, "S/"])
def test_a_monto_invalido(texto):
    assert np.isnan(arqueo.a_monto(texto))


@pytest.mark.parametrize("valor,esperado", [
    ("05/11/2026", d(5)),
    ("05/11/2026 14:30:00", d(5)),
    ("2026-11-05", d(5)),
    ("2026-11-05 21:00:00", d(5)),
    (pd.Timestamp("2026-11-05 10:00"), d(5)),
    ("5 nov 2026", d(5)),
    ("5 ene 2026", date(2026, 1, 5)),
    (46331, date(2026, 11, 5)),  # serie de Excel
])
def test_a_fecha(valor, esperado):
    assert arqueo.a_fecha(valor) == esperado


def test_a_fecha_utc_pasa_a_hora_de_lima():
    # 01:00 UTC del 6 es la noche del 5 en Lima (UTC-5)
    assert arqueo.a_fecha("2026-11-06T01:00:00Z") == d(5)
    assert arqueo.a_fecha("2026-11-06T01:00:00+00:00") == d(5)


@pytest.mark.parametrize("valor", [None, "", "no es fecha", float("nan")])
def test_a_fecha_invalida(valor):
    assert arqueo.a_fecha(valor) is None


def test_clasificar_metodo():
    assert arqueo.clasificar_metodo("Efectivo") == "Efectivo"
    assert arqueo.clasificar_metodo("Caja chica") == "Efectivo"
    assert arqueo.clasificar_metodo("Tarjeta Visa/Mastercard") == "Culqi"
    assert arqueo.clasificar_metodo("Tarjeta") == "Culqi"
    assert arqueo.clasificar_metodo("YAPE") == "Yape"
    assert arqueo.clasificar_metodo("Transferencia") == "Otros"


def test_adivinar_local():
    assert arqueo.adivinar_local("SUCURSAL 2", SUC) == "Sucursal 2"
    assert arqueo.adivinar_local("Mi Tienda - Sucursal 3 (POS)", SUC) == "Sucursal 3"
    assert arqueo.adivinar_local("Almacén central", SUC) is None
    assert arqueo.adivinar_local("", SUC) is None
    # nombres distintos pero con el mismo número al final
    assert arqueo.adivinar_local("TIENDA DEMO 3", SUC) == "Sucursal 3"
    assert arqueo.adivinar_local("TIENDA DEMO 5", SUC) is None  # no hay Sucursal 5
    assert arqueo.adivinar_local("TIENDA DEMO", SUC) is None  # sin número: se elige a mano


# ---------- lectura ----------

def test_csv_con_filas_de_titulo_y_punto_y_coma():
    texto = "Reporte de ventas\nGenerado 05/11/2026\n\nFecha;Local;Método;Monto\n05/11/2026;Sucursal 1;Efectivo;100,50\n05/11/2026;Sucursal 1;Yape;20\n"
    raw = arqueo.leer_crudo("odoo.csv", texto.encode("utf-8"))
    fila = arqueo.detectar_encabezado(raw)
    df = arqueo.con_encabezado(raw, fila)
    assert list(df.columns) == ["Fecha", "Local", "Método", "Monto"]
    assert len(df) == 2


def test_csv_latin1_y_columnas_repetidas():
    texto = "Fecha,Monto,Monto\n05/11/2026,10,20\n"
    raw = arqueo.leer_crudo("x.csv", texto.encode("cp1252"))
    df = arqueo.con_encabezado(raw, 0)
    assert list(df.columns) == ["Fecha", "Monto", "Monto (2)"]


def test_excel_roundtrip(tmp_path):
    p = tmp_path / "x.xlsx"
    pd.DataFrame({"Fecha": [pd.Timestamp("2026-11-05")], "Monto": [10.5]}).to_excel(p, index=False)
    datos = p.read_bytes()
    assert arqueo.hojas("x.xlsx", datos) == ["Sheet1"]
    df = arqueo.con_encabezado(arqueo.leer_crudo("x.xlsx", datos), 0)
    assert arqueo.a_fecha(df["Fecha"][0]) == d(5)
    assert arqueo.a_monto(df["Monto"][0]) == 10.5


def test_adivinar_columna():
    cols = ["Fecha de creación", "Punto de venta", "Método de pago", "Importe"]
    assert arqueo.adivinar_columna(cols, arqueo.PISTAS_FECHA) == "Fecha de creación"
    assert arqueo.adivinar_columna(cols, arqueo.PISTAS_LOCAL) == "Punto de venta"
    assert arqueo.adivinar_columna(cols, arqueo.PISTAS_METODO) == "Método de pago"
    assert arqueo.adivinar_columna(cols, arqueo.PISTAS_MONTO) == "Importe"


# ---------- normalizar ----------

def test_normalizar_odoo_con_metodo_y_local():
    df = pd.DataFrame({
        "Fecha": ["05/11/2026", "05/11/2026", "06/11/2026", "xx", "06/11/2026"],
        "Local": ["S1", "S1", "S2", "S1", "OTRO"],
        "Pago": ["Efectivo", "Visa", "Yape", "Efectivo", "Efectivo"],
        "Monto": ["100", "50.5", "20", "9", "7"],
    })
    out, info = arqueo.normalizar(
        df, "Fecha", "Monto", col_local="Local", mapa_local={"S1": "Sucursal 1", "S2": "Sucursal 2"},
        col_metodo="Pago", mapa_metodo={"Efectivo": "Efectivo", "Visa": "Culqi", "Yape": "Yape"},
    )
    assert out[["fecha", "local", "metodo", "monto"]].values.tolist() == [
        [d(5), "Sucursal 1", "Efectivo", 100.0],
        [d(5), "Sucursal 1", "Culqi", 50.5],
        [d(6), "Sucursal 2", "Yape", 20.0],
    ]
    assert info["sin_fecha_o_monto"] == 1 and info["local_ignorado"] == 1 and info["validas"] == 3


def test_normalizar_estado_centimos_y_local_fijo():
    df = pd.DataFrame({
        "f": ["2026-11-05"] * 3,
        "m": [1500, 2000, 999],
        "estado": ["Exitoso", "Fallido", "exitoso"],
    })
    out, info = arqueo.normalizar(
        df, "f", "m", local_fijo="Sucursal 1", col_estado="estado",
        estados_validos=["Exitoso", "exitoso"], centimos=True,
    )
    assert out["monto"].tolist() == [15.0, 9.99]
    assert info["estado_excluido"] == 1
    assert set(out["local"]) == {"Sucursal 1"}


def test_estados_exitosos():
    assert arqueo.estados_exitosos(["Exitoso", "Fallido", "Capturado", "Rechazado"]) == ["Exitoso", "Capturado"]


# ---------- conciliar ----------



def _fuente(filas):
    return pd.DataFrame(filas, columns=["fecha", "local", "metodo", "monto"])


def _odoo():
    return _fuente([
        (d(5), "Sucursal 1", "Efectivo", 100.0),
        (d(5), "Sucursal 1", "Efectivo", 50.0),
        (d(5), "Sucursal 1", "Culqi", 200.0),
        (d(5), "Sucursal 1", "Yape", 80.0),
        (d(5), "Sucursal 2", "Culqi", 300.0),
        (d(5), "Sucursal 2", "Otros", 10.0),
    ])


def test_conciliar_cuadra_y_diferencias():
    culqi = _fuente([(d(5), "Sucursal 1", "", 200.0), (d(5), "Sucursal 2", "", 290.0)])
    yape = _fuente([(d(5), "Sucursal 1", "", 80.0)])
    efec = _fuente([(d(5), "Sucursal 1", "", 145.0)])
    det = arqueo.conciliar(_odoo(), culqi, yape, efec, tolerancia=0.5).set_index("local")

    s1 = det.loc["Sucursal 1"]
    assert s1["odoo_efectivo"] == 150.0 and s1["efectivo"] == 145.0 and s1["dif_efectivo"] == -5.0
    assert s1["dif_culqi"] == 0 and s1["dif_yape"] == 0
    assert s1["estado"] == "Diferencia"
    assert s1["odoo_total"] == 430.0

    s2 = det.loc["Sucursal 2"]
    assert s2["dif_culqi"] == -10.0
    assert s2["odoo_otros"] == 10.0
    # Yape directo cargado pero sin movimientos ese día = 0, así que no hay diferencia
    assert s2["yape"] == 0 and s2["dif_yape"] == 0
    # efectivo sin contar sigue vacío, no es cero
    assert np.isnan(s2["efectivo"]) and np.isnan(s2["dif_efectivo"])
    assert s2["estado"] == "Diferencia"


def test_tolerancia_absorbe_redondeos():
    culqi = _fuente([(d(5), "Sucursal 1", "", 200.30), (d(5), "Sucursal 2", "", 300.0)])
    det = arqueo.conciliar(_odoo(), culqi, tolerancia=0.50)
    assert set(det["estado"]) == {"Cuadra"}
    det = arqueo.conciliar(_odoo(), culqi, tolerancia=0.10)
    assert det.set_index("local").loc["Sucursal 1", "estado"] == "Diferencia"


def test_fuente_no_cargada_queda_vacia_no_cero():
    det = arqueo.conciliar(_odoo(), culqi=None, yape=None, efectivo=None)
    cols = ["culqi", "culqi_tarjeta", "yape", "efectivo", "dif_culqi", "dif_yape", "dif_efectivo"]
    assert det[cols].isna().all().all()
    assert set(det["estado"]) == {"Sin datos"}


def test_cobro_sin_venta_en_odoo_aparece_como_sobrante():
    culqi = _fuente([(d(7), "Sucursal 3", "", 55.0)])
    det = arqueo.conciliar(_odoo(), culqi)
    fila = det[det["local"] == "Sucursal 3"].iloc[0]
    assert fila["fecha"] == d(7)
    assert fila["odoo_culqi"] == 0 and fila["dif_culqi"] == 55.0
    assert fila["estado"] == "Diferencia"


def test_conciliar_vacio():
    det = arqueo.conciliar(_fuente([]))
    assert det.empty and list(det.columns) == arqueo.COLUMNAS_DETALLE


def test_resumen_por_local_con_total():
    culqi = _fuente([(d(5), "Sucursal 1", "", 190.0), (d(5), "Sucursal 2", "", 290.0)])
    efec = _fuente([(d(5), "Sucursal 1", "", 150.0)])
    det = arqueo.conciliar(_odoo(), culqi, None, efec)
    res = arqueo.resumen_por_local(det).set_index("local")
    assert res.loc["Sucursal 1", "dif_culqi"] == -10.0
    assert res.loc["TOTAL", "dif_culqi"] == -20.0
    assert res.loc["TOTAL", "dias"] == 2 and res.loc["TOTAL", "dias_con_diferencia"] == 2
    # Yape directo no se cargó: sigue vacío en el resumen
    assert np.isnan(res.loc["TOTAL", "dif_yape"])
    # efectivo solo contado en el local 1
    assert res.loc["TOTAL", "efectivo"] == 150.0


def test_culqi_se_compara_en_total_y_el_yape_qr_no_se_mezcla_con_el_yape_directo():
    # Odoo registra todo lo de Culqi (tarjeta + Yape QR + Plin) como CULQI
    odoo = _fuente([
        (d(5), "Sucursal 1", "Culqi", 280.0),
        (d(5), "Sucursal 1", "Yape", 30.0),  # YAPE AUX: Yape directo
    ])
    culqi = _fuente([
        (d(5), "Sucursal 1", "Tarjeta", 200.0),
        (d(5), "Sucursal 1", "Yape", 50.0),
        (d(5), "Sucursal 1", "Otros", 30.0),
    ])
    yape_app = _fuente([(d(5), "Sucursal 1", "", 30.0)])
    s1 = arqueo.conciliar(odoo, culqi, yape_app).iloc[0]
    assert s1["culqi"] == 280.0 and s1["dif_culqi"] == 0
    assert (s1["culqi_tarjeta"], s1["culqi_yape"], s1["culqi_otros"]) == (200.0, 50.0, 30.0)
    assert s1["yape"] == 30.0 and s1["dif_yape"] == 0
    assert s1["estado"] == "Cuadra"

    # Si el Yape directo falta en la app, queda como faltante; lo de Culqi no lo tapa
    s1 = arqueo.conciliar(odoo, culqi, _fuente([])).iloc[0]
    assert s1["dif_yape"] == -30.0 and s1["dif_culqi"] == 0


def test_clasificar_metodo_culqi():
    assert arqueo.clasificar_metodo_culqi("-") == "Tarjeta"
    assert arqueo.clasificar_metodo_culqi("") == "Tarjeta"
    assert arqueo.clasificar_metodo_culqi("Yape") == "Yape"
    assert arqueo.clasificar_metodo_culqi("Plin") == "Otros"
    assert arqueo.clasificar_metodo_culqi("Otros") == "Otros"


def test_export_culqipanel_real_de_punta_a_punta(tmp_path):
    """Imita las columnas del Excel «Ventas» de CulquiPanel (Reporte)."""
    filas = [
        # Comercio, Producto, ID Venta, Fecha, Hora, Monto VENTA, Estado, Marca QR
        ("TIENDA DEMO", "QR Culqi", "a1", "2026-11-30", "22:02:02", 18, "abonada", "Yape"),
        ("TIENDA DEMO", "CulqiFull", "a2", "2026-11-30", "09:53:10", 2.8, "abonada", "-"),
        ("TIENDA DEMO 5", "QR Culqi", "a3", "2026-11-30", "22:01:50", 4.5, "aprobada", "Yape"),
        ("TIENDA DEMO 5", "CulqiFull", "a4", "2026-11-30", "10:00:00", 99, "rechazada", "-"),
        ("TIENDA DEMO 5", "CulqiFull", "a5", "2026-11-30", "11:00:00", 7, "abonada", "Plin"),
    ]
    cols = ["Empresa", "Comercio", "Producto", "ID Venta", "Fecha de la transaccion", "Hora de la transaccion",
            "Monto VENTA", "Venta Final", "Estado", "Marca QR", "Tipo de Pago", "Fecha expiracion PE", "Monto Propina"]
    df = pd.DataFrame(
        [["EMPRESA DEMO", c, p, i, f, h, m, m, e, q, "Total", "-", 0] for c, p, i, f, h, m, e, q in filas],
        columns=cols,
    )
    ruta = tmp_path / "ventas.xlsx"
    df.to_excel(ruta, sheet_name="Reporte", index=False)

    datos = ruta.read_bytes()
    raw = arqueo.leer_crudo("ventas.xlsx", datos)
    df = arqueo.con_encabezado(raw, arqueo.detectar_encabezado(raw))
    cols = list(df.columns)
    # La detección automática acierta con el export real
    assert arqueo.adivinar_columna(cols, arqueo.PISTAS_FECHA) == "Fecha de la transaccion"
    assert arqueo.adivinar_columna(cols, arqueo.PISTAS_MONTO) == "Monto VENTA"
    assert arqueo.adivinar_columna(cols, arqueo.PISTAS_LOCAL) == "Comercio"
    assert arqueo.adivinar_columna(cols, arqueo.PISTAS_ESTADO) == "Estado"
    assert arqueo.adivinar_columna(cols, arqueo.PISTAS_METODO_CULQI) == "Marca QR"
    estados = sorted(df["Estado"].unique())
    assert arqueo.estados_exitosos(estados) == ["abonada", "aprobada"]

    out, info = arqueo.normalizar(
        df, "Fecha de la transaccion", "Monto VENTA",
        col_local="Comercio",
        mapa_local={"TIENDA DEMO": "Sucursal 1", "TIENDA DEMO 5": "Sucursal 5"},
        col_metodo="Marca QR", clasificador=arqueo.clasificar_metodo_culqi,
        col_estado="Estado", estados_validos=["abonada", "aprobada"],
    )
    assert info["estado_excluido"] == 1 and info["validas"] == 4
    por = out.groupby(["local", "metodo"])["monto"].sum().to_dict()
    assert por == {
        ("Sucursal 1", "Yape"): 18.0, ("Sucursal 1", "Tarjeta"): 2.8,
        ("Sucursal 5", "Yape"): 4.5, ("Sucursal 5", "Otros"): 7.0,
    }
