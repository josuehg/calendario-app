"""Quién ve qué en Campañas y Capacitaciones: marketing y sucursal no deben
llegar a nada de finanzas."""
from datetime import timedelta

import pytest
import streamlit as st

import estrategia as es
from tests.conftest import click

AGENDA = "views/17_Mi_Agenda.py"
CAMP = "views/15_Campanas.py"


def _menu(run_view, monkeypatch, role, branch=None):
    """Las páginas que app.py registra para un rol (lo único alcanzable)."""
    seen = {}
    real = st.navigation

    def spy(pages, *args, **kwargs):
        flat = [p for grupo in pages.values() for p in grupo] if isinstance(pages, dict) else pages
        seen["titles"] = [p.title for p in flat]
        return real(pages, *args, **kwargs)

    monkeypatch.setattr(st, "navigation", spy)
    at = run_view("app.py", role=role, branch=branch)
    assert not at.exception, at.exception
    return seen.get("titles")


def _campaign(db, name, branches, **extra):
    import utils

    today = utils.today_lima()
    row = es.campaign_template(today.year)[0]
    return db.create_campaign({
        **row, "name": name, "branches": branches, "start_date": today.isoformat(),
        "end_date": (today + timedelta(days=10)).isoformat(), "budget": 4321.0, **extra,
    })


def _texts(at):
    return " ".join(str(x.value) for x in list(at.markdown) + list(at.title) + list(at.caption))


def test_marketing_solo_tiene_sus_dos_secciones(run_view, monkeypatch):
    assert _menu(run_view, monkeypatch, "marketing") == ["Campañas", "Capacitaciones"]


def test_sucursal_solo_registra_y_ve_su_agenda(run_view, monkeypatch):
    assert _menu(run_view, monkeypatch, "branch", "Sucursal 1") == ["Registrar documento", "Mi agenda"]


def test_rol_desconocido_no_recibe_el_menu_de_administrador(run_view, monkeypatch):
    assert _menu(run_view, monkeypatch, "otro") is None


@pytest.mark.parametrize("pin,role", [("clave-mkt", "marketing"), ("clave-admin", "admin")])
def test_cada_pin_entra_con_su_rol(run_view, monkeypatch, pin, role):
    monkeypatch.setenv("APP_PASSWORD", "clave-admin")
    monkeypatch.setenv("MARKETING_PASSWORD", "clave-mkt")
    at = run_view("app.py", role=None)
    at.text_input[0].set_value(pin)
    at = click(at, "Entrar")
    assert not at.exception, at.exception
    assert at.session_state["auth_role"] == role


def test_ventas_del_local_solo_las_ve_el_administrador(run_view, db):
    import utils

    _campaign(db, "En curso", ["Sucursal 1"])
    today = utils.today_lima().isoformat()
    db.create_income({"branch": "Sucursal 1", "date": today, "amount": 987.0})
    db.create_income({"branch": "Sucursal 2", "date": today, "amount": 5000.0})

    year = utils.today_lima().year
    for role, visible in (("admin", True), ("marketing", False)):
        at = run_view(CAMP, role=role)
        at = at.selectbox(key="camp_year").set_value(year).run()
        assert not at.exception, at.exception
        assert ("987.00" in _texts(at)) is visible
        assert "5,987.00" not in _texts(at)


def test_agenda_de_sucursal_solo_lo_suyo_y_sin_montos(run_view, db):
    _campaign(db, "Para todas", [])
    _campaign(db, "Solo la uno", ["Sucursal 1"])
    _campaign(db, "Solo la dos", ["Sucursal 2"])
    db.create_log_entry({"area": "campanas", "ref_id": None, "ref_name": None, "entry_date": "2026-01-01",
                         "branch": "Sucursal 2", "author": "x", "entry_type": "nota",
                         "detail": "secreto de la dos", "follow_up": False})
    at = run_view(AGENDA, role="branch", branch="Sucursal 1")
    assert not at.exception, at.exception
    text = _texts(at)
    assert "Para todas" in text and "Solo la uno" in text
    assert "Solo la dos" not in text and "secreto" not in text and "4,321" not in text
    assert [b.label for b in at.button] == ["Guardar en bitácora"]


def test_bitacora_de_sucursal_queda_a_su_nombre(run_view, db):
    camp = _campaign(db, "Para todas", [])
    at = run_view(AGENDA, role="branch", branch="Sucursal 3")
    at.selectbox(key="branch_ref_campanas").set_value(camp["id"])
    at.text_input(key="branch_author").set_value("Luz")
    at.text_area(key="branch_detail").set_value("Llegó el material")
    at = click(at, "Guardar en bitácora")
    assert not at.exception, at.exception
    entry = db.log_entries[0]
    assert (entry["branch"], entry["ref_id"]) == ("Sucursal 3", camp["id"])


def test_avisa_si_una_sucursal_fue_renombrada(run_view, db):
    import utils

    _campaign(db, "Antigua", ["Nombre viejo"])
    at = run_view(CAMP)
    at = at.selectbox(key="camp_year").set_value(utils.today_lima().year).run()
    assert any("Nombre viejo" in w.value for w in at.warning)



def test_admin_tiene_el_menu_por_secciones(run_view, monkeypatch):
    seen = {}
    real = st.navigation

    def spy(pages, *args, **kwargs):
        seen["pages"] = pages
        return real(pages, *args, **kwargs)

    monkeypatch.setattr(st, "navigation", spy)
    at = run_view("app.py", role="admin")
    assert not at.exception, at.exception
    secciones = seen["pages"]
    assert list(secciones) == ["Inicio", "Compras", "Caja y pagos", "Finanzas", "Sucursales", "Equipo y marketing", "Ajustes"]
    titulos = [p.title for g in secciones.values() for p in g]
    assert len(titulos) == len(set(titulos)) == 18
    assert "Ventas e ingresos" in titulos and "Arqueo de pagos" in secciones["Caja y pagos"][3].title
