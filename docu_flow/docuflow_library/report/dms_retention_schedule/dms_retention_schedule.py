import frappe
from frappe.utils import getdate

from docu_flow.utils import calculations as calc
from docu_flow.utils.reports import col
from docu_flow.utils.settings import today


def execute(filters=None):
	filters = frappe._dict(filters or {})
	where, params = ["(d.status in ('Obsolete', 'Archived') or d.legal_hold = 1)"], {}
	if filters.document_type:
		where.append("d.document_type = %(document_type)s")
		params["document_type"] = filters.document_type
	rows = frappe.db.sql(
		f"""select d.name, d.title, d.document_type, d.status, d.obsolete_on, d.disposal_due, d.legal_hold,
			d.legal_hold_reason, t.retention_policy, p.action, p.retention_years, p.trigger
		from `tabDMS Document` d
		join `tabDMS Document Type` t on t.name = d.document_type
		left join `tabDMS Retention Policy` p on p.name = t.retention_policy
		where {" and ".join(where)}
		order by d.disposal_due is null, d.disposal_due""",
		params,
		as_dict=True,
	)
	day = getdate(today())
	out = []
	for r in rows:
		r.state = calc.disposal_state(r.disposal_due, day, bool(r.legal_hold))
		if filters.state and r.state != filters.state:
			continue
		out.append(r)
	columns = [
		col("Document", "name", "Link", 120, "DMS Document"),
		col("Title", "title", "Data", 220),
		col("Type", "document_type", "Link", 120, "DMS Document Type"),
		col("Status", "status", "Data", 90),
		col("Obsolete On", "obsolete_on", "Date", 100),
		col("Policy", "retention_policy", "Link", 180, "DMS Retention Policy"),
		col("Disposal Due", "disposal_due", "Date", 100),
		col("When Due", "action", "Data", 90),
		col("State", "state", "Data", 110),
		col("Legal Hold Reason", "legal_hold_reason", "Data", 200),
	]
	return columns, out
