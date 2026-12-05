"""
Estrategia comercial: campañas de retail farmacéutico y plan de capacitaciones.

Aquí solo hay lógica pura (fechas, plan anual base, alertas e indicadores),
sin Streamlit ni base de datos, para poder probarla sola. La interfaz está en
estrategia_ui.py y views/15, 16 y 17.
"""
from datetime import date, timedelta

CAMPAIGN_TYPES = ["Estacional", "Salud", "Comercial", "Institucional"]
CAMPAIGN_STATUS = {
    "planificada": "⚪ Planificada",
    "preparacion": "🟡 En preparación",
    "ejecucion": "🔵 En ejecución",
    "finalizada": "🟢 Finalizada",
    "cancelada": "⚫ Cancelada",
}
TRAINING_CATEGORIES = [
    "Normativa y buenas prácticas", "Producto y categoría", "Atención y ventas",
    "Operación de tienda", "Seguridad y salud", "Inducción",
]
TRAINING_MODES = ["Presencial", "Virtual", "En mostrador"]
TRAINING_AUDIENCES = ["Todo el personal", "Químicos farmacéuticos", "Técnicos en farmacia", "Caja y ventas", "Administradores de local"]
TRAINING_STATUS = {
    "programada": "⚪ Programada",
    "realizada": "🟢 Realizada",
    "reprogramada": "🟡 Reprogramada",
    "cancelada": "⚫ Cancelada",
}
LOG_TYPES = {
    "avance": "✅ Avance",
    "incidencia": "⚠️ Incidencia",
    "acuerdo": "🤝 Acuerdo",
    "resultado": "📈 Resultado",
    "nota": "📝 Nota",
}
PROMO_SERVICE = "Servicio gratuito en local"
PROMO_TYPES = [
    "Descuento directo", "2da unidad con descuento", "Pack o combo",
    "Obsequio por compra", "Cupón o puntos de recompra", PROMO_SERVICE,
]
# Mínimos por tipo de campaña. Son un punto de partida de marketing, no una
# norma: se ajustan aquí según el margen y el tamaño de la cadena.
PROMO_RULES = {
    "Estacional": {"promos": 4, "types": 3, "products": 20, "required": None, "slow": True},
    "Comercial": {"promos": 3, "types": 2, "products": 15, "required": "Pack o combo", "slow": True},
    "Salud": {"promos": 2, "types": 2, "products": 8, "required": PROMO_SERVICE, "slow": False},
    "Institucional": {"promos": 1, "types": 1, "products": 3, "required": PROMO_SERVICE, "slow": False},
}
_SUGGESTED_PROMOS = {
    "Estacional": ["Descuento directo", "2da unidad con descuento", "Pack o combo", "Cupón o puntos de recompra"],
    "Comercial": ["Pack o combo", "Descuento directo", "Obsequio por compra"],
    "Salud": [PROMO_SERVICE, "Descuento directo"],
    "Institucional": [PROMO_SERVICE],
}
GENERAL_RULES = [
    "Publicidad al público solo de productos de venta sin receta (Ley 29459).",
    "No promocionar fórmulas infantiles, biberones ni chupones; confirma el alcance con tu químico farmacéutico.",
    "El descuento nunca supera el margen del producto.",
    "Stock suficiente para toda la campaña antes de anunciarla.",
    "Nada vencido; lo próximo a vencer, solo dentro de lo que permite la norma e informando la fecha.",
    "En campañas de más de 30 días, renovar al menos una promoción cada mes.",
    "No más de 3 campañas activas a la vez en vitrina: una principal y las demás de apoyo.",
]
PASSING_SCORE = 14  # nota aprobatoria sugerida, escala 0 a 20


# ---------- fechas ----------

def nth_weekday(year, month, weekday, n):
    """El n-ésimo día de la semana (lunes=0 … domingo=6) de un mes."""
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def _habil(d):
    """Si cae domingo, pasa al lunes."""
    return d + timedelta(days=1) if d.weekday() == 6 else d


def _d(value):
    return date.fromisoformat(value) if isinstance(value, str) else value


# ---------- checklist de campaña ----------

# (días antes del inicio, tarea). La última se cuenta desde el cierre.
_TASKS_BEFORE = [
    (45, "Negociar bonificaciones o auspicio con laboratorios"),
    (30, "Confirmar stock y hacer pedido (revisar fechas de vencimiento)"),
    (15, "Preparar material POP, exhibición y precios"),
    (10, "Verificar que la publicidad al público sea solo de productos sin receta"),
    (7, "Capacitar al personal en la mecánica y la venta sugerida"),
    (0, "Montar exhibición en las sucursales"),
]
_TASK_CLOSE = (7, "Cerrar resultados: venta, gasto y aprendizajes")


def default_tasks(start, end):
    start, end = _d(start), _d(end)
    tasks = [
        {"task": text, "due": (start - timedelta(days=days)).isoformat(), "done": False}
        for days, text in _TASKS_BEFORE
    ]
    tasks.append({"task": _TASK_CLOSE[1], "due": (end + timedelta(days=_TASK_CLOSE[0])).isoformat(), "done": False})
    return tasks


def shift_tasks(tasks, old_start, new_start):
    """Al mover la fecha de inicio, las tareas pendientes se mueven igual."""
    delta = _d(new_start) - _d(old_start)
    return [
        t if t.get("done") or not t.get("due")
        else {**t, "due": (_d(t["due"]) + delta).isoformat()}
        for t in tasks
    ]


# ---------- promociones y reglas mínimas ----------

def default_promotions(kind):
    """Filas sugeridas para completar; no cuentan hasta tener productos."""
    return [{"type": t, "detail": "", "products": 0, "slow": False} for t in _SUGGESTED_PROMOS.get(kind, [])]


def active_promotions(promotions):
    """Las que ya son reales: tienen productos, o son un servicio descrito."""
    return [
        p for p in promotions or []
        if int(p.get("products") or 0) > 0 or (p.get("type") == PROMO_SERVICE and (p.get("detail") or "").strip())
    ]


def check_rules(kind, promotions):
    """Lista de lo que falta para cumplir los mínimos (vacía = cumple)."""
    rule = PROMO_RULES.get(kind)
    if not rule:
        return []
    live = active_promotions(promotions)
    types = {p["type"] for p in live}
    products = sum(int(p.get("products") or 0) for p in live)
    missing = []
    if len(live) < rule["promos"]:
        missing.append(f"promociones: {len(live)} de {rule['promos']}")
    if len(types) < rule["types"]:
        missing.append(f"tipos distintos: {len(types)} de {rule['types']}")
    if products < rule["products"]:
        missing.append(f"productos: {products} de {rule['products']}")
    if rule["required"] and rule["required"] not in types:
        missing.append(f"falta «{rule['required']}»")
    if rule["slow"] and not any(p.get("slow") for p in live):
        missing.append("ninguna promoción mueve stock lento")
    return missing


# ---------- plan anual base ----------

def campaign_template(year):
    """Calendario base de campañas de una botica en Arequipa: lluvias de verano,
    radiación UV muy alta, invierno frío y seco, y las fiestas locales. Es un
    punto de partida editable: fechas, productos y metas se ajustan después."""
    y = year
    madre = nth_weekday(y, 5, 6, 2)
    padre = nth_weekday(y, 6, 6, 3)
    nino = nth_weekday(y, 4, 6, 2)
    febrero_fin = date(y, 3, 1) - timedelta(days=1)
    rows = [
        ("Vacaciones y radiación UV: protección solar", "Estacional", date(y, 1, 5), febrero_fin,
         "Liderar la venta de cuidado de la piel e hidratación", "Protectores solares, labiales con filtro, rehidratantes"),
        ("Temporada de lluvias", "Estacional", date(y, 1, 5), date(y, 3, 31),
         "Tener stock ante malestares propios de las lluvias",
         "Sales de rehidratación, antisépticos, antifúngicos sin receta, botiquín del hogar"),
        ("San Valentín: salud sexual responsable", "Comercial", date(y, 2, 1), date(y, 2, 14),
         "Subir ticket promedio en cuidado personal", "Preservativos, cuidado íntimo, packs de regalo"),
        ("Regreso a clases", "Estacional", date(y, 2, 15), date(y, 3, 31),
         "Captar compra familiar escolar", "Vitaminas, pediculicidas, botiquín escolar, higiene"),
        ("Día de la Mujer: salud femenina", "Salud", date(y, 3, 1), date(y, 3, 15),
         "Fidelizar clientas", "Hierro, calcio, ácido fólico, cuidado íntimo"),
        ("Día Mundial de la Salud: chequeo gratuito", "Salud", date(y, 4, 1), date(y, 4, 10),
         "Atraer tráfico con servicios en local", "Control de presión y glucosa, tensiómetros, glucómetros"),
        ("Día del Niño", "Comercial", nino - timedelta(days=10), nino,
         "Impulsar categoría infantil", "Vitaminas infantiles, higiene del bebé"),
        ("Virgen de Chapi: botiquín del peregrino", "Comercial", date(y, 4, 24), date(y, 5, 3),
         "Atender a quienes peregrinan al santuario",
         "Protector solar, sales de rehidratación, cuidado de ampollas, abrigo de labios y piel"),
        ("Día de la Madre", "Comercial", date(y, 5, 1), madre,
         "Maximizar venta de regalo y dermocosmética", "Dermocosméticos, perfumería, packs"),
        ("Hipertensión arterial", "Salud", date(y, 5, 12), date(y, 5, 20),
         "Fidelizar pacientes crónicos", "Tensiómetros, programa de recompra de crónicos"),
        ("Frío y salud respiratoria", "Estacional", date(y, 5, 15), date(y, 8, 15),
         "Asegurar stock y venta sugerida en la temporada de frío",
         "Antigripales sin receta, solución salina, vitamina C, mascarillas, termómetros"),
        ("Aire seco: cuidado de piel y labios", "Estacional", date(y, 6, 1), date(y, 8, 31),
         "Venta sugerida de dermocosmética en la época seca",
         "Humectantes, labiales, lágrimas artificiales, protector solar"),
        ("Día del Padre", "Comercial", date(y, 6, 8), padre,
         "Impulsar cuidado masculino", "Cuidado personal, vitaminas, packs"),
        ("Fiestas Patrias", "Comercial", date(y, 7, 15), date(y, 7, 31),
         "Aprovechar la gratificación con ofertas", "Ofertas por categoría, canasta de botiquín"),
        ("Aniversario de Arequipa", "Comercial", date(y, 8, 1), date(y, 8, 16),
         "Aprovechar la principal fiesta comercial de la ciudad",
         "Ofertas por categoría, protector solar y rehidratantes para el corso"),
        ("Semana de la lactancia materna", "Salud", date(y, 8, 1), date(y, 8, 7),
         "Posicionar la botica en cuidado materno infantil", "Cuidado de la madre y del bebé (sin fórmulas, biberones ni chupones)"),
        ("Adulto mayor", "Salud", date(y, 8, 20), date(y, 8, 31),
         "Fidelizar al adulto mayor", "Calcio, suplementos, pañales de adulto"),
        ("Primavera: alergias y radiación UV", "Estacional", date(y, 9, 15), date(y, 11, 15),
         "Venta sugerida en alergias y fotoprotección",
         "Antialérgicos sin receta, solución salina, protectores solares"),
        ("Día Mundial del Corazón", "Salud", date(y, 9, 22), date(y, 9, 30),
         "Prevención cardiovascular", "Omega 3, tensiómetros, control de presión"),
        ("Prevención del cáncer de mama", "Institucional", date(y, 10, 1), date(y, 10, 31),
         "Reforzar imagen de botica comprometida", "Material informativo, activación en local"),
        ("Diabetes", "Salud", date(y, 11, 7), date(y, 11, 21),
         "Fidelizar pacientes crónicos", "Glucómetros, tiras, endulzantes, cuidado de pies"),
        ("Cyber / Black Friday", "Comercial", date(y, 11, 20), date(y, 11, 30),
         "Rotar inventario de lento movimiento", "Dermocosméticos, cuidado personal, próximos a vencer (dentro de norma)"),
        ("Navidad y fin de año", "Comercial", date(y, 12, 1), date(y, 12, 31),
         "Cerrar el año con venta de regalo", "Packs, perfumería, digestivos sin receta"),
    ]
    return [
        {
            "name": name, "campaign_type": kind, "start_date": start.isoformat(), "end_date": end.isoformat(),
            "status": "planificada", "branches": [], "owner": None, "objective": objective,
            "mechanic": None, "products": products, "budget": 0.0, "actual_cost": None,
            "sales_target": 0.0, "actual_sales": None, "tasks": default_tasks(start, end),
            "promotions": default_promotions(kind),
        }
        for name, kind, start, end, objective, products in rows
    ]


def training_template(year):
    """Plan base de capacitaciones: una o dos por mes, antes de cada temporada."""
    rows = [
        (1, 7, "Temporada de lluvias: orientación y signos de alarma", "Producto y categoría", 2, "Todo el personal"),
        (1, 12, "Radiación UV en Arequipa: protección solar y venta sugerida", "Producto y categoría", 2, "Caja y ventas"),
        (1, 22, "Buenas Prácticas de Dispensación", "Normativa y buenas prácticas", 3, "Químicos farmacéuticos"),
        (2, 9, "Campaña escolar: vitaminas y pediculosis", "Producto y categoría", 2, "Todo el personal"),
        (3, 10, "Buenas Prácticas de Almacenamiento y control de vencimientos", "Normativa y buenas prácticas", 3, "Todo el personal"),
        (4, 7, "Toma de presión y glucosa: protocolo en local", "Producto y categoría", 3, "Técnicos en farmacia"),
        (4, 21, "Venta consultiva y atención al cliente", "Atención y ventas", 3, "Todo el personal"),
        (5, 5, "Frío y aire seco: cuadros respiratorios y signos de alarma", "Producto y categoría", 2, "Todo el personal"),
        (6, 9, "Farmacovigilancia: reporte de reacciones adversas", "Normativa y buenas prácticas", 2, "Químicos farmacéuticos"),
        (7, 7, "Caja, cuadre y prevención de billetes falsos", "Operación de tienda", 2, "Caja y ventas"),
        (7, 21, "Plan de ventas por el Aniversario de Arequipa", "Atención y ventas", 2, "Todo el personal"),
        (8, 11, "Manejo de pacientes crónicos y fidelización", "Atención y ventas", 2, "Todo el personal"),
        (9, 8, "Alergias, radiación UV y dermocosmética", "Producto y categoría", 2, "Caja y ventas"),
        (10, 13, "Sismos y evacuación, primeros auxilios y extintores", "Seguridad y salud", 3, "Todo el personal"),
        (11, 3, "Diabetes: productos y orientación al paciente", "Producto y categoría", 2, "Todo el personal"),
        (11, 17, "Cierre de año: venta cruzada y ticket promedio", "Atención y ventas", 2, "Caja y ventas"),
        (12, 15, "Evaluación anual y plan del siguiente año", "Operación de tienda", 2, "Administradores de local"),
    ]
    return [
        {
            "topic": topic, "category": category, "date": _habil(date(year, month, day)).isoformat(),
            "hours": float(hours), "mode": "Presencial", "trainer": None, "audience": audience,
            "branches": [], "status": "programada", "campaign_id": None, "objective": None,
            "invited": 0, "attended": None, "passed": None, "avg_score": None,
        }
        for month, day, topic, category, hours, audience in rows
    ]


def missing_from_template(template, existing, name_key, date_key):
    """Lo del plan base que aún no está en ese año (compara por nombre), para
    poder volver a generar sin duplicar."""
    have = {(r[name_key].strip().lower(), r[date_key][:4]) for r in existing}
    return [r for r in template if (r[name_key].strip().lower(), r[date_key][:4]) not in have]


def of_year(rows, date_key, year):
    return [r for r in rows if (r.get(date_key) or "")[:4] == str(year)]


# ---------- alertas ----------

def pending_tasks(campaigns, today, days_ahead=14):
    """Tareas sin hacer, vencidas o que vencen pronto, de campañas vivas."""
    limit = today + timedelta(days=days_ahead)
    out = []
    for c in campaigns:
        if c.get("status") == "cancelada":
            continue
        for t in c.get("tasks") or []:
            if t.get("done") or not t.get("due"):
                continue
            due = _d(t["due"])
            if due <= limit:
                out.append({"campaign": c["name"], "task": t["task"], "due": due, "late": due < today})
    return sorted(out, key=lambda r: (r["due"], r["campaign"]))


def campaign_is_overdue(c, today):
    """Terminó su fecha y nadie la cerró."""
    return c.get("status") not in ("finalizada", "cancelada") and _d(c["end_date"]) < today


def training_is_overdue(t, today):
    return t.get("status") in ("programada", "reprogramada") and _d(t["date"]) < today


def task_progress(c):
    tasks = c.get("tasks") or []
    return sum(1 for t in tasks if t.get("done")), len(tasks)


# ---------- indicadores y metas ----------

def _ratio(a, b):
    return a / b * 100 if b else None


def campaign_kpis(campaigns, today):
    live = [c for c in campaigns if c.get("status") != "cancelada"]
    done = [c for c in live if c.get("status") == "finalizada"]
    # "Debían estar hechas": las ya finalizadas y las que pasaron su fecha.
    due = [c for c in live if c.get("status") == "finalizada" or _d(c["end_date"]) < today]
    with_sales = [c for c in live if c.get("actual_sales") is not None]
    sales = sum(float(c["actual_sales"]) for c in with_sales)
    target_of_closed = sum(float(c.get("sales_target") or 0) for c in with_sales)
    with_cost = [c for c in with_sales if c.get("actual_cost")]
    cost = sum(float(c["actual_cost"]) for c in with_cost)
    tasks = [task_progress(c) for c in live]
    return {
        "total": len(live),
        "finished": len(done),
        "plan_compliance": _ratio(len(done), len(due)),
        "budget": sum(float(c.get("budget") or 0) for c in live),
        "spent": sum(float(c.get("actual_cost") or 0) for c in live),
        "sales_target": sum(float(c.get("sales_target") or 0) for c in live),
        "sales": sales,
        "sales_compliance": _ratio(sales, target_of_closed),
        "sales_per_sol": sum(float(c["actual_sales"]) for c in with_cost) / cost if cost else None,
        "task_compliance": _ratio(sum(d for d, _ in tasks), sum(n for _, n in tasks)),
        "rules_compliance": _ratio(
            sum(1 for c in live if not check_rules(c.get("campaign_type"), c.get("promotions"))), len(live)),
    }


def training_kpis(trainings, today):
    live = [t for t in trainings if t.get("status") != "cancelada"]
    done = [t for t in live if t.get("status") == "realizada"]
    due = [t for t in live if t.get("status") == "realizada" or _d(t["date"]) < today]
    counted = [t for t in done if t.get("attended") is not None]
    attended = sum(int(t["attended"]) for t in counted)
    invited = sum(int(t.get("invited") or 0) for t in counted if t.get("invited"))
    attended_of_invited = sum(int(t["attended"]) for t in counted if t.get("invited"))
    graded = [t for t in counted if t.get("passed") is not None and t["attended"]]
    scored = [t for t in counted if t.get("avg_score") is not None and t["attended"]]
    weight = sum(int(t["attended"]) for t in scored)
    return {
        "total": len(live),
        "done": len(done),
        "plan_compliance": _ratio(len(done), len(due)),
        "hours": sum(float(t.get("hours") or 0) for t in done),
        "person_hours": sum(float(t.get("hours") or 0) * int(t["attended"]) for t in counted),
        "attendees": attended,
        "attendance": _ratio(attended_of_invited, invited),
        "approval": _ratio(sum(int(t["passed"]) for t in graded), sum(int(t["attended"]) for t in graded)),
        "avg_score": sum(float(t["avg_score"]) * int(t["attended"]) for t in scored) / weight if weight else None,
    }


# Indicadores que la app calcula sola: clave -> (nombre, unidad, meta sugerida)
AUTO_INDICATORS = {
    "campanas": {
        "plan_compliance": ("Cumplimiento del plan de campañas", "%", 90),
        "task_compliance": ("Checklist de campañas completado", "%", 90),
        "rules_compliance": ("Campañas que cumplen las reglas mínimas", "%", 100),
        "sales_compliance": ("Cumplimiento de la meta de venta", "%", 100),
        "sales": ("Venta de campañas", "S/", 0),
        "sales_per_sol": ("Venta por cada S/ 1 invertido", "S/", 0),
        "finished": ("Campañas finalizadas", "campañas", 0),
    },
    "capacitaciones": {
        "plan_compliance": ("Cumplimiento del plan de capacitación", "%", 90),
        "attendance": ("Asistencia de convocados", "%", 85),
        "approval": ("Aprobación de evaluaciones", "%", 80),
        "avg_score": ("Nota promedio (0-20)", "puntos", 15),
        "person_hours": ("Horas-persona de capacitación", "horas", 0),
        "done": ("Capacitaciones realizadas", "sesiones", 0),
    },
}


def goal_progress(goal, kpis):
    """(valor actual, avance 0-1 para la barra, ¿cumplida?). Sin dato: (None, 0, False)."""
    key = goal.get("indicator")
    value = goal.get("manual_value") if key == "manual" else kpis.get(key)
    if value is None:
        return None, 0.0, False
    value, target = float(value), float(goal.get("target") or 0)
    if goal.get("lower_is_better"):
        met = value <= target
        ratio = 1.0 if met else (target / value if value else 0.0)
    else:
        met = target > 0 and value >= target
        ratio = value / target if target > 0 else 0.0
    return value, max(0.0, min(ratio, 1.0)), met


def suggested_goals(area, year, existing):
    """Metas porcentuales sugeridas que aún no existen. Las de montos (meta 0)
    no se crean solas: dependen del negocio."""
    have = {g["indicator"] for g in existing if g["area"] == area and g["year"] == year}
    return [
        {"year": year, "area": area, "name": name, "indicator": key, "unit": unit,
         "target": float(target), "manual_value": None, "lower_is_better": False}
        for key, (name, unit, target) in AUTO_INDICATORS[area].items()
        if target > 0 and key not in have
    ]


def sales_during(incomes, campaign):
    """Venta TOTAL de los locales de la campaña en sus fechas (no solo la de
    los productos en promoción). Devuelve (monto, días con registro)."""
    start, end = campaign["start_date"], campaign["end_date"]
    mine = [
        i for i in incomes
        if start <= i["date"] <= end and (not campaign["branches"] or i["branch"] in campaign["branches"])
    ]
    return round(sum(float(i["amount"]) for i in mine), 2), len({i["date"] for i in mine})
