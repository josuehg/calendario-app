"""
Capa de acceso a datos — todas las consultas a Supabase viven aquí para que
las páginas de Streamlit no repitan lógica de base de datos.
"""
from datetime import date

import streamlit as st
from supabase import create_client, Client

DEFAULT_BRANCHES = [
    "Sucursal 1", "Sucursal 2", "Sucursal 3",
    "Sucursal 4", "Sucursal 5", "Sucursal 6",
]


@st.cache_resource
def get_client() -> Client:
    import utils  # local: evita el import circular utils <-> db

    url = utils.secret("SUPABASE_URL")
    key = utils.secret("SUPABASE_SERVICE_KEY")
    if not url or not key:
        raise RuntimeError("Faltan SUPABASE_URL y/o SUPABASE_SERVICE_KEY (en Secrets o variables de entorno).")
    return create_client(url, key)


# ---------- sucursales ----------

def get_branches():
    sb = get_client()
    res = sb.table("branches").select("name").order("id").execute()
    names = [r["name"] for r in res.data]
    return names if names else DEFAULT_BRANCHES


def get_branches_full():
    """Devuelve [{id, name, pin}, ...] para la página de Configuración."""
    sb = get_client()
    res = sb.table("branches").select("id, name, pin").order("id").execute()
    return res.data


def save_branches(rows):
    """Reemplaza la lista completa de sucursales, en orden.
    rows: lista de dicts {name, pin}. pin vacío se guarda como None."""
    sb = get_client()
    sb.table("branches").delete().neq("id", 0).execute()
    payload = [
        {"name": r["name"].strip(), "pin": (r.get("pin") or "").strip() or None}
        for r in rows if r["name"].strip()
    ]
    if payload:
        sb.table("branches").insert(payload).execute()


def find_branch_by_pin(pin):
    """Devuelve el nombre de la sucursal cuyo PIN coincide, o None."""
    pin = (pin or "").strip()
    if not pin:
        return None
    sb = get_client()
    res = sb.table("branches").select("name, pin").execute()
    for r in res.data:
        if r.get("pin") and r["pin"] == pin:
            return r["name"]
    return None


# ---------- proveedores ----------

def get_vendors():
    sb = get_client()
    res = sb.table("vendors").select("*").order("name").execute()
    return res.data


def get_vendor_by_name(name):
    sb = get_client()
    res = sb.table("vendors").select("*").eq("name", name).limit(1).execute()
    return res.data[0] if res.data else None


def get_vendor_by_ruc(ruc):
    ruc = (ruc or "").strip()
    if not ruc:
        return None
    sb = get_client()
    res = sb.table("vendors").select("*").eq("ruc", ruc).limit(1).execute()
    return res.data[0] if res.data else None


def create_vendor(data: dict):
    """Crea un proveedor nuevo. Lanza una excepción si el nombre o el RUC
    ya existen (restricción unique en la base de datos) — quien llama debe
    validar antes con get_vendors()/get_vendor_by_ruc() para dar un mensaje
    claro, y puede envolver esto en try/except como respaldo."""
    sb = get_client()
    return sb.table("vendors").insert(data).execute()


def update_vendor(vendor_id, data: dict):
    """Actualiza un proveedor existente por id (no por nombre, para que
    renombrarlo no cree una fila duplicada). Si cambia el nombre, arrastra
    el cambio a las facturas ya registradas (guardan el nombre como texto)."""
    sb = get_client()
    new_name = (data.get("name") or "").strip()
    prev = None
    if new_name:
        cur = sb.table("vendors").select("name").eq("id", vendor_id).limit(1).execute().data
        prev = cur[0]["name"] if cur else None
    res = sb.table("vendors").update(data).eq("id", vendor_id).execute()
    if prev and new_name and prev != new_name:
        sb.table("invoices").update({"vendor": new_name}).eq("vendor", prev).execute()
    return res


def delete_vendor(vendor_id):
    sb = get_client()
    return sb.table("vendors").delete().eq("id", vendor_id).execute()


# ---------- ajustes ----------

def get_settings():
    sb = get_client()
    res = sb.table("app_settings").select("*").eq("id", 1).limit(1).execute()
    return res.data[0] if res.data else {
        "track_contado": True, "letra_dias_pago_tipico": 8, "letra_dias_gracia_max": 10,
        "caja_saldo_inicial": 0.0, "caja_saldo_inicial_fecha": None,
    }


def save_settings(data: dict):
    sb = get_client()
    return sb.table("app_settings").update(data).eq("id", 1).execute()


# ---------- facturas ----------

def list_invoices():
    sb = get_client()
    res = sb.table("invoices").select("*").order("issue_date", desc=True).execute()
    return res.data


def create_invoice(data: dict):
    sb = get_client()
    return sb.table("invoices").insert(data).execute()


def update_invoice(invoice_id: str, data: dict):
    sb = get_client()
    return sb.table("invoices").update(data).eq("id", invoice_id).execute()


def delete_invoice(invoice_id: str):
    sb = get_client()
    return sb.table("invoices").delete().eq("id", invoice_id).execute()


def mark_invoice_paid(invoice_id: str, paid_at: str, paid_by: str | None = None):
    return update_invoice(invoice_id, {"status": "pagada", "paid_at": paid_at, "paid_by": paid_by})


def mark_invoice_validated(invoice_id: str, validated_by: str, validated_at: str):
    return update_invoice(invoice_id, {"validated": True, "validated_by": validated_by, "validated_at": validated_at})


def unmark_invoice_validated(invoice_id: str):
    return update_invoice(invoice_id, {"validated": False, "validated_by": None, "validated_at": None})


# ---------- canjes y letras ----------

def list_canjes():
    sb = get_client()
    return sb.table("canjes").select("*").execute().data


def list_canje_facturas():
    sb = get_client()
    return sb.table("canje_facturas").select("*").execute().data


def list_letras():
    sb = get_client()
    res = sb.table("letras").select("*").order("fecha_vencimiento").execute()
    return res.data


def create_canje(invoice_ids: list, letras: list, notes: str = "", created_by: str | None = None):
    """
    invoice_ids: lista de ids de facturas incluidas en el canje.
    letras: lista de dicts {numero, monto, fecha_vencimiento}.
    Marca las facturas incluidas como 'canjeada'.
    """
    sb = get_client()
    canje_res = sb.table("canjes").insert({"notes": notes, "created_by": created_by}).execute()
    canje_id = canje_res.data[0]["id"]

    sb.table("canje_facturas").insert(
        [{"canje_id": canje_id, "invoice_id": iid} for iid in invoice_ids]
    ).execute()

    sb.table("letras").insert(
        [
            {
                "canje_id": canje_id,
                "numero": l.get("numero", ""),
                "monto": l["monto"],
                "fecha_vencimiento": l["fecha_vencimiento"],
                "estado": "pendiente",
            }
            for l in letras
        ]
    ).execute()

    for iid in invoice_ids:
        sb.table("invoices").update({"status": "canjeada"}).eq("id", iid).execute()

    return canje_id


def mark_letra_paid(letra_id: str, fecha_pago: str, paid_by: str | None = None):
    sb = get_client()
    return sb.table("letras").update(
        {"estado": "pagada", "fecha_pago": fecha_pago, "paid_by": paid_by}
    ).eq("id", letra_id).execute()


def create_letra(data: dict):
    """Registra una letra ya programada, sin canje (canje_id queda null).
    data: {numero, monto, fecha_vencimiento, vendor, branch, notes}."""
    sb = get_client()
    return sb.table("letras").insert({**data, "estado": "pendiente"}).execute()


def update_letra(letra_id: str, data: dict):
    sb = get_client()
    return sb.table("letras").update(data).eq("id", letra_id).execute()


def delete_letra(letra_id: str):
    sb = get_client()
    return sb.table("letras").delete().eq("id", letra_id).execute()


# ---------- categorías de gasto ----------

def list_expense_categories():
    sb = get_client()
    res = sb.table("expense_categories").select("*").order("sort_order").order("name").execute()
    return res.data


def add_expense_category(name: str):
    sb = get_client()
    return sb.table("expense_categories").insert({"name": name.strip(), "sort_order": 50}).execute()


def rename_expense_category(cat_id: int, new_name: str):
    """Renombra la categoría y arrastra el cambio a los gastos ya guardados
    (category se guarda como texto en fixed_expenses y expenses) y a sus
    subcategorías."""
    sb = get_client()
    old = sb.table("expense_categories").select("name").eq("id", cat_id).limit(1).execute().data
    new_name = new_name.strip()
    sb.table("expense_categories").update({"name": new_name}).eq("id", cat_id).execute()
    if old:
        prev = old[0]["name"]
        sb.table("fixed_expenses").update({"category": new_name}).eq("category", prev).execute()
        sb.table("expenses").update({"category": new_name}).eq("category", prev).execute()
        sb.table("expense_subcategories").update({"category": new_name}).eq("category", prev).execute()


def delete_expense_category(cat_id: int):
    """Borra la categoría y sus subcategorías (los gastos ya guardados
    conservan el texto que tenían, igual que al borrar una subcategoría)."""
    sb = get_client()
    cat = sb.table("expense_categories").select("name").eq("id", cat_id).limit(1).execute().data
    res = sb.table("expense_categories").delete().eq("id", cat_id).execute()
    if cat:
        sb.table("expense_subcategories").delete().eq("category", cat[0]["name"]).execute()
    return res


# ---------- subcategorías de gasto ----------

def list_expense_subcategories(category: str | None = None):
    sb = get_client()
    q = sb.table("expense_subcategories").select("*").order("sort_order").order("name")
    if category:
        q = q.eq("category", category)
    return q.execute().data


def add_expense_subcategory(category: str, name: str):
    sb = get_client()
    return sb.table("expense_subcategories").insert(
        {"category": category, "name": name.strip(), "sort_order": 50}
    ).execute()


def rename_expense_subcategory(subcat_id: int, new_name: str):
    """Renombra la subcategoría y arrastra el cambio a los gastos ya
    guardados de esa misma categoría."""
    sb = get_client()
    old = sb.table("expense_subcategories").select("category, name").eq("id", subcat_id).limit(1).execute().data
    new_name = new_name.strip()
    sb.table("expense_subcategories").update({"name": new_name}).eq("id", subcat_id).execute()
    if old:
        cat, prev = old[0]["category"], old[0]["name"]
        sb.table("fixed_expenses").update({"subcategory": new_name}).eq("category", cat).eq("subcategory", prev).execute()
        sb.table("expenses").update({"subcategory": new_name}).eq("category", cat).eq("subcategory", prev).execute()


def delete_expense_subcategory(subcat_id: int):
    sb = get_client()
    return sb.table("expense_subcategories").delete().eq("id", subcat_id).execute()


# ---------- gastos fijos (plantillas recurrentes) ----------

def list_fixed_expenses(active_only: bool = False):
    sb = get_client()
    q = sb.table("fixed_expenses").select("*").order("name")
    if active_only:
        q = q.eq("active", True)
    return q.execute().data


def create_fixed_expense(data: dict):
    sb = get_client()
    return sb.table("fixed_expenses").insert(data).execute()


def update_fixed_expense(fx_id: int, data: dict):
    """Actualiza la plantilla y **sincroniza las cuotas futuras que aún están
    pendientes**: nombre, categoría, sucursal, monto y la fecha (si cambió el
    día de pago). Las cuotas ya pagadas u omitidas, y los meses pasados, no se
    tocan. Si la plantilla queda inactiva o fuera del rango de fin, sus cuotas
    futuras pendientes se eliminan."""
    import utils
    from datetime import date

    sb = get_client()
    res = sb.table("fixed_expenses").update(data).eq("id", fx_id).execute()

    fx = sb.table("fixed_expenses").select("*").eq("id", fx_id).limit(1).execute().data
    fx = fx[0] if fx else None
    pend = sb.table("expenses").select("*").eq("fixed_expense_id", fx_id).eq("status", "pendiente").execute().data
    if not fx or not pend:
        return res

    this_month = date.today().replace(day=1)
    end = date.fromisoformat(fx["end_month"]).replace(day=1) if fx.get("end_month") else None

    for e in pend:
        period = e.get("period") or ""
        parts = period.split("-")
        try:
            y, mo = int(parts[0]), int(parts[1])
        except (ValueError, IndexError):
            continue
        quincena = parts[2] if len(parts) > 2 else None  # "Q1" / "Q2" / None (mensual)
        first = date(y, mo, 1)
        if first < this_month:
            continue  # cuota vencida sin pagar: se ajusta a mano
        if not fx["active"] or (end and first > end):
            sb.table("expenses").delete().eq("id", e["id"]).execute()
            continue

        if fx.get("frequency") == "quincenal" and fx.get("pay_day_2"):
            # Repuntúa cualquier cuota suelta (period sin quincena, de cuando
            # era mensual) como la 1ra quincena; la 2da la crea
            # ensure_expense_instances en la siguiente carga de la página.
            q = quincena or "Q1"
            pay_day = fx["pay_day"] if q == "Q1" else fx["pay_day_2"]
            new_period = f"{y:04d}-{mo:02d}-{q}"
        else:
            if quincena == "Q2":
                # Volvió a ser mensual: la 2da quincena sobra.
                sb.table("expenses").delete().eq("id", e["id"]).execute()
                continue
            pay_day = fx["pay_day"]
            new_period = f"{y:04d}-{mo:02d}"

        day = utils.due_day_for_month(y, mo, pay_day)
        inicio = utils.fixed_start_date(fx)
        if inicio and date(y, mo, day) < inicio:
            # Antes del día en que empieza: la cuota que aún no vence sobra; una
            # ya vencida sin pagar no se toca (se ajusta a mano).
            if e["due_date"] >= date.today().isoformat():
                sb.table("expenses").delete().eq("id", e["id"]).execute()
            continue
        sb.table("expenses").update({
            "name": fx["name"],
            "category": fx["category"],
            "subcategory": fx.get("subcategory"),
            "branch": fx.get("branch"),
            "amount": fx["amount"],
            "due_date": date(y, mo, day).isoformat(),
            "period": new_period,
        }).eq("id", e["id"]).execute()
    return res


def delete_fixed_expense(fx_id: int):
    """Borra la plantilla. Las instancias ya generadas quedan (con
    fixed_expense_id en null por el ON DELETE SET NULL)."""
    sb = get_client()
    return sb.table("fixed_expenses").delete().eq("id", fx_id).execute()


# ---------- gastos concretos ----------

def list_expenses():
    sb = get_client()
    res = sb.table("expenses").select("*").order("due_date").execute()
    return res.data


def create_expense(data: dict):
    sb = get_client()
    return sb.table("expenses").insert(data).execute()


def update_expense(expense_id: str, data: dict):
    sb = get_client()
    return sb.table("expenses").update(data).eq("id", expense_id).execute()


def delete_expense(expense_id: str):
    sb = get_client()
    return sb.table("expenses").delete().eq("id", expense_id).execute()


def delete_future_fixed_expenses(fixed_expense_id: int, from_date: str):
    """Elimina las instancias 'pendiente' de un gasto fijo desde from_date
    (inclusive) en adelante, y desactiva la plantilla para que no se sigan
    generando más meses. Las ya pagadas quedan intactas, como historial."""
    if not fixed_expense_id:
        return
    sb = get_client()
    sb.table("expenses").delete().eq("fixed_expense_id", fixed_expense_id).eq(
        "status", "pendiente"
    ).gte("due_date", from_date).execute()
    sb.table("fixed_expenses").update({"active": False}).eq("id", fixed_expense_id).execute()


def set_expense_status(expense_id: str, status: str, paid_at: str | None = None, paid_by: str | None = None):
    return update_expense(expense_id, {"status": status, "paid_at": paid_at, "paid_by": paid_by})


# ---------- ingresos ----------

def list_incomes():
    sb = get_client()
    res = sb.table("incomes").select("*").order("date", desc=True).execute()
    return res.data


def create_income(data: dict):
    sb = get_client()
    return sb.table("incomes").insert(data).execute()


def update_income(income_id: str, data: dict):
    sb = get_client()
    return sb.table("incomes").update(data).eq("id", income_id).execute()


def delete_income(income_id: str):
    sb = get_client()
    return sb.table("incomes").delete().eq("id", income_id).execute()


# ---------- ingresos fijos mensuales (comisiones BCP, etc.) ----------
# Aparte de `incomes` (ventas de los locales): no entran en los indicadores ni
# en el promedio de venta, pero lo recibido sí suma al saldo de caja.
def list_fixed_incomes():
    sb = get_client()
    return sb.table("fixed_incomes").select("*").order("name").execute().data


def create_fixed_income(data: dict):
    sb = get_client()
    return sb.table("fixed_incomes").insert(data).execute()


def update_fixed_income(fi_id: str, data: dict):
    sb = get_client()
    return sb.table("fixed_incomes").update(data).eq("id", fi_id).execute()


def delete_fixed_income(fi_id: str):
    """Borra la plantilla; lo ya recibido queda en el historial (y en caja)."""
    sb = get_client()
    return sb.table("fixed_incomes").delete().eq("id", fi_id).execute()


def list_fixed_income_receipts():
    sb = get_client()
    return sb.table("fixed_income_receipts").select("*").order("date", desc=True).execute().data


def create_fixed_income_receipt(data: dict):
    sb = get_client()
    return sb.table("fixed_income_receipts").insert(data).execute()


def delete_fixed_income_receipt(receipt_id: str):
    sb = get_client()
    return sb.table("fixed_income_receipts").delete().eq("id", receipt_id).execute()


# ---------- escenarios guardados del Simulador ----------
def list_sim_scenarios():
    sb = get_client()
    return sb.table("sim_scenarios").select("*").order("created_at", desc=True).execute().data


def create_sim_scenario(data: dict):
    sb = get_client()
    return sb.table("sim_scenarios").insert(data).execute()


def delete_sim_scenario(scenario_id: str):
    sb = get_client()
    return sb.table("sim_scenarios").delete().eq("id", scenario_id).execute()


def ensure_expense_instances(months_ahead: int = 6):
    """Genera las filas de 'expenses' que faltan para cada gasto fijo activo,
    desde el mes actual hasta months_ahead meses adelante. Idempotente: solo
    inserta lo que no existe (además del índice único como red de seguridad).
    Se llama al abrir Gastos, Calendario y Presupuesto — no hay cron.
    La lógica pura vive en utils.fixed_expense_rows_to_create (testeable)."""
    import utils  # local: evita el import circular utils <-> db

    # Una vez por sesión y día (revisar en cada clic eran 2 consultas más por
    # página). Cualquier escritura desde la app borra la marca (ver
    # _invalida_cache), así un gasto fijo recién creado genera sus cuotas.
    hoy = date.today().isoformat()
    if st.session_state.get("_instancias_gastos_ok") == hoy:
        return
    fixed = list_fixed_expenses(active_only=True)
    if fixed:
        rows = utils.fixed_expense_rows_to_create(fixed, list_expenses(), date.today(), months_ahead)
        if rows:
            try:
                get_client().table("expenses").insert(rows).execute()
            except Exception:
                # carrera con otra sesión: el índice único ya cubrió el hueco
                pass
            st.cache_data.clear()
    st.session_state["_instancias_gastos_ok"] = hoy


# ---------- deudas (capital/saldo, separado de la cuota en gastos fijos) ----------

def list_debts(active_only: bool = False):
    sb = get_client()
    q = sb.table("debts").select("*")
    if active_only:
        q = q.eq("active", True)
    return q.order("creditor").execute().data


def create_debt(data: dict):
    sb = get_client()
    return sb.table("debts").insert(data).execute()


def update_debt(debt_id, data: dict):
    sb = get_client()
    return sb.table("debts").update(data).eq("id", debt_id).execute()


def delete_debt(debt_id):
    sb = get_client()
    return sb.table("debts").delete().eq("id", debt_id).execute()


# ---------- estrategia: campañas, capacitaciones, bitácora y metas ----------

def list_campaigns():
    sb = get_client()
    return sb.table("campaigns").select("*").order("start_date").execute().data


def create_campaign(data: dict):
    sb = get_client()
    return sb.table("campaigns").insert(data).execute()


def update_campaign(row_id: str, data: dict):
    sb = get_client()
    return sb.table("campaigns").update(data).eq("id", row_id).execute()


def delete_campaign(row_id: str):
    sb = get_client()
    return sb.table("campaigns").delete().eq("id", row_id).execute()


def list_trainings():
    sb = get_client()
    return sb.table("trainings").select("*").order("date").execute().data


def create_training(data: dict):
    sb = get_client()
    return sb.table("trainings").insert(data).execute()


def update_training(row_id: str, data: dict):
    sb = get_client()
    return sb.table("trainings").update(data).eq("id", row_id).execute()


def delete_training(row_id: str):
    sb = get_client()
    return sb.table("trainings").delete().eq("id", row_id).execute()


def list_log_entries():
    sb = get_client()
    return sb.table("strategy_log").select("*").order("entry_date").execute().data


def create_log_entry(data: dict):
    sb = get_client()
    return sb.table("strategy_log").insert(data).execute()


def update_log_entry(row_id: str, data: dict):
    sb = get_client()
    return sb.table("strategy_log").update(data).eq("id", row_id).execute()


def delete_log_entry(row_id: str):
    sb = get_client()
    return sb.table("strategy_log").delete().eq("id", row_id).execute()


def list_goals():
    sb = get_client()
    return sb.table("strategy_goals").select("*").order("created_at").execute().data


def create_goal(data: dict):
    sb = get_client()
    return sb.table("strategy_goals").insert(data).execute()


def update_goal(row_id: str, data: dict):
    sb = get_client()
    return sb.table("strategy_goals").update(data).eq("id", row_id).execute()


def delete_goal(row_id: str):
    sb = get_client()
    return sb.table("strategy_goals").delete().eq("id", row_id).execute()


# ---------- caché de lecturas ----------
# Streamlit vuelve a correr la página entera en cada clic, y cada corrida
# repetía todas sus consultas a Supabase (unas 8 en Calendario). Las lecturas
# se guardan un minuto; cualquier escritura hecha desde la app las invalida
# al instante. Lo que escriba el bot u otra PC se ve a más tardar en ese minuto.
import functools  # noqa: E402

_TTL_LECTURAS = 60
_LECTURAS = ("get_", "list_", "find_")
_ESCRITURAS = ("save_", "create_", "update_", "delete_", "mark_", "unmark_", "add_", "rename_", "set_")


def _invalida_cache(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        finally:
            st.cache_data.clear()
            # Un gasto fijo nuevo o editado necesita que ensure_expense_instances
            # vuelva a correr para generar sus cuotas, aunque ya haya corrido hoy.
            st.session_state.pop("_instancias_gastos_ok", None)
    return wrapper


for _nombre, _fn in list(globals().items()):
    if not callable(_fn) or getattr(_fn, "__module__", None) != __name__ or _nombre == "get_client":
        continue
    if _nombre.startswith(_LECTURAS):
        globals()[_nombre] = st.cache_data(ttl=_TTL_LECTURAS, show_spinner=False)(_fn)
    elif _nombre.startswith(_ESCRITURAS):
        globals()[_nombre] = _invalida_cache(_fn)
