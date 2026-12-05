import pandas as pd
import streamlit as st
import arqueo
import db
import utils

st.title("🧾 Arqueo de pagos")
st.caption(
    "Cruza por día y por local lo que dice Odoo contra lo que realmente entró: "
    "CulquiPanel, Yape directo y efectivo de caja. Sube los reportes "
    "exportados, revisa el mapeo y mira el resultado en la última "
    "pestaña. Nada de esto se guarda: si cierras la página, vuelve a subir los archivos."
)

branches = db.get_branches()
NINGUNA = "(ninguna)"
IGNORAR = "(ignorar)"
cierres_cargados = []  # reportes de cierre de caja de Odoo subidos en esta corrida


def _sel(label, cols, guess, key, opcional=False):
    opciones = ([NINGUNA] if opcional else []) + cols
    idx = opciones.index(guess) if guess in opciones else 0
    v = st.selectbox(label, opciones, index=idx, key=key)
    return None if v == NINGUNA else v


def _mapear_locales(valores, k):
    """Un selector por cada nombre de local del archivo -> sucursal de la app."""
    mapa = {}
    opciones = [IGNORAR] + branches
    for v in valores:
        sug = arqueo.adivinar_local(v, branches)
        sel = st.selectbox(
            f"«{v}» corresponde a", opciones,
            index=opciones.index(sug) if sug else 0, key=f"{k}_loc_{v}",
        )
        if sel != IGNORAR:
            mapa[v] = sel
    return mapa


def bloque_cierres(df, k):
    """Reporte de cierre de caja: columnas conocidas, solo falta mapear tiendas."""
    cierres = arqueo.leer_cierres(df)
    st.success(
        f"Reporte de **cierres de caja** reconocido: {cierres['sesion'].nunique()} sesiones. "
        "De aquí salen las ventas de Odoo y el efectivo contado; no hace falta el reporte de pagos."
    )
    mapa = _mapear_locales(sorted(cierres["tienda"].unique()), k)
    cierres["local"] = cierres["tienda"].map(mapa)
    sin_local = int(cierres["local"].isna().sum())
    if sin_local:
        st.warning(f"{sin_local} filas quedan fuera porque su tienda está en «{IGNORAR}».")
    cierres_cargados.append(cierres)


def bloque_fuente(clave, *, con_metodo=False, con_estado=False, con_centimos=False,
                  pistas_metodo=None, clasificador=None, opciones_metodo=arqueo.METODOS):
    """Sube uno o varios archivos de una fuente, deja mapear sus columnas y
    devuelve todo junto en [fecha, local, metodo, monto] (o None si no hay)."""
    archivos = st.file_uploader(
        "Archivos (CSV o Excel .xlsx)", type=["csv", "xlsx", "xlsm"],
        accept_multiple_files=True, key=f"arq_{clave}_up",
    )
    partes = []
    for f in archivos:
        k = f"arq_{clave}_{f.file_id}"
        datos = f.getvalue()
        with st.expander(f"📄 {f.name}", expanded=True):
            hoja = None
            try:
                hs = arqueo.hojas(f.name, datos)
                if len(hs) > 1:
                    hoja = st.selectbox("Hoja", hs, key=f"{k}_hoja")
                raw = arqueo.leer_crudo(f.name, datos, hoja)
            except Exception as e:  # archivo corrupto o formato raro
                st.error(f"No pude leer el archivo: {e}")
                continue
            if raw.empty:
                st.warning("El archivo no tiene datos.")
                continue

            fila = st.number_input(
                "Fila del encabezado", min_value=1, max_value=len(raw),
                value=arqueo.detectar_encabezado(raw) + 1, key=f"{k}_fila",
                help="La fila donde están los nombres de las columnas (Fecha, Monto…).",
            )
            df = arqueo.con_encabezado(raw, int(fila) - 1)
            cols = list(df.columns)
            if df.empty:
                st.warning("No hay filas debajo del encabezado elegido.")
                continue
            if clave == "odoo" and arqueo.es_reporte_cierre(cols):
                bloque_cierres(df, k)
                continue

            c1, c2 = st.columns(2)
            with c1:
                col_fecha = _sel("Columna de fecha", cols, arqueo.adivinar_columna(cols, arqueo.PISTAS_FECHA), f"{k}_fecha")
            with c2:
                col_monto = _sel(
                    "Columna de monto", cols,
                    arqueo.adivinar_columna(cols, arqueo.PISTAS_MONTO, excluir=(col_fecha,)), f"{k}_monto",
                )
            centimos = False
            if con_centimos:
                centimos = st.checkbox(
                    "Los montos vienen en céntimos (1500 = S/ 15.00)", key=f"{k}_cent",
                    help="Márcalo solo si los montos del archivo no tienen decimales y están multiplicados por 100.",
                )

            # --- local ---
            guess_local = arqueo.adivinar_columna(cols, arqueo.PISTAS_LOCAL, excluir=(col_fecha, col_monto))
            modo = st.radio(
                "¿De qué local es cada fila?",
                ["Viene en una columna", "Todo el archivo es de un solo local"],
                index=0 if guess_local else 1, horizontal=True, key=f"{k}_modo",
            )
            col_local = local_fijo = None
            mapa_local = {}
            if modo == "Viene en una columna":
                col_local = _sel("Columna del local", cols, guess_local, f"{k}_local")
                vals = sorted({str(v).strip() for v in df[col_local].dropna()})
                if len(vals) > 60:
                    st.error(f"Esa columna tiene {len(vals)} valores distintos; no parece ser el local.")
                    continue
                mapa_local = _mapear_locales(vals, k)
            else:
                local_fijo = st.selectbox("Local de este archivo", branches, key=f"{k}_fijo")

            # --- método de pago ---
            col_metodo, mapa_metodo = None, {}
            if con_metodo:
                clas = clasificador or arqueo.clasificar_metodo
                col_metodo = _sel(
                    "Columna del método de pago", cols,
                    arqueo.adivinar_columna(cols, pistas_metodo or arqueo.PISTAS_METODO,
                                            excluir=(col_fecha, col_monto, col_local)),
                    f"{k}_metodo",
                )
                for v in sorted({str(x).strip() for x in df[col_metodo].dropna()}):
                    sug = clas(v)
                    mapa_metodo[v] = st.selectbox(
                        f"«{v}» cuenta como", opciones_metodo,
                        index=opciones_metodo.index(sug), key=f"{k}_met_{v}",
                    )

            # --- estado (Culqi: solo cobros exitosos) ---
            col_estado, estados_ok = None, None
            if con_estado:
                col_estado = _sel(
                    "Columna del estado del cobro", cols,
                    arqueo.adivinar_columna(cols, arqueo.PISTAS_ESTADO, excluir=(col_fecha, col_monto, col_local)),
                    f"{k}_estado", opcional=True,
                )
                if col_estado:
                    vals = sorted({str(x).strip() for x in df[col_estado].dropna()})
                    estados_ok = st.multiselect(
                        "Estados que cuentan como cobro válido", vals,
                        default=arqueo.estados_exitosos(vals), key=f"{k}_estados",
                    )

            out, info = arqueo.normalizar(
                df, col_fecha, col_monto, col_local=col_local, local_fijo=local_fijo,
                mapa_local=mapa_local, col_metodo=col_metodo, mapa_metodo=mapa_metodo,
                clasificador=clasificador, col_estado=col_estado, estados_validos=estados_ok, centimos=centimos,
            )
            notas = [f"✅ {info['validas']} de {info['filas']} filas entran al arqueo"]
            if info["sin_fecha_o_monto"]:
                notas.append(f"{info['sin_fecha_o_monto']} sin fecha o monto legible")
            if info["local_ignorado"]:
                notas.append(f"{info['local_ignorado']} de locales ignorados")
            if info["estado_excluido"]:
                notas.append(f"{info['estado_excluido']} excluidas por estado")
            st.caption(" · ".join(notas))
            if info["validas"] == 0:
                st.warning("Ninguna fila quedó válida: revisa las columnas, el local o los estados.")
            else:
                st.dataframe(out.head(8), hide_index=True, width="stretch")
            partes.append(out)
    if not partes:
        return None
    return pd.concat(partes, ignore_index=True)


tab_odoo, tab_culqi, tab_yape, tab_efec, tab_res = st.tabs(
    ["1 · Odoo", "2 · CulquiPanel", "3 · Yape", "4 · Efectivo", "5 · Resultado"]
)

with tab_odoo:
    st.markdown(
        "Sube el **Arqueo de cierre de caja por medio de pago** (la lista, no la tabla dinámica): "
        "trae las ventas y el efectivo declarado de cada sesión. Si no lo tienes, sirve el reporte "
        "de **pagos** (Punto de venta → Órdenes → Pagos) con fecha, tienda, método y monto. "
        "«CULQI» se compara con CulquiPanel y «YAPE AUX» con el Yape directo."
    )
    odoo = bloque_fuente("odoo", con_metodo=True)

cierres = contado = culqi_declarado = None
if cierres_cargados:
    if odoo is not None:
        with tab_odoo:
            st.error("Subiste cierres de caja y también otro reporte de Odoo. Uso solo los cierres, "
                     "para no contar las ventas dos veces.")
    cierres = pd.concat(cierres_cargados, ignore_index=True).drop_duplicates(["sesion", "medio"])
    odoo, contado, culqi_declarado = arqueo.fuentes_desde_cierres(cierres)

with tab_culqi:
    st.markdown(
        "Exportación de **CulquiPanel → Ventas → Descargar (Excel)**. Un solo archivo trae todos "
        "los comercios. Todo lo cobrado por Culqi (tarjeta, Yape QR, Plin…) se compara **junto** "
        "con el método **CULQI** de Odoo; la columna **Marca QR** solo da el desglose (sin QR "
        "`-` es tarjeta). Usa el monto **bruto** de la venta, no el neto abonado. Las ventas "
        "rechazadas no cuentan."
    )
    culqi = bloque_fuente(
        "culqi", con_metodo=True, con_estado=True, con_centimos=True,
        pistas_metodo=arqueo.PISTAS_METODO_CULQI, clasificador=arqueo.clasificar_metodo_culqi,
        opciones_metodo=arqueo.METODOS_CULQI,
    )

with tab_yape:
    st.markdown(
        "**Opcional.** Solo para el Yape que **no** pasa por Culqi (el Yape directo de un local, "
        "lo que Odoo registra como «YAPE AUX»). Se compara con el Yape de Odoo, por separado de "
        "Culqi: no subas aquí lo que ya está en CulquiPanel. Si cada local tiene su propio Yape, "
        "sube un archivo por local y elige «un solo local»."
    )
    yape = bloque_fuente("yape", con_estado=True)

with tab_efec:
    if cierres is not None:
        st.info(
            "No hay que digitar nada: el efectivo sale de lo que cada cajero declaró al cerrar. "
            "El fondo y los gastos pagados con caja ya están descontados. El detalle por tienda, "
            "cajero y sesión está en **5 · Resultado**."
        )
    elif odoo is None or odoo.empty:
        st.info("Primero carga el reporte de Odoo (pestaña 1): de ahí salen los días y locales a contar.")
    else:
        pares = odoo[["fecha", "local"]].drop_duplicates()
        esperado = odoo[odoo["metodo"] == "Efectivo"].groupby(["fecha", "local"])["monto"].sum()
        base = pares.merge(esperado.rename("esp").reset_index(), how="left", on=["fecha", "local"])
        base["esp"] = base["esp"].fillna(0.0).round(2)
        base = base.sort_values(["fecha", "local"]).reset_index(drop=True)
        base.columns = ["Fecha", "Local", "Efectivo según Odoo"]
        base["Efectivo contado"] = None
        st.caption(
            "Escribe el efectivo de las ventas de cada día (sin contar el fondo fijo). Deja vacío "
            "lo que aún no arqueas. Puedes pegar una columna desde Excel."
        )
        clave_editor = f"arq_efectivo_{len(base)}_{base['Efectivo según Odoo'].sum():.2f}_{base['Fecha'].min()}_{base['Fecha'].max()}"
        editado = st.data_editor(
            base, hide_index=True, width="stretch", key=clave_editor,
            disabled=["Fecha", "Local", "Efectivo según Odoo"],
            column_config={
                "Fecha": st.column_config.DateColumn(format="DD/MM/YYYY"),
                "Efectivo según Odoo": st.column_config.NumberColumn(format="S/ %.2f"),
                "Efectivo contado": st.column_config.NumberColumn(min_value=0.0, step=0.1, format="S/ %.2f"),
            },
        )
        cargados = editado.dropna(subset=["Efectivo contado"])
        if not cargados.empty:
            contado = pd.DataFrame({
                "fecha": cargados["Fecha"], "local": cargados["Local"],
                "metodo": "", "monto": cargados["Efectivo contado"].astype(float),
            })


def _estilo(df, tolerancia):
    """Formato en soles y colores: rojo = faltante, naranja = sobrante."""
    montos = [c for c in df.columns if c not in ("Fecha", "Local", "Estado", "Días", "Días con dif.")]
    difs = [c for c in df.columns if c.startswith("Dif.")]

    def color(v):
        if pd.isna(v) or abs(v) <= tolerancia + 1e-9:
            return ""
        return "color:#c0392b;font-weight:600" if v < 0 else "color:#d35400;font-weight:600"

    return df.style.format("S/ {:,.2f}", subset=montos, na_rep="—").map(color, subset=difs)


def _soles(df, columnas):
    return df.style.format("S/ {:,.2f}", subset=columnas, na_rep="—")


def seccion_cajas(c, usual, tolerancia):
    """Detalle de efectivo a partir de los cierres de caja."""
    st.subheader("Cajas (según los cierres de Odoo)")
    ef = c[c["metodo"] == "Efectivo"]
    if ef.empty:
        st.info("No hay cierres de efectivo en ese periodo.")
        return
    st.caption(
        "Faltantes y sobrantes se suman por separado: no se compensan entre sí. "
        "«Gastos y retiros» es lo que salió de la caja durante el turno."
    )
    nombres = {"tienda": "Tienda", "cajero": "Cajero", "sesiones": "Sesiones", "movimientos": "Gastos y retiros",
               "faltantes": "Faltantes", "sobrantes": "Sobrantes", "neto": "Neto"}
    montos = ["Gastos y retiros", "Faltantes", "Sobrantes", "Neto"]
    for por in ("tienda", "cajero"):
        st.markdown(f"**Por {por}**")
        tabla = arqueo.resumen_cajas(c, por, tolerancia).rename(columns=nombres)
        st.dataframe(_soles(tabla, montos), hide_index=True, width="stretch")

    revisar = ef[(ef["diferencia"].abs() > tolerancia + 1e-9) | (ef["movimientos"].abs() > 0.005)
                 | ((ef["apertura"] - ef["tienda"].map(usual)).abs() > 0.5)]
    st.markdown(f"**Sesiones a revisar** ({len(revisar)} de {len(ef)}): con diferencia, gasto o fondo distinto al usual")
    revisar = revisar.assign(fondo_usual=revisar["tienda"].map(usual)).sort_values("diferencia")
    columnas = {"fecha": "Fecha", "tienda": "Tienda", "cajero": "Cajero", "sesion": "Sesión",
                "apertura": "Fondo", "fondo_usual": "Fondo usual", "ventas": "Ventas",
                "movimientos": "Gastos y retiros", "sistema": "Sistema", "declarado": "Declarado",
                "diferencia": "Diferencia", "justificacion": "Justificación"}
    tabla = revisar[list(columnas)].rename(columns=columnas)
    tabla["Fecha"] = tabla["Fecha"].map(lambda d: d.strftime("%d/%m/%Y"))
    st.dataframe(
        _soles(tabla, ["Fondo", "Fondo usual", "Ventas", "Gastos y retiros", "Sistema", "Declarado", "Diferencia"]),
        hide_index=True, width="stretch",
    )


with tab_res:
    if cierres is not None and odoo.empty:
        st.info("Falta asignar las tiendas: en **1 · Odoo**, elige a qué local corresponde cada una.")
    elif odoo is None or odoo.empty:
        st.info("Carga el reporte de Odoo para ver el arqueo.")
    else:
        faltan = [n for n, d in (("CulquiPanel", culqi), ("Yape directo", yape)) if d is None]
        if contado is None:
            faltan.append("efectivo contado")
        if faltan:
            st.warning("Aún sin datos de: " + ", ".join(faltan) + ". Esas columnas quedan vacías, no en cero.")

        f1, f2, f3 = st.columns([1, 1, 2])
        tol = f1.number_input("Tolerancia (S/)", min_value=0.0, max_value=100.0, value=0.50, step=0.10, key="arq_tol",
                              help="Diferencias menores o iguales a esto se consideran cuadradas (redondeos).")
        detalle = arqueo.conciliar(odoo, culqi, yape, contado, tol, culqi_declarado=culqi_declarado)
        fmin, fmax = min(detalle["fecha"]), max(detalle["fecha"])
        # Por defecto, solo los días que cubre CulquiPanel: fuera de ese rango
        # todo Odoo saldría como faltante sin serlo.
        ini, fin = fmin, fmax
        if culqi is not None and not culqi.empty:
            comun = max(min(odoo["fecha"]), min(culqi["fecha"])), min(max(odoo["fecha"]), max(culqi["fecha"]))
            if comun[0] <= comun[1]:
                ini, fin = comun
        rango = f2.date_input("Periodo", value=(ini, fin), min_value=fmin, max_value=fmax,
                              format="DD/MM/YYYY", key=f"arq_rango_{ini}_{fin}_{fmin}_{fmax}")
        locales = f3.multiselect("Locales", sorted(detalle["local"].unique()),
                                 default=sorted(detalle["local"].unique()), key="arq_locales")
        if isinstance(rango, tuple) and len(rango) == 2:
            desde, hasta = rango
        else:
            desde = hasta = rango[0] if isinstance(rango, tuple) else rango
        detalle = detalle[(detalle["fecha"] >= desde) & (detalle["fecha"] <= hasta) & detalle["local"].isin(locales)]
        detalle = detalle.reset_index(drop=True)

        if detalle.empty:
            st.info("No hay datos en ese periodo y locales.")
        else:
            st.caption("Diferencia = real − Odoo. 🔴 negativo: faltante · 🟠 positivo: sobrante.")
            resumen = arqueo.resumen_por_local(detalle)
            total = resumen[resumen["local"] == "TOTAL"].iloc[0]

            k = st.columns(4)
            for col, titulo, campo in (
                (k[0], "Culqi", "dif_culqi"),
                (k[1], "Yape directo", "dif_yape"),
                (k[2], "Efectivo", "dif_efectivo"),
            ):
                v = total[campo]
                col.metric(titulo, "—" if pd.isna(v) else utils.money(v),
                           help="Real − Odoo en todo el periodo")
            k[3].metric("Días con diferencia", int(total["dias_con_diferencia"]), help=f"de {int(total['dias'])} días-local")

            st.subheader("Resumen por local")
            res_v = resumen.rename(columns={**arqueo.ETIQUETAS, "local": "Local", "dias": "Días",
                                            "dias_con_diferencia": "Días con dif."})
            orden = ["Local", "Días", "Días con dif."] + [arqueo.ETIQUETAS[c] for c in arqueo.COLUMNAS_MONTO]
            st.dataframe(_estilo(res_v[orden], tol), hide_index=True, width="stretch")

            st.subheader("Detalle por día")
            solo_dif = st.checkbox("Mostrar solo días con diferencia", value=False, key="arq_solo_dif")
            det = detalle[detalle["estado"] == "Diferencia"] if solo_dif else detalle
            det_v = det.copy()
            det_v["estado"] = det_v["estado"].map({"Cuadra": "✅ Cuadra", "Diferencia": "⚠️ Diferencia", "Sin datos": "— Sin datos"})
            det_v["fecha"] = det_v["fecha"].map(lambda d: d.strftime("%d/%m/%Y"))
            det_v = det_v.rename(columns=arqueo.ETIQUETAS)
            st.dataframe(_estilo(det_v, tol), hide_index=True, width="stretch")

            cajas = None
            if cierres is not None:
                cajas = cierres[(cierres["fecha"] >= desde) & (cierres["fecha"] <= hasta)
                                & cierres["local"].isin(locales)]
                # El fondo usual de cada tienda se calcula con todo el historial cargado.
                usual = cierres[cierres["metodo"] == "Efectivo"].groupby("tienda")["apertura"].median().to_dict()
                seccion_cajas(cajas, usual, tol)

            hojas_xlsx = {
                "Resumen": resumen.rename(columns=arqueo.ETIQUETAS).to_dict("records"),
                "Detalle": detalle.rename(columns=arqueo.ETIQUETAS).to_dict("records"),
                "Odoo": odoo.to_dict("records"),
            }
            if culqi is not None:
                hojas_xlsx["CulquiPanel"] = culqi.to_dict("records")
            if yape is not None:
                hojas_xlsx["Yape"] = yape.to_dict("records")
            if cajas is not None:
                hojas_xlsx["Cierres de caja"] = cajas.to_dict("records")
            elif contado is not None:
                hojas_xlsx["Efectivo contado"] = contado.to_dict("records")
            st.download_button(
                "⬇️ Descargar arqueo en Excel", utils.dict_list_to_xlsx_bytes(hojas_xlsx),
                file_name=f"arqueo_{desde.isoformat()}_{hasta.isoformat()}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
