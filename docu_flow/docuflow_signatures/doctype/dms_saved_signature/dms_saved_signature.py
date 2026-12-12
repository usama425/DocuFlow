# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from docu_flow.utils import calculations as calc


class DMSSavedSignature(Document):
	def validate(self):
		self.user = self.user or frappe.session.user
		if self.signature_type == "Drawn":
			try:
				self.signature_data = frappe.as_json(calc.clean_strokes(self.signature_data or "[]"))
			except (ValueError, TypeError):
				frappe.throw(_("Draw a signature first."))
		elif len((self.typed_name or "").strip()) < 2:
			frappe.throw(_("Type your full name."))
