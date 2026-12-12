# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class DMSSignatureEvent(Document):
	def validate(self):
		if not self.is_new():
			frappe.throw(_("Audit events cannot be changed."))

	def on_trash(self):
		if not frappe.flags.docu_flow_purging_events:
			frappe.throw(_("Audit events cannot be deleted."))
