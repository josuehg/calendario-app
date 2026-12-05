"""Bandeja de Reclamos y Notificaciones: se lee de otro Supabase para mostrar
pendientes y plazos (página propia, Calendario). Aquí se simula su lectura."""
from datetime import date, timedelta

import pytest

import bandeja

HOY = date(2026, 12, 4)  # viernes


def test_dias_habiles_saltan_fines_de_semana_y_feriados():
    assert bandeja.dias_habiles_hasta("2026-12-04", HOY) == 0
    assert bandeja.dias_habiles_hasta("2026-12-07", HOY) == 1  # lunes
    # 8 y 9 de diciembre son feriados: el jueves 10 es el 2.º día hábil.
    assert bandeja.dias_habiles_hasta("2026-12-10", HOY) == 2
    assert bandeja.dias_habiles_hasta("2026-12-03", HOY) == -1
    assert bandeja.dias_habiles_hasta("2026-11-30", HOY) == -4


def _rec(**kw):
    base = {"id": kw.get("fecha_limite", "x"), "tipo": "reclamo_libro", "estado": "pendiente",
            "sucursal_nombre": "COLON", "institucion": "INDECOPI", "created_at": "2026-11-20T10:00:00"}
    return {**base, **kw}


def test_pendientes_ordenados_y_clasificados():
    recs = [
        _rec(fecha_limite="2026-12-30"),
        _rec(fecha_limite="2026-12-01"),
        _rec(fecha_limite="2026-12-07"),
        _rec(tipo=None, fecha_limite=None),
        _rec(fecha_limite="2026-11-01", estado="resuelto"),
    ]
    docs = bandeja.documentos_pendientes(recs, HOY)
    assert [d["nivel"] for d in docs] == ["vencido", "urgente", "ok", "sin_plazo"]
    assert docs[0]["plazo_texto"].startswith("Vencido hace 3")
    assert bandeja.estado_de(docs[-1]) == "nuevo"


def test_plazos_por_fecha_ignora_resueltos_y_sin_clasificar():
    recs = [_rec(fecha_limite="2026-12-10"), _rec(fecha_limite="2026-12-10", sucursal_nombre="FAUCETTE"),
            _rec(fecha_limite="2026-12-11", estado="resuelto"), _rec(tipo=None, fecha_limite="2026-12-12")]
    marcas = bandeja.plazos_por_fecha(recs)
    assert list(marcas) == ["2026-12-10"] and len(marcas["2026-12-10"]) == 2


def test_incidentes_abiertos_pendientes_primero():
    incs = [{"estado": "recibida", "created_at": "1"}, {"estado": "atendida", "created_at": "2"},
            {"estado": "pendiente", "created_at": "3"}]
    assert [i["estado"] for i in bandeja.incidentes_abiertos(incs)] == ["pendiente", "recibida"]


@pytest.fixture
def con_bandeja(monkeypatch):
    hoy = date.today()
    data = {
        "records": [
            _rec(fecha_limite=(hoy - timedelta(days=10)).isoformat(), sucursal_nombre="ZOLEZZI A"),
            _rec(fecha_limite=hoy.isoformat(), tipo="notificacion", institucion="DIGEMID"),
            _rec(tipo=None, fecha_limite=None),
        ],
        "incidentes": [{"estado": "pendiente", "sucursal_nombre": "COLON", "tipo": "Vidrios, ventanas o puertas",
                        "descripcion": "Vidrio roto", "created_at": hoy.isoformat()}],
    }
    monkeypatch.setattr(bandeja, "configurada", lambda: True)
    monkeypatch.setattr(bandeja, "url_app", lambda: "https://bandeja.example")
    monkeypatch.setattr(bandeja, "cargar", lambda: data)
    return data


def test_pagina_muestra_pendientes(run_view, con_bandeja):
    at = run_view("views/18_Bandeja.py", role="admin")
    assert not at.exception, at.exception
    metricas = {m.label: m.value for m in at.metric}
    assert metricas["Vencidos"] == "1"
    assert metricas["Sin clasificar"] == "1"
    assert metricas["Incidentes sin revisar"] == "1"
    assert any("plazo vencido" in e.value for e in at.error)
    df = at.dataframe[0].value
    assert df.iloc[0]["Sucursal"] == "ZOLEZZI A" and df.iloc[0]["Plazo"].startswith("🔴")
    assert at.dataframe[1].value.iloc[0]["Descripción"] == "Vidrio roto"


def test_pagina_sin_configurar_explica_que_falta(run_view, db, monkeypatch):
    monkeypatch.setattr(bandeja, "configurada", lambda: False)
    at = run_view("views/18_Bandeja.py", role="admin")
    assert not at.exception
    assert any("BANDEJA_SUPABASE_KEY" in i.value for i in at.info)


def test_pagina_con_error_de_lectura(run_view, db, monkeypatch):
    monkeypatch.setattr(bandeja, "configurada", lambda: True)

    def falla():
        raise RuntimeError("Invalid API key")

    monkeypatch.setattr(bandeja, "cargar", falla)
    at = run_view("views/18_Bandeja.py", role="admin")
    assert not at.exception
    assert any("Invalid API key" in e.value for e in at.error)


def test_calendario_marca_el_plazo(run_view, con_bandeja):
    at = run_view("views/4_Calendario.py", role="admin")
    assert not at.exception, at.exception
    html = " ".join(m.value for m in at.markdown)
    assert "⚖️ 1 reclamo(s) vence(n)" in html  # el de hoy (el vencido es de otro día)
    assert "DIGEMID" in html


def test_calendario_sale_igual_si_la_bandeja_falla(run_view, db, monkeypatch):
    monkeypatch.setattr(bandeja, "configurada", lambda: True)

    def falla():
        raise RuntimeError("sin red")

    monkeypatch.setattr(bandeja, "cargar", falla)
    at = run_view("views/4_Calendario.py", role="admin")
    assert not at.exception
    assert "⚖️" not in " ".join(m.value for m in at.markdown)


@pytest.mark.parametrize("pegado", [
    "https://kbhk.supabase.co", " https://kbhk.supabase.co\n", '"https://kbhk.supabase.co"',
    "kbhk.supabase.co", "https://kbhk.supabase.co/", "https://kbhk.supabase.co/rest/v1/",
])
def test_url_de_la_bandeja_se_limpia(monkeypatch, pegado):
    monkeypatch.setattr(bandeja, "_secret", lambda n: pegado if n == "BANDEJA_SUPABASE_URL" else None)
    assert bandeja.supabase_url() == "https://kbhk.supabase.co"
