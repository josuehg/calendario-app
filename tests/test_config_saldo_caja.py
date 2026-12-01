"""Caja de partida: se corrige en el Simulador (✏️ Corregir caja), ya no en
Configuración. Desde ese punto la app suma ventas y resta pagos registrados."""
from datetime import date, timedelta

from tests.conftest import click

SIM = "views/12_Simulador.py"


def _con_deuda(db):
    db.create_debt({"creditor": "Sra China", "debt_type": "informal", "principal": 30000.0, "balance": 30000.0,
                    "monthly_payment": 3000.0, "active": True})


def test_configuracion_ya_no_tiene_saldo_inicial(run_view, db):
    at = run_view("views/6_Configuracion.py", role="admin")
    assert not at.exception
    assert not any(n.key == "cfg_saldo_inicial" for n in at.number_input)


def test_corregir_caja_desde_el_simulador(run_view, db):
    _con_deuda(db)
    hoy = date.today().isoformat()
    at = run_view(SIM, role="admin")
    next(n for n in at.number_input if n.key == "sim_credito").set_value(237000.0).run()
    next(n for n in at.number_input if n.key == "sim_cc_banco").set_value(300000.0)
    next(n for n in at.number_input if n.key == "sim_cc_bcp").set_value(20000.0)
    at = click(at, "Guardar caja")
    assert not at.exception
    # Se guarda la caja REAL; el crédito ya depositado se anota aparte y el plan lo resta.
    assert db.settings["caja_saldo_inicial"] == 280000.0
    assert db.settings["caja_credito_incluido"] == 237000.0
    assert db.settings["caja_saldo_inicial_fecha"] == hoy  # por defecto, hoy
    assert next(n for n in at.number_input if n.key == "sim_caja").value == 43000.0
    assert any("Caja real corregida" in s.value for s in at.success)

    # Lo que se registre después de esa fecha se suma solo (aquí, con fecha de mañana).
    import utils
    manana = (date.today() + timedelta(days=1)).isoformat()
    db.create_income({"branch": "Sucursal 1", "date": manana, "amount": 5000.0})
    caja = utils.compute_cash_balance([], [], [], db.list_incomes(), saldo_inicial=280000.0, saldo_inicial_fecha=hoy)
    assert caja["saldo_actual"] == 285000.0


def test_corregir_caja_sin_credito_en_banco(run_view, db):
    _con_deuda(db)
    at = run_view(SIM, role="admin")
    next(n for n in at.number_input if n.key == "sim_cc_banco").set_value(50000.0)
    next(c for c in at.checkbox if c.key == "sim_cc_cred").uncheck()
    at = click(at, "Guardar caja")
    assert db.settings["caja_saldo_inicial"] == 50000.0
    assert db.settings["caja_credito_incluido"] == 0.0



def test_vista_previa_avisa_lo_que_se_restaria(run_view, db):
    _con_deuda(db)
    hoy = date.today().isoformat()
    ayer = (date.today() - timedelta(days=1)).isoformat()
    db.create_expense({"name": "Luz", "kind": "variable", "category": "Servicios", "branch": "General",
                       "amount": 3000.0, "due_date": hoy, "status": "pagado", "paid_at": hoy})
    at = run_view(SIM, role="admin")
    next(n for n in at.number_input if n.key == "sim_cc_banco").set_value(100000.0)
    next(d for d in at.date_input if d.key == "sim_cc_fecha").set_value(date.fromisoformat(ayer)).run()
    assert not at.exception
    assert any("S/ -3,000.00" in i.value and "S/ 97,000.00" in i.value for i in at.info)
    # Con la fecha de hoy no se resta nada.
    next(d for d in at.date_input if d.key == "sim_cc_fecha").set_value(date.today()).run()
    assert not any("S/ -3,000.00" in i.value for i in at.info)
    assert any("S/ 100,000.00" in c.value for c in at.caption)
