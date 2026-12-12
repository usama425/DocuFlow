"""Whitelisted DocuFlow endpoints for the desk (library, inbox, forms) and the website pages."""

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import cint, getdate

from docu_flow.utils import access, library, sharing
from docu_flow.utils import calculations as calc
from docu_flow.utils.roles import STAFF, require
from docu_flow.utils.settings import setting, today


def _send_file(file_name: str, content: bytes, inline: bool = False):
	frappe.local.response.filename = file_name
	frappe.local.response.filecontent = content
	frappe.local.response.type = "download"
	frappe.local.response.display_content_as = "inline" if inline else "attachment"


# ------------------------------------------------------------------ folders


@frappe.whitelist()
def folder_children(doctype="DMS Folder", parent=None, is_root=False, **kwargs):
	"""Tree view children, limited to folders the user can see."""
	if parent and not frappe.db.exists("DMS Folder", parent):
		parent = None  # the tree's virtual root
	visible = None if access.is_manager() or access.is_auditor() else access.visible_folders()
	rows = frappe.get_all(
		"DMS Folder",
		filters={"parent_dms_folder": parent or ("is", "not set")},
		fields=["name as value", "folder_name as title", "is_group as expandable"],
		order_by="folder_name",
		ignore_permissions=True,
	)
	return [r for r in rows if visible is None or r.value in visible]


@frappe.whitelist()
def library_folder(folder: str | None = None, show_obsolete: int = 0) -> dict:
	"""Everything the library page shows for one folder."""
	require(*STAFF, "DocuFlow Auditor")
	folder = folder or setting("root_folder")
	if not folder or not frappe.db.exists("DMS Folder", folder):
		folder = frappe.db.get_value("DMS Folder", {"parent_dms_folder": ("is", "not set")}, "name")
	if not folder:
		return {"folder": None, "folders": [], "documents": [], "breadcrumbs": [], "level": "None"}
	visible = None if access.is_manager() or access.is_auditor() else access.visible_folders()
	if visible is not None and folder not in visible:
		frappe.throw(_("You do not have access to this folder."), frappe.PermissionError)
	info = frappe.db.get_value(
		"DMS Folder",
		folder,
		["name", "folder_name", "description", "owner_user", "default_document_type"],
		as_dict=True,
	)
	crumbs = [{"name": f, "title": access.folder_title(f)} for f in reversed(access.ancestors(folder))]
	subfolders = frappe.get_all(
		"DMS Folder",
		filters={"parent_dms_folder": folder},
		fields=["name", "folder_name", "description"],
		order_by="folder_name",
		ignore_permissions=True,
	)
	subfolders = [f for f in subfolders if visible is None or f.name in visible]
	for f in subfolders:
		f.count = frappe.db.count("DMS Document", {"folder": f.name})
	statuses = ["Draft", "In Review", "Approved", "Published"]
	if cint(show_obsolete):
		statuses += ["Obsolete", "Archived", "Disposed"]
	documents = frappe.get_list(
		"DMS Document",
		filters={"folder": folder, "status": ("in", statuses)},
		fields=[
			"name",
			"title",
			"document_type",
			"status",
			"current_version",
			"file_type",
			"file_size",
			"confidentiality",
			"checked_out_by",
			"next_review_date",
			"modified",
			"document_owner",
		],
		order_by="title asc",
		limit_page_length=500,
	)
	level = access.folder_level(folder)
	day = getdate(today())
	for d in documents:
		d.review_state = calc.review_state(d.next_review_date, day)
	return {
		"folder": info,
		"breadcrumbs": crumbs,
		"folders": subfolders,
		"documents": documents,
		"level": calc.LEVEL_NAMES[level],
		"can_write": level >= calc.WRITE,
		"can_manage": level >= calc.MANAGE,
		"types": frappe.get_all("DMS Document Type", filters={"is_active": 1}, pluck="name", order_by="name"),
	}


@frappe.whitelist()
def create_folder(parent: str, folder_name: str) -> str:
	access.require_folder(parent, calc.WRITE)
	doc = frappe.get_doc({"doctype": "DMS Folder", "folder_name": folder_name, "parent_dms_folder": parent})
	doc.insert(ignore_permissions=True)
	return doc.name


# ------------------------------------------------------------------ documents and versions


@frappe.whitelist()
def upload_document(
	folder: str,
	file_url: str,
	title: str | None = None,
	document_type: str | None = None,
	description: str | None = None,
) -> dict:
	"""New document from an uploaded file: the file becomes version 1.0."""
	access.require_folder(folder, calc.WRITE)
	document_type = (
		document_type
		or frappe.db.get_value("DMS Folder", folder, "default_document_type")
		or frappe.db.get_value("DMS Document Type", {"is_active": 1}, "name", order_by="creation asc")
	)
	if not document_type:
		frappe.throw(_("Create a document type first."))
	file_name = (
		frappe.db.get_value("File", {"file_url": file_url}, "file_name") or file_url.rsplit("/", 1)[-1]
	)
	doc = frappe.get_doc(
		{
			"doctype": "DMS Document",
			"title": (title or file_name.rsplit(".", 1)[0].replace("_", " ")).strip()[:140],
			"document_type": document_type,
			"folder": folder,
			"description": description,
		}
	)
	doc.flags.from_upload = True
	doc.insert(ignore_permissions=True)
	version = library.add_version(doc.name, file_url, _("First version"))
	return {"document": doc.name, "version": version.name}


@frappe.whitelist()
def add_version(
	document: str, file_url: str, change_summary: str = "", major: int = 0, effective_from=None
) -> str:
	return library.add_version(
		document, file_url, change_summary, cint(major), effective_from=effective_from or None
	).name


@frappe.whitelist()
def check_out(document: str, note: str = ""):
	library.check_out(document, note)


@frappe.whitelist()
def cancel_check_out(document: str):
	library.cancel_check_out(document)


@frappe.whitelist()
def download(document: str, version: str | None = None, inline: int = 0):
	file_name, content = library.download(document, version, inline=bool(cint(inline)))
	_send_file(file_name, content, inline=bool(cint(inline)))


@frappe.whitelist()
def document_history(document: str) -> dict:
	return library.history(document)


@frappe.whitelist()
def publish_now(document: str, version: str | None = None):
	library.publish_directly(document, version)


@frappe.whitelist()
def make_obsolete(document: str, reason: str = ""):
	library.make_obsolete(document, reason)


@frappe.whitelist()
def archive(document: str):
	library.archive(document)


@frappe.whitelist()
def restore(document: str):
	library.restore(document)


@frappe.whitelist()
def dispose(document: str, reason: str):
	library.dispose(document, reason)


@frappe.whitelist()
def mark_reviewed(document: str, note: str = ""):
	"""The periodic review found the document still right: restart the review clock."""
	access.require_document(document, calc.WRITE)
	doc = frappe.get_doc("DMS Document", document)
	if doc.status != "Published":
		frappe.throw(_("Only published documents are reviewed."))
	doc.next_review_date = calc.review_due(getdate(today()), cint(doc.review_cycle_months) or 12)
	doc.flags.ignore_permissions = True
	doc.flags.from_library = True
	doc.save()
	doc.add_comment(
		"Info",
		_("Reviewed by {0}, no changes needed. Next review {1}. {2}").format(
			frappe.session.user, doc.next_review_date, note or ""
		),
	)
	return str(doc.next_review_date)


# ------------------------------------------------------------------ sharing and reading


@frappe.whitelist()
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
	return sharing.create_share(
		document,
		expires_on,
		recipient_email,
		password,
		cint(max_downloads),
		cint(watermark),
		message,
		version,
		cint(send_email),
	)


@frappe.whitelist()
def revoke_share(name: str):
	sharing.revoke(name)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=30, seconds=60 * 60)
def shared_download(token: str, password: str | None = None):
	file_name, content = sharing.download(token, password)
	_send_file(file_name, content)


@frappe.whitelist()
def acknowledge(name: str, comment: str = ""):
	from docu_flow.utils.acknowledgements import acknowledge as ack

	ack(name, comment)


@frappe.whitelist()
def search(
	query: str, folder: str | None = None, document_type: str | None = None, include_obsolete: int = 0
) -> list:
	from docu_flow.utils.search import search as run

	return run(query, folder, document_type, cint(include_obsolete))


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=20, seconds=60 * 10)
def check_share(token: str, password: str | None = None) -> dict:
	"""The shared page asks first, so a wrong password gives a message instead of an error page."""
	share = sharing.find(token)
	reason = sharing.problem(share)
	if reason:
		return {"ok": False, "message": reason}
	if not sharing.check_password(share, password):
		return {"ok": False, "message": _("The password is not right.")}
	return {"ok": True}


# ------------------------------------------------------------------ approvals


@frappe.whitelist()
def start_approval(
	document: str, version: str | None = None, route: str | None = None, note: str = ""
) -> str:
	from docu_flow.utils.approvals import start

	return start(document, version, route, note).name


@frappe.whitelist(methods=["POST"])
def decide(request: str, decision: str, comment: str = "", password: str | None = None) -> str:
	from docu_flow.utils.approvals import decide as run

	return run(request, decision, comment, password).status


@frappe.whitelist()
def cancel_approval(request: str, reason: str = ""):
	from docu_flow.utils.approvals import cancel

	cancel(request, reason)


@frappe.whitelist()
def approval_context(request: str) -> dict:
	from docu_flow.utils import approvals

	doc = frappe.get_doc("DMS Approval Request", request)
	doc.check_permission("read")
	step = approvals.active_step(doc)
	user = frappe.session.user
	out = {
		"can_decide": False,
		"can_cancel": doc.status == "Pending" and (user == doc.requested_by or access.is_manager()),
	}
	if doc.status != "Pending" or not step:
		return out
	approver = approvals.acting_for(approvals.approvers_of(step), user)
	decided = any(a.step_no == step.step_no and (a.on_behalf_of or a.user) == approver for a in doc.actions)
	out.update(
		{
			"can_decide": bool(approver) and not decided,
			"on_behalf_of": approver if approver and approver != user else None,
			"needs_password": approvals.needs_password(step),
			"meaning": step.signature_meaning,
			"step": step.step_name,
		}
	)
	return out


# ------------------------------------------------------------------ signatures (desk)


@frappe.whitelist()
def new_signature_request(
	document: str | None = None,
	version: str | None = None,
	reference_doctype: str | None = None,
	reference_name: str | None = None,
	print_format: str | None = None,
) -> str:
	from docu_flow.utils import signing

	require(*STAFF)
	if document:
		return signing.new_from_document(document, version)
	if reference_doctype and reference_name:
		return signing.new_from_record(reference_doctype, reference_name, print_format)
	frappe.throw(_("Choose a document or a record to sign."))


@frappe.whitelist()
def send_signature_request(name: str) -> str:
	from docu_flow.utils.signing import send

	return send(name).status


@frappe.whitelist()
def void_signature_request(name: str, reason: str):
	from docu_flow.utils.signing import void

	void(name, reason)


@frappe.whitelist()
def remind_signers(name: str) -> list:
	from docu_flow.utils.signing import remind

	return remind(name)


@frappe.whitelist()
def desk_signing_link(name: str) -> str:
	from docu_flow.utils.signing import desk_link

	return desk_link(name)


@frappe.whitelist()
def signature_audit(name: str) -> dict:
	from docu_flow.utils.signing import chain_status, events_of

	request = frappe.get_doc("DMS Signature Request", name)
	request.check_permission("read")
	ok, bad = chain_status(name)
	return {"events": events_of(name), "chain_ok": ok, "broken_at": bad}


@frappe.whitelist()
def download_signed(name: str, inline: int = 0):
	from docu_flow.utils.files import file_name_of, read_file

	request = frappe.get_doc("DMS Signature Request", name)
	request.check_permission("read")
	if not request.signed_file:
		frappe.throw(_("This request is not complete yet."))
	_send_file(file_name_of(request.signed_file), read_file(request.signed_file), inline=bool(cint(inline)))


# ------------------------------------------------------------------ signatures (website)


def _signing(token: str):
	from docu_flow.utils import signing

	request, signer = signing.find(token)
	if not request:
		frappe.throw(_("This signing link is not valid."), frappe.PermissionError)
	return signing, request, signer


@frappe.whitelist(allow_guest=True)
@rate_limit(limit=60, seconds=60 * 10)
def signing_file(token: str):
	"""The PDF to sign, for the signing page (never the signed copy, never another file)."""
	from docu_flow.utils.files import file_name_of, read_file

	signing, request, signer = _signing(token)
	if signing.problem(request, signer) and signer.status != "Signed":
		frappe.throw(signing.problem(request, signer), frappe.PermissionError)
	signing.record_view(request, signer)
	if request.document:
		from docu_flow.utils.library import log_access

		log_access(
			request.document,
			request.version,
			"Signing Download",
			via=f"{request.name} ({signer.email})",
			user="Guest",
		)
	_send_file(file_name_of(request.source_file), read_file(request.source_file), inline=True)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=5, seconds=60 * 10)
def signing_send_code(token: str):
	from docu_flow.utils.signing import send_code

	send_code(token)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=20, seconds=60 * 10)
def signing_verify_code(token: str, code: str) -> dict:
	from docu_flow.utils.signing import verify_code

	result = verify_code(token, code)
	messages = {
		"ok": _("Thank you, the code is right."),
		"wrong": _("That code is not right. Check the latest email and try again."),
		"expired": _("The code has expired. Send a new one."),
		"locked": _("Too many wrong codes. Send a new one."),
		"missing": _("Send yourself a code first."),
	}
	return {"ok": result == "ok", "message": messages[result]}


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=10, seconds=60 * 10)
def signing_sign(
	token: str,
	signature_type: str,
	strokes=None,
	typed_name: str | None = None,
	consent: int = 0,
	save: int = 0,
) -> dict:
	from docu_flow.utils.signing import sign

	result = sign(token, signature_type, strokes, typed_name, cint(consent))
	if cint(save) and frappe.session.user != "Guest":
		_save_my_signature(signature_type, strokes, typed_name)
	return result


def _save_my_signature(signature_type: str, strokes, typed_name: str | None):
	user = frappe.session.user
	name = frappe.db.exists("DMS Saved Signature", user)
	doc = frappe.get_doc("DMS Saved Signature", name) if name else frappe.new_doc("DMS Saved Signature")
	doc.update(
		{
			"user": user,
			"signature_type": signature_type,
			"signature_data": strokes if signature_type == "Drawn" else None,
			"typed_name": typed_name if signature_type == "Typed" else None,
		}
	)
	doc.flags.ignore_permissions = True
	doc.save()


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=10, seconds=60 * 10)
def signing_decline(token: str, reason: str):
	from docu_flow.utils.signing import decline

	decline(token, reason)


@frappe.whitelist(allow_guest=True)
@rate_limit(limit=30, seconds=60 * 10)
def verify_document(code: str, sha256: str | None = None) -> dict:
	"""Check a verification code and, optionally, the SHA-256 of a file (hashed in the browser)."""
	from docu_flow.utils.signing import chain_status

	if not calc.valid_code(code):
		return {
			"found": False,
			"message": _("This is not a valid verification code. Check for typing mistakes."),
		}
	pretty = calc.pretty_code(code)
	request = frappe.db.get_value(
		"DMS Signature Request",
		{"verification_code": pretty},
		["name", "title", "status", "completed_on", "signed_hash", "source_hash", "page_count", "sent_on"],
		as_dict=True,
	)
	if not request:
		return {"found": False, "message": _("No signed document has this code.")}
	signers = frappe.get_all(
		"DMS Signer",
		filters={"parent": request.name, "parenttype": "DMS Signature Request", "role": ("!=", "CC")},
		fields=["signer_name", "email", "status", "signed_at"],
		order_by="signing_order asc, idx asc",
	)
	ok, _bad = chain_status(request.name)
	out = {
		"found": True,
		"title": request.title,
		"status": request.status,
		"completed_on": request.completed_on,
		"sent_on": request.sent_on,
		"pages": request.page_count,
		"chain_ok": ok,
		"signers": [
			{"name": s.signer_name, "email": _mask(s.email), "status": s.status, "signed_at": s.signed_at}
			for s in signers
		],
	}
	if sha256:
		digest = (sha256 or "").strip().lower()
		out["match"] = (
			"signed"
			if digest == request.signed_hash
			else "original"
			if digest == request.source_hash
			else "none"
		)
	return out


def _mask(email: str) -> str:
	local, _sep, domain = (email or "").partition("@")
	return (local[:1] + "•" * max(1, len(local) - 1) + "@" + domain) if domain else "•••"


# ------------------------------------------------------------------ inbox


@frappe.whitelist()
def inbox() -> dict:
	"""Everything waiting for the current user: approvals, signatures, reading, reviews, check-outs."""
	from docu_flow.utils.approvals import my_pending

	require(*STAFF, "DocuFlow Auditor")
	user = frappe.session.user
	email = frappe.db.get_value("User", user, "email") or user
	day = getdate(today())
	signatures = frappe.db.sql(
		"""select r.name, r.title, r.sender, r.expires_on, s.status as signer_status
		from `tabDMS Signature Request` r
		join `tabDMS Signer` s on s.parent = r.name and s.parenttype = 'DMS Signature Request'
		where r.status in ('Sent', 'Partially Signed') and s.status in ('Sent', 'Viewed')
			and (s.user = %s or s.email = %s)
		order by r.sent_on""",
		(user, email),
		as_dict=True,
	)
	acknowledgements = frappe.db.sql(
		"""select a.name, a.document, a.version, a.due_date, d.title
		from `tabDMS Acknowledgement` a join `tabDMS Document` d on d.name = a.document
		where a.user = %s and a.status = 'Pending' order by a.due_date""",
		(user,),
		as_dict=True,
	)
	warn = cint(setting("review_warning_days") or 30)
	reviews = frappe.get_all(
		"DMS Document",
		filters={
			"status": "Published",
			"next_review_date": ("<=", frappe.utils.add_days(day, warn)),
			"document_owner": user,
		},
		fields=["name", "title", "next_review_date"],
		order_by="next_review_date asc",
		ignore_permissions=True,
	)
	for r in reviews:
		r.state = calc.review_state(r.next_review_date, day, warn)
	checked_out = frappe.get_all(
		"DMS Document",
		filters={"checked_out_by": user},
		fields=["name", "title", "checked_out_on"],
		ignore_permissions=True,
	)
	sent = frappe.get_all(
		"DMS Signature Request",
		filters={"sender": user, "status": ("in", ("Sent", "Partially Signed"))},
		fields=["name", "title", "status", "sent_on", "expires_on"],
		order_by="sent_on desc",
		ignore_permissions=True,
	)
	requested = frappe.get_all(
		"DMS Approval Request",
		filters={"requested_by": user, "status": "Pending"},
		fields=["name", "title", "current_step", "requested_on"],
		order_by="requested_on desc",
		ignore_permissions=True,
	)
	return {
		"approvals": my_pending(user),
		"signatures": signatures,
		"acknowledgements": acknowledgements,
		"reviews": reviews,
		"checked_out": checked_out,
		"sent": sent,
		"requested": requested,
	}


@frappe.whitelist(methods=["POST"])
def load_demo() -> dict:
	from docu_flow.utils.demo import run
	from docu_flow.utils.roles import MANAGER

	require(MANAGER)
	return run()
