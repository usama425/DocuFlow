import frappe
from frappe.utils import flt, getdate

from docu_flow.utils.reports import col, doc_permission
from docu_flow.utils.settings import today


def execute(filters=None):
	filters = frappe._dict(filters or {})
	where, params = ["1=1"], {"today": getdate(today())}
	if filters.document_type:
		where.append("d.document_type = %(document_type)s")
		params["document_type"] = filters.document_type
	if filters.document:
		where.append("a.document = %(document)s")
		params["document"] = filters.document
	person = filters.group_by == "Person"
	key = "a.user" if person else "a.document, d.title, a.version"
	rows = frappe.db.sql(
		f"""select {"a.user" if person else "a.document, d.title, a.version"},
			count(*) as required,
			sum(a.status = 'Acknowledged') as acknowledged,
			sum(a.status = 'Pending') as pending,
			sum(a.status = 'Pending' and a.due_date < %(today)s) as overdue
		from `tabDMS Acknowledgement` a join `tabDMS Document` d on d.name = a.document
		where {" and ".join(where)}{doc_permission("d")}
		group by {key}
		order by overdue desc, pending desc""",
		params,
		as_dict=True,
	)
	for r in rows:
		r.percent = flt(100.0 * (r.acknowledged or 0) / r.required, 1) if r.required else 0
	first = (
		[col("Person", "user", "Link", 200, "User")]
		if person
		else [
			col("Document", "document", "Link", 120, "DMS Document"),
			col("Title", "title", "Data", 220),
			col("Version", "version", "Link", 150, "DMS Document Version"),
		]
	)
	columns = [
		*first,
		col("Required", "required", "Int", 90),
		col("Confirmed", "acknowledged", "Int", 90),
		col("Pending", "pending", "Int", 90),
		col("Overdue", "overdue", "Int", 90),
		col("Confirmed %", "percent", "Percent", 110),
	]
	return columns, rows
