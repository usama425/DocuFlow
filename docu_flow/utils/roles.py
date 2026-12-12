"""DocuFlow roles and the checks every endpoint makes."""

import frappe
from frappe import _

MANAGER = "DocuFlow Manager"
USER = "DocuFlow User"
AUDITOR = "DocuFlow Auditor"
STAFF = (MANAGER, USER)

# (role, desk access)
ROLES = [(MANAGER, 1), (USER, 1), (AUDITOR, 1)]


def roles(user: str | None = None) -> set[str]:
	return set(frappe.get_roles(user or frappe.session.user))


def has_any(*wanted, user: str | None = None) -> bool:
	mine = roles(user)
	return "System Manager" in mine or bool(mine & set(wanted))


def is_manager(user: str | None = None) -> bool:
	return has_any(MANAGER, user=user)


def sees_everything(user: str | None = None) -> bool:
	"""Managers and auditors read every folder; auditors cannot change anything."""
	user = user or frappe.session.user
	return user == "Administrator" or has_any(MANAGER, AUDITOR, user=user)


def require(*wanted) -> None:
	if not has_any(*wanted):
		frappe.throw(
			_("You need one of these roles: {0}.").format(", ".join(_(r) for r in wanted)),
			frappe.PermissionError,
		)


def has_app_permission() -> bool:
	return has_any(*STAFF, AUDITOR)
