# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class DMSRetentionPolicy(Document):
	def validate(self):
		if (self.retention_years or 0) < 0 or (self.retention_months or 0) < 0:
			frappe.throw(_("Retention cannot be negative."))
		if not self.retention_years and not self.retention_months:
			frappe.throw(_("Set how long documents are kept."))
