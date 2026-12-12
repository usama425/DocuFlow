import frappe

from docu_flow.utils.reports import col
from docu_flow.utils.roles import AUDITOR, MANAGER, require


def execute(filters=None):
	require(MANAGER, AUDITOR)
	filters = frappe._dict(filters or {})
	where = ["date(l.at) between %(from_date)s and %(to_date)s"]
	params = {"from_date": filters.from_date, "to_date": filters.to_date}
	for key in ("document", "user", "action"):
		if filters.get(key):
			where.append(f"l.{key} = %({key})s")
			params[key] = filters[key]
	rows = frappe.db.sql(
		f"""select l.at, l.document, d.title, l.version, l.user, l.action, l.ip_address, l.via
		from `tabDMS Access Log` l left join `tabDMS Document` d on d.name = l.document
		where {" and ".join(where)}
		order by l.at desc limit 5000""",
		params,
		as_dict=True,
	)
	columns = [
		col("Time", "at", "Datetime", 160),
		col("Document", "document", "Link", 120, "DMS Document"),
		col("Title", "title", "Data", 200),
		col("Version", "version", "Link", 150, "DMS Document Version"),
		col("User", "user", "Link", 170, "User"),
		col("Action", "action", "Data", 120),
		col("IP Address", "ip_address", "Data", 120),
		col("Via", "via", "Data", 200),
	]
	by_action = {}
	for r in rows:
		by_action[r.action] = by_action.get(r.action, 0) + 1
	chart = {
		"data": {
			"labels": list(by_action),
			"datasets": [{"name": "Events", "values": list(by_action.values())}],
		},
		"type": "bar",
	}
	return columns, rows, None, chart
