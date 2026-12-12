"""Optional ERPNext touches: signature status on sales and purchase documents, and signed Contracts.

Nothing here runs unless ERPNext is installed; install and every migrate re-apply the fields,
so installing ERPNext after DocuFlow works too.
"""

import frappe

from docu_flow.utils.settings import erpnext_installed

SIGNABLE = ("Quotation", "Sales Order", "Purchase Order", "Contract")
STATUS_OPTIONS = "\nSent\nPartially Signed\nCompleted\nDeclined\nExpired\nVoided"


def get_custom_fields() -> dict:
	fields = {}
	for doctype in SIGNABLE:
		fields[doctype] = [
			{
				"fieldname": "docuflow_signature_status",
				"label": "Signature Status",
				"fieldtype": "Select",
				"options": STATUS_OPTIONS,
				"insert_after": "status",
				"read_only": 1,
				"no_copy": 1,
				"allow_on_submit": 1,
				"print_hide": 1,
				"in_standard_filter": 1,
			},
			{
				"fieldname": "docuflow_signature_request",
				"label": "Signature Request",
				"fieldtype": "Link",
				"options": "DMS Signature Request",
				"insert_after": "docuflow_signature_status",
				"read_only": 1,
				"no_copy": 1,
				"allow_on_submit": 1,
				"print_hide": 1,
			},
		]
	return fields


def sync_custom_fields():
	if not erpnext_installed():
		return
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	wanted = {dt: f for dt, f in get_custom_fields().items() if frappe.db.exists("DocType", dt)}
	create_custom_fields(wanted, ignore_validate=True, update=True)
	add_default_signables()


# doctype: (signer email field, signer name field)
DEFAULT_SIGNERS = {
	"Quotation": ("contact_email", "customer_name"),
	"Sales Order": ("contact_email", "customer_name"),
	"Purchase Order": ("contact_email", "supplier_name"),
	"Contract": (None, "party_name"),
}


def add_default_signables():
	"""Offer Send for Signature on quotations, orders and contracts, once, if nobody chose forms yet."""
	settings = frappe.get_doc("DocuFlow Settings")
	if settings.signable_doctypes or settings.flags.get("signables_done"):
		return
	for doctype, (email_field, name_field) in DEFAULT_SIGNERS.items():
		if not frappe.db.exists("DocType", doctype):
			continue
		meta = frappe.get_meta(doctype)
		settings.append(
			"signable_doctypes",
			{
				"document_type": doctype,
				"signer_email_field": email_field if email_field and meta.has_field(email_field) else None,
				"signer_name_field": name_field if name_field and meta.has_field(name_field) else None,
			},
		)
	if settings.signable_doctypes:
		settings.flags.ignore_permissions = True
		settings.flags.ignore_mandatory = True
		settings.save()


def has_status_field(doctype: str) -> bool:
	return (
		doctype in SIGNABLE
		and erpnext_installed()
		and frappe.get_meta(doctype).has_field("docuflow_signature_status")
	)


def update_reference_status(request):
	"""Mirror the envelope status on the ERPNext document it came from."""
	if (
		not request.reference_doctype
		or not request.reference_name
		or not has_status_field(request.reference_doctype)
	):
		return
	frappe.db.set_value(
		request.reference_doctype,
		request.reference_name,
		{"docuflow_signature_status": request.status, "docuflow_signature_request": request.name},
		update_modified=False,
	)


def mark_contract_signed(request):
	"""A completed envelope for an ERPNext Contract signs the contract: is_signed, signee, signed_on."""
	if request.reference_doctype != "Contract" or not erpnext_installed():
		return
	meta = frappe.get_meta("Contract")
	signers = [s for s in request.signers if s.role != "CC" and s.status == "Signed"]
	values = {}
	if meta.has_field("is_signed"):
		values["is_signed"] = 1
	if meta.has_field("signee") and signers:
		values["signee"] = ", ".join(s.signer_name for s in signers)[:140]
	if meta.has_field("signed_on"):
		values["signed_on"] = request.completed_on
	if values:
		frappe.db.set_value("Contract", request.reference_name, values)
