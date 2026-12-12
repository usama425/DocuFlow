import frappe
from frappe.utils import flt

from docu_flow.utils import calculations as calc
from docu_flow.utils.access import is_auditor, is_manager
from docu_flow.utils.reports import col


def execute(filters=None):
	filters = frappe._dict(filters or {})
	where = ["date(r.sent_on) between %(from_date)s and %(to_date)s"]
	params = {"from_date": filters.from_date, "to_date": filters.to_date}
	if filters.status:
		where.append("r.status = %(status)s")
		params["status"] = filters.status
	if not (is_manager() or is_auditor()):
		where.append("(r.sender = %(user)s or r.owner = %(user)s)")
		params["user"] = frappe.session.user
	rows = frappe.db.sql(
		f"""select r.name, r.title, r.status, r.sender, r.sent_on, r.completed_on, r.reference_doctype, r.reference_name,
			(select count(*) from `tabDMS Signer` s where s.parent = r.name and s.role != 'CC') as signers,
			(select count(*) from `tabDMS Signer` s where s.parent = r.name and s.status = 'Signed') as signed,
			(select sum(s.reminder_count) from `tabDMS Signer` s where s.parent = r.name) as reminders
		from `tabDMS Signature Request` r
		where {" and ".join(where)}
		order by r.sent_on desc""",
		params,
		as_dict=True,
	)
	for r in rows:
		r.hours = calc.turnaround_hours(r.sent_on, r.completed_on)
	columns = [
		col("Request", "name", "Link", 110, "DMS Signature Request"),
		col("Title", "title", "Data", 240),
		col("Status", "status", "Data", 120),
		col("Sender", "sender", "Link", 150, "User"),
		col("Sent", "sent_on", "Datetime", 150),
		col("Completed", "completed_on", "Datetime", 150),
		col("Hours", "hours", "Float", 80),
		col("Signers", "signers", "Int", 70),
		col("Signed", "signed", "Int", 70),
		col("Reminders", "reminders", "Int", 80),
		col("Record Type", "reference_doctype", "Link", 120, "DocType"),
		col("Record", "reference_name", "Dynamic Link", 140, "reference_doctype"),
	]
	statuses = {}
	for r in rows:
		statuses[r.status] = statuses.get(r.status, 0) + 1
	completed = [r for r in rows if r.status == "Completed" and r.hours is not None]
	chart = {
		"data": {
			"labels": list(statuses),
			"datasets": [{"name": "Envelopes", "values": list(statuses.values())}],
		},
		"type": "donut",
	}
	summary = [
		{"label": "Sent", "value": len(rows), "indicator": "Blue"},
		{
			"label": "Completion Rate",
			"value": f"{flt(100.0 * len(completed) / len(rows), 1) if rows else 0}%",
			"indicator": "Green",
		},
		{
			"label": "Median Hours to Complete",
			"value": sorted(r.hours for r in completed)[len(completed) // 2] if completed else 0,
			"indicator": "Blue",
		},
	]
	return columns, rows, None, chart, summary
