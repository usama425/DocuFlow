# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class DMSAccessLog(Document):
	def validate(self):
		if not self.is_new():
			frappe.throw(_("The access log cannot be changed."))
