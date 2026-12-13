"""Emails. A failed email never breaks the action that sent it; it is logged instead."""

import frappe
from frappe import _
from frappe.utils import formatdate, get_fullname, get_url

from docu_flow.utils.settings import brand_name, desk_url, form_url


def _send(recipients, subject: str, template: str, args: dict, **kwargs) -> bool:
	recipients = [r for r in dict.fromkeys(recipients or []) if r and r not in ("Administrator", "Guest")]
	if not recipients:
		return False
	args = {"brand": brand_name(), "site_url": get_url(), "note": None, "doc": None, **args}
	try:
		frappe.sendmail(
			recipients=recipients,
			subject=subject,
			template=template,
			args=args,
			now=bool(frappe.flags.in_test),
			**kwargs,
		)
	except Exception:
		frappe.log_error(title=f"DocuFlow email failed: {template}")
		return False
	else:
		return True


def _email_of(user: str) -> str:
	return frappe.db.get_value("User", user, "email") or user


# ------------------------------------------------------------------ library


def document_published(doc, version):
	owner = doc.document_owner or doc.owner
	if owner == frappe.session.user:
		return
	_send(
		[_email_of(owner)],
		_("{0} {1} is published").format(doc.name, doc.title),
		"docuflow_document",
		{
			"heading": _("Version {0} is published").format(version.version_label),
			"intro": _("{0} is now in effect.").format(doc.title),
			"doc": doc,
			"button": _("Open the document"),
			"url": form_url("DMS Document", doc.name, full=True),
		},
		reference_doctype="DMS Document",
		reference_name=doc.name,
	)


def acknowledgement_requested(doc, version, users, due):
	_send(
		[_email_of(u) for u in users],
		_("Please read: {0} {1}").format(doc.name, doc.title),
		"docuflow_document",
		{
			"heading": _("Please read and confirm"),
			"intro": _("Version {0} of {1} was published. Read it and confirm by {2}.").format(
				version.version_label, doc.title, formatdate(due)
			),
			"doc": doc,
			"button": _("Read and confirm"),
			"url": desk_url("docuflow-inbox", full=True),
		},
		reference_doctype="DMS Document",
		reference_name=doc.name,
	)


def acknowledgement_reminder(user, items):
	_send(
		[_email_of(user)],
		_("Reminder: {0} documents to read").format(len(items)),
		"docuflow_list",
		{
			"heading": _("Documents waiting for your confirmation"),
			"intro": _("These documents were due to be read and confirmed:"),
			"items": [
				{
					"label": f"{i.document} {frappe.db.get_value('DMS Document', i.document, 'title') or ''}",
					"note": formatdate(i.due_date),
					"url": form_url("DMS Document", i.document, full=True),
				}
				for i in items
			],
		},
	)


def review_due(doc, state: str):
	owner = doc.document_owner or doc.owner
	_send(
		[_email_of(owner)],
		_("Review {0}: {1} {2}").format(_(state).lower(), doc.name, doc.title),
		"docuflow_document",
		{
			"heading": _("Time to review {0}").format(doc.title),
			"intro": _(
				"The periodic review is {0} (due {1}). Confirm the document is still right, or upload a new version."
			).format(_(state).lower(), formatdate(doc.next_review_date)),
			"doc": doc,
			"button": _("Review the document"),
			"url": form_url("DMS Document", doc.name, full=True),
		},
		reference_doctype="DMS Document",
		reference_name=doc.name,
	)


# ------------------------------------------------------------------ approvals


def approval_requested(request, users, step, reminder: bool = False, escalated: bool = False):
	if escalated:
		heading = _("Escalated: an approval is overdue")
	elif reminder:
		heading = _("Reminder: your approval is waiting")
	else:
		heading = _("Your approval is needed")
	_send(
		[_email_of(u) for u in users],
		_("{0}: {1} ({2})").format(heading, request.title or request.document, step.step_name),
		"docuflow_document",
		{
			"heading": heading,
			"intro": _("{0} asks you to approve version {1} of {2} (step: {3}, due {4}).").format(
				get_fullname(request.requested_by),
				frappe.db.get_value("DMS Document Version", request.version, "version_label"),
				request.title or request.document,
				step.step_name,
				formatdate(step.due_on) if step.due_on else _("soon"),
			),
			"note": request.note,
			"doc": frappe.get_doc("DMS Document", request.document),
			"button": _("Review and decide"),
			"url": form_url("DMS Approval Request", request.name, full=True),
		},
		reference_doctype="DMS Approval Request",
		reference_name=request.name,
	)


def approval_decided(request):
	last = request.actions[-1] if request.actions else None
	_send(
		[_email_of(request.requested_by)],
		_("{0}: {1}").format(_(request.status), request.title or request.document),
		"docuflow_document",
		{
			"heading": _("Approval {0}").format(_(request.status).lower()),
			"intro": _("{0} decided: {1}.").format(get_fullname(last.user), _(last.decision)) if last else "",
			"note": last.comment if last else "",
			"doc": frappe.get_doc("DMS Document", request.document),
			"button": _("Open the request"),
			"url": form_url("DMS Approval Request", request.name, full=True),
		},
		reference_doctype="DMS Approval Request",
		reference_name=request.name,
	)


# ------------------------------------------------------------------ signatures


def signature_invitation(request, signer, url: str, reminder: bool = False):
	sender = get_fullname(request.sender or request.owner)
	_send(
		[signer.email],
		(_("Reminder: ") if reminder else "")
		+ (request.subject or _("{0} asks you to sign {1}").format(sender, request.title)),
		"docuflow_sign",
		{
			"heading": _("Please sign: {0}").format(request.title),
			"signer": signer.signer_name,
			"sender": sender,
			"message": request.message,
			"url": url,
			"expires_on": formatdate(request.expires_on) if request.expires_on else None,
			"role": signer.role,
		},
		reference_doctype="DMS Signature Request",
		reference_name=request.name,
	)


def signature_code(request, signer, code: str, minutes: int):
	_send(
		[signer.email],
		_("Your signing code: {0}").format(code),
		"docuflow_code",
		{"code": code, "minutes": minutes, "title": request.title, "signer": signer.signer_name},
	)


def signature_completed(request, file_name: str, content: bytes):
	recipients = [request.sender and _email_of(request.sender)] + [s.email for s in request.signers]
	_send(
		recipients,
		_("Completed: {0}").format(request.title),
		"docuflow_completed",
		{
			"title": request.title,
			"code": request.verification_code,
			"verify_url": get_url("/verify?code=" + (request.verification_code or "")),
			"signers": [s for s in request.signers if s.role != "CC"],
		},
		attachments=[{"fname": file_name, "fcontent": content}],
		reference_doctype="DMS Signature Request",
		reference_name=request.name,
	)


def signature_declined(request, signer):
	_send(
		[_email_of(request.sender or request.owner)],
		_("Declined: {0}").format(request.title),
		"docuflow_document",
		{
			"heading": _("{0} declined to sign").format(signer.signer_name),
			"intro": _("{0} ({1}) declined {2}.").format(signer.signer_name, signer.email, request.title),
			"note": signer.decline_reason,
			"button": _("Open the request"),
			"url": form_url("DMS Signature Request", request.name, full=True),
		},
		reference_doctype="DMS Signature Request",
		reference_name=request.name,
	)


# ------------------------------------------------------------------ sharing


def share_link(share, url: str, title: str):
	_send(
		[share.recipient_email],
		_("{0} shared {1} with you").format(get_fullname(share.owner), title),
		"docuflow_share",
		{
			"title": title,
			"sender": get_fullname(share.owner),
			"message": share.message,
			"url": url,
			"expires_on": formatdate(share.expires_on),
			"has_password": bool(share.password),
		},
		reference_doctype="DMS Share Link",
		reference_name=share.name,
	)
