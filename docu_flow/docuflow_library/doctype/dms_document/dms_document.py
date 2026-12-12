# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.model.naming import make_autoname
from frappe.utils import cint, getdate

from docu_flow.utils import access
from docu_flow.utils import calculations as calc
from docu_flow.utils.settings import setting

LOCKED_STATES = ("Obsolete", "Archived", "Disposed")


class DMSDocument(Document):
	def autoname(self):
		abbr = frappe.db.get_value("DMS Document Type", self.document_type, "abbreviation") or "DOC"
		self.name = make_autoname(f"{abbr}-.####", doc=self)

	def before_insert(self):
		dtype = frappe.db.get_value(
			"DMS Document Type",
			self.document_type,
			["default_confidentiality", "review_cycle_months", "is_active"],
			as_dict=True,
		)
		if dtype and not dtype.is_active:
			frappe.throw(_("Document type {0} is not active.").format(self.document_type))
		self.document_owner = self.document_owner or frappe.session.user
		if not self.confidentiality:
			self.confidentiality = (dtype and dtype.default_confidentiality) or setting(
				"default_confidentiality", "Internal"
			)
		if not self.review_cycle_months:
			self.review_cycle_months = cint(dtype and dtype.review_cycle_months)
		self.status = "Draft"
		for field in (
			"published_version",
			"latest_version",
			"current_version",
			"effective_date",
			"obsolete_on",
			"checked_out_by",
		):
			self.set(field, None)

	def validate(self):
		self.title = (self.title or "").strip()
		self.sync_metadata()
		if not self.is_new() and not self.flags.from_library:
			self.guard_changes()
		if self.legal_hold and self.status in ("Archived", "Disposed") and self.has_value_changed("status"):
			frappe.throw(_("This document is on legal hold."))
		if (
			self.next_review_date
			and self.effective_date
			and getdate(self.next_review_date) < getdate(self.effective_date)
		):
			frappe.throw(_("The next review cannot be before the effective date."))

	def guard_changes(self):
		before = self.get_doc_before_save()
		if not before:
			return
		if before.status in LOCKED_STATES and not access.is_manager():
			frappe.throw(_("A {0} document cannot be changed.").format(_(before.status).lower()))
		for field in (
			"status",
			"published_version",
			"latest_version",
			"current_version",
			"effective_date",
			"checked_out_by",
		):
			if before.get(field) != self.get(field):
				self.set(field, before.get(field))
		if before.folder != self.folder:
			access.require_folder(self.folder, calc.WRITE)
			if access.document_level(before) < calc.MANAGE:
				frappe.throw(_("You need Manage access to move this document."), frappe.PermissionError)
		if before.legal_hold != self.legal_hold and not access.is_manager():
			frappe.throw(_("Only a DocuFlow Manager can place or lift a legal hold."), frappe.PermissionError)
		if self.checked_out_by and self.checked_out_by != frappe.session.user:
			frappe.throw(_("{0} has this document checked out.").format(self.checked_out_by))

	def sync_metadata(self):
		"""Keep one row per index field of the document type and check the values."""
		fields = frappe.get_all(
			"DMS Document Type Field",
			filters={"parent": self.document_type, "parenttype": "DMS Document Type"},
			fields=["field_label", "field_type", "options", "reqd"],
			order_by="idx",
		)
		existing = {(r.field_label or "").strip().lower(): r for r in self.metadata}
		for f in fields:
			row = existing.get(f.field_label.strip().lower())
			if not row:
				row = self.append("metadata", {"field_label": f.field_label})
			row.field_type = f.field_type
			value = (row.value or "").strip()
			if f.reqd and not value and not self.is_new_without_values():
				frappe.throw(_("Fill in {0}.").format(frappe.bold(f.field_label)))
			if not value:
				continue
			if f.field_type == "Date":
				try:
					row.value = str(getdate(value))
				except Exception:
					frappe.throw(_("{0} must be a date.").format(frappe.bold(f.field_label)))
			elif f.field_type == "Number":
				try:
					float(value.replace(",", ""))
				except ValueError:
					frappe.throw(_("{0} must be a number.").format(frappe.bold(f.field_label)))
			elif f.field_type == "Select":
				options = [o.strip() for o in (f.options or "").splitlines() if o.strip()]
				if value not in options:
					frappe.throw(
						_("{0} must be one of: {1}.").format(frappe.bold(f.field_label), ", ".join(options))
					)
			elif f.field_type == "Check":
				row.value = "1" if value.lower() in ("1", "yes", "true", "y") else "0"

	def is_new_without_values(self) -> bool:
		# documents made from an upload get their index values on the form afterwards,
		# and new versions or status changes do not wait for them
		return bool(self.flags.from_upload or self.flags.from_library)

	def on_update(self):
		access.clear_access_cache()

	def on_trash(self):
		if self.legal_hold:
			frappe.throw(_("This document is on legal hold."))
		if self.published_version and not access.is_manager():
			frappe.throw(_("Published documents are made obsolete, not deleted."))
		for doctype in ("DMS Approval Request", "DMS Signature Request"):
			if frappe.db.exists(doctype, {"document": self.name}):
				frappe.throw(
					_("{0} has {1} records. Make it obsolete instead of deleting it.").format(
						self.name, _(doctype)
					)
				)
		frappe.flags.docu_flow_deleting_document = self.name
		try:
			for version in frappe.get_all(
				"DMS Document Version", filters={"document": self.name}, pluck="name"
			):
				frappe.delete_doc("DMS Document Version", version, ignore_permissions=True, force=True)
		finally:
			frappe.flags.docu_flow_deleting_document = None
		for doctype in ("DMS Share Link", "DMS Acknowledgement", "DMS Access Log"):
			frappe.db.delete(doctype, {"document": self.name})
