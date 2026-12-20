"""Formulario de ventas del día por sucursal, compartido por Ingresos y el
Calendario (que lo abre en un diálogo)."""
import streamlit as st


def formulario_ventas(branches, incomes, fecha_iso, prefijo, msg_key, al_guardar=None):
    """Un campo por sucursal para la fecha dada. Lo ya registrado ese día sale
    precargado: cambiar el monto corrige ese registro (no agrega otro, que
    sumaría doble en el saldo de caja). Al guardar deja el mensaje en
    session_state[msg_key], llama a `al_guardar` (si hay) y hace rerun."""
    # Importados aquí y no arriba: así siempre se usa el `db` vigente (los
    # tests lo reemplazan por uno en memoria en cada caso).
    import db
    import utils

    registros_del_dia = {}
    for r in incomes:
        if r["date"] == fecha_iso:
            registros_del_dia.setdefault(r["branch"], []).append(r)

    with st.form(f"{prefijo}_form", enter_to_submit=False, border=False):
        st.caption(
            "Deja vacía la sucursal que aún no tengas. Si el local cerró ese día, pon 0. "
            "Lo ya registrado sale cargado: cámbialo para corregirlo."
        )
        montos = {}
        columnas = st.columns(3)
        for i, branch in enumerate(branches):
            col = columnas[i % 3]
            previos = registros_del_dia.get(branch, [])
            if len(previos) > 1:
                # Varios registros el mismo día (p. ej. "sumar" desde el bot): se
                # corrigen uno por uno en el Historial de Ingresos.
                col.markdown(f"**{branch}**")
                total_previo = utils.dsum(float(r["amount"]) for r in previos)
                col.caption(f"✅ {len(previos)} registros: {utils.money(total_previo)} · corrígelos en el Historial de Ingresos")
                continue
            previo = previos[0] if previos else None
            # La key lleva la fecha y el registro: al cambiar de día (o si el
            # registro cambia) el campo se vuelve a cargar con lo guardado.
            montos[branch] = col.number_input(
                f"{branch} ✅" if previo else branch,
                min_value=0.0, step=0.01, format="%.2f",
                value=float(previo["amount"]) if previo else None,
                placeholder="Sin registrar",
                key=f"{prefijo}_monto_{fecha_iso}_{branch}_{previo['id'] if previo else 'nuevo'}_{previo['amount'] if previo else ''}",
            )
        notas = st.text_input("Notas (opcional, se guardan en los nuevos)", key=f"{prefijo}_notas")
        guardar = st.form_submit_button("Guardar ingresos", type="primary")

    if not guardar:
        return
    # None = sin llenar. 0 es válido (local cerrado ese día).
    nuevos, corregidos = {}, {}
    for branch, monto in montos.items():
        if monto is None:
            continue
        previos = registros_del_dia.get(branch, [])
        if not previos:
            nuevos[branch] = monto
        elif utils.round2(monto) != utils.round2(float(previos[0]["amount"])):
            corregidos[branch] = (previos[0]["id"], monto)
    if not nuevos and not corregidos:
        st.warning("No hay montos nuevos ni cambios para guardar.")
        return
    for branch, monto in nuevos.items():
        db.create_income({
            "branch": branch,
            "date": fecha_iso,
            "amount": utils.round2(monto),
            "notes": notas.strip() or None,
            "registered_by": utils.current_actor(),
            "source": "app",
        })
    for branch, (income_id, monto) in corregidos.items():
        db.update_income(income_id, {"amount": utils.round2(monto)})
    partes = []
    if nuevos:
        partes.append(f"{len(nuevos)} nuevo(s) · {utils.money(utils.dsum(nuevos.values()))}")
    if corregidos:
        partes.append(f"{len(corregidos)} corregido(s)")
    st.session_state[msg_key] = f"Guardado: {' · '.join(partes)} · {utils.fmt_short(fecha_iso)}."
    if al_guardar:
        al_guardar()
    st.rerun()


# ---------- cargar la venta por día desde Odoo (Tablero Gerencial) ----------

def leer_venta_por_dia(nombre, datos, today):
    """Lee el archivo "Venta del mes" del Tablero Gerencial de Odoo, vista
    "Por día" (CSV o Excel): [{date: 'YYYY-MM-DD', amount}], usando la columna
    Venta (con IGV, lo que entra a caja). El día viene como "Mar 01/12", sin
    año: se toma el de `today` (o el anterior, si esa fecha aún no llegó).
    Los días futuros y la fila Total no se cargan."""
    import re
    from datetime import date as _date

    import pandas as pd

    import arqueo
    import utils

    raw = arqueo.leer_crudo(nombre, datos)
    if raw.empty:
        raise ValueError("El archivo está vacío.")
    df = arqueo.con_encabezado(raw, arqueo.detectar_encabezado(raw))
    col_dia = arqueo.adivinar_columna(df.columns, ["dia", "fecha"])
    col_venta = next((c for c in df.columns if arqueo._norm(c) == "venta"), None) \
        or arqueo.adivinar_columna(df.columns, ["venta"], excluir=["Venta sin IGV"])
    if not col_dia or not col_venta:
        raise ValueError("No encuentro las columnas Día y Venta. Exporta la vista «Por día» de Venta del mes.")
    hoy = _date.fromisoformat(today)
    por_fecha = {}
    for _, fila in df.iterrows():
        dia, monto = fila[col_dia], arqueo.a_monto(fila[col_venta])
        if pd.isna(monto):
            continue
        if isinstance(dia, (pd.Timestamp, _date)):
            f = pd.Timestamp(dia).date()
        else:
            m = re.search(r"(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?", str(dia or ""))
            if not m:
                continue  # fila Total u otra cosa
            d, mes = int(m[1]), int(m[2])
            anio = int(m[3]) + (2000 if m[3] and len(m[3]) == 2 else 0) if m[3] else hoy.year
            try:
                f = _date(anio, mes, d)
                if not m[3] and f > hoy:
                    f = _date(anio - 1, mes, d)
            except ValueError:
                continue
        if f > hoy:
            continue
        por_fecha[f.isoformat()] = utils.round2(float(monto))
    if not por_fecha:
        raise ValueError("No encontré días con venta en el archivo.")
    return [{"date": k, "amount": v} for k, v in sorted(por_fecha.items())]


def plan_de_carga(filas, incomes, branch):
    """Qué pasa con cada día del archivo para la sucursal `branch`:
    'nuevo' (no hay registro), 'corrige' (hay uno con otro monto), 'igual'
    o 'varios' (hay más de un registro ese día: se corrige a mano)."""
    import utils

    previos = {}
    for r in incomes:
        if r["branch"] == branch:
            previos.setdefault(r["date"], []).append(r)
    out = []
    for f in filas:
        p = previos.get(f["date"], [])
        if not p:
            accion, antes, rid = "nuevo", None, None
        elif len(p) > 1:
            accion, antes, rid = "varios", utils.dsum(float(x["amount"]) for x in p), None
        else:
            antes, rid = float(p[0]["amount"]), p[0]["id"]
            accion = "igual" if utils.round2(antes) == utils.round2(f["amount"]) else "corrige"
        out.append({**f, "accion": accion, "antes": antes, "income_id": rid})
    return out


def cargar_desde_odoo(branches, incomes, prefijo, msg_key):
    """Sube el archivo de Odoo, muestra qué se va a guardar y lo guarda."""
    import pandas as pd

    import db
    import utils

    st.caption(
        "En Odoo → Tablero Gerencial → **Venta del mes** → **Por día** → **Exportar**. Antes, en «Local», marca solo "
        "los locales de **una** farmacia (por ejemplo, FAUCETTE = FAUCETTEA50-A + FAUCETTEA50-B) y aquí elige esa "
        "misma farmacia. Se usa la columna Venta (con IGV)."
    )
    c1, c2 = st.columns([1, 2])
    branch = c1.selectbox("Farmacia del archivo", branches, index=None, placeholder="Elige la farmacia",
                          key=f"{prefijo}_odoo_branch")
    archivo = c2.file_uploader("Archivo de Odoo (CSV o Excel)", type=["csv", "xlsx", "xls"],
                               key=f"{prefijo}_odoo_file")
    if not archivo or not branch:
        return
    try:
        filas = leer_venta_por_dia(archivo.name, archivo.getvalue(), utils.today_str())
    except Exception as ex:  # noqa: BLE001 — archivo con otro formato
        st.error(f"No se pudo leer el archivo: {ex}")
        return
    plan = plan_de_carga(filas, incomes, branch)
    etiquetas = {"nuevo": "🆕 Nuevo", "corrige": "✏️ Corrige", "igual": "✅ Igual", "varios": "⚠️ Varios registros"}
    hoy = utils.today_str()
    cambia = [p for p in plan if p["accion"] in ("nuevo", "corrige")]
    st.caption(
        "Marca los días que quieres cargar. Hoy viene desmarcado: la venta del día todavía no está cerrada. "
        "Los que ya están iguales o tienen varios registros no se tocan."
    )
    tabla = st.data_editor(
        pd.DataFrame([
            {"Cargar": p["accion"] in ("nuevo", "corrige") and p["date"] < hoy,
             "Día": utils.fmt_short(p["date"]) + (" (hoy)" if p["date"] == hoy else ""),
             "Odoo": utils.money(p["amount"]),
             "Ya registrado": utils.money(p["antes"]) if p["antes"] is not None else "—",
             "Qué pasa": etiquetas[p["accion"]]}
            for p in plan
        ]),
        hide_index=True, width="stretch", num_rows="fixed",
        disabled=["Día", "Odoo", "Ya registrado", "Qué pasa"],
        column_config={"Cargar": st.column_config.CheckboxColumn(width="small")},
        key=f"{prefijo}_odoo_tabla_{branch}_{archivo.file_id}",
    )
    elegidos = [p for p, marcado in zip(plan, tabla["Cargar"]) if marcado and p["accion"] in ("nuevo", "corrige")]
    nuevos = [p for p in elegidos if p["accion"] == "nuevo"]
    corrige = [p for p in elegidos if p["accion"] == "corrige"]
    varios = [p for p in plan if p["accion"] == "varios"]
    st.caption(
        f"{branch}: vas a cargar {len(nuevos)} día(s) nuevo(s) y corregir {len(corrige)} · "
        f"{utils.money(utils.dsum(p['amount'] for p in elegidos))}"
        + (f" · {len(varios)} día(s) con varios registros: corrígelos en el Historial" if varios else "")
    )
    if not cambia:
        st.info("Todo lo del archivo ya está registrado igual.")
        return
    if st.button(f"Guardar {len(elegidos)} día(s) en {branch}", type="primary", disabled=not elegidos,
                 key=f"{prefijo}_odoo_guardar"):
        for p in nuevos:
            db.create_income({"branch": branch, "date": p["date"], "amount": p["amount"], "notes": "Odoo",
                              "registered_by": utils.current_actor(), "source": "app"})
        for p in corrige:
            db.update_income(p["income_id"], {"amount": p["amount"]})
        st.session_state[msg_key] = (
            f"Cargado desde Odoo · {branch}: {len(nuevos)} nuevo(s), {len(corrige)} corregido(s)."
        )
        st.session_state.pop(f"{prefijo}_odoo_file", None)
        st.rerun()
