"""Daily DocuFlow housekeeping. Each job runs on its own, so one failure does not stop the rest."""

import frappe
from frappe.utils import add_days, getdate

from docu_flow.utils.settings import setting_int, today


def _run(job, *args):
	try:
		result = job(*args)
		if not frappe.flags.in_test:
			frappe.db.commit()
	except Exception:
		frappe.db.rollback()
		frappe.log_error(title=f"DocuFlow daily job failed: {job.__module__}.{job.__name__}")
		return None
	else:
		return result


def daily():
	from docu_flow.utils import acknowledgements, approvals, library, sharing, signing

	_run(library.publish_due_versions)
	_run(approvals.remind_and_escalate)
	_run(signing.daily)
	_run(acknowledgements.remind_overdue)
	_run(send_review_reminders)
	_run(sharing.expire_links)
	_run(library.mark_disposals)


def send_review_reminders() -> int:
	"""Tell owners when a review comes within the warning window, and weekly once it is overdue."""
	from docu_flow.utils.notify import review_due

	day = getdate(today())
	warn = setting_int("review_warning_days", 30)
	sent = 0
	for doc in frappe.get_all(
		"DMS Document",
		filters={"status": "Published", "next_review_date": ("<=", add_days(day, warn))},
		fields=["name"],
	):
		d = frappe.get_doc("DMS Document", doc.name)
		gap = (getdate(d.next_review_date) - day).days
		if gap == warn:
			review_due(d, "Due Soon")
			sent += 1
		elif gap < 0 and (-gap) % 7 == 1:
			review_due(d, "Overdue")
			sent += 1
	return sent
