"""Base de datos en memoria que imita la superficie pública de db.py.

Se instala en sys.modules['db'] (ver conftest.py) para que las páginas de
Streamlit y las utilidades corran en los tests sin Supabase.
"""
import copy
import itertools
from datetime import date, datetime, timezone


class FakeDB:
    def __init__(self):
        self._branches = [
            {"id": i + 1, "name": n, "pin": None}
            for i, n in enumerate(["Sucursal 1", "Sucursal 2", "Sucursal 3"])
        ]
        self.vendors = []
        self.invoices = []
        self.canjes = []
        self.canje_facturas = []
        self.letras = []
        self.settings = {
            "track_contado": True, "letra_dias_pago_tipico": 8, "letra_dias_gracia_max": 10,
            "caja_saldo_inicial": 0.0, "caja_saldo_inicial_fecha": None,
        }
        self.expense_categories = [
            {"id": 1, "name": "Alquiler", "sort_order": 1},
            {"id": 2, "name": "Servicios", "sort_order": 2},
            {"id": 3, "name": "Planilla", "sort_order": 3},
        ]
        self.expense_subcategories = []
        self.fixed_expenses = []
        self.expenses = []
        self.debts = []
        self.incomes = []
        self.fixed_incomes = []
        self.fixed_income_receipts = []
        self.sim_scenarios = []
        self.campaigns = []
        self.trainings = []
        self.log_entries = []
        self.goals = []
        self._seq = itertools.count(1)

    def _nid(self, prefix):
        return f"{prefix}{next(self._seq)}"

    # ---- sucursales ----
    def get_branches(self):
        return [b["name"] for b in self._branches]

    def get_branches_full(self):
        return [dict(b) for b in self._branches]

    def save_branches(self, rows):
        self._branches = [
            {"id": i + 1, "name": r["name"].strip(), "pin": (r.get("pin") or "").strip() or None}
            for i, r in enumerate(rows) if r["name"].strip()
        ]

    def find_branch_by_pin(self, pin):
        pin = (pin or "").strip()
        return next((b["name"] for b in self._branches if b.get("pin") and b["pin"] == pin), None)

    # ---- proveedores ----
    def get_vendors(self):
        return [dict(v) for v in sorted(self.vendors, key=lambda v: v["name"].lower())]

    def get_vendor_by_name(self, name):
        return next((dict(v) for v in self.vendors if v["name"] == name), None)

    def get_vendor_by_ruc(self, ruc):
        ruc = (ruc or "").strip()
        if not ruc:
            return None
        return next((dict(v) for v in self.vendors if (v.get("ruc") or "") == ruc), None)

    def create_vendor(self, data):
        low = data["name"].strip().lower()
        if any(v["name"].strip().lower() == low for v in self.vendors):
            raise ValueError("nombre duplicado")
        if data.get("ruc") and any((v.get("ruc") or "") == data["ruc"] for v in self.vendors):
            raise ValueError("ruc duplicado")
        row = {"id": next(self._seq), **data}
        self.vendors.append(row)
        return row

    def update_vendor(self, vid, data):
        new_name = (data.get("name") or "").strip()
        prev = None
        for v in self.vendors:
            if v["id"] == vid:
                prev = v["name"]
                v.update(data)
        if prev and new_name and prev != new_name:
            for i in self.invoices:
                if i.get("vendor") == prev:
                    i["vendor"] = new_name

    def delete_vendor(self, vid):
        self.vendors[:] = [v for v in self.vendors if v["id"] != vid]

    # ---- ajustes ----
    def get_settings(self):
        return dict(self.settings)

    def save_settings(self, data):
        self.settings.update(data)

    # ---- facturas ----
    def list_invoices(self):
        return [dict(i) for i in sorted(self.invoices, key=lambda i: i.get("issue_date", ""), reverse=True)]

    def create_invoice(self, data):
        from datetime import datetime, timezone

        row = {"id": self._nid("inv"),
               "created_at": datetime.now(timezone.utc).isoformat(), **data}
        self.invoices.append(row)
        return row

    def update_invoice(self, iid, data):
        for i in self.invoices:
            if i["id"] == iid:
                i.update(data)

    def delete_invoice(self, iid):
        self.invoices[:] = [i for i in self.invoices if i["id"] != iid]

    def mark_invoice_paid(self, iid, paid_at, paid_by=None):
        self.update_invoice(iid, {"status": "pagada", "paid_at": paid_at, "paid_by": paid_by})

    def mark_invoice_validated(self, iid, validated_by, validated_at):
        self.update_invoice(iid, {"validated": True, "validated_by": validated_by, "validated_at": validated_at})

    def unmark_invoice_validated(self, iid):
        self.update_invoice(iid, {"validated": False, "validated_by": None, "validated_at": None})

    # ---- canjes / letras ----
    def list_canjes(self):
        return [dict(c) for c in self.canjes]

    def list_canje_facturas(self):
        return [dict(c) for c in self.canje_facturas]

    def list_letras(self):
        return [dict(l) for l in sorted(self.letras, key=lambda l: l["fecha_vencimiento"])]

    def create_canje(self, invoice_ids, letras, notes="", created_by=None):
        cid = self._nid("canje")
        self.canjes.append({"id": cid, "notes": notes, "created_by": created_by})
        for iid in invoice_ids:
            self.canje_facturas.append({"canje_id": cid, "invoice_id": iid})
            self.update_invoice(iid, {"status": "canjeada"})
        for l in letras:
            self.letras.append({
                "id": self._nid("letra"), "canje_id": cid, "numero": l.get("numero", ""),
                "monto": l["monto"], "fecha_vencimiento": l["fecha_vencimiento"], "estado": "pendiente",
            })
        return cid

    def mark_letra_paid(self, lid, fecha_pago, paid_by=None):
        for l in self.letras:
            if l["id"] == lid:
                l.update({"estado": "pagada", "fecha_pago": fecha_pago, "paid_by": paid_by})

    def create_letra(self, data):
        row = {"id": self._nid("letra"), "canje_id": None, "estado": "pendiente",
               "vendor": None, "branch": None, "notes": None, **data}
        self.letras.append(row)
        return row

    def update_letra(self, lid, data):
        for l in self.letras:
            if l["id"] == lid:
                l.update(data)

    def delete_letra(self, lid):
        self.letras[:] = [l for l in self.letras if l["id"] != lid]

    # ---- categorías de gasto ----
    def list_expense_categories(self):
        return [dict(c) for c in sorted(self.expense_categories, key=lambda c: (c["sort_order"], c["name"]))]

    def add_expense_category(self, name):
        self.expense_categories.append({"id": next(self._seq), "name": name.strip(), "sort_order": 50})

    def rename_expense_category(self, cid, new_name):
        cat = next((c for c in self.expense_categories if c["id"] == cid), None)
        if not cat:
            return
        prev, new_name = cat["name"], new_name.strip()
        cat["name"] = new_name
        for f in self.fixed_expenses:
            if f["category"] == prev:
                f["category"] = new_name
        for e in self.expenses:
            if e["category"] == prev:
                e["category"] = new_name
        for s in self.expense_subcategories:
            if s["category"] == prev:
                s["category"] = new_name

    def delete_expense_category(self, cid):
        cat = next((c for c in self.expense_categories if c["id"] == cid), None)
        self.expense_categories[:] = [c for c in self.expense_categories if c["id"] != cid]
        if cat:
            self.expense_subcategories[:] = [s for s in self.expense_subcategories if s["category"] != cat["name"]]

    # ---- subcategorías de gasto ----
    def list_expense_subcategories(self, category=None):
        rows = [dict(s) for s in sorted(self.expense_subcategories, key=lambda s: (s["sort_order"], s["name"]))]
        return [s for s in rows if s["category"] == category] if category else rows

    def add_expense_subcategory(self, category, name):
        self.expense_subcategories.append({
            "id": next(self._seq), "category": category, "name": name.strip(), "sort_order": 50,
        })

    def rename_expense_subcategory(self, sid, new_name):
        sub = next((s for s in self.expense_subcategories if s["id"] == sid), None)
        if not sub:
            return
        cat, prev, new_name = sub["category"], sub["name"], new_name.strip()
        sub["name"] = new_name
        for f in self.fixed_expenses:
            if f["category"] == cat and f.get("subcategory") == prev:
                f["subcategory"] = new_name
        for e in self.expenses:
            if e["category"] == cat and e.get("subcategory") == prev:
                e["subcategory"] = new_name

    def delete_expense_subcategory(self, sid):
        self.expense_subcategories[:] = [s for s in self.expense_subcategories if s["id"] != sid]

    # ---- gastos fijos ----
    def list_fixed_expenses(self, active_only=False):
        rows = [dict(f) for f in sorted(self.fixed_expenses, key=lambda f: f["name"].lower())]
        return [f for f in rows if f["active"]] if active_only else rows

    def create_fixed_expense(self, data):
        row = {
            "id": max([f["id"] for f in self.fixed_expenses], default=0) + 1,
            "active": True, "start_month": None, "end_month": None, "notes": None, "subcategory": None,
            "frequency": "mensual", "pay_day_2": None,
            **data,
        }
        self.fixed_expenses.append(row)
        return row

    def update_fixed_expense(self, fid, data):
        import utils
        from datetime import date

        fx = None
        for f in self.fixed_expenses:
            if f["id"] == fid:
                f.update(data)
                fx = f
        if not fx:
            return
        this_month = date.today().replace(day=1)
        end = date.fromisoformat(fx["end_month"]).replace(day=1) if fx.get("end_month") else None
        keep = []
        for e in self.expenses:
            if e.get("fixed_expense_id") != fid or e["status"] != "pendiente":
                keep.append(e)
                continue
            parts = (e.get("period") or "").split("-")
            try:
                y, mo = int(parts[0]), int(parts[1])
            except (ValueError, IndexError):
                keep.append(e)
                continue
            quincena = parts[2] if len(parts) > 2 else None
            first = date(y, mo, 1)
            if first < this_month:
                keep.append(e)
                continue
            if not fx["active"] or (end and first > end):
                continue  # se elimina

            if fx.get("frequency") == "quincenal" and fx.get("pay_day_2"):
                q = quincena or "Q1"
                pay_day = fx["pay_day"] if q == "Q1" else fx["pay_day_2"]
                new_period = f"{y:04d}-{mo:02d}-{q}"
            else:
                if quincena == "Q2":
                    continue  # se elimina: sobra al volver a mensual
                pay_day = fx["pay_day"]
                new_period = f"{y:04d}-{mo:02d}"

            day = utils.due_day_for_month(y, mo, pay_day)
            inicio = utils.fixed_start_date(fx)
            if inicio and date(y, mo, day) < inicio:
                if e["due_date"] >= date.today().isoformat():
                    continue  # se elimina
                keep.append(e)
                continue
            e.update({"name": fx["name"], "category": fx["category"], "subcategory": fx.get("subcategory"),
                      "branch": fx.get("branch"), "amount": fx["amount"],
                      "due_date": date(y, mo, day).isoformat(), "period": new_period})
            keep.append(e)
        self.expenses[:] = keep

    def delete_fixed_expense(self, fid):
        self.fixed_expenses[:] = [f for f in self.fixed_expenses if f["id"] != fid]

    # ---- gastos concretos ----
    def list_expenses(self):
        return [dict(e) for e in sorted(self.expenses, key=lambda e: e["due_date"])]

    def create_expense(self, data):
        row = {"id": self._nid("exp"), "fixed_expense_id": None, "period": None, "notes": None,
               "subcategory": None, **data}
        self.expenses.append(row)
        return row

    def update_expense(self, eid, data):
        for e in self.expenses:
            if e["id"] == eid:
                e.update(data)

    def delete_expense(self, eid):
        self.expenses[:] = [e for e in self.expenses if e["id"] != eid]

    def delete_future_fixed_expenses(self, fixed_expense_id, from_date):
        self.expenses[:] = [
            e for e in self.expenses
            if not (e.get("fixed_expense_id") == fixed_expense_id and e["status"] == "pendiente"
                    and e["due_date"] >= from_date)
        ]
        for f in self.fixed_expenses:
            if f["id"] == fixed_expense_id:
                f["active"] = False

    def set_expense_status(self, eid, status, paid_at=None, paid_by=None):
        self.update_expense(eid, {"status": status, "paid_at": paid_at, "paid_by": paid_by})

    def ensure_expense_instances(self, months_ahead=6):
        import utils

        active = self.list_fixed_expenses(active_only=True)
        rows = utils.fixed_expense_rows_to_create(active, self.list_expenses(), date.today(), months_ahead)
        for r in rows:
            self.create_expense(r)

    # ---- ingresos ----
    def list_incomes(self):
        return [dict(i) for i in sorted(self.incomes, key=lambda i: i["date"], reverse=True)]

    def create_income(self, data):
        row = {"id": self._nid("inc"), "notes": None, "registered_by": None, "source": "app", **data}
        self.incomes.append(row)
        return row

    def update_income(self, iid, data):
        for i in self.incomes:
            if i["id"] == iid:
                i.update(data)

    def delete_income(self, iid):
        self.incomes[:] = [i for i in self.incomes if i["id"] != iid]

    # ---- ingresos fijos ----
    def list_fixed_incomes(self):
        return [dict(f) for f in sorted(self.fixed_incomes, key=lambda f: f["name"].lower())]

    def create_fixed_income(self, data):
        row = {"id": self._nid("fi"), "active": True, "notes": None, **data}
        self.fixed_incomes.append(row)
        return row

    def update_fixed_income(self, fid, data):
        for f in self.fixed_incomes:
            if f["id"] == fid:
                f.update(data)

    def delete_fixed_income(self, fid):
        self.fixed_incomes[:] = [f for f in self.fixed_incomes if f["id"] != fid]
        for r in self.fixed_income_receipts:
            if r["fixed_income_id"] == fid:
                r["fixed_income_id"] = None

    def list_fixed_income_receipts(self):
        return [dict(r) for r in sorted(self.fixed_income_receipts, key=lambda r: r["date"], reverse=True)]

    def create_fixed_income_receipt(self, data):
        if any(r["fixed_income_id"] == data.get("fixed_income_id") and r["period"] == data["period"]
               for r in self.fixed_income_receipts if data.get("fixed_income_id")):
            raise ValueError("duplicate key value violates unique constraint")
        row = {"id": self._nid("fir"), "registered_by": None, **data}
        self.fixed_income_receipts.append(row)
        return row

    def delete_fixed_income_receipt(self, rid):
        self.fixed_income_receipts[:] = [r for r in self.fixed_income_receipts if r["id"] != rid]

    # ---- escenarios del simulador ----
    def list_sim_scenarios(self):
        return [dict(e) for e in reversed(self.sim_scenarios)]

    def create_sim_scenario(self, data):
        row = {"id": self._nid("esc"), "created_at": datetime.now(timezone.utc).isoformat(), **data}
        self.sim_scenarios.append(row)
        return row

    def delete_sim_scenario(self, eid):
        self.sim_scenarios[:] = [e for e in self.sim_scenarios if e["id"] != eid]

    # ---- deudas ----
    def list_debts(self, active_only=False):
        rows = [d for d in self.debts if (not active_only or d["active"])]
        return [dict(d) for d in sorted(rows, key=lambda d: d["creditor"].lower())]

    def create_debt(self, data):
        row = {
            "id": self._nid("debt"), "debt_type": "bancario", "fixed_expense_id": None, "rate_pct": None,
            "rate_period": None, "monthly_payment": None, "start_date": None,
            "end_date": None, "notes": None, "active": True,
            **data,
        }
        self.debts.append(row)
        return row

    def update_debt(self, debt_id, data):
        for d in self.debts:
            if d["id"] == debt_id:
                d.update(data)

    def delete_debt(self, debt_id):
        self.debts[:] = [d for d in self.debts if d["id"] != debt_id]

    # ---- estrategia ----

    def list_campaigns(self):
        return copy.deepcopy(sorted(self.campaigns, key=lambda r: r["start_date"]))

    def create_campaign(self, data):
        row = {"id": self._nid("campaign"), **copy.deepcopy(data)}
        self.campaigns.append(row)
        return row

    def update_campaign(self, row_id, data):
        for r in self.campaigns:
            if r["id"] == row_id:
                r.update(copy.deepcopy(data))

    def delete_campaign(self, row_id):
        self.campaigns[:] = [r for r in self.campaigns if r["id"] != row_id]

    def list_trainings(self):
        return copy.deepcopy(sorted(self.trainings, key=lambda r: r["date"]))

    def create_training(self, data):
        row = {"id": self._nid("training"), **copy.deepcopy(data)}
        self.trainings.append(row)
        return row

    def update_training(self, row_id, data):
        for r in self.trainings:
            if r["id"] == row_id:
                r.update(copy.deepcopy(data))

    def delete_training(self, row_id):
        self.trainings[:] = [r for r in self.trainings if r["id"] != row_id]

    def list_log_entries(self):
        return copy.deepcopy(sorted(self.log_entries, key=lambda r: r["entry_date"]))

    def create_log_entry(self, data):
        row = {"id": self._nid("log_entry"), **copy.deepcopy(data)}
        self.log_entries.append(row)
        return row

    def update_log_entry(self, row_id, data):
        for r in self.log_entries:
            if r["id"] == row_id:
                r.update(copy.deepcopy(data))

    def delete_log_entry(self, row_id):
        self.log_entries[:] = [r for r in self.log_entries if r["id"] != row_id]

    def list_goals(self):
        return copy.deepcopy(sorted(self.goals, key=lambda r: r["year"]))

    def create_goal(self, data):
        row = {"id": self._nid("goal"), **copy.deepcopy(data)}
        self.goals.append(row)
        return row

    def update_goal(self, row_id, data):
        for r in self.goals:
            if r["id"] == row_id:
                r.update(copy.deepcopy(data))

    def delete_goal(self, row_id):
        self.goals[:] = [r for r in self.goals if r["id"] != row_id]
