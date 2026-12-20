"""El Neto proyectado del Calendario sale del Simulador con el plan activo."""
from datetime import date


def _ev(fecha, monto, kind="expense", fid=None):
    return {"date": fecha, "amount": monto, "kind": kind, "fixed_expense_id": fid}


DEUDA = {"id": "d1", "nombre": "PR X", "saldo": 50000.0, "cuota": 5000.0, "fixed_expense_id": "fx1"}
VENTAS = [{"date": f"2026-12-{d:02d}", "amount": 10000.0} for d in range(1, 11)]
EVENTOS = [
    _ev("2026-12-15", 20000.0, "invoice"),
    _ev("2026-12-28", 5000.0, fid="fx1"),
    _ev("2027-01-28", 5000.0, fid="fx1"),
    _ev("2027-01-20", 3000.0),
]


def test_sin_plan_es_el_simulador_sin_tocar_nada():
    import utils
    r = utils.plan_projection(EVENTOS, VENTAS, [], [DEUDA], {}, 1000.0, today="2026-12-20")
    base = utils.simulation_base(EVENTOS, VENTAS, [], [DEUDA], 10000.0, 0.0, "2026-12-20", compras_nuevas={})
    esperado = utils.simulate_credit(base, [DEUDA], {}, 1000.0, 0.0)
    assert r["serie"] == esperado["serie"]
    dic = r["serie"][0]
    # Diciembre: venta del mes (10,000/día) × 12 días que faltan; todo lo pendiente del mes.
    assert dic["ventas"] == 120000.0 and dic["proveedores"] == 20000.0 and dic["otros"] == 5000.0


def test_con_plan_usa_credito_compras_nuevas_y_deudas_canceladas():
    import utils
    plan = {"sim_compras": 30000.0, "sim_credito": 50000.0, "pagos": {"d1": 50000.0},
            "prov_nuevas": {"2027-02": 12000.0}, "inversiones": []}
    r = utils.plan_projection(EVENTOS, VENTAS, [], [DEUDA], plan, 1000.0, today="2026-12-20")
    meses = {s["mes"]: s for s in r["serie"]}
    assert meses["2027-01"]["cuotas_deudas"] == 0.0          # la cancela el crédito
    assert meses["2027-02"]["prov_nuevas"] == 12000.0          # lo que dice el plan, no la meta
    assert meses["2027-03"]["prov_nuevas"] == 30000.0          # mes sin dato guardado: la meta
    assert r["venta_dia"] == 10000.0


def test_calendario_muestra_el_neto_del_plan(run_view, db):
    db.create_sim_scenario({"name": "PLAN FINAL", "data": {"sim_compras": 30000.0, "sim_credito": 0.0}})
    hoy = date.today().isoformat()
    db.create_income({"date": hoy, "amount": 5000.0, "branch": "Sucursal 1"})
    at = run_view("views/4_Calendario.py", role="admin")
    assert not at.exception
    m = {x.label: x for x in at.metric}
    assert m["📈 Neto proyectado"].value != "—"
    assert any("Según ⭐ PLAN FINAL" in c.value for c in at.caption)
