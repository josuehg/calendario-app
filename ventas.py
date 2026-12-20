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


def farmacia_del_nombre(nombre, branches):
    """La farmacia de la app que corresponde al nombre de un archivo, o None.
    «COLON.xlsx» → COLON, «ZOLEZZI 305-A.xlsx» → ZOLEZZI A,
    «FAUCETTEA50-B.csv» → FAUCETTE, «Ferrer213.xlsx» → FERRER 213."""
    import re

    import arqueo

    base = re.sub(r"\.(csv|xlsx?|xls)$", "", str(nombre), flags=re.I)
    tokens = arqueo._norm(base).split()
    compacto = "".join(tokens)
    candidatas = []
    for b in branches:
        bt = arqueo._norm(b).split()
        if not bt:
            continue
        # Todas las palabras de la farmacia están en el nombre (o lo empiezan:
        # FAUCETTE ↔ FAUCETTEA50), o la farmacia entera aparece pegada.
        por_palabras = all(any(t == x or (len(x) > 2 and t.startswith(x)) for t in tokens) for x in bt)
        if por_palabras or "".join(bt) in compacto:
            candidatas.append(b)
    if not candidatas:
        return None
    # La más específica: ZOLEZZI A antes que un ZOLEZZI a secas.
    candidatas.sort(key=lambda b: -len(arqueo._norm(b)))
    if len(candidatas) > 1 and len(arqueo._norm(candidatas[0])) == len(arqueo._norm(candidatas[1])):
        return None
    return candidatas[0]


def farmacia_por_montos(filas, incomes, branches, tolerancia=0.15):
    """La farmacia cuyas ventas ya registradas (por el bot o a mano) más se
    parecen a las del archivo, día por día, o None si ninguna se parece lo
    suficiente (diferencia típica por día mayor a `tolerancia`) o hay pocos días para
    comparar. Sirve cuando el archivo se llama «Venta del mes por día (3)»."""
    import utils

    por_suc = {}
    for r in incomes:
        por_suc.setdefault(r["branch"], {}).setdefault(r["date"], 0.0)
        por_suc[r["branch"]][r["date"]] += float(r["amount"])
    puntajes = []
    for b in branches:
        reg = por_suc.get(b, {})
        comunes = [(f["amount"], reg[f["date"]]) for f in filas if f["date"] in reg]
        if len(comunes) < 2:
            continue
        # Diferencia típica por día (la mediana): un día mal registrado no la mueve.
        difs = sorted(abs(a - r) / r for a, r in comunes if r > 0)
        if len(difs) < 2:
            continue
        mitad = len(difs) // 2
        puntajes.append(((difs[mitad] + difs[~mitad]) / 2, b))
    if not puntajes:
        return None
    puntajes.sort()
    mejor, b = puntajes[0]
    if mejor > tolerancia:
        return None
    # Si otra farmacia se parece casi igual, mejor no adivinar.
    if len(puntajes) > 1 and puntajes[1][0] < mejor * 2 + 0.02:
        return None
    return b


def juntar_por_farmacia(leidos):
    """[(farmacia, [{date, amount}])] → {farmacia: [{date, amount}]}, sumando
    por día los archivos de la misma farmacia (p. ej. FAUCETTEA50-A y -B)."""
    import utils

    out = {}
    for branch, filas in leidos:
        dias = out.setdefault(branch, {})
        for f in filas:
            dias[f["date"]] = utils.dsum([dias.get(f["date"], 0.0), f["amount"]])
    return {b: [{"date": d, "amount": m} for d, m in sorted(dias.items())] for b, dias in out.items()}


def cargar_desde_odoo(branches, incomes, prefijo, msg_key):
    """Sube uno o varios archivos de Odoo (uno por farmacia o por local),
    muestra qué se va a guardar, deja elegir los días y lo guarda."""
    import pandas as pd

    import db
    import utils

    st.caption(
        "En Odoo → Tablero Gerencial → **Venta del mes** → **Por día** → **Exportar**, con un archivo por farmacia "
        "(o por local). Puedes subir **varios a la vez**: la farmacia se adivina por el nombre del archivo (COLON, "
        "FERRER 213, ZOLEZZI 305-A…) o, si se llama «Venta del mes por día (3)», comparando sus montos con las "
        "ventas que ya tienes registradas. Revísala y cámbiala si hace falta; deja vacío el archivo que no quieras "
        "cargar (por ejemplo, el de todos los locales juntos). Si dos archivos son de la misma farmacia (FAUCETTEA50-A y "
        "FAUCETTEA50-B), se suman. Se usa la columna Venta (con IGV)."
    )
    archivos = st.file_uploader("Archivos de Odoo (CSV o Excel)", type=["csv", "xlsx", "xls"],
                                accept_multiple_files=True, key=f"{prefijo}_odoo_files")
    if not archivos:
        return
    hoy = utils.today_str()
    leidos = []
    for archivo in archivos:
        c1, c2 = st.columns([2, 1])
        try:
            filas = leer_venta_por_dia(archivo.name, archivo.getvalue(), hoy)
        except Exception as ex:  # noqa: BLE001 — archivo con otro formato
            c1.error(f"**{archivo.name}**: no se pudo leer ({ex})")
            continue
        c1.markdown(f"📄 **{archivo.name}** · {len(filas)} día(s) · {utils.money(utils.dsum(f['amount'] for f in filas))}")
        adivinada = farmacia_del_nombre(archivo.name, branches) or farmacia_por_montos(filas, incomes, branches)
        branch = c2.selectbox(
            f"Farmacia de {archivo.name}", branches,
            index=branches.index(adivinada) if adivinada in branches else None,
            placeholder="¿De qué farmacia es?", label_visibility="collapsed",
            key=f"{prefijo}_odoo_branch_{archivo.file_id}",
        )
        if branch:
            leidos.append((branch, filas))
    if not leidos:
        st.info("Elige de qué farmacia es cada archivo.")
        return
    por_farmacia = juntar_por_farmacia(leidos)
    plan = [{**p, "branch": b} for b, filas in por_farmacia.items() for p in plan_de_carga(filas, incomes, b)]
    etiquetas = {"nuevo": "🆕 Nuevo", "corrige": "✏️ Corrige", "igual": "✅ Igual", "varios": "⚠️ Varios registros"}
    st.caption(
        "Marca los días que quieres cargar. Hoy viene desmarcado: la venta del día todavía no está cerrada. "
        "Los que ya están iguales o tienen varios registros no se tocan."
    )
    firma = "_".join(sorted(f"{a.file_id}" for a in archivos)) + "_" + "_".join(sorted(por_farmacia))
    tabla = st.data_editor(
        pd.DataFrame([
            {"Cargar": p["accion"] in ("nuevo", "corrige") and p["date"] < hoy,
             "Farmacia": p["branch"],
             "Día": utils.fmt_short(p["date"]) + (" (hoy)" if p["date"] == hoy else ""),
             "Odoo": utils.money(p["amount"]),
             "Ya registrado": utils.money(p["antes"]) if p["antes"] is not None else "—",
             "Qué pasa": etiquetas[p["accion"]]}
            for p in plan
        ]),
        hide_index=True, width="stretch", num_rows="fixed",
        disabled=["Farmacia", "Día", "Odoo", "Ya registrado", "Qué pasa"],
        column_config={"Cargar": st.column_config.CheckboxColumn(width="small")},
        key=f"{prefijo}_odoo_tabla_{abs(hash(firma))}",
    )
    elegidos = [p for p, marcado in zip(plan, tabla["Cargar"]) if marcado and p["accion"] in ("nuevo", "corrige")]
    nuevos = [p for p in elegidos if p["accion"] == "nuevo"]
    corrige = [p for p in elegidos if p["accion"] == "corrige"]
    varios = [p for p in plan if p["accion"] == "varios"]
    st.caption(
        f"Vas a cargar {len(nuevos)} día(s) nuevo(s) y corregir {len(corrige)} en {len(por_farmacia)} farmacia(s) · "
        f"{utils.money(utils.dsum(p['amount'] for p in elegidos))}"
        + (f" · {len(varios)} día(s) con varios registros: corrígelos en el Historial" if varios else "")
    )
    if not any(p["accion"] in ("nuevo", "corrige") for p in plan):
        st.info("Todo lo de los archivos ya está registrado igual.")
        return
    if st.button(f"Guardar {len(elegidos)} día(s)", type="primary", disabled=not elegidos,
                 key=f"{prefijo}_odoo_guardar"):
        for p in nuevos:
            db.create_income({"branch": p["branch"], "date": p["date"], "amount": p["amount"], "notes": "Odoo",
                              "registered_by": utils.current_actor(), "source": "app"})
        for p in corrige:
            db.update_income(p["income_id"], {"amount": p["amount"]})
        st.session_state[msg_key] = (
            f"Cargado desde Odoo: {len(nuevos)} nuevo(s), {len(corrige)} corregido(s) en "
            + ", ".join(sorted({p["branch"] for p in elegidos})) + "."
        )
        st.session_state.pop(f"{prefijo}_odoo_files", None)
        st.rerun()
