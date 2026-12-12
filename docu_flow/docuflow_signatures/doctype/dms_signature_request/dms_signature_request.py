# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import validate_email_address

from docu_flow.utils import calculations as calc


class DMSSignatureRequest(Document):
	def before_insert(self):
		self.sender = self.sender or frappe.session.user
		self.status = "Draft"

	def validate(self):
		if not self.is_new() and not self.flags.from_engine:
			before = self.get_doc_before_save()
			if before and before.status != "Draft":
				frappe.throw(_("A sent request cannot be changed. Withdraw it and send a new one."))
		if self.status != "Draft":
			return
		if bool(self.reference_doctype) != bool(self.reference_name):
			frappe.throw(_("Choose both the record type and the record."))
		if self.source_file and calc.extension_of(self.source_file) != "pdf":
			frappe.throw(_("Only PDF files can be signed."))
		if (
			self.version
			and frappe.db.get_value("DMS Document Version", self.version, "document") != self.document
		):
			frappe.throw(_("Version {0} is not a version of {1}.").format(self.version, self.document))
		self.validate_signers()
		self.validate_fields()

	def validate_signers(self):
		emails = set()
		for signer in self.signers:
			signer.email = (signer.email or "").strip().lower()
			if not validate_email_address(signer.email):
				frappe.throw(_("Row {0}: {1} is not an email address.").format(signer.idx, signer.email))
			if signer.email in emails:
				frappe.throw(_("{0} is listed twice.").format(signer.email))
			emails.add(signer.email)
			signer.signing_order = max(1, signer.signing_order or 1)
			if signer.user and frappe.db.get_value("User", signer.user, "email") != signer.email:
				signer.user = None
			if not signer.user:
				signer.user = frappe.db.get_value(
					"User", {"email": signer.email, "enabled": 1, "user_type": "System User"}
				)
		if self.signers and not any(calc.is_signing(s.as_dict()) for s in self.signers):
			frappe.throw(_("Add at least one signer; carbon copies only receive the result."))

	def validate_fields(self):
		signing = {s.email for s in self.signers if calc.is_signing(s.as_dict())}
		for field in self.fields:
			field.signer_email = (field.signer_email or "").strip().lower()
			if field.signer_email not in signing:
				frappe.throw(_("Field row {0}: {1} is not a signer.").format(field.idx, field.signer_email))
			if field.position == "Custom":
				for key in ("x_pct", "y_pct", "width_pct", "height_pct"):
					if not 0 <= (field.get(key) or 0) <= 100:
						frappe.throw(
							_("Field row {0}: positions are percentages from 0 to 100.").format(field.idx)
						)

	def on_trash(self):
		if self.status not in ("Draft", "Voided"):
			frappe.throw(_("Signature records are kept. Only drafts and withdrawn requests can be deleted."))
		frappe.flags.docu_flow_purging_events = True
		try:
			frappe.db.delete("DMS Signature Event", {"request": self.name})
		finally:
			frappe.flags.docu_flow_purging_events = False
