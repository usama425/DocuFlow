# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from docu_flow.utils.settings import clear_cache


class DocuFlowSettings(Document):
	def validate(self):
		for field in (
			"max_file_size_mb",
			"approval_reminder_days",
			"review_warning_days",
			"acknowledgement_days",
			"signature_expiry_days",
			"signature_reminder_days",
			"otp_validity_minutes",
			"max_share_days",
		):
			if (self.get(field) or 0) < 0:
				frappe.throw(_("{0} cannot be negative.").format(_(self.meta.get_label(field))))
		if self.otp_validity_minutes and self.otp_validity_minutes > 60:
			frappe.throw(_("Codes should not be valid for more than an hour."))
		if self.allowed_extensions:
			parts = [
				p.strip().lstrip(".").lower() for p in self.allowed_extensions.replace(" ", ",").split(",")
			]
			self.allowed_extensions = ", ".join(dict.fromkeys(p for p in parts if p))
		seen = set()
		for row in self.signable_doctypes:
			if row.document_type in seen:
				frappe.throw(_("{0} is listed twice.").format(frappe.bold(row.document_type)))
			seen.add(row.document_type)
			if (
				row.print_format
				and frappe.db.get_value("Print Format", row.print_format, "doc_type") != row.document_type
			):
				frappe.throw(
					_("Print format {0} is not for {1}.").format(
						frappe.bold(row.print_format), row.document_type
					)
				)
			for field in (row.signer_email_field, row.signer_name_field):
				if field and not frappe.get_meta(row.document_type).has_field(field):
					frappe.throw(_("{0} has no field {1}.").format(row.document_type, frappe.bold(field)))

	def on_update(self):
		clear_cache()
