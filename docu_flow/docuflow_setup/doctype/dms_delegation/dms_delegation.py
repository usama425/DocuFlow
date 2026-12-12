# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate


class DMSDelegation(Document):
	def validate(self):
		if self.user == self.delegate:
			frappe.throw(_("Delegate to someone else."))
		if getdate(self.to_date) < getdate(self.from_date):
			frappe.throw(_("The delegation ends before it starts."))
		overlap = frappe.db.sql(
			"""select name from `tabDMS Delegation`
			where user = %s and name != %s and is_active = 1
				and from_date <= %s and to_date >= %s""",
			(self.user, self.name or "", self.to_date, self.from_date),
		)
		if self.is_active and overlap:
			frappe.throw(_("{0} already delegates in this period ({1}).").format(self.user, overlap[0][0]))
