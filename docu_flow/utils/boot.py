"""What the desk needs to know at start: which forms get a Send for Signature button."""

import frappe

from docu_flow.utils.roles import STAFF, has_any


def boot_session(bootinfo):
	if frappe.session.user == "Guest" or not has_any(*STAFF):
		return
	try:
		rows = frappe.get_cached_doc("DocuFlow Settings").signable_doctypes
	except frappe.DoesNotExistError:
		rows = []
	bootinfo.docu_flow = {"signable": [r.document_type for r in rows]}
