"""The document library: versions, check-out and check-in, publishing, life cycle and downloads."""

import frappe
from frappe import _
from frappe.utils import cint, getdate

from docu_flow.utils import access
from docu_flow.utils import calculations as calc
from docu_flow.utils.files import file_name_of, pdf_page_count, read_file, watermark_pdf
from docu_flow.utils.settings import get_settings, keep_writes, now, request_ip, setting_int, today
from docu_flow.utils.textract import extract_text

LIVE = ("Published", "Approved")


# ------------------------------------------------------------------ versions


def inspect_version(version) -> None:
	"""Fill a new version's file facts and refuse files that break the rules."""
	content = read_file(version.file)
	file_name = file_name_of(version.file)
	settings = get_settings()
	allowed = frappe.db.get_value(
		"DMS Document Type",
		frappe.db.get_value("DMS Document", version.document, "document_type"),
		"allowed_extensions",
	)
	for rule in (settings.allowed_extensions, allowed):
		if not calc.allowed_extension(file_name, rule):
			frappe.throw(
				_("{0} files are not allowed here. Allowed: {1}.").format(
					calc.extension_of(file_name) or _("These"), rule
				)
			)
	limit = cint(settings.max_file_size_mb) * 1024 * 1024
	if limit and len(content) > limit:
		frappe.throw(_("The file is larger than {0} MB.").format(settings.max_file_size_mb))
	if not calc.content_matches_extension(file_name, content):
		frappe.throw(
			_("The content of {0} does not match its file extension.").format(frappe.bold(file_name))
		)
	version.file_name = file_name
	version.file_type = calc.extension_of(file_name)
	version.file_size = len(content)
	version.sha256 = calc.sha256_hex(content)
	version.page_count = pdf_page_count(content) if version.file_type == "pdf" else None
	version.flags.extracted_text = extract_text(file_name, content) if cint(settings.extract_text) else ""


def latest_label(document: str) -> str | None:
	labels = frappe.get_all("DMS Document Version", filters={"document": document}, pluck="version_label")
	return max(labels, key=calc.version_key) if labels else None


def next_label(document: str, major: bool = False) -> str:
	return calc.next_version(latest_label(document), major=major)


def after_version_insert(version) -> None:
	"""A new version becomes the document's latest file; uploading it checks the document back in."""
	doc = frappe.get_doc("DMS Document", version.document)
	was_checked_out = doc.checked_out_by
	doc.latest_version = version.name
	doc.current_version = version.version_label
	doc.file_type = version.file_type
	doc.file_size = version.file_size
	doc.page_count = version.page_count
	if version.flags.extracted_text is not None and not version.is_signed_copy:
		doc.content_text = version.flags.extracted_text
	doc.checked_out_by = None
	doc.checked_out_on = None
	doc.checkout_note = None
	doc.flags.ignore_permissions = True
	doc.flags.from_library = True
	doc.save()
	if was_checked_out:
		log_access(doc.name, version.name, "Check In")


def add_version(document: str, file_url: str, change_summary: str = "", major: bool = False, **extra):
	"""Upload a new version of a document (also used to check a document back in)."""
	access.require_document(document, calc.WRITE)
	version = frappe.get_doc(
		{
			"doctype": "DMS Document Version",
			"document": document,
			"file": file_url,
			"change_type": "Major" if cint(major) else "Minor",
			"change_summary": change_summary,
			**extra,
		}
	)
	version.insert(ignore_permissions=True)
	return version


# ------------------------------------------------------------------ check-out


def check_out(document: str, note: str = ""):
	access.require_document(document, calc.WRITE)
	doc = frappe.get_doc("DMS Document", document)
	if doc.checked_out_by and doc.checked_out_by != frappe.session.user:
		frappe.throw(
			_("{0} has had this document checked out since {1}.").format(
				doc.checked_out_by, doc.checked_out_on
			)
		)
	if doc.status in ("Obsolete", "Archived", "Disposed"):
		frappe.throw(_("A {0} document cannot be changed.").format(_(doc.status).lower()))
	doc.checked_out_by = frappe.session.user
	doc.checked_out_on = now()
	doc.checkout_note = (note or "")[:140]
	doc.flags.ignore_permissions = True
	doc.flags.from_library = True
	doc.save()
	log_access(document, doc.latest_version, "Check Out")
	return doc


def cancel_check_out(document: str):
	doc = frappe.get_doc("DMS Document", document)
	if doc.checked_out_by != frappe.session.user and not access.is_manager():
		frappe.throw(
			_("Only {0} or a DocuFlow Manager can cancel this check-out.").format(doc.checked_out_by)
		)
	doc.checked_out_by = None
	doc.checked_out_on = None
	doc.checkout_note = None
	doc.flags.ignore_permissions = True
	doc.flags.from_library = True
	doc.save()
	return doc


# ------------------------------------------------------------------ publishing


def publish(version_name: str, effective_from=None):
	"""Make a version the published one: the previous published version is superseded,
	the review clock restarts and the required readers are asked to acknowledge it."""
	version = frappe.get_doc("DMS Document Version", version_name)
	doc = frappe.get_doc("DMS Document", version.document)
	day = getdate(today())
	if effective_from and getdate(effective_from) > day:
		version.db_set({"status": "Approved", "published_on": getdate(effective_from)})
		if doc.status in ("Draft", "In Review"):
			doc.db_set("status", "Approved")
		return version
	previous = doc.published_version
	if previous and previous != version.name:
		frappe.db.set_value("DMS Document Version", previous, {"status": "Superseded", "superseded_on": day})
	version.db_set({"status": "Published", "published_on": day})
	doc.reload()
	doc.published_version = version.name
	doc.status = "Published"
	doc.effective_date = day
	doc.obsolete_on = None
	doc.disposal_due = None
	doc.next_review_date = calc.review_due(day, cint(doc.review_cycle_months))
	doc.flags.ignore_permissions = True
	doc.flags.from_library = True
	doc.save()
	from docu_flow.utils.acknowledgements import request_acknowledgements

	request_acknowledgements(doc, version)
	from docu_flow.utils.notify import document_published

	document_published(doc, version)
	return version


def publish_due_versions():
	"""Approved versions whose effective date has come are published (daily)."""
	for name in frappe.get_all(
		"DMS Document Version",
		filters={"status": "Approved", "published_on": ("<=", today())},
		pluck="name",
	):
		publish(name)


def publish_directly(document: str, version: str | None = None):
	"""Publish without an approval: only for document types that do not require one."""
	access.require_document(document, calc.WRITE)
	doc = frappe.get_doc("DMS Document", document)
	if cint(frappe.db.get_value("DMS Document Type", doc.document_type, "requires_approval")):
		frappe.throw(_("{0} documents need an approval before they are published.").format(doc.document_type))
	version = version or doc.latest_version
	if not version:
		frappe.throw(_("Upload a file first."))
	return publish(version)


# ------------------------------------------------------------------ life cycle


def retention_policy_of(doc) -> str | None:
	return frappe.db.get_value("DMS Document Type", doc.document_type, "retention_policy")


def compute_disposal_due(doc):
	policy = retention_policy_of(doc)
	if not policy:
		return None
	p = frappe.db.get_value(
		"DMS Retention Policy", policy, ["retention_years", "retention_months", "trigger"], as_dict=True
	)
	trigger = calc.retention_trigger(p.trigger, doc.as_dict())
	return calc.disposal_date(trigger, cint(p.retention_years), cint(p.retention_months))


def make_obsolete(document: str, reason: str = ""):
	access.require_document(document, calc.MANAGE)
	doc = frappe.get_doc("DMS Document", document)
	if doc.status not in ("Published", "Approved", "Draft"):
		frappe.throw(_("Only draft or published documents can be made obsolete."))
	doc.status = "Obsolete"
	doc.obsolete_on = getdate(today())
	doc.disposal_due = compute_disposal_due(doc)
	doc.next_review_date = None
	doc.flags.ignore_permissions = True
	doc.flags.from_library = True
	doc.save()
	frappe.db.delete("DMS Acknowledgement", {"document": document, "status": "Pending"})
	if reason:
		doc.add_comment("Info", _("Made obsolete: {0}").format(reason))
	return doc


def archive(document: str):
	access.require_document(document, calc.MANAGE)
	doc = frappe.get_doc("DMS Document", document)
	if doc.legal_hold:
		frappe.throw(_("This document is on legal hold."))
	if doc.status not in ("Obsolete", "Published"):
		frappe.throw(_("Only published or obsolete documents can be archived."))
	if doc.status == "Published":
		doc.obsolete_on = getdate(today())
		doc.disposal_due = compute_disposal_due(doc)
	doc.status = "Archived"
	doc.next_review_date = None
	doc.flags.ignore_permissions = True
	doc.flags.from_library = True
	doc.save()
	return doc


def restore(document: str):
	access.require_document(document, calc.MANAGE)
	doc = frappe.get_doc("DMS Document", document)
	if doc.status not in ("Obsolete", "Archived"):
		frappe.throw(_("Only obsolete or archived documents can be restored."))
	doc.status = "Published" if doc.published_version else "Draft"
	doc.obsolete_on = None
	doc.disposal_due = None
	if doc.published_version:
		doc.next_review_date = calc.review_due(getdate(today()), cint(doc.review_cycle_months))
	doc.flags.ignore_permissions = True
	doc.flags.from_library = True
	doc.save()
	return doc


def dispose(document: str, reason: str):
	"""End of retention: delete every file of the document but keep the record and its history."""
	if not access.is_manager():
		frappe.throw(_("Only a DocuFlow Manager can dispose of documents."), frappe.PermissionError)
	if not (reason or "").strip():
		frappe.throw(_("Give a reason for the disposal."))
	doc = frappe.get_doc("DMS Document", document)
	if doc.legal_hold:
		frappe.throw(_("This document is on legal hold."))
	if doc.status not in ("Obsolete", "Archived"):
		frappe.throw(_("Make the document obsolete or archive it first."))
	versions = frappe.get_all("DMS Document Version", filters={"document": document}, pluck="name")
	files = frappe.get_all(
		"File",
		filters={"attached_to_doctype": "DMS Document Version", "attached_to_name": ("in", versions or [""])},
		pluck="name",
	)
	frappe.flags.docu_flow_disposing = True
	try:
		for name in files:
			frappe.delete_doc("File", name, ignore_permissions=True, force=True)
	finally:
		frappe.flags.docu_flow_disposing = False
	frappe.db.set_value("DMS Share Link", {"document": document, "status": "Active"}, "status", "Revoked")
	doc.status = "Disposed"
	doc.content_text = None
	doc.flags.ignore_permissions = True
	doc.flags.from_library = True
	doc.save()
	doc.add_comment(
		"Info", _("Disposed by {0}: {1}. {2} files deleted.").format(frappe.session.user, reason, len(files))
	)
	return doc


def mark_disposals() -> list[str]:
	"""Documents whose retention has ended (daily): archive or list them for review per policy."""
	due = []
	rows = frappe.db.sql(
		"""select d.name, p.action from `tabDMS Document` d
		join `tabDMS Document Type` t on t.name = d.document_type
		join `tabDMS Retention Policy` p on p.name = t.retention_policy
		where d.disposal_due <= %s and d.legal_hold = 0 and d.status in ('Obsolete', 'Archived')""",
		(today(),),
		as_dict=True,
	)
	for row in rows:
		due.append(row.name)
		if row.action == "Archive":
			frappe.db.set_value("DMS Document", row.name, "status", "Archived")
	return due


# ------------------------------------------------------------------ downloads


def log_access(
	document: str, version: str | None, action: str, via: str | None = None, user: str | None = None
):
	keep_writes()
	frappe.get_doc(
		{
			"doctype": "DMS Access Log",
			"document": document,
			"version": version,
			"user": user or frappe.session.user,
			"action": action,
			"at": now(),
			"ip_address": request_ip(),
			"via": via,
		}
	).insert(ignore_permissions=True)


def version_for_download(document: str, version: str | None = None) -> str:
	doc = frappe.db.get_value(
		"DMS Document", document, ["published_version", "latest_version", "status"], as_dict=True
	)
	if not doc:
		frappe.throw(_("Document {0} not found.").format(document))
	if doc.status == "Disposed":
		frappe.throw(_("This document was disposed of; its files no longer exist."))
	version = version or doc.published_version or doc.latest_version
	if not version or frappe.db.get_value("DMS Document Version", version, "document") != document:
		frappe.throw(_("This document has no file yet."))
	return version


def download(document: str, version: str | None = None, inline: bool = False) -> tuple[str, bytes]:
	"""(file name, content) of a version for a desk user, logged and watermarked if set."""
	access.require_document(document, calc.READ)
	version = version_for_download(document, version)
	row = frappe.db.get_value(
		"DMS Document Version", version, ["file", "file_name", "file_type"], as_dict=True
	)
	content = read_file(row.file)
	if row.file_type == "pdf" and cint(get_settings().watermark_downloads):
		full_name = frappe.utils.get_fullname(frappe.session.user)
		content = watermark_pdf(
			content, f"{full_name} · {frappe.session.user} · {frappe.utils.now_datetime():%Y-%m-%d %H:%M}"
		)
	log_access(document, version, "View" if inline else "Download")
	return row.file_name or version, content


# ------------------------------------------------------------------ history


def history(document: str) -> dict:
	access.require_document(document, calc.READ)
	versions = frappe.get_all(
		"DMS Document Version",
		filters={"document": document},
		fields=[
			"name",
			"version_label",
			"status",
			"file_name",
			"file_size",
			"change_type",
			"change_summary",
			"uploaded_by",
			"uploaded_on",
			"published_on",
			"approval_request",
			"signature_request",
			"is_signed_copy",
			"sha256",
		],
	)
	versions.sort(key=lambda v: calc.version_key(v.version_label), reverse=True)
	approvals = frappe.get_all(
		"DMS Approval Request",
		filters={"document": document},
		fields=["name", "version", "status", "requested_by", "requested_on", "completed_on"],
		order_by="creation desc",
	)
	signatures = frappe.get_all(
		"DMS Signature Request",
		filters={"document": document},
		fields=["name", "title", "status", "sent_on", "completed_on"],
		order_by="creation desc",
	)
	acks = frappe.db.sql(
		"""select status, count(*) as n from `tabDMS Acknowledgement` where document = %s group by status""",
		(document,),
		as_dict=True,
	)
	stats = {r.status: r.n for r in acks}
	can = access.document_level_by_name(document)
	return {
		"versions": versions,
		"approvals": approvals,
		"signatures": signatures,
		"acknowledged": stats.get("Acknowledged", 0),
		"pending_acknowledgements": stats.get("Pending", 0),
		"views": frappe.db.count("DMS Access Log", {"document": document})
		if access.is_manager() or access.is_auditor()
		else None,
		"level": calc.LEVEL_NAMES[can],
		"review_state": calc.review_state(
			frappe.db.get_value("DMS Document", document, "next_review_date"),
			getdate(today()),
			setting_int("review_warning_days", 30),
		),
	}


def protect_version_file(file_doc, method=None):
	"""File on_trash hook: the files behind versions are evidence and stay unless the version goes."""
	if file_doc.attached_to_doctype != "DMS Document Version" or frappe.flags.docu_flow_disposing:
		return
	status = frappe.db.get_value("DMS Document Version", file_doc.attached_to_name, "status")
	if status and status not in ("Draft", "Rejected"):
		frappe.throw(_("This file is version {0} and cannot be deleted.").format(file_doc.attached_to_name))
