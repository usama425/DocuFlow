import frappe
from frappe.utils import add_days, cint, getdate

from docu_flow.utils import calculations as calc
from docu_flow.utils.reports import col, doc_permission
from docu_flow.utils.settings import setting_int, today


def execute(filters=None):
	filters = frappe._dict(filters or {})
	day = getdate(today())
	horizon = add_days(day, cint(filters.days) if filters.days is not None else 60)
	where, params = ["d.status = 'Published'", "d.next_review_date <= %(horizon)s"], {"horizon": horizon}
	for key in ("document_type", "document_owner"):
		if filters.get(key):
			where.append(f"d.{key} = %({key})s")
			params[key] = filters[key]
	rows = frappe.db.sql(
		f"""select d.name, d.title, d.document_type, d.document_owner, d.current_version,
			d.effective_date, d.next_review_date, d.review_cycle_months
		from `tabDMS Document` d where {" and ".join(where)}{doc_permission("d")}
		order by d.next_review_date""",
		params,
		as_dict=True,
	)
	warn = setting_int("review_warning_days", 30)
	counts = {"Overdue": 0, "Due Soon": 0, "OK": 0}
	for r in rows:
		r.state = calc.review_state(r.next_review_date, day, warn)
		r.days_left = (getdate(r.next_review_date) - day).days
		counts[r.state] = counts.get(r.state, 0) + 1
	columns = [
		col("Document", "name", "Link", 120, "DMS Document"),
		col("Title", "title", "Data", 240),
		col("Type", "document_type", "Link", 120, "DMS Document Type"),
		col("Owner", "document_owner", "Link", 160, "User"),
		col("Version", "current_version", "Data", 70),
		col("Effective", "effective_date", "Date", 100),
		col("Review Due", "next_review_date", "Date", 100),
		col("Days Left", "days_left", "Int", 80),
		col("State", "state", "Data", 90),
		col("Cycle (months)", "review_cycle_months", "Int", 100),
	]
	summary = [
		{
			"label": "Overdue",
			"value": counts["Overdue"],
			"indicator": "Red" if counts["Overdue"] else "Green",
		},
		{"label": "Due Soon", "value": counts["Due Soon"], "indicator": "Orange"},
	]
	return columns, rows, None, None, summary
