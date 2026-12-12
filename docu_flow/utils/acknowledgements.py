"""Read and understood: people in the required roles confirm each published version."""

import frappe
from frappe import _
from frappe.utils import add_days, cint, getdate

from docu_flow.utils.settings import now, setting_int, today


def users_with_roles(roles: list[str]) -> list[str]:
	if not roles:
		return []
	return frappe.db.sql_list(
		"""select distinct u.name from `tabUser` u
		join `tabHas Role` r on r.parent = u.name and r.parenttype = 'User'
		where u.enabled = 1 and u.user_type = 'System User'
			and u.name not in ('Administrator', 'Guest') and r.role in %(roles)s
		order by u.name""",
		{"roles": tuple(roles)},
	)


def readers_of(document_type: str) -> list[str]:
	roles = frappe.get_all(
		"DMS Document Type Reader",
		filters={"parent": document_type, "parenttype": "DMS Document Type"},
		pluck="role",
	)
	return users_with_roles(roles)


def request_acknowledgements(doc, version) -> list[str]:
	"""Ask every required reader to confirm the newly published version.

	Pending requests for older versions are replaced; people who already confirmed this
	version are not asked again.
	"""
	if not cint(frappe.db.get_value("DMS Document Type", doc.document_type, "require_acknowledgement")):
		return []
	frappe.db.delete("DMS Acknowledgement", {"document": doc.name, "status": "Pending"})
	done = set(
		frappe.get_all(
			"DMS Acknowledgement",
			filters={"document": doc.name, "version": version.name, "status": "Acknowledged"},
			pluck="user",
		)
	)
	due = add_days(getdate(today()), setting_int("acknowledgement_days", 7))
	users = [u for u in readers_of(doc.document_type) if u not in done]
	for user in users:
		frappe.get_doc(
			{
				"doctype": "DMS Acknowledgement",
				"document": doc.name,
				"version": version.name,
				"user": user,
				"status": "Pending",
				"requested_on": getdate(today()),
				"due_date": due,
			}
		).insert(ignore_permissions=True)
	if users:
		from docu_flow.utils.notify import acknowledgement_requested

		acknowledgement_requested(doc, version, users, due)
	return users


def acknowledge(name: str, comment: str = ""):
	ack = frappe.get_doc("DMS Acknowledgement", name)
	if ack.user != frappe.session.user:
		frappe.throw(_("Only {0} can confirm this.").format(ack.user), frappe.PermissionError)
	if ack.status == "Acknowledged":
		return ack
	published = frappe.db.get_value("DMS Document", ack.document, "published_version")
	if published and ack.version and published != ack.version:
		frappe.throw(_("A newer version was published. Read that one instead."))
	ack.db_set({"status": "Acknowledged", "acknowledged_on": now(), "comment": (comment or "")[:500]})
	return ack


def remind_overdue() -> int:
	"""One email per person listing what they still have to read (daily, past the due date)."""
	rows = frappe.get_all(
		"DMS Acknowledgement",
		filters={"status": "Pending", "due_date": ("<", today())},
		fields=["name", "user", "document", "due_date", "reminder_count"],
	)
	by_user = {}
	for row in rows:
		by_user.setdefault(row.user, []).append(row)
	from docu_flow.utils.notify import acknowledgement_reminder

	for user, items in by_user.items():
		acknowledgement_reminder(user, items)
		for item in items:
			frappe.db.set_value(
				"DMS Acknowledgement", item.name, "reminder_count", cint(item.reminder_count) + 1
			)
	return len(rows)
