"""
Lógica pura del arqueo de pagos (sin Streamlit, para poder probarla).

Cruza, por día y por local, lo que dice Odoo contra lo que realmente entró:
  - Tarjeta  -> Odoo vs CulquiPanel
  - Yape     -> Odoo vs movimientos de la app Yape
  - Efectivo -> Odoo vs efectivo contado en caja

Convención de signos: diferencia = REAL - ODOO.
  negativo = faltante (entró menos de lo que dice el sistema)
  positivo = sobrante
"""
import csv
import io
import difflib
import numbers
import re
import unicodedata
import warnings
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

# Categorías de Odoo. En Odoo todo lo cobrado por Culqi (tarjeta, Yape QR, Plin…)
# es un solo método, «CULQI»; el «Yape» de Odoo es el Yape directo, fuera de Culqi.
METODOS = ["Efectivo", "Culqi", "Yape", "Otros"]
# Desglose de los cobros del archivo de CulquiPanel (solo informativo).
METODOS_CULQI = ["Tarjeta", "Yape", "Otros"]

PISTAS_FECHA = ["fecha", "date", "creado", "creacion", "hora"]
PISTAS_MONTO = ["monto", "importe", "amount", "total", "valor", "pago"]
PISTAS_LOCAL = ["punto de venta", "sucursal", "tienda", "local", "comercio", "almacen", "compania", "empresa"]
PISTAS_METODO = ["metodo de pago", "medio de pago", "forma de pago", "tipo de pago", "metodo", "diario", "journal"]
PISTAS_ESTADO = ["estado", "status", "state", "resultado"]
PISTAS_METODO_CULQI = ["marca qr"]

_ESTADOS_OK = ("exito", "success", "pagad", "paid", "captur", "aprob", "complet", "autoriz", "confirm", "abonad", "liquidad")

ETIQUETAS = {
    "fecha": "Fecha",
    "local": "Local",
    "odoo_culqi": "Odoo · CULQI",
    "culqi_declarado": "Declarado por cajero",
    "culqi": "CulquiPanel (total)",
    "dif_culqi": "Dif. Culqi",
    "culqi_tarjeta": "↳ Tarjeta",
    "culqi_yape": "↳ Yape QR",
    "culqi_otros": "↳ Plin y otros",
    "odoo_yape": "Odoo · Yape directo",
    "yape": "Yape (app)",
    "dif_yape": "Dif. Yape",
    "odoo_efectivo": "Odoo · Efectivo",
    "efectivo": "Efectivo real (sin fondo)",
    "dif_efectivo": "Dif. Efectivo",
    "odoo_otros": "Odoo · Otros",
    "odoo_total": "Odoo · Total",
    "estado": "Estado",
}
COLUMNAS_DETALLE = list(ETIQUETAS)
COLUMNAS_DIF = ["dif_culqi", "dif_yape", "dif_efectivo"]
COLUMNAS_MONTO = [c for c in COLUMNAS_DETALLE if c not in ("fecha", "local", "estado")]


# ---------- lectura de archivos ----------

def _norm(texto):
    s = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _es_excel(nombre):
    return nombre.lower().endswith((".xlsx", ".xlsm"))


def hojas(nombre, datos):
    """Nombres de hoja de un Excel; [None] para un CSV."""
    if _es_excel(nombre):
        return pd.ExcelFile(io.BytesIO(datos)).sheet_names
    return [None]


def _decodificar(datos):
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return datos.decode(enc)
        except UnicodeDecodeError:
            continue
    return datos.decode("latin-1")


def _separador(texto):
    lineas = [ln for ln in texto.splitlines() if ln.strip()][:8]
    mejor, mejor_n = ",", -1
    for cand in (",", ";", "\t", "|"):
        n = sum(ln.count(cand) for ln in lineas)
        if n > mejor_n:
            mejor, mejor_n = cand, n
    return mejor


def leer_crudo(nombre, datos, hoja=None):
    """Lee el archivo tal cual (sin encabezado), quitando filas/columnas vacías."""
    if _es_excel(nombre):
        df = pd.read_excel(io.BytesIO(datos), sheet_name=hoja if hoja is not None else 0,
                           header=None, dtype=object)
    else:
        texto = _decodificar(datos)
        filas = list(csv.reader(io.StringIO(texto), delimiter=_separador(texto)))
        ancho = max((len(f) for f in filas), default=0)
        df = pd.DataFrame([f + [None] * (ancho - len(f)) for f in filas], dtype=object)
        df = df.replace(r"^\s*$", None, regex=True)
    return df.dropna(how="all").dropna(axis=1, how="all").reset_index(drop=True)


def _es_numero(v):
    try:
        float(str(v).replace(",", ""))
        return True
    except ValueError:
        return False


def detectar_encabezado(raw):
    """Índice (0-based) de la primera fila que parece el encabezado: tiene casi
    tantas celdas llenas como la más ancha y son mayormente texto."""
    if raw.empty:
        return 0
    llenos = raw.notna().sum(axis=1)
    umbral = max(2, 0.6 * llenos.max())
    for i in range(min(len(raw), 30)):
        if llenos.iloc[i] < umbral:
            continue
        vals = [v for v in raw.iloc[i].tolist() if pd.notna(v)]
        textos = [v for v in vals if isinstance(v, str) and not _es_numero(v)]
        if len(textos) >= max(1, len(vals) // 2):
            return i
    return 0


def con_encabezado(raw, fila):
    """DataFrame con la fila `fila` (0-based) como nombres de columna."""
    nombres, vistos = [], {}
    for j, v in enumerate(raw.iloc[fila].tolist()):
        n = str(v).strip() if pd.notna(v) and str(v).strip() else f"columna {j + 1}"
        vistos[n] = vistos.get(n, 0) + 1
        nombres.append(n if vistos[n] == 1 else f"{n} ({vistos[n]})")
    df = raw.iloc[fila + 1:].reset_index(drop=True).copy()
    df.columns = nombres
    return df.dropna(how="all").reset_index(drop=True)


def adivinar_columna(columnas, pistas, excluir=()):
    for pista in pistas:
        for c in columnas:
            if c not in excluir and pista in _norm(c):
                return c
    return None


# ---------- limpieza de valores ----------

def a_monto(v):
    """Número desde 'S/ 1,234.50', '1.234,50', '(25.00)', 12, etc. NaN si no hay."""
    if v is None:
        return np.nan
    if isinstance(v, numbers.Number) and not isinstance(v, bool):
        return float(v)
    s = str(v).strip()
    if not s:
        return np.nan
    neg = "-" in s or (s.startswith("(") and s.endswith(")"))
    s = re.sub(r"[^0-9.,]", "", s)
    if not s:
        return np.nan
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        partes = s.split(",")
        if len(partes) == 2 and len(partes[1]) in (1, 2):
            s = partes[0] + "." + partes[1]
        else:
            s = s.replace(",", "")
    elif s.count(".") > 1:
        s = s.replace(".", "")
    try:
        n = float(s)
    except ValueError:
        return np.nan
    return -n if neg else n


_MESES = {"ene": "jan", "abr": "apr", "ago": "aug", "set": "sep", "sept": "sep", "dic": "dec"}


def _lima(ts):
    return ts.tz_convert("America/Lima").date()


def a_fecha(v):
    """date desde datetime, texto (dd/mm/aaaa o aaaa-mm-dd), serie de Excel o
    epoch. Los instantes con zona horaria (UTC) se pasan a hora de Lima, para
    que una venta de las 8 pm no caiga en el día siguiente. None si no se puede."""
    if v is None or (not isinstance(v, str) and pd.isna(v)):
        return None
    if isinstance(v, pd.Timestamp):
        return _lima(v) if v.tzinfo else v.date()
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, numbers.Number) and not isinstance(v, bool):
        x = float(v)
        if 20000 < x < 80000:  # número de serie de Excel
            return (pd.Timestamp("1899-12-30") + pd.Timedelta(days=x)).date()
        if x > 1e11:  # epoch en milisegundos
            return _lima(pd.Timestamp(x, unit="ms", tz="UTC"))
        if x > 1e9:  # epoch en segundos
            return _lima(pd.Timestamp(x, unit="s", tz="UTC"))
        return None
    s = str(v).strip()
    if not s:
        return None
    if re.search(r"(Z|[+-]\d{2}:?\d{2})$", s) and re.match(r"\d{4}-\d{2}-\d{2}", s):
        ts = pd.to_datetime(s, utc=True, errors="coerce")
        return None if pd.isna(ts) else _lima(ts)
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        try:
            return date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            return None
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        ts = pd.to_datetime(s, dayfirst=True, errors="coerce")
        if pd.isna(ts):
            t = re.sub(r"\b(sept|ene|abr|ago|set|dic)\b", lambda mo: _MESES[mo[1]], _norm(s))
            ts = pd.to_datetime(t, dayfirst=True, errors="coerce")
    return None if pd.isna(ts) else ts.date()


# ---------- mapeos sugeridos ----------

def clasificar_metodo(texto):
    t = _norm(texto)
    if "yape" in t:
        return "Yape"
    if any(p in t for p in ("efectivo", "cash", "caja")):
        return "Efectivo"
    if any(p in t for p in ("culqi", "tarjeta", "card", "visa", "master", "niubiz", "izipay", "credito", "debito")):
        return "Culqi"
    return "Otros"


def clasificar_metodo_culqi(valor):
    """Desglose de un cobro de CulquiPanel según su columna «Marca QR»: vacío o
    «-» es un cobro con tarjeta (no fue QR); Yape es Yape; Plin y demás QR, Otros.
    Solo informativo: Odoo no separa estos medios, todos son su método CULQI."""
    t = _norm(valor)
    if not t:
        return "Tarjeta"
    return "Yape" if "yape" in t else "Otros"


def adivinar_local(valor, sucursales):
    """Sucursal de la app que mejor corresponde al texto de un archivo, o None."""
    v = _norm(valor)
    if not v:
        return None
    normas = {s: _norm(s) for s in sucursales}
    for s, n in normas.items():
        if n and (n == v or n in v or v in n):
            return s
    mejor = difflib.get_close_matches(v, list(normas.values()), n=1, cutoff=0.6)
    if mejor:
        return next(s for s, n in normas.items() if n == mejor[0])
    # Mismo número al final («… DIEM 3» ↔ «Sucursal 3»). Sin número no se adivina.
    num = _num_final(v)
    iguales = [s for s, n in normas.items() if num and _num_final(n) == num]
    return iguales[0] if len(iguales) == 1 else None


def _num_final(texto):
    m = re.search(r"(\d+)$", texto)
    return m[1] if m else None


def estados_exitosos(valores):
    return [x for x in valores if any(p in _norm(x) for p in _ESTADOS_OK)]


# ---------- normalización de una fuente ----------

def normalizar(df, col_fecha, col_monto, *, col_local=None, local_fijo=None, mapa_local=None,
               col_metodo=None, mapa_metodo=None, clasificador=None, col_estado=None,
               estados_validos=None, centimos=False):
    """Deja una fuente en columnas [fecha, local, metodo, monto].

    mapa_local:  {texto del archivo: sucursal de la app}; los no mapeados se ignoran.
    mapa_metodo: {texto del archivo: Efectivo|Culqi|Yape|Otros} en Odoo (en el
    archivo de Culqi es el desglose Tarjeta|Yape|Otros).
    clasificador: función texto -> método para lo que no esté en mapa_metodo
    (por defecto clasificar_metodo).
    estados_validos: si se da junto con col_estado, solo esas filas cuentan.
    Devuelve (DataFrame, info) donde info cuenta las filas que se dejaron fuera.
    """
    n = len(df)
    fecha = [a_fecha(v) for v in df[col_fecha]]
    monto = np.array([a_monto(v) for v in df[col_monto]], dtype=float)
    if centimos:
        monto = monto / 100

    if col_local:
        mapa = mapa_local or {}
        local = [mapa.get(str(v).strip()) if pd.notna(v) else None for v in df[col_local]]
    else:
        local = [local_fijo] * n

    if col_metodo:
        mm = mapa_metodo or {}
        clas = clasificador or clasificar_metodo
        metodo = [mm.get(str(v).strip(), clas(v)) if pd.notna(v) else "Otros" for v in df[col_metodo]]
    else:
        metodo = [""] * n

    if col_estado and estados_validos is not None:
        ok = set(estados_validos)
        estado_ok = [(str(v).strip() in ok) if pd.notna(v) else False for v in df[col_estado]]
    else:
        estado_ok = [True] * n

    out = pd.DataFrame({"fecha": fecha, "local": local, "metodo": metodo, "monto": monto})
    sin_dato = out["fecha"].isna() | out["monto"].isna()
    sin_local = out["local"].isna() & ~sin_dato
    excl_estado = pd.Series([not x for x in estado_ok], index=out.index) & ~sin_dato & ~sin_local
    valido = ~sin_dato & ~sin_local & ~excl_estado
    info = {
        "filas": n,
        "validas": int(valido.sum()),
        "sin_fecha_o_monto": int(sin_dato.sum()),
        "local_ignorado": int(sin_local.sum()),
        "estado_excluido": int(excl_estado.sum()),
    }
    return out[valido].reset_index(drop=True), info


# ---------- reporte de cierres de caja de Odoo (pharma.session.closing.line) ----------

_COLUMNAS_CIERRE = {"cierre", "tienda", "sesion", "medio de pago", "apertura",
                    "efectivo ventas", "sistema", "declarado"}
# Un turno que cierra de madrugada pertenece al día anterior.
_CORTE_TURNO = timedelta(hours=6)


def es_reporte_cierre(columnas):
    return _COLUMNAS_CIERRE <= {_norm(c) for c in columnas}


def _fecha_turno(v):
    if isinstance(v, datetime):  # incluye pd.Timestamp
        return None if pd.isna(v) else (v - _CORTE_TURNO).date()
    s = str(v).strip()
    if re.match(r"\d{4}-\d{2}-\d{2} \d", s):
        ts = pd.to_datetime(s, errors="coerce")
        return None if pd.isna(ts) else (ts - _CORTE_TURNO).date()
    return a_fecha(v)


def leer_cierres(df):
    """Una fila por sesión y medio de pago. Las filas de subtotal del reporte
    (sin sesión) se descartan.

    Para el efectivo: sistema = fondo (apertura) + ventas + movimientos de caja
    (gastos/retiros, en negativo), y diferencia = declarado - sistema.
    Para los demás medios, la venta es lo que dice «Sistema»."""
    col = {_norm(c): c for c in df.columns}
    d = df[df[col["sesion"]].notna() & df[col["medio de pago"]].notna()].reset_index(drop=True)

    def montos(nombre):
        return np.array([a_monto(v) for v in d[col[nombre]]], dtype=float)

    def textos(nombre):
        if nombre not in col:
            return [""] * len(d)
        return [str(v).strip() if pd.notna(v) else "" for v in d[col[nombre]]]

    out = pd.DataFrame({
        "fecha": [_fecha_turno(v) for v in d[col["cierre"]]],
        "tienda": textos("tienda"),
        "sesion": textos("sesion"),
        "cajero": textos("cajero"),
        "medio": textos("medio de pago"),
        "apertura": np.nan_to_num(montos("apertura")),
        "sistema": np.nan_to_num(montos("sistema")),
        "declarado": montos("declarado"),
        "justificacion": textos("justificacion"),
    })
    out["metodo"] = [clasificar_metodo(m) for m in out["medio"]]
    es_efectivo = out["metodo"] == "Efectivo"
    ventas_efectivo = np.nan_to_num(montos("efectivo ventas"))
    out["ventas"] = np.where(es_efectivo, ventas_efectivo, out["sistema"])
    out["movimientos"] = np.where(es_efectivo, out["sistema"] - out["apertura"] - ventas_efectivo, 0.0)
    out["movimientos"] = out["movimientos"].round(2) + 0.0
    out["diferencia"] = (out["declarado"] - out["sistema"]).round(2)
    return out[out["fecha"].notna() & out["declarado"].notna()].reset_index(drop=True)


def fuentes_desde_cierres(cierres):
    """De cierres ya con columna `local`: (ventas Odoo, efectivo real, CULQI declarado),
    las tres en formato [fecha, local, metodo, monto]."""
    def fuente(d, monto):
        return pd.DataFrame({"fecha": d["fecha"], "local": d["local"], "metodo": d["metodo"],
                             "monto": monto}).reset_index(drop=True)

    c = cierres[cierres["local"].notna()]
    ef = c[c["metodo"] == "Efectivo"]
    cu = c[c["metodo"] == "Culqi"]
    efectivo = fuente(ef, ef["ventas"] + ef["diferencia"])
    efectivo["metodo"] = ""
    return fuente(c, c["ventas"]), efectivo, fuente(cu, cu["declarado"])


def resumen_cajas(cierres, por, tolerancia=0.5):
    """Efectivo agrupado por `por` («tienda» o «cajero»): sesiones, gastos
    pagados con caja, faltantes y sobrantes (sin compensar entre sí) y neto."""
    ef = cierres[cierres["metodo"] == "Efectivo"]
    columnas = [por, "sesiones", "movimientos", "faltantes", "sobrantes", "neto"]
    if ef.empty:
        return pd.DataFrame(columns=columnas)
    dif = ef["diferencia"]
    ef = ef.assign(
        faltantes=dif.where(dif < -tolerancia - 1e-9, 0.0),
        sobrantes=dif.where(dif > tolerancia + 1e-9, 0.0),
    )
    g = ef.groupby(por)
    r = g[["movimientos", "faltantes", "sobrantes", "diferencia"]].sum().round(2)
    r.insert(0, "sesiones", g.size())
    r = r.rename(columns={"diferencia": "neto"}).reset_index()
    return r[columnas].sort_values("faltantes").reset_index(drop=True)


# ---------- conciliación ----------

def _por_dia(df, metodo=None):
    if df is None or df.empty:
        return pd.Series(dtype=float, index=pd.MultiIndex.from_arrays([[], []], names=["fecha", "local"]))
    d = df if metodo is None else df[df["metodo"] == metodo]
    return d.groupby(["fecha", "local"])["monto"].sum()


def conciliar(odoo, culqi=None, yape=None, efectivo=None, tolerancia=0.5, culqi_declarado=None):
    """Detalle por (fecha, local).

    - culqi: todos los cobros válidos de CulquiPanel (tarjeta, Yape QR, Plin…),
      que se comparan JUNTOS con el método CULQI de Odoo. Su método
      (Tarjeta/Yape/Otros) solo se muestra como desglose.
    - yape: Yape directo, fuera de Culqi (app Yape Negocios); se compara con el
      «Yape» de Odoo.
    - efectivo: efectivo de ventas que de verdad hay en caja (sin el fondo).
    - culqi_declarado: lo que el cajero declaró en CULQI al cerrar (informativo).

    Una fuente no cargada (None) deja sus columnas vacías en vez de contarla
    como cero; una fuente cargada sin movimientos ese día cuenta como 0."""
    s_odoo = {m: _por_dia(odoo, m) for m in METODOS}
    s_culqi = _por_dia(culqi)
    desglose = {}
    if culqi is not None:
        c = culqi.assign(metodo=culqi["metodo"].replace("", "Tarjeta"))
        desglose = {m: _por_dia(c, m) for m in ("Tarjeta", "Yape", "Otros")}
    s_yape, s_efec = _por_dia(yape), _por_dia(efectivo)

    series = list(s_odoo.values())
    for fuente, s in ((culqi, s_culqi), (yape, s_yape), (efectivo, s_efec)):
        if fuente is not None:
            series.append(s)
    idx = None
    for s in series:
        idx = s.index if idx is None else idx.union(s.index)
    if idx is None or len(idx) == 0:
        return pd.DataFrame(columns=COLUMNAS_DETALLE)

    f = pd.DataFrame(index=idx)
    for m, col in (("Culqi", "odoo_culqi"), ("Yape", "odoo_yape"), ("Efectivo", "odoo_efectivo"), ("Otros", "odoo_otros")):
        f[col] = s_odoo[m].reindex(idx).fillna(0.0)
    f["odoo_total"] = f[["odoo_culqi", "odoo_yape", "odoo_efectivo", "odoo_otros"]].sum(axis=1)

    f["culqi"] = s_culqi.reindex(idx).fillna(0.0) if culqi is not None else np.nan
    f["culqi_declarado"] = _por_dia(culqi_declarado).reindex(idx) if culqi_declarado is not None else np.nan
    for m, col in (("Tarjeta", "culqi_tarjeta"), ("Yape", "culqi_yape"), ("Otros", "culqi_otros")):
        f[col] = desglose[m].reindex(idx).fillna(0.0) if culqi is not None else np.nan
    f["yape"] = s_yape.reindex(idx).fillna(0.0) if yape is not None else np.nan
    # Efectivo: lo no contado sigue vacío (aún no se arquea), no es cero.
    f["efectivo"] = s_efec.reindex(idx) if efectivo is not None else np.nan

    f["dif_culqi"] = f["culqi"] - f["odoo_culqi"]
    f["dif_yape"] = f["yape"] - f["odoo_yape"]
    f["dif_efectivo"] = f["efectivo"] - f["odoo_efectivo"]
    for c in COLUMNAS_MONTO:
        f[c] = f[c].astype(float).round(2)

    difs = f[COLUMNAS_DIF]
    hay = difs.notna().any(axis=1)
    mal = (difs.abs() > tolerancia + 1e-9).any(axis=1)
    f["estado"] = np.where(~hay, "Sin datos", np.where(mal, "Diferencia", "Cuadra"))

    f = f.reset_index().sort_values(["fecha", "local"]).reset_index(drop=True)
    return f[COLUMNAS_DETALLE]


def resumen_por_local(detalle):
    """Totales del periodo por local, más una fila TOTAL."""
    if detalle.empty:
        return pd.DataFrame(columns=["local", "dias", "dias_con_diferencia"] + COLUMNAS_MONTO)
    g = detalle.groupby("local")
    r = g[COLUMNAS_MONTO].sum(min_count=1)
    r.insert(0, "dias", g.size())
    r.insert(1, "dias_con_diferencia", g["estado"].apply(lambda s: int((s == "Diferencia").sum())))
    total = r[COLUMNAS_MONTO].sum(min_count=1)
    total["dias"] = r["dias"].sum()
    total["dias_con_diferencia"] = r["dias_con_diferencia"].sum()
    r.loc["TOTAL"] = total
    r[COLUMNAS_MONTO] = r[COLUMNAS_MONTO].round(2)
    r[["dias", "dias_con_diferencia"]] = r[["dias", "dias_con_diferencia"]].astype(int)
    return r.reset_index()
