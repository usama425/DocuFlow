"""E-signature requests ("envelopes"): send, sign, decline, void, remind, expire and complete.

Signers get a link with a random token; only its SHA-256 is stored. Signers with the same
order sign in parallel, and the next order is invited when they are done. An optional
second factor sends a six-digit code by email. Every event is written to an append-only,
hash-chained audit trail. When the last signer signs, the PDF is stamped and a
Certificate of Completion is appended (see signed_pdf.py).
"""

import os
import secrets
from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import add_days, cint, get_url, getdate

from docu_flow.utils import access
from docu_flow.utils import calculations as calc
from docu_flow.utils.files import read_file, require_signable_pdf, save_file
from docu_flow.utils.settings import (
	get_settings,
	keep_writes,
	now,
	request_ip,
	setting_int,
	today,
	user_agent,
)

REQ = "DMS Signature Request"
OPEN = ("Sent", "Partially Signed")


# ------------------------------------------------------------------ creating


def new_from_document(document: str, version: str | None = None) -> str:
	access.require_document(document, calc.READ)
	doc = frappe.get_doc("DMS Document", document)
	version = version or doc.published_version or doc.latest_version
	row = frappe.db.get_value(
		"DMS Document Version", version, ["file", "file_type", "version_label"], as_dict=True
	)
	if not row:
		frappe.throw(_("Upload a file first."))
	if row.file_type != "pdf":
		frappe.throw(_("Only PDF versions can be sent for signature."))
	request = frappe.get_doc(
		{
			"doctype": REQ,
			"title": f"{doc.title} v{row.version_label}"[:140],
			"document": doc.name,
			"version": version,
			"source_file": row.file,
			"status": "Draft",
		}
	)
	request.flags.ignore_mandatory = True
	request.insert(ignore_permissions=True)
	return request.name


def signable_settings(doctype: str):
	for row in get_settings().signable_doctypes:
		if row.document_type == doctype:
			return row
	return None


def new_from_record(doctype: str, name: str, print_format: str | None = None) -> str:
	"""A signature request for any record: its print format becomes the PDF to sign."""
	if not frappe.has_permission(doctype, "read", name):
		frappe.throw(_("You cannot read {0} {1}.").format(_(doctype), name), frappe.PermissionError)
	config = signable_settings(doctype)
	print_format = print_format or (config and config.print_format) or None
	record = frappe.get_doc(doctype, name)
	signers = []
	if config and config.signer_email_field and record.get(config.signer_email_field):
		signers.append(
			{
				"signer_name": (config.signer_name_field and record.get(config.signer_name_field))
				or record.get(config.signer_email_field),
				"email": record.get(config.signer_email_field),
				"role": "Signer",
				"signing_order": 1,
			}
		)
	request = frappe.get_doc(
		{
			"doctype": REQ,
			"title": f"{_(doctype)} {name}"[:140],
			"reference_doctype": doctype,
			"reference_name": name,
			"print_format": print_format,
			"status": "Draft",
			"signers": signers,
		}
	)
	request.flags.ignore_mandatory = True
	request.insert(ignore_permissions=True)
	pdf = frappe.get_print(doctype, name, print_format, as_pdf=True)
	file = save_file(f"{doctype}-{name}.pdf".replace("/", "-"), pdf, REQ, request.name)
	request.db_set("source_file", file.file_url)
	return request.name


# ------------------------------------------------------------------ audit trail


def log_event(request, event: str, signer_email: str | None = None, detail: str | None = None):
	at = now().replace(microsecond=0)
	record = {
		"request": request.name,
		"event": event,
		"signer_email": signer_email or "",
		"at": at,
		"ip_address": request_ip(),
		"detail": (detail or "")[:500],
	}
	prev = request.get("last_event_hash") or ""
	digest = calc.chain_hash(prev, record)
	frappe.get_doc(
		{
			"doctype": "DMS Signature Event",
			**record,
			"user_agent": user_agent(),
			"prev_hash": prev,
			"hash": digest,
		}
	).insert(ignore_permissions=True)
	request.last_event_hash = digest
	frappe.db.set_value(REQ, request.name, "last_event_hash", digest, update_modified=False)
	return digest


def events_of(name: str) -> list[dict]:
	return frappe.get_all(
		"DMS Signature Event",
		filters={"request": name},
		fields=[
			"request",
			"event",
			"signer_email",
			"at",
			"ip_address",
			"user_agent",
			"detail",
			"prev_hash",
			"hash",
		],
		order_by="creation asc, at asc",
	)


def chain_status(name: str) -> tuple[bool, int | None]:
	return calc.verify_chain(events_of(name))


# ------------------------------------------------------------------ sending


def _lock(name: str):
	frappe.db.sql(f"select name from `tab{REQ}` where name = %s for update", (name,))


def _save(request):
	request.flags.ignore_permissions = True
	request.flags.from_engine = True
	request.save()


def _can_manage(request) -> bool:
	return access.is_manager() or frappe.session.user in (request.owner, request.sender)


def send(name: str):
	request = frappe.get_doc(REQ, name)
	if not _can_manage(request):
		frappe.throw(
			_("Only the sender or a DocuFlow Manager can send this request."), frappe.PermissionError
		)
	if request.status != "Draft":
		frappe.throw(_("This request was already sent."))
	if not request.source_file:
		frappe.throw(_("Attach the PDF to sign."))
	if not any(calc.is_signing(s.as_dict()) for s in request.signers):
		frappe.throw(_("Add at least one signer."))
	content = read_file(request.source_file)
	request.page_count = require_signable_pdf(content)
	request.source_hash = calc.sha256_hex(content)
	settings = get_settings()
	request.expires_on = request.expires_on or add_days(
		getdate(today()), setting_int("signature_expiry_days", 30) or 30
	)
	if getdate(request.expires_on) <= getdate(today()):
		frappe.throw(_("The expiry date must be in the future."))
	if not request.reminder_every_days:
		request.reminder_every_days = setting_int("signature_reminder_days", 3)
	request.require_otp = 1 if cint(settings.require_email_otp) else cint(request.require_otp)
	request.verification_code = new_code()
	request.sender = frappe.session.user
	request.sent_on = now()
	request.status = "Sent"
	for signer in request.signers:
		signer.status = "Waiting"
	_save(request)
	log_event(
		request, "Created", detail=_("{0} pages, SHA-256 {1}").format(request.page_count, request.source_hash)
	)
	invite_next(request)
	_save(request)
	_mirror(request)
	return request


def new_code() -> str:
	for _i in range(10):
		code = calc.make_code(os.urandom(8))
		if not frappe.db.exists(REQ, {"verification_code": code}):
			return code
	frappe.throw(_("Could not create a verification code. Try again."))


def invite_next(request) -> list[str]:
	"""Invite everyone whose turn it is and who has not had an invitation yet."""
	rows = [s.as_dict() for s in request.signers]
	invited = []
	for index in calc.current_group(rows):
		signer = request.signers[index]
		if signer.status == "Waiting":
			_invite(request, signer)
			invited.append(signer.email)
	return invited


def _new_link(signer) -> str:
	token = secrets.token_urlsafe(32)
	signer.token_hash = calc.hash_token(token)
	return get_url(f"/sign/{token}")


def _invite(request, signer, reminder: bool = False):
	url = _new_link(signer)
	if signer.status == "Waiting":
		signer.status = "Sent"
	if reminder:
		signer.last_reminder_on = getdate(today())
		signer.reminder_count = cint(signer.reminder_count) + 1
	if isinstance(frappe.flags.docu_flow_links, dict):
		# the demo and the tests sign through the real links
		frappe.flags.docu_flow_links[signer.email] = url
	from docu_flow.utils.notify import signature_invitation

	signature_invitation(request, signer, url, reminder=reminder)
	log_event(request, "Reminded" if reminder else "Sent", signer.email)
	return url


def _mirror(request):
	from docu_flow.utils.erpnext import update_reference_status

	update_reference_status(request)


# ------------------------------------------------------------------ the signer's side


def find(token: str):
	"""(request, signer row) for a signing token, or (None, None)."""
	if not token or len(token) > 100:
		return None, None
	row = frappe.db.get_value(
		"DMS Signer",
		{"token_hash": calc.hash_token(token), "parenttype": REQ},
		["parent", "name"],
		as_dict=True,
	)
	if not row:
		return None, None
	request = frappe.get_doc(REQ, row.parent)
	signer = next((s for s in request.signers if s.name == row.name), None)
	return request, signer


def problem(request, signer) -> str | None:
	"""Why this link cannot be used to sign now, or None."""
	if not request or not signer:
		return _("This signing link is not valid. If you received a newer email, use the link in that one.")
	if request.status in OPEN and request.expires_on and getdate(request.expires_on) < getdate(today()):
		expire(request)
	if request.status == "Voided":
		return _("The sender withdrew this request.")
	if request.status == "Expired":
		return _("This request has expired. Ask the sender to send it again.")
	if request.status == "Declined":
		return _("Someone declined to sign, so this request is closed.")
	if signer.status == "Signed":
		return _("You have already signed. Everyone receives the completed copy by email.")
	if signer.status == "Declined":
		return _("You declined to sign this document.")
	if request.status == "Completed":
		return _("This document is already fully signed.")
	if request.status not in OPEN:
		return _("This request is not open for signing.")
	return None


def needs_code(request, signer) -> bool:
	if not cint(request.require_otp):
		return False
	if signer.user and frappe.session.user == signer.user:
		return False
	return not cint(signer.otp_verified)


def record_view(request, signer):
	if signer.viewed_at:
		return
	keep_writes()
	_lock(request.name)
	request.reload()
	signer = next(s for s in request.signers if s.name == signer.name)
	signer.viewed_at = now()
	if signer.status == "Sent":
		signer.status = "Viewed"
	log_event(request, "Viewed", signer.email)
	_save(request)


def _otp_salt(signer) -> str:
	from frappe.utils.password import get_encryption_key

	return calc.sha256_hex(f"{get_encryption_key()}:{signer.name}:{signer.token_hash}")


def send_code(token: str):
	request, signer = find(token)
	reason = problem(request, signer)
	if reason:
		frappe.throw(reason)
	minutes = setting_int("otp_validity_minutes", 10) or 10
	current = now()
	if signer.otp_expires and signer.otp_expires - timedelta(minutes=minutes) > current - timedelta(
		seconds=60
	):
		frappe.throw(_("A code was sent less than a minute ago. Check your inbox."))
	code = f"{secrets.randbelow(10**6):06d}"
	_lock(request.name)
	request.reload()
	signer = next(s for s in request.signers if s.name == signer.name)
	signer.otp_hash = calc.otp_hash(_otp_salt(signer), code)
	signer.otp_expires = current + timedelta(minutes=minutes)
	signer.otp_attempts = 0
	signer.otp_verified = 0
	log_event(request, "Code Sent", signer.email)
	_save(request)
	from docu_flow.utils.notify import signature_code

	signature_code(request, signer, code, minutes)


def verify_code(token: str, code: str) -> str:
	request, signer = find(token)
	reason = problem(request, signer)
	if reason:
		frappe.throw(reason)
	_lock(request.name)
	request.reload()
	signer = next(s for s in request.signers if s.name == signer.name)
	result = calc.check_otp(
		signer.otp_hash, _otp_salt(signer), code, signer.otp_expires, now(), cint(signer.otp_attempts)
	)
	if result == "ok":
		signer.otp_verified = 1
		log_event(request, "Code Verified", signer.email)
	elif result == "wrong":
		signer.otp_attempts = cint(signer.otp_attempts) + 1
	_save(request)
	return result


def sign(
	token: str, signature_type: str, strokes=None, typed_name: str | None = None, consent: int = 0
) -> dict:
	request, signer = find(token)
	reason = problem(request, signer)
	if reason:
		frappe.throw(reason)
	if not cint(consent):
		frappe.throw(_("Agree to sign electronically first."))
	if needs_code(request, signer):
		frappe.throw(_("Enter the code we emailed you first."))
	if signature_type == "Drawn":
		try:
			data = frappe.as_json(calc.clean_strokes(strokes))
		except (ValueError, TypeError):
			frappe.throw(_("Draw your signature in the box (it was too short or could not be read)."))
		typed = None
	elif signature_type == "Typed":
		typed = (typed_name or "").strip()[:80]
		if len(typed) < 2:
			frappe.throw(_("Type your full name."))
		data = None
	else:
		frappe.throw(_("Choose to draw or type your signature."))
	_lock(request.name)
	request.reload()
	signer = next(s for s in request.signers if s.name == signer.name)
	if signer.status == "Signed":
		frappe.throw(_("You have already signed."))
	moment = now()
	if signer.user and frappe.session.user == signer.user:
		method = _("Logged-in user {0}").format(signer.user)
	elif cint(signer.otp_verified):
		method = _("Email link and one-time code")
	else:
		method = _("Email link")
	signer.update(
		{
			"status": "Signed",
			"signed_at": moment,
			"consented_at": moment,
			"ip_address": request_ip(),
			"user_agent": user_agent(),
			"signature_type": signature_type,
			"signature_data": data,
			"typed_name": typed,
			"verification_method": method,
		}
	)
	log_event(request, "Consented", signer.email, (get_settings().consent_text or "")[:200])
	log_event(request, "Signed", signer.email, _("{0} signature").format(_(signature_type)))
	request.status = calc.envelope_status([s.as_dict() for s in request.signers], request.status)
	if request.status == "Completed":
		_save(request)
		complete(request)
	else:
		invite_next(request)
		_save(request)
		_mirror(request)
	return {"status": request.status}


def decline(token: str, reason: str):
	request, signer = find(token)
	problem_text = problem(request, signer)
	if problem_text:
		frappe.throw(problem_text)
	if not (reason or "").strip():
		frappe.throw(_("Tell the sender why you decline."))
	_lock(request.name)
	request.reload()
	signer = next(s for s in request.signers if s.name == signer.name)
	signer.status = "Declined"
	signer.decline_reason = reason.strip()[:1000]
	signer.ip_address = request_ip()
	log_event(request, "Declined", signer.email, signer.decline_reason)
	request.status = "Declined"
	_save(request)
	_mirror(request)
	from docu_flow.utils.notify import signature_declined

	signature_declined(request, signer)


# ------------------------------------------------------------------ the sender's side


def void(name: str, reason: str):
	request = frappe.get_doc(REQ, name)
	if not _can_manage(request):
		frappe.throw(
			_("Only the sender or a DocuFlow Manager can withdraw this request."), frappe.PermissionError
		)
	if request.status not in ("Draft", *OPEN):
		frappe.throw(_("A {0} request cannot be withdrawn.").format(_(request.status).lower()))
	if not (reason or "").strip():
		frappe.throw(_("Give a reason."))
	request.status = "Voided"
	request.voided_reason = reason.strip()
	for signer in request.signers:
		signer.token_hash = None
	if request.sent_on:
		log_event(request, "Voided", detail=request.voided_reason)
	_save(request)
	_mirror(request)
	return request


def remind(name: str) -> list[str]:
	request = frappe.get_doc(REQ, name)
	if not _can_manage(request):
		frappe.throw(_("Only the sender or a DocuFlow Manager can send reminders."), frappe.PermissionError)
	if request.status not in OPEN:
		frappe.throw(_("Only open requests get reminders."))
	reminded = _remind(request)
	_save(request)
	return reminded


def _remind(request) -> list[str]:
	rows = [s.as_dict() for s in request.signers]
	reminded = []
	for index in calc.current_group(rows):
		signer = request.signers[index]
		if signer.status in ("Sent", "Viewed"):
			_invite(request, signer, reminder=True)
			reminded.append(signer.email)
	return reminded


def expire(request):
	if request.status not in OPEN:
		return
	keep_writes()
	request.status = "Expired"
	for signer in request.signers:
		signer.token_hash = None
	log_event(request, "Expired")
	_save(request)
	_mirror(request)


def daily() -> dict:
	"""Expire overdue requests and remind signers who have not signed yet."""
	day = getdate(today())
	expired = reminded = 0
	for name in frappe.get_all(REQ, filters={"status": ("in", OPEN)}, pluck="name"):
		request = frappe.get_doc(REQ, name)
		if request.expires_on and getdate(request.expires_on) < day:
			expire(request)
			expired += 1
			continue
		every = cint(request.reminder_every_days)
		if not every:
			continue
		due = [
			s
			for i, s in enumerate(request.signers)
			if i in calc.current_group([r.as_dict() for r in request.signers])
			and s.status in ("Sent", "Viewed")
			and (day - getdate(s.last_reminder_on or request.sent_on)).days >= every
		]
		if due:
			for signer in due:
				_invite(request, signer, reminder=True)
			_save(request)
			reminded += len(due)
	return {"expired": expired, "reminded": reminded}


def desk_link(name: str) -> str:
	"""A fresh signing link for a colleague who signs from the desk while logged in."""
	request = frappe.get_doc(REQ, name)
	signer = next(
		(s for s in request.signers if s.user == frappe.session.user and s.status in ("Sent", "Viewed")), None
	)
	if not signer or request.status not in OPEN:
		frappe.throw(_("Nothing is waiting for your signature here."))
	url = _new_link(signer)
	_save(request)
	return url


# ------------------------------------------------------------------ completion


def complete(request):
	"""Stamp the PDF, add the certificate, file the signed copy and send it to everyone."""
	from docu_flow.utils import signed_pdf

	request.completed_on = now()
	log_event(request, "Completed", detail=_("All signatures collected"))
	content = signed_pdf.build(request)
	file_name = f"{request.title} - signed.pdf".replace("/", "-")
	file = save_file(file_name, content, REQ, request.name)
	request.signed_file = file.file_url
	request.signed_hash = calc.sha256_hex(content)
	for signer in request.signers:
		signer.token_hash = None
	_save(request)
	if request.document and cint(get_settings().signed_copy_to_library):
		frappe.db.savepoint("docuflow_signed_copy")
		try:
			file_to_library(request, file)
		except Exception:
			# the envelope is complete either way; the library copy can be added by hand
			frappe.db.rollback(save_point="docuflow_signed_copy")
			frappe.log_error(title=f"DocuFlow could not file the signed copy of {request.name}")
	if request.reference_doctype and request.reference_name:
		save_file(file_name, content, request.reference_doctype, request.reference_name)
		names = ", ".join(s.signer_name for s in request.signers if s.status == "Signed")
		frappe.get_doc(request.reference_doctype, request.reference_name).add_comment(
			"Info", _("Signed electronically by {0} ({1}).").format(names, request.verification_code)
		)
		from docu_flow.utils.erpnext import mark_contract_signed

		mark_contract_signed(request)
	_mirror(request)
	from docu_flow.utils.notify import signature_completed

	signature_completed(request, file_name, content)


def file_to_library(request, file):
	from docu_flow.utils.library import next_label

	status = frappe.db.get_value("DMS Document", request.document, "status")
	if status in ("Obsolete", "Archived", "Disposed"):
		return
	version = frappe.get_doc(
		{
			"doctype": "DMS Document Version",
			"document": request.document,
			"version_label": next_label(request.document),
			"file": file.file_url,
			"is_signed_copy": 1,
			"signature_request": request.name,
			"change_summary": _("Signed copy of {0} ({1})").format(request.title, request.verification_code),
		}
	)
	version.flags.signed_copy = True
	version.flags.ignore_permissions = True
	version.insert(ignore_permissions=True)
	if request.version:
		frappe.db.set_value("DMS Document Version", request.version, "signature_request", request.name)
