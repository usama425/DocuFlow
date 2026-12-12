"""Install DocuFlow: roles and the settings."""

import frappe
from frappe import _

from docu_flow.utils.roles import ROLES
from docu_flow.utils.settings import SETTINGS, clear_cache


def after_install():
	create_roles()
	setup_settings()
	frappe.db.commit()
	print(_("DocuFlow installed. Open the DocuFlow workspace to get started."))


def after_migrate():
	create_roles()


def before_uninstall():
	pass


def before_tests():
	frappe.clear_cache()
	after_install()


def create_roles():
	for role, desk_access in ROLES:
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": desk_access}).insert(
				ignore_permissions=True
			)


def setup_settings():
	if not frappe.db.exists("DocType", SETTINGS):
		return
	settings = frappe.get_doc(SETTINGS)
	settings.flags.ignore_permissions = True
	settings.flags.ignore_mandatory = True
	settings.save()
	clear_cache()
