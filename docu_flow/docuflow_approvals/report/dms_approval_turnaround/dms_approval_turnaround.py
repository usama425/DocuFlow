import frappe
from frappe.utils import flt

from docu_flow.utils import calculations as calc
from docu_flow.utils.reports import col, doc_permission


def execute(filters=None):
	filters = frappe._dict(filters or {})
	where = ["date(r.requested_on) between %(from_date)s and %(to_date)s"]
	params = {"from_date": filters.from_date, "to_date": filters.to_date}
	if filters.route:
		where.append("r.route = %(route)s")
		params["route"] = filters.route
	rows = frappe.db.sql(
		f"""select r.name, r.title, r.document, r.route, r.status, r.requested_by, r.requested_on, r.completed_on,
			(select count(*) from `tabDMS Approval Action` a where a.parent = r.name) as decisions,
			(select count(*) from `tabDMS Approval Request Step` s where s.parent = r.name and s.escalated = 1) as escalations
		from `tabDMS Approval Request` r join `tabDMS Document` d on d.name = r.document
		where {" and ".join(where)}{doc_permission("d")}
		order by r.requested_on desc""",
		params,
		as_dict=True,
	)
	per_route = {}
	for r in rows:
		r.hours = calc.turnaround_hours(r.requested_on, r.completed_on)
		if r.hours is not None and r.status in ("Approved", "Rejected", "Changes Requested"):
			per_route.setdefault(r.route, []).append(r.hours)
	columns = [
		col("Request", "name", "Link", 110, "DMS Approval Request"),
		col("Title", "title", "Data", 240),
		col("Route", "route", "Link", 150, "DMS Approval Route"),
		col("Status", "status", "Data", 120),
		col("Requested By", "requested_by", "Link", 150, "User"),
		col("Requested", "requested_on", "Datetime", 150),
		col("Completed", "completed_on", "Datetime", 150),
		col("Hours", "hours", "Float", 80),
		col("Decisions", "decisions", "Int", 80),
		col("Escalations", "escalations", "Int", 90),
	]
	averages = {route: flt(sum(h) / len(h), 1) for route, h in per_route.items()}
	chart = {
		"data": {
			"labels": list(averages),
			"datasets": [{"name": "Average hours", "values": list(averages.values())}],
		},
		"type": "bar",
	}
	done = [r for r in rows if r.status not in ("Pending", "Cancelled")]
	summary = [
		{"label": "Requests", "value": len(rows), "indicator": "Blue"},
		{"label": "Approved", "value": sum(1 for r in done if r.status == "Approved"), "indicator": "Green"},
		{"label": "Pending", "value": sum(1 for r in rows if r.status == "Pending"), "indicator": "Orange"},
		{
			"label": "Average Hours",
			"value": flt(sum(r.hours for r in done if r.hours is not None) / len(done), 1) if done else 0,
			"indicator": "Blue",
		},
	]
	return columns, rows, None, chart, summary
