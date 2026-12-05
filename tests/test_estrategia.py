"""Campañas y capacitaciones: plan anual, alertas, indicadores y páginas."""
from datetime import date

import estrategia as es
from tests.conftest import click, widget

CAMP = "views/15_Campanas.py"
TRAIN = "views/16_Capacitaciones.py"
HOY = date(2027, 6, 1)


def _camp(**kw):
    base = es.campaign_template(2027)[0]
    return {**base, **kw}


def test_plan_base_cae_en_el_anio_y_fechas_moviles():
    camps = es.campaign_template(2027)
    assert all(c["start_date"].startswith("2027") and c["end_date"] >= c["start_date"] for c in camps)
    by_name = {c["name"]: c for c in camps}
    assert by_name["Día de la Madre"]["end_date"] == "2027-05-09"   # 2do domingo de mayo
    assert by_name["Día del Padre"]["end_date"] == "2027-06-20"     # 3er domingo de junio
    # Fechas propias de Arequipa.
    assert by_name["Aniversario de Arequipa"]["start_date"] <= "2027-08-15" <= by_name["Aniversario de Arequipa"]["end_date"]
    chapi = by_name["Virgen de Chapi: botiquín del peregrino"]
    assert chapi["start_date"] <= "2027-05-01" <= chapi["end_date"]
    # Año bisiesto: el verano llega hasta el 29 de febrero.
    assert es.campaign_template(2028)[0]["end_date"] == "2028-02-29"
    trainings = es.training_template(2027)
    assert len(trainings) == 17
    assert all(date.fromisoformat(t["date"]).weekday() != 6 for t in trainings)


def test_plan_base_no_duplica():
    template = es.campaign_template(2027)
    existing = [_camp(name=template[0]["name"].upper())]
    missing = es.missing_from_template(template, existing, "name", "start_date")
    assert len(missing) == len(template) - 1
    # Las de otro año no cuentan como ya programadas.
    assert len(es.missing_from_template(es.campaign_template(2028), existing, "name", "start_date")) == len(template)


def test_tareas_se_mueven_con_el_inicio_salvo_las_hechas():
    tasks = es.default_tasks(date(2027, 5, 1), date(2027, 5, 10))
    tasks[0]["done"] = True
    moved = es.shift_tasks(tasks, "2027-05-01", "2027-05-11")
    assert moved[0]["due"] == tasks[0]["due"]
    assert moved[-2]["due"] == "2027-05-11"
    assert moved[-1]["due"] == "2027-05-27"


def test_alertas():
    c = _camp(start_date="2027-05-01", end_date="2027-05-10",
              tasks=es.default_tasks("2027-05-01", "2027-05-10"))
    assert es.campaign_is_overdue(c, HOY)
    assert all(t["late"] for t in es.pending_tasks([c], HOY))
    assert es.pending_tasks([{**c, "status": "cancelada"}], HOY) == []


def test_reglas_minimas_de_promociones():
    # Las filas sugeridas no cuentan hasta completarlas.
    suggested = es.default_promotions("Comercial")
    assert "promociones: 0 de 3" in es.check_rules("Comercial", suggested)
    full = [
        {"type": "Pack o combo", "detail": "Pack mamá", "products": 6, "slow": False},
        {"type": "Descuento directo", "detail": "20 %", "products": 8, "slow": True},
        {"type": "Obsequio por compra", "detail": "Neceser", "products": 1, "slow": False},
    ]
    assert es.check_rules("Comercial", full) == []
    assert es.check_rules("Comercial", full[1:]) != []
    service = [{"type": es.PROMO_SERVICE, "detail": "Toma de presión", "products": 0, "slow": False},
               {"type": "Descuento directo", "detail": "", "products": 8, "slow": False}]
    assert es.check_rules("Salud", service) == []
    # Cada tipo sugiere filas suficientes para cumplir su propia regla.
    for kind, rule in es.PROMO_RULES.items():
        rows = es.default_promotions(kind)
        assert len(rows) >= rule["promos"] and len({r["type"] for r in rows}) >= rule["types"]
        assert rule["required"] is None or rule["required"] in {r["type"] for r in rows}


def test_indicadores_de_campanas():
    done = _camp(start_date="2027-01-01", end_date="2027-01-31", status="finalizada",
                 sales_target=1000, actual_sales=1200, actual_cost=100, budget=150)
    not_done = _camp(start_date="2027-02-01", end_date="2027-02-28", sales_target=5000)
    future = _camp(start_date="2027-12-01", end_date="2027-12-31")
    cancelled = _camp(status="cancelada", budget=999)
    k = es.campaign_kpis([done, not_done, future, cancelled], HOY)
    assert k["total"] == 3
    assert k["plan_compliance"] == 50
    # Solo se compara contra la meta de las campañas con venta registrada.
    assert k["sales_compliance"] == 120
    assert k["sales_per_sol"] == 12
    assert k["budget"] == 150
    assert es.campaign_kpis([], HOY)["plan_compliance"] is None


def test_indicadores_de_capacitacion():
    base = es.training_template(2027)[0]
    a = {**base, "status": "realizada", "hours": 2, "invited": 10, "attended": 8, "passed": 6, "avg_score": 15}
    b = {**base, "status": "realizada", "hours": 3, "invited": 0, "attended": 2, "passed": 2, "avg_score": 20}
    k = es.training_kpis([a, b], HOY)
    assert k["hours"] == 5
    assert k["person_hours"] == 22
    assert k["attendance"] == 80      # la sesión sin convocados no distorsiona
    assert k["approval"] == 80
    assert k["avg_score"] == 16


def test_avance_de_metas():
    goal = {"indicator": "attendance", "target": 80, "lower_is_better": False}
    assert es.goal_progress(goal, {"attendance": 40}) == (40, 0.5, False)
    assert es.goal_progress(goal, {"attendance": 90}) == (90, 1.0, True)
    assert es.goal_progress(goal, {"attendance": None}) == (None, 0.0, False)
    merma = {"indicator": "manual", "target": 2, "manual_value": 4, "lower_is_better": True}
    assert es.goal_progress(merma, {}) == (4, 0.5, False)


def _year(at, key, year=2027):
    return at.selectbox(key=key).set_value(year).run()


def _save(at, prefix):
    """El botón Guardar del diálogo (hay otros «Guardar…» en la página)."""
    return widget(at, prefix, "button").click().run()


def test_paginas_vacias_renderizan(run_view):
    for view in (CAMP, TRAIN):
        at = run_view(view)
        assert not at.exception, at.exception


def test_programar_plan_anual_de_campanas(run_view, db):
    at = _year(run_view(CAMP), "camp_year")
    at = click(at, "Programar plan anual base 2027")
    assert not at.exception, at.exception
    assert len(db.campaigns) == len(es.campaign_template(2027))
    assert not any("Programar plan anual" in b.label for b in at.button)


def test_programar_plan_anual_de_capacitaciones_y_metas(run_view, db):
    at = _year(run_view(TRAIN), "train_year")
    at = click(at, "Programar plan anual base 2027")
    assert not at.exception, at.exception
    assert len(db.trainings) == 17
    at = click(at, "sugerida")
    assert not at.exception, at.exception
    assert {g["indicator"] for g in db.goals} == {"plan_compliance", "attendance", "approval", "avg_score"}


def test_nueva_campana_desde_el_dialogo(run_view, db):
    at = click(run_view(CAMP), "Nueva campaña")
    widget(at, "cd_name_").set_value("Feria de salud")
    at = _save(at, "cd_save_")
    assert not at.exception, at.exception
    assert [c["name"] for c in db.campaigns] == ["Feria de salud"]
    assert len(db.campaigns[0]["tasks"]) == 7


def test_editar_campana_conserva_checklist(run_view, db):
    row = db.create_campaign(es.campaign_template(2027)[0])
    at = _year(run_view(CAMP), "camp_year")
    at = at.button(key=f"camp_open_{row['id']}").click().run()
    widget(at, "cd_owner_").set_value("Rosa")
    at = _save(at, "cd_save_")
    assert not at.exception, at.exception
    assert db.campaigns[0]["owner"] == "Rosa"
    assert db.campaigns[0]["tasks"] == row["tasks"]
    assert db.campaigns[0]["promotions"] == row["promotions"]


def test_realizada_exige_asistentes(run_view, db):
    row = db.create_training(es.training_template(2027)[0])
    at = _year(run_view(TRAIN), "train_year")
    at = at.button(key=f"train_open_{row['id']}").click().run()
    widget(at, "td_status_", "selectbox").set_value("realizada")
    at = _save(at, "td_save_")
    assert any("asistieron" in e.value for e in at.error)
    assert db.trainings[0]["status"] == "programada"


def test_bitacora_registra_y_resuelve(run_view, db):
    camp = db.create_campaign(es.campaign_template(2027)[0])
    at = _year(run_view(CAMP), "camp_year")
    at.selectbox(key="log_ref_campanas").set_value(camp["id"])
    at.text_input(key="log_author_campanas").set_value("Ana")
    at.text_area(key="log_detail_campanas").set_value("Falta material POP")
    at.checkbox(key="log_follow_campanas").check()
    at = click(at, "Guardar en bitácora")
    assert not at.exception, at.exception
    entry = db.log_entries[0]
    assert (entry["ref_id"], entry["follow_up"]) == (camp["id"], True)
    at = click(at, "Resolver")
    assert db.log_entries[0]["follow_up"] is False
