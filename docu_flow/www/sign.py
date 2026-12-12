import json

import frappe
from frappe import _

from docu_flow.utils import signing
from docu_flow.utils.settings import brand_name, get_settings

no_cache = 1


def get_context(context):
	context.no_cache = 1
	context.brand = brand_name()
	context.title = _("Sign a document")
	token = frappe.form_dict.token or ""
	request, signer = signing.find(token)
	context.token = token
	context.problem = signing.problem(request, signer)
	context.envelope = None
	if not request:
		return context
	others = [
		{"name": s.signer_name, "status": s.status, "order": s.signing_order}
		for s in request.signers
		if s.role != "CC" and s.name != signer.name
	]
	context.envelope = {
		"title": request.title,
		"name": request.name,
		"sender": frappe.utils.get_fullname(request.sender),
		"message": request.message,
		"expires_on": request.expires_on,
		"pages": request.page_count,
		"signer": signer.signer_name,
		"email": signer.email,
		"role": signer.role,
		"others": others,
		"fields": len([f for f in request.fields if (f.signer_email or "").lower() == signer.email.lower()]),
	}
	context.title = request.title
	context.needs_code = signing.needs_code(request, signer)
	context.consent_text = get_settings().consent_text or _("I agree to sign this document electronically.")
	context.logged_in = frappe.session.user != "Guest"
	saved = None
	if context.logged_in and frappe.db.exists("DMS Saved Signature", frappe.session.user):
		row = frappe.db.get_value(
			"DMS Saved Signature",
			frappe.session.user,
			["signature_type", "signature_data", "typed_name"],
			as_dict=True,
		)
		saved = {
			"type": row.signature_type,
			"strokes": json.loads(row.signature_data or "null"),
			"typed": row.typed_name,
		}
	context.saved = saved
	return context
