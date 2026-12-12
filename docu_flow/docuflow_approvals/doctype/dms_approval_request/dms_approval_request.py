# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class DMSApprovalRequest(Document):
	def validate(self):
		if not self.flags.from_engine:
			if self.is_new():
				frappe.throw(_("Use Submit for Approval on the document to start an approval."))
			before = self.get_doc_before_save()
			if before and before.note != self.note and before.status != "Pending":
				self.note = before.note

	def on_trash(self):
		if self.status != "Cancelled":
			frappe.throw(_("Approval records are kept. Only cancelled requests can be deleted."))
		frappe.db.set_value("DMS Document Version", {"approval_request": self.name}, "approval_request", None)
