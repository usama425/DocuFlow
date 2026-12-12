# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import re

import frappe
from frappe import _
from frappe.model.document import Document


class DMSDocumentType(Document):
	def validate(self):
		self.abbreviation = re.sub(r"[^A-Z0-9]", "", (self.abbreviation or "").upper())
		if not self.abbreviation:
			frappe.throw(_("The abbreviation needs at least one letter or digit."))
		if len(self.abbreviation) > 10:
			frappe.throw(_("Keep the abbreviation to ten characters."))
		clash = frappe.db.get_value(
			"DMS Document Type", {"abbreviation": self.abbreviation, "name": ("!=", self.name)}
		)
		if clash:
			frappe.throw(_("{0} already uses the abbreviation {1}.").format(clash, self.abbreviation))
		if self.review_cycle_months and self.review_cycle_months < 0:
			frappe.throw(_("The review cycle cannot be negative."))
		if self.requires_approval and self.approval_route:
			if not frappe.db.get_value("DMS Approval Route", self.approval_route, "is_active"):
				frappe.throw(_("Approval route {0} is not active.").format(self.approval_route))
		labels = set()
		for row in self.fields:
			key = (row.field_label or "").strip().lower()
			if key in labels:
				frappe.throw(_("The field {0} is listed twice.").format(frappe.bold(row.field_label)))
			labels.add(key)
			if row.field_type == "Select" and not (row.options or "").strip():
				frappe.throw(
					_("Give the options for {0}, one per line.").format(frappe.bold(row.field_label))
				)
		if self.require_acknowledgement and not self.readers:
			frappe.throw(_("Add the roles that must read documents of this type."))
