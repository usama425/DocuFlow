# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, getdate

from docu_flow.utils.access import is_manager
from docu_flow.utils.settings import setting_int, today


class DMSShareLink(Document):
	def validate(self):
		if not self.token_hash:
			frappe.throw(_("Create share links with the Share button on the document."))
		if (
			self.version
			and frappe.db.get_value("DMS Document Version", self.version, "document") != self.document
		):
			frappe.throw(_("Version {0} is not a version of {1}.").format(self.version, self.document))
		if self.has_value_changed("expires_on") and self.status == "Active":
			day = getdate(today())
			if getdate(self.expires_on) < day:
				frappe.throw(_("The link would already be expired."))
			longest = setting_int("max_share_days", 30)
			if longest and getdate(self.expires_on) > add_days(day, longest) and not is_manager():
				frappe.throw(_("Share links can last at most {0} days.").format(longest))
		if (self.max_downloads or 0) < 0:
			frappe.throw(_("Allowed downloads cannot be negative."))
