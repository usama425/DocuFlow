# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class DMSApprovalRoute(Document):
	def validate(self):
		if not self.steps:
			frappe.throw(_("Add at least one step."))
		for step in self.steps:
			if step.approver_type == "User" and not step.user:
				frappe.throw(_("Step {0}: choose the approver.").format(step.idx))
			if step.approver_type == "Role" and not step.role:
				frappe.throw(_("Step {0}: choose the role.").format(step.idx))
			if step.approver_type != "User":
				step.user = None
			if step.approver_type != "Role":
				step.role = None
			if step.mode == "Minimum" and (step.min_approvals or 0) < 1:
				frappe.throw(_("Step {0}: at least one approval is needed.").format(step.idx))
			if (step.due_days or 0) < 0:
				frappe.throw(_("Step {0}: days to decide cannot be negative.").format(step.idx))
			if (
				step.mode == "Minimum"
				and step.approver_type in ("User", "Document Owner", "Folder Owner")
				and step.min_approvals > 1
			):
				frappe.throw(
					_("Step {0} has one approver, so it cannot need {1} approvals.").format(
						step.idx, step.min_approvals
					)
				)
