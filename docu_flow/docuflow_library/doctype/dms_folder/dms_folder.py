# Copyright (c) 2026, Usama Abdullah and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.utils.nestedset import NestedSet

from docu_flow.utils.access import clear_access_cache, is_manager


class DMSFolder(NestedSet):
	nsm_parent_field = "parent_dms_folder"

	def validate(self):
		self.folder_name = (self.folder_name or "").strip()
		if "/" in self.folder_name:
			frappe.throw(_("Folder names cannot contain a slash."))
		if self.parent_dms_folder and not frappe.db.exists("DMS Folder", self.parent_dms_folder):
			# the tree view's virtual root
			self.parent_dms_folder = None
		if not self.parent_dms_folder and not is_manager() and not self.flags.ignore_permissions:
			frappe.throw(_("Only a DocuFlow Manager can create top-level folders."), frappe.PermissionError)
		if self.parent_dms_folder == self.name:
			frappe.throw(_("A folder cannot be its own parent."))
		sibling = frappe.db.get_value(
			"DMS Folder",
			{
				"folder_name": self.folder_name,
				"parent_dms_folder": self.parent_dms_folder or ("is", "not set"),
				"name": ("!=", self.name),
			},
		)
		if sibling:
			frappe.throw(
				_("There is already a folder called {0} here.").format(frappe.bold(self.folder_name))
			)
		self.is_group = 1
		seen = set()
		for row in self.access:
			key = (
				row.applies_to,
				row.user if row.applies_to == "User" else row.role if row.applies_to == "Role" else "",
			)
			if key in seen:
				frappe.throw(_("Row {0}: this access rule is listed twice.").format(row.idx))
			seen.add(key)
			if row.applies_to != "User":
				row.user = None
			if row.applies_to != "Role":
				row.role = None

	def on_update(self):
		super().on_update()
		clear_access_cache()

	def on_trash(self):
		if frappe.db.exists("DMS Document", {"folder": self.name}):
			frappe.throw(
				_("Move or delete the documents in {0} first.").format(frappe.bold(self.folder_name))
			)
		if frappe.db.get_single_value("DocuFlow Settings", "root_folder") == self.name:
			frappe.throw(_("This is the top folder in DocuFlow Settings."))
		super().on_trash(allow_root_deletion=True)
		clear_access_cache()
