"""Marca visual de la 'ventana de pago' de una letra en el grid de Calendario
(día de vencimiento real + día límite de gracia), sin alterar los totales
de ningún día — es solo una referencia, no suma montos."""
from datetime import date, timedelta

from tests.conftest import click

VIEW = "views/4_Calendario.py"


def test_dia_de_vencimiento_muestra_marca_sin_sumar_monto(run_view, db):
    db.create_letra({"numero": "L-1", "monto": 500.0, "fecha_vencimiento": "2020-01-10",
                     "vendor": "Prov Letra", "branch": "Sucursal 1"})
    at = run_view(VIEW, role="admin", cal_year=2020, cal_month=1)
    assert not at.exception
    # El vencimiento real (10) debe traer la marca, pero el total de ese
    # día no debe incluir el monto (la letra "vive" en el 10+8=18).
    text = " ".join(str(m.value) for m in at.markdown)
    assert "1 letra vence" in text
    # El total del mes (KPI) no debe incluir el monto en el día de vencimiento
    # real (10) -- la letra "vive" para efectos de monto en el 10+8=18, y el
    # total del mes sigue siendo el mismo monto una sola vez.
    total_mes = next(m.value for m in at.metric if m.label == "Total del mes")
    assert total_mes == "S/ 500.00"


def test_dia_limite_muestra_marca_si_es_otro_dia_que_el_pago(run_view, db):
    db.create_letra({"numero": "L-1", "monto": 500.0, "fecha_vencimiento": "2020-01-10",
                     "vendor": "Prov Letra", "branch": "Sucursal 1"})
    at = run_view(VIEW, role="admin", cal_year=2020, cal_month=1)
    text = " ".join(str(m.value) for m in at.markdown)
    assert "1 límite de pago" in text


def test_sin_marca_de_limite_si_coincide_con_el_dia_del_pago(run_view, db):
    db.settings["letra_dias_gracia_max"] = 8
    db.create_letra({"numero": "L-1", "monto": 500.0, "fecha_vencimiento": "2020-01-10",
                     "vendor": "Prov Letra", "branch": "Sucursal 1"})
    at = run_view(VIEW, role="admin", cal_year=2020, cal_month=1, _cal_day="2020-01-18")
    assert not at.exception
    text = " ".join(str(m.value) for m in at.markdown)
    assert "1 letra vence" in text and "límite de pago" not in text
    caps = " ".join(str(c.value) for c in at.caption)
    assert "Vence: 10/01/20" in caps and "Límite de pago" not in caps


def test_seccion_atrasados_con_dias_de_atraso(run_view, db):
    hoy = date.today()
    db.create_expense({"kind": "fijo", "name": "Prestamo X", "category": "Servicios",
                       "amount": 100.0, "due_date": (hoy - timedelta(days=5)).isoformat(),
                       "status": "pendiente"})
    # Letra: sale como atrasada recién pasado el plazo máximo (10), pero los
    # días de atraso se cuentan desde el vencimiento.
    db.create_letra({"numero": "L-1", "monto": 500.0, "vendor": "Prov Letra", "branch": "Sucursal 1",
                     "fecha_vencimiento": (hoy - timedelta(days=11)).isoformat()})
    db.create_letra({"numero": "L-2", "monto": 700.0, "vendor": "Prov Al Dia", "branch": "Sucursal 1",
                     "fecha_vencimiento": (hoy - timedelta(days=3)).isoformat()})
    at = run_view(VIEW, role="admin")
    assert not at.exception
    seccion = next(e for e in at.expander if "Atrasados: 2 · S/ 600.00" in e.label)
    text = " ".join(str(m.value) for m in seccion.markdown)
    assert "5 días de atraso" in text
    assert "11 días de atraso" in text
    assert "Prov Al Dia" not in text


def test_dialogo_del_dia_muestra_dias_de_atraso(run_view, db):
    ds = (date.today() - timedelta(days=5)).isoformat()
    db.create_expense({"kind": "fijo", "name": "Prestamo X", "category": "Servicios",
                       "amount": 100.0, "due_date": ds, "status": "pendiente"})
    at = run_view(VIEW, role="admin", _cal_day=ds)
    assert not at.exception
    assert "5 días de atraso" in " ".join(str(c.value) for c in at.caption)


def test_marca_dice_de_que_letra_es_al_pasar_el_mouse(run_view, db):
    db.create_letra({"numero": "L-1", "monto": 500.0, "fecha_vencimiento": "2020-01-10",
                     "vendor": "Prov Letra", "branch": "Sucursal 1"})
    db.create_letra({"numero": "L-2", "monto": 300.0, "fecha_vencimiento": "2020-01-10",
                     "vendor": "O'Brien & Cía", "branch": "Sucursal 1"})
    at = run_view(VIEW, role="admin", cal_year=2020, cal_month=1)
    assert not at.exception
    text = " ".join(str(m.value) for m in at.markdown)
    assert "2 letras vencen" in text
    # Un pergamino por letra, cada uno con su propio detalle.
    assert ">🧾</span><span" in text
    assert "title='Vence: Prov Letra · Letra L-1 · S/ 500.00'" in text
    assert "Vence: Prov Letra · Letra L-1 · S/ 500.00" in text
    # Un apóstrofe sin escapar cerraría el atributo title antes de tiempo.
    assert "Vence: O&#x27;Brien &amp; Cía · Letra L-2 · S/ 300.00" in text
    assert "Límite de pago: Prov Letra · Letra L-1 · S/ 500.00" in text


def test_dia_dialogo_muestra_vence_y_limite(run_view, db):
    db.create_letra({"numero": "L-1", "monto": 500.0, "fecha_vencimiento": "2020-01-10",
                     "vendor": "Prov Letra", "branch": "Sucursal 1"})
    at = run_view(VIEW, role="admin", cal_year=2020, cal_month=1, _cal_day="2020-01-18")
    assert not at.exception
    caps = " ".join(str(c.value) for c in at.caption)
    assert "Vence: 10/01/20" in caps
    assert "Límite de pago: 20/01/20" in caps


def test_marca_respeta_filtro_de_tipo(run_view, db):
    db.create_invoice({
        "branch": "Sucursal 1", "vendor": "Prov A", "invoice_number": "F-1",
        "document_type": "Factura", "doc_type": "credito", "term_days": 30, "amount": 100.0,
        "issue_date": "2020-01-01", "due_date": "2020-01-10", "status": "pendiente",
    })
    at = run_view(VIEW, role="admin", cal_year=2020, cal_month=1)
    for sb in at.selectbox:
        if sb.key == "cal_f_tipo":
            sb.set_value("Facturas a crédito").run()
            break
    text = " ".join(str(m.value) for m in at.markdown)
    assert "letra vence" not in text and "límite de pago" not in text


def test_cajas_del_mismo_alto_segun_el_dia_mas_cargado(run_view, db):
    """Todas las cajas del mes miden lo mismo: el alto del día más cargado."""
    import re
    from datetime import date
    hoy = date.today()
    db.create_invoice({"vendor": "Lab", "invoice_number": "F1", "branch": "Sucursal 1", "amount": 100.0,
                       "issue_date": hoy.isoformat(), "due_date": hoy.isoformat(), "doc_type": "credito",
                       "status": "pendiente"})
    at = run_view("views/4_Calendario.py", role="admin")
    assert not at.exception
    altos = {int(h) for md in at.markdown for h in re.findall(r"height:(\d+)px;overflow-y:auto", md.value)}
    assert len(altos) == 1
    con_pagos = altos.pop()
    assert con_pagos > 70
