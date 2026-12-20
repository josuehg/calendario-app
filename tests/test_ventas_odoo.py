"""Cargar la venta por día desde el archivo de Odoo (Tablero Gerencial)."""
import pytest

CSV = (
    '\ufeff"Día";"Tickets";"Unidades";"Venta";"Ticket prom.";"Margen";"Margen %";"% del total"\n'
    '"Mar 01/12";293;1564;3557,47;12,14;1216,59;40,35;5,01\n'
    '"Mié 02/12";347;1874;4431,2;12,77;1776,01;47,24;6,25\n'
    '"Jue 03/12";307;1711;3727,68;12,14;1246,18;39,45;5,25\n'
    '"Total";947;5149;11716,35;12,3;4238,78;42,3;100\n'
).encode("utf-8")


def test_lee_el_csv_de_odoo():
    import ventas
    filas = ventas.leer_venta_por_dia("Venta del mes.csv", CSV, "2026-12-20")
    assert filas == [
        {"date": "2026-12-01", "amount": 3557.47},
        {"date": "2026-12-02", "amount": 4431.2},
        {"date": "2026-12-03", "amount": 3727.68},
    ]


def test_dias_sin_anio_que_aun_no_llegan_son_del_anio_pasado_y_futuros_no():
    import ventas
    filas = ventas.leer_venta_por_dia("v.csv", CSV, "2027-01-05")
    assert filas[0]["date"] == "2026-12-01"
    assert ventas.leer_venta_por_dia("v.csv", CSV, "2026-12-02")[-1]["date"] == "2026-12-02"


def test_lee_excel(tmp_path):
    import pandas as pd

    import ventas
    ruta = tmp_path / "v.xlsx"
    pd.DataFrame({"Día": ["Mar 01/12", "Total"], "Venta": [3557.47, 3557.47],
                  "Venta sin IGV": [3014.8, 3014.8]}).to_excel(ruta, index=False)
    assert ventas.leer_venta_por_dia("v.xlsx", ruta.read_bytes(), "2026-12-20") == [
        {"date": "2026-12-01", "amount": 3557.47}]


def test_otro_archivo_avisa():
    import ventas
    with pytest.raises(ValueError):
        ventas.leer_venta_por_dia("x.csv", b"a;b\n1;2\n", "2026-12-20")


def test_plan_nuevo_corrige_igual_varios():
    import ventas
    incomes = [
        {"id": "a", "branch": "ZOLEZZI A", "date": "2026-12-02", "amount": 4000.0},
        {"id": "b", "branch": "ZOLEZZI A", "date": "2026-12-03", "amount": 3727.68},
        {"id": "c", "branch": "ZOLEZZI A", "date": "2026-12-04", "amount": 1.0},
        {"id": "d", "branch": "ZOLEZZI A", "date": "2026-12-04", "amount": 2.0},
        {"id": "e", "branch": "COLON", "date": "2026-12-01", "amount": 9.0},
    ]
    filas = [{"date": f"2026-12-0{d}", "amount": 3727.68} for d in (1, 2, 3, 4)]
    plan = ventas.plan_de_carga(filas, incomes, "ZOLEZZI A")
    assert [p["accion"] for p in plan] == ["nuevo", "corrige", "igual", "varios"]
    assert plan[1]["income_id"] == "a"


def test_pagina_ingresos_carga_el_archivo(run_view, db):
    from streamlit.testing.v1 import AppTest  # noqa: F401
    db.create_income({"branch": "Sucursal 1", "date": "2026-12-02", "amount": 4000.0})
    at = run_view("views/10_Ingresos.py", role="admin")
    assert not at.exception
    assert any("Cargar desde Odoo" in e.label for e in at.expander)


SUC = ["COLON", "FAUCETTE", "FERRER 213", "FERRER 217", "ZOLEZZI A", "ZOLEZZI B"]


@pytest.mark.parametrize("nombre,esperada", [
    ("COLON.xlsx", "COLON"), ("COLON A4.csv", "COLON"), ("Venta COLON.xlsx", "COLON"),
    ("FAUCETTEA50-A.xlsx", "FAUCETTE"), ("faucette.csv", "FAUCETTE"),
    ("FERRER213.xlsx", "FERRER 213"), ("Ferrer 217.xlsx", "FERRER 217"),
    ("ZOLEZZI 305-A.xlsx", "ZOLEZZI A"), ("ZOLEZZI 305-B.csv", "ZOLEZZI B"), ("zolezzi b.xlsx", "ZOLEZZI B"),
    ("Venta del mes.xlsx", None), ("FERRER.xlsx", None),
])
def test_farmacia_por_nombre_de_archivo(nombre, esperada):
    import ventas
    assert ventas.farmacia_del_nombre(nombre, SUC) == esperada


def test_archivos_de_la_misma_farmacia_se_suman():
    import ventas
    out = ventas.juntar_por_farmacia([
        ("FAUCETTE", [{"date": "2026-12-01", "amount": 100.0}, {"date": "2026-12-02", "amount": 50.0}]),
        ("FAUCETTE", [{"date": "2026-12-01", "amount": 20.5}]),
        ("COLON", [{"date": "2026-12-01", "amount": 7.0}]),
    ])
    assert out == {"FAUCETTE": [{"date": "2026-12-01", "amount": 120.5}, {"date": "2026-12-02", "amount": 50.0}],
                   "COLON": [{"date": "2026-12-01", "amount": 7.0}]}


def test_farmacia_por_montos_ya_registrados():
    import ventas
    inc = [
        {"branch": "COLON", "date": "2026-12-01", "amount": 573.3},
        {"branch": "COLON", "date": "2026-12-02", "amount": 586.1},
        {"branch": "ZOLEZZI A", "date": "2026-12-02", "amount": 1733.0},
        {"branch": "ZOLEZZI A", "date": "2026-12-03", "amount": 1516.5},
        {"branch": "ZOLEZZI A", "date": "2026-12-04", "amount": 1377.5},
        {"branch": "ZOLEZZI B", "date": "2026-12-02", "amount": 2247.1},
        {"branch": "ZOLEZZI B", "date": "2026-12-03", "amount": 2225.81},
        {"branch": "ZOLEZZI B", "date": "2026-12-04", "amount": 2000.7},
    ]
    def f(*m):
        return [{"date": f"2026-12-0{i + 1}", "amount": x} for i, x in enumerate(m)]
    assert ventas.farmacia_por_montos(f(573.3, 586.1, 700.0), inc, SUC) == "COLON"
    assert ventas.farmacia_por_montos(f(1410.44, 2125.9, 1490.0, 1380.0), inc, SUC) == "ZOLEZZI A"
    assert ventas.farmacia_por_montos(f(2147.03, 2305.3, 2210.0, 2050.0), inc, SUC) == "ZOLEZZI B"
    # El de todos los locales juntos no se parece a ninguna: no se adivina.
    assert ventas.farmacia_por_montos(f(6811.99, 7230.44, 6900.0, 6500.0), inc, SUC) is None
    # Sin días para comparar, tampoco.
    assert ventas.farmacia_por_montos([{"date": "2026-11-01", "amount": 5.0}], inc, SUC) is None
