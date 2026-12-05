"""
Bandeja de Reclamos y Notificaciones (notififarma): la app de las sucursales
para registrar reclamos, notificaciones, actas e incidentes. Vive en OTRO
proyecto de Supabase; aquí solo se LEE para mostrar pendientes y plazos dentro
de FarmaRetCtrl. Registrar o responder se sigue haciendo en la bandeja.

Secretos (Railway / secrets.toml):
  BANDEJA_SUPABASE_URL  — URL del proyecto de la bandeja
  BANDEJA_SUPABASE_KEY  — su service_role key (la bandeja protege las tablas
                          con RLS: la clave pública no ve nada sin login)
  BANDEJA_APP_URL       — (opcional) dirección web de la bandeja, para el botón
"""
from datetime import date, timedelta

import streamlit as st

# Plazos en días HÁBILES (como la bandeja): sin sábados, domingos ni feriados de Perú.
FERIADOS = {
    "2026-01-01", "2026-04-02", "2026-04-03", "2026-05-01", "2026-06-07", "2026-06-29",
    "2026-07-23", "2026-07-28", "2026-07-29", "2026-08-06", "2026-08-30", "2026-10-08",
    "2026-11-01", "2026-12-08", "2026-12-09", "2026-12-25",
    "2027-01-01", "2027-03-25", "2027-03-26", "2027-05-01", "2027-06-07", "2027-06-29",
    "2027-07-23", "2027-07-28", "2027-07-29", "2027-08-06", "2027-08-30", "2027-10-08",
    "2027-11-01", "2027-12-08", "2027-12-09", "2027-12-25",
}

TIPOS = {
    "reclamo_libro": "Reclamo / queja",
    "notificacion": "Notificación",
    "acta_inspeccion": "Acta de inspección",
    "resolucion": "Resolución / multa",
    "carta_oficio": "Carta / oficio",
    "otro": "Otro",
}
ESTADOS = {"pendiente": "Pendiente", "en_proceso": "En proceso", "resuelto": "Resuelto", "nuevo": "Sin clasificar"}
ESTADOS_INC = {"pendiente": "Pendiente", "recibida": "Recibida", "atendida": "Atendida"}

URGENTE_DIAS = 5  # igual que la bandeja: "urgente" = vence en 5 días hábiles o menos


def _secret(name):
    import utils  # local: utils importa db

    return utils.secret(name)


def _limpio(valor):
    """Quita espacios, saltos de línea y comillas que se cuelan al pegar en Railway."""
    return str(valor or "").strip().strip("\"'").strip()


def supabase_url():
    """La URL del proyecto tal como la pide supabase-py: con https:// y sin
    rutas (a veces se pega .../rest/v1/ o sin el https://)."""
    url = _limpio(_secret("BANDEJA_SUPABASE_URL"))
    if url and not url.lower().startswith(("http://", "https://")):
        url = "https://" + url
    url = url.rstrip("/")
    for ruta in ("/rest/v1", "/auth/v1"):
        if url.endswith(ruta):
            url = url[: -len(ruta)]
    return url


def configurada():
    return bool(_secret("BANDEJA_SUPABASE_URL") and _secret("BANDEJA_SUPABASE_KEY"))


def url_app():
    return _limpio(_secret("BANDEJA_APP_URL")) or None


def _es_habil(d):
    return d.weekday() < 5 and d.isoformat() not in FERIADOS


def dias_habiles_hasta(fecha_iso, hoy=None):
    """Días hábiles desde hoy hasta la fecha (negativo si ya pasó; 0 = hoy)."""
    if not fecha_iso:
        return None
    hoy = hoy or date.today()
    objetivo = date.fromisoformat(str(fecha_iso)[:10])
    if objetivo == hoy:
        return 0
    paso = 1 if objetivo > hoy else -1
    cur, n = hoy, 0
    while cur != objetivo:
        cur += timedelta(days=paso)
        if _es_habil(cur):
            n += paso
    return n


def estado_de(r):
    """Como la bandeja: sin tipo (y sin trabajar) = "nuevo" = falta clasificar."""
    if not r.get("tipo") and r.get("estado") not in ("resuelto", "en_proceso"):
        return "nuevo"
    return r.get("estado") or "pendiente"


def plazo(r, hoy=None):
    """(nivel, texto) del plazo de un documento: vencido / urgente / ok / sin_plazo / resuelto."""
    if r.get("estado") == "resuelto":
        return "resuelto", "Resuelto"
    if not r.get("tipo") or not r.get("fecha_limite"):
        return "sin_plazo", "Sin clasificar: falta fijar el plazo"
    d = dias_habiles_hasta(r["fecha_limite"], hoy)
    if d < 0:
        return "vencido", f"Vencido hace {-d} día(s) hábil(es)"
    if d == 0:
        return "urgente", "Vence hoy"
    if d <= URGENTE_DIAS:
        return "urgente", f"Vence en {d} día(s) hábil(es)"
    return "ok", f"Vence en {d} días hábiles"


def documentos_pendientes(records, hoy=None):
    """Documentos sin resolver, con su plazo, del más urgente al más holgado
    (vencidos primero; los sin clasificar al final)."""
    hoy = hoy or date.today()
    filas = []
    for r in records:
        if r.get("estado") == "resuelto":
            continue
        nivel, texto = plazo(r, hoy)
        filas.append({**r, "nivel": nivel, "plazo_texto": texto,
                      "dias": dias_habiles_hasta(r.get("fecha_limite"), hoy) if r.get("tipo") else None})
    filas.sort(key=lambda f: (f["dias"] is None, f["dias"] if f["dias"] is not None else 0,
                              str(f.get("created_at") or "")))
    return filas


def incidentes_abiertos(incidentes):
    """Incidentes no atendidos: pendientes (nadie los vio) primero, luego recibidos."""
    orden = {"pendiente": 0, "recibida": 1}
    abiertos = [i for i in incidentes if i.get("estado") != "atendida"]
    return sorted(abiertos, key=lambda i: (orden.get(i.get("estado"), 0), str(i.get("created_at") or "")))


def plazos_por_fecha(records):
    """{fecha_limite: [documentos sin resolver que vencen ese día]} para el Calendario."""
    out = {}
    for r in records:
        if r.get("estado") == "resuelto" or not r.get("tipo") or not r.get("fecha_limite"):
            continue
        out.setdefault(str(r["fecha_limite"])[:10], []).append(r)
    return out


def tipo_corto(r):
    return TIPOS.get(r.get("tipo") or "", "Sin clasificar")


@st.cache_data(ttl=300, show_spinner=False)
def _leer():
    from supabase import create_client

    sb = create_client(supabase_url(), _limpio(_secret("BANDEJA_SUPABASE_KEY")))
    records = sb.table("records").select("*").order("created_at", desc=True).execute().data or []
    incidentes = sb.table("incidentes").select("*").order("created_at", desc=True).execute().data or []
    return {"records": records, "incidentes": incidentes}


def cargar():
    """{"records": [...], "incidentes": [...]} o None si no está configurada.
    Lanza si está configurada pero no se pudo leer (clave mala, sin red...)."""
    if not configurada():
        return None
    return _leer()


def cargar_seguro():
    """Igual que cargar(), pero nunca rompe la página que la usa (Calendario)."""
    try:
        return cargar()
    except Exception:
        return None
