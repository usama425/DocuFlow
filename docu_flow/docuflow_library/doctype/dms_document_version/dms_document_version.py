# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from docu_flow.utils import access, library
from docu_flow.utils import calculations as calc
from docu_flow.utils.settings import now


class DMSDocumentVersion(Document):
	def autoname(self):
		self.name = f"{self.document}-v{self.version_label}"

	def before_insert(self):
		doc = frappe.db.get_value(
			"DMS Document", self.document, ["status", "checked_out_by", "name"], as_dict=True
		)
		if not doc:
			frappe.throw(_("Document {0} not found.").format(self.document))
		if doc.status in ("Obsolete", "Archived", "Disposed"):
			frappe.throw(
				_("A {0} document takes no new versions. Restore it first.").format(_(doc.status).lower())
			)
		if doc.checked_out_by and doc.checked_out_by != frappe.session.user and not self.flags.signed_copy:
			frappe.throw(_("{0} has this document checked out.").format(doc.checked_out_by))
		if not self.flags.ignore_permissions:
			access.require_document(self.document, calc.WRITE)
		if not self.version_label:
			self.version_label = library.next_label(self.document, major=self.change_type == "Major")
		self.version_label = self.version_label.strip()
		if frappe.db.exists(
			"DMS Document Version", {"document": self.document, "version_label": self.version_label}
		):
			frappe.throw(_("Version {0} already exists.").format(self.version_label))
		latest = library.latest_label(self.document)
		if latest and calc.version_key(self.version_label) <= calc.version_key(latest):
			frappe.throw(_("The new version must come after {0}.").format(latest))
		self.status = "Signed" if self.is_signed_copy else "Draft"
		self.uploaded_by = frappe.session.user
		self.uploaded_on = now()
		library.inspect_version(self)

	def validate(self):
		if self.is_new():
			return
		before = self.get_doc_before_save()
		if before and (before.file != self.file or before.version_label != self.version_label):
			frappe.throw(_("A version's file and label never change. Upload a new version instead."))
		if before and before.sha256 != self.sha256:
			self.sha256 = before.sha256

	def after_insert(self):
		library.after_version_insert(self)

	def on_trash(self):
		deleting_document = frappe.flags.docu_flow_deleting_document == self.document
		if not deleting_document:
			if self.status not in ("Draft", "Rejected"):
				frappe.throw(_("Only draft or rejected versions can be deleted."))
			if frappe.db.get_value("DMS Document", self.document, "latest_version") == self.name:
				frappe.throw(_("The latest version cannot be deleted. Upload a newer one first."))
			if frappe.db.exists("DMS Approval Request", {"version": self.name}):
				frappe.throw(_("This version has an approval history and is kept."))
		for name in frappe.get_all(
			"File", filters={"attached_to_doctype": self.doctype, "attached_to_name": self.name}, pluck="name"
		):
			frappe.flags.docu_flow_disposing = True
			try:
				frappe.delete_doc("File", name, ignore_permissions=True, force=True)
			finally:
				frappe.flags.docu_flow_disposing = False
