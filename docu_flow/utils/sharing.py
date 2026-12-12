"""Share links: time-limited, optionally password-protected downloads for people outside the desk."""

import secrets

import frappe
from frappe import _
from frappe.utils import add_days, cint, get_url, getdate

from docu_flow.utils import access
from docu_flow.utils import calculations as calc
from docu_flow.utils.files import read_file, watermark_pdf
from docu_flow.utils.library import log_access, version_for_download
from docu_flow.utils.settings import keep_writes, now, setting_int, today


def create_share(
	document: str,
	expires_on=None,
	recipient_email: str | None = None,
	password: str | None = None,
	max_downloads: int = 0,
	watermark: int = 1,
	message: str | None = None,
	version: str | None = None,
	send_email: int = 1,
) -> dict:
	"""Create a link and return its URL. The token is shown once; only its hash is stored."""
	access.require_document(document, calc.WRITE)
	status = frappe.db.get_value("DMS Document", document, "status")
	if status in ("Disposed", "Archived"):
		frappe.throw(_("A {0} document cannot be shared.").format(_(status).lower()))
	token = secrets.token_urlsafe(24)
	share = frappe.get_doc(
		{
			"doctype": "DMS Share Link",
			"document": document,
			"version": version,
			"recipient_email": recipient_email,
			"expires_on": expires_on
			or add_days(getdate(today()), min(7, setting_int("max_share_days", 30) or 7)),
			"password": password or None,
			"max_downloads": cint(max_downloads),
			"watermark": cint(watermark),
			"message": message,
			"token_hash": calc.hash_token(token),
			"token_hint": token[-6:],
		}
	)
	share.insert(ignore_permissions=True)
	url = get_url(f"/shared/{token}")
	if recipient_email and cint(send_email):
		from docu_flow.utils.notify import share_link

		share_link(share, url, frappe.db.get_value("DMS Document", document, "title"))
	return {"name": share.name, "url": url, "expires_on": str(share.expires_on)}


def find(token: str):
	"""The share link for a token, or None. Expired links are marked on the way."""
	if not token or len(token) > 100:
		return None
	name = frappe.db.get_value("DMS Share Link", {"token_hash": calc.hash_token(token)}, "name")
	if not name:
		return None
	share = frappe.get_doc("DMS Share Link", name)
	if share.status == "Active" and getdate(share.expires_on) < getdate(today()):
		keep_writes()
		share.db_set("status", "Expired")
	return share


def problem(share) -> str | None:
	"""Why a link cannot be used right now, or None."""
	if not share:
		return _("This link is not valid.")
	if share.status == "Revoked":
		return _("This link was withdrawn by the sender.")
	if share.status == "Expired":
		return _("This link has expired.")
	if share.max_downloads and cint(share.download_count) >= cint(share.max_downloads):
		return _("This link has been used the maximum number of times.")
	if frappe.db.get_value("DMS Document", share.document, "status") in ("Disposed", "Archived"):
		return _("This document is no longer available.")
	return None


def check_password(share, password: str | None) -> bool:
	if not share.password:
		return True
	stored = share.get_password("password", raise_exception=False)
	return bool(password) and secrets.compare_digest(stored or "", password)


def download(token: str, password: str | None = None) -> tuple[str, bytes]:
	share = find(token)
	reason = problem(share)
	if reason:
		frappe.throw(reason, frappe.PermissionError)
	if not check_password(share, password):
		frappe.throw(_("The password is not right."), frappe.AuthenticationError)
	version = version_for_download(share.document, share.version)
	row = frappe.db.get_value(
		"DMS Document Version", version, ["file", "file_name", "file_type"], as_dict=True
	)
	content = read_file(row.file)
	if row.file_type == "pdf" and share.watermark:
		who = share.recipient_email or _("Shared link {0}").format(share.name)
		content = watermark_pdf(content, f"{who} · {frappe.utils.now_datetime():%Y-%m-%d}")
	frappe.db.set_value(
		"DMS Share Link",
		share.name,
		{"download_count": cint(share.download_count) + 1, "last_accessed": now()},
	)
	via = f"{share.name} ({share.recipient_email})" if share.recipient_email else share.name
	log_access(share.document, version, "Share Download", via=via, user="Guest")
	return row.file_name or version, content


def revoke(name: str):
	share = frappe.get_doc("DMS Share Link", name)
	if not access.share_permission(share, "write"):
		frappe.throw(
			_("Only the person who shared it or the document owner can withdraw this link."),
			frappe.PermissionError,
		)
	share.db_set("status", "Revoked")
	return share


def expire_links() -> int:
	names = frappe.get_all(
		"DMS Share Link", filters={"status": "Active", "expires_on": ("<", today())}, pluck="name"
	)
	for name in names:
		frappe.db.set_value("DMS Share Link", name, "status", "Expired")
	return len(names)
