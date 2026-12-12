import frappe
from frappe import _

from docu_flow.utils import sharing
from docu_flow.utils.library import version_for_download
from docu_flow.utils.settings import brand_name

no_cache = 1


def get_context(context):
	context.no_cache = 1
	context.brand = brand_name()
	token = frappe.form_dict.token or ""
	share = sharing.find(token)
	context.reason = sharing.problem(share)
	context.token = token
	context.title = _("Shared document")
	context.share = None
	if context.reason:
		return context
	doc = frappe.db.get_value(
		"DMS Document", share.document, ["name", "title", "document_type"], as_dict=True
	)
	version = version_for_download(share.document, share.version)
	file = frappe.db.get_value(
		"DMS Document Version",
		version,
		["version_label", "file_name", "file_size", "file_type"],
		as_dict=True,
	)
	context.title = doc.title
	context.share = {
		"title": doc.title,
		"number": doc.name,
		"document_type": doc.document_type,
		"version": file.version_label,
		"file_name": file.file_name,
		"file_size": file.file_size,
		"expires_on": share.expires_on,
		"message": share.message,
		"sender": frappe.utils.get_fullname(share.owner),
		"needs_password": bool(share.password),
		"downloads_left": (share.max_downloads - (share.download_count or 0))
		if share.max_downloads
		else None,
		"watermark": bool(share.watermark) and file.file_type == "pdf",
	}
	return context
