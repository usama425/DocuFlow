"""Install DocuFlow: roles, a top folder, retention policies, an approval route, document types and settings."""

import frappe
from frappe import _
from frappe.utils import cint

from docu_flow.utils.roles import MANAGER, ROLES, USER
from docu_flow.utils.settings import SETTINGS, clear_cache

ROOT_FOLDER = "All Documents"

RETENTION = [
	("Seven Years after Obsolete", 7, "Made Obsolete", "Review"),
	("Five Years after Creation", 5, "Created", "Archive"),
]

ROUTE = "Owner then Quality"

# name, abbreviation, needs approval, review months, retention, readers, description
DOCUMENT_TYPES = [
	("Policy", "POL", 1, 12, "Seven Years after Obsolete", [], "Company policies approved by management."),
	(
		"Procedure",
		"SOP",
		1,
		24,
		"Seven Years after Obsolete",
		[USER],
		"Standard operating procedures everyone must read.",
	),
	(
		"Work Instruction",
		"WI",
		1,
		24,
		"Seven Years after Obsolete",
		[],
		"Step-by-step instructions for one task.",
	),
	("Form", "FRM", 0, 36, None, [], "Blank forms and templates."),
	(
		"Contract",
		"CTR",
		0,
		0,
		"Seven Years after Obsolete",
		[],
		"Signed agreements with customers, suppliers and staff.",
	),
	("Record", "REC", 0, 0, "Five Years after Creation", [], "Completed forms, reports and evidence."),
]


def after_install():
	create_roles()
	create_masters()
	setup_settings()
	sync_custom_fields()
	frappe.db.commit()
	print(_("DocuFlow installed. Open the DocuFlow workspace to get started."))


def after_migrate():
	create_roles()
	sync_custom_fields()


def sync_custom_fields():
	from docu_flow.utils.erpnext import sync_custom_fields as sync

	sync()


def before_uninstall():
	from docu_flow.utils.erpnext import get_custom_fields

	for doctype, fields in get_custom_fields().items():
		for field in fields:
			frappe.db.delete("Custom Field", {"dt": doctype, "fieldname": field["fieldname"]})


def before_tests():
	frappe.clear_cache()
	after_install()


def create_roles():
	for role, desk_access in ROLES:
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": desk_access}).insert(
				ignore_permissions=True
			)


def root_folder() -> str:
	name = frappe.db.get_value(
		"DMS Folder", {"folder_name": ROOT_FOLDER, "parent_dms_folder": ("is", "not set")}
	)
	if name:
		return name
	doc = frappe.get_doc(
		{
			"doctype": "DMS Folder",
			"folder_name": ROOT_FOLDER,
			"description": _("Top of the DocuFlow library."),
			"inherit_permissions": 0,
			"access": [{"applies_to": "Role", "role": USER, "access": "Write"}],
		}
	)
	doc.flags.ignore_permissions = True
	doc.insert(ignore_permissions=True)
	return doc.name


def create_masters():
	for name, years, trigger, action in RETENTION:
		if not frappe.db.exists("DMS Retention Policy", name):
			frappe.get_doc(
				{
					"doctype": "DMS Retention Policy",
					"policy_name": name,
					"retention_years": years,
					"trigger": trigger,
					"action": action,
				}
			).insert(ignore_permissions=True)
	if not frappe.db.exists("DMS Approval Route", ROUTE):
		frappe.get_doc(
			{
				"doctype": "DMS Approval Route",
				"route_name": ROUTE,
				"description": _(
					"The folder owner reviews, then a DocuFlow Manager approves with their password."
				),
				"steps": [
					{
						"step_name": _("Folder owner review"),
						"approver_type": "Folder Owner",
						"mode": "Any",
						"due_days": 3,
						"signature_meaning": "Reviewed",
					},
					{
						"step_name": _("Quality approval"),
						"approver_type": "Role",
						"role": MANAGER,
						"mode": "Any",
						"due_days": 3,
						"require_password": 1,
						"signature_meaning": "Approved",
					},
				],
			}
		).insert(ignore_permissions=True)
	for name, abbr, approval, months, retention, readers, description in DOCUMENT_TYPES:
		if frappe.db.exists("DMS Document Type", name):
			continue
		frappe.get_doc(
			{
				"doctype": "DMS Document Type",
				"type_name": name,
				"abbreviation": abbr,
				"requires_approval": approval,
				"approval_route": ROUTE if approval else None,
				"review_cycle_months": months,
				"retention_policy": retention,
				"require_acknowledgement": 1 if readers else 0,
				"readers": [{"role": r} for r in readers],
				"description": description,
			}
		).insert(ignore_permissions=True)


def setup_settings():
	settings = frappe.get_doc(SETTINGS)
	if not settings.brand_name:
		for df in settings.meta.fields:
			if df.default and df.fieldtype not in ("Table", "Section Break", "Column Break", "Tab Break"):
				value = cint(df.default) if df.fieldtype in ("Int", "Check") else df.default
				settings.set(df.fieldname, value)
	settings.root_folder = settings.root_folder or root_folder()
	settings.flags.ignore_permissions = True
	settings.flags.ignore_mandatory = True
	settings.save()
	clear_cache()
