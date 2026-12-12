# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class DMSAcknowledgement(Document):
	def validate(self):
		if self.is_new() and frappe.db.exists(
			"DMS Acknowledgement", {"document": self.document, "version": self.version, "user": self.user}
		):
			frappe.throw(_("{0} was already asked to read this version.").format(self.user))
