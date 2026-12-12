"""Approval routes in action: steps one after another, approvers in parallel within a step.

A request copies its route's steps and resolves them to people when it starts (roles,
the document owner, the folder owner, delegations). Decisions can be electronic
signatures: the approver confirms with their password and the meaning of the signature
is recorded with the decision. When the last step approves, the version is published
(or scheduled for its effective date).
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, getdate

from docu_flow.utils import access
from docu_flow.utils import calculations as calc
from docu_flow.utils.acknowledgements import users_with_roles
from docu_flow.utils.settings import get_settings, now, request_ip, setting_int, today

REFERENCE = "DMS Approval Request"


# ------------------------------------------------------------------ people


def active_delegations(on=None) -> list[dict]:
	on = getdate(on or today())
	return frappe.get_all(
		"DMS Delegation",
		filters={"is_active": 1, "from_date": ("<=", on), "to_date": (">=", on)},
		fields=["user", "delegate", "from_date", "to_date"],
	)


def folder_owner(folder: str | None) -> str | None:
	"""The nearest folder owner going up the tree."""
	for name in [folder, *access.ancestors(folder)] if folder else []:
		owner = frappe.db.get_value("DMS Folder", name, "owner_user")
		if owner:
			return owner
	return None


def resolve_approvers(step, doc, requested_by: str, uploader: str | None = None) -> list[str]:
	kind = step.approver_type or "User"
	if kind == "User":
		people = [step.user]
	elif kind == "Role":
		people = users_with_roles([step.role])
	elif kind == "Document Owner":
		people = [doc.document_owner or doc.owner]
	else:
		people = [folder_owner(doc.folder)]
	delegations = active_delegations()
	day = getdate(today())
	people = [calc.resolve_delegate(p, delegations, day) for p in people if p]
	people = [p for p in dict.fromkeys(people) if frappe.db.get_value("User", p, "enabled")]
	if cint(get_settings().prevent_self_approval):
		blocked = {requested_by, uploader}
		kept = [p for p in people if p not in blocked]
		if people and not kept:
			# everyone in the step is the author: the managers decide instead
			kept = [m for m in users_with_roles(["DocuFlow Manager"]) if m not in blocked]
		people = kept
	return people


def acting_for(step_approvers: list[str], user: str) -> str | None:
	"""The approver `user` decides for: themselves, or someone who delegates to them today."""
	if user in step_approvers:
		return user
	delegations = active_delegations()
	day = getdate(today())
	for approver in step_approvers:
		if calc.resolve_delegate(approver, delegations, day) == user:
			return approver
	return None


def approvers_of(step) -> list[str]:
	return [p.strip() for p in (step.approvers or "").splitlines() if p.strip()]


# ------------------------------------------------------------------ start


def start(document: str, version: str | None = None, route: str | None = None, note: str = ""):
	access.require_document(document, calc.WRITE)
	doc = frappe.get_doc("DMS Document", document)
	if doc.status in ("Obsolete", "Archived", "Disposed"):
		frappe.throw(_("A {0} document cannot be approved.").format(_(doc.status).lower()))
	if doc.checked_out_by:
		frappe.throw(_("Check the document in before asking for approval."))
	version = version or doc.latest_version
	if not version:
		frappe.throw(_("Upload a file first."))
	v = frappe.get_doc("DMS Document Version", version)
	if v.document != doc.name:
		frappe.throw(_("Version {0} is not a version of {1}.").format(version, doc.name))
	if v.status not in ("Draft", "Rejected"):
		frappe.throw(
			_("Version {0} is {1}; only draft versions go for approval.").format(
				v.version_label, _(v.status).lower()
			)
		)
	if frappe.db.exists(REFERENCE, {"document": doc.name, "status": "Pending"}):
		frappe.throw(_("{0} already has an approval in progress.").format(doc.name))
	route = route or frappe.db.get_value("DMS Document Type", doc.document_type, "approval_route")
	if not route:
		frappe.throw(
			_("Choose an approval route (or set one on the document type {0}).").format(doc.document_type)
		)
	route_doc = frappe.get_doc("DMS Approval Route", route)
	if not route_doc.is_active:
		frappe.throw(_("Approval route {0} is not active.").format(route))
	requested_by = frappe.session.user
	request = frappe.get_doc(
		{
			"doctype": REFERENCE,
			"document": doc.name,
			"version": v.name,
			"title": f"{doc.name} {doc.title} v{v.version_label}"[:140],
			"route": route,
			"note": note,
			"status": "Pending",
			"requested_by": requested_by,
			"requested_on": now(),
		}
	)
	password_everywhere = cint(get_settings().require_password_for_approval)
	for i, step in enumerate(route_doc.steps, start=1):
		people = resolve_approvers(step, doc, requested_by, v.uploaded_by)
		request.append(
			"steps",
			{
				"step_no": i,
				"step_name": step.step_name,
				"approvers": "\n".join(people),
				"mode": step.mode or "Any",
				"min_approvals": cint(step.min_approvals) or 1,
				"status": "Waiting" if people else "Skipped",
				"escalate_to": step.escalate_to,
				"require_password": 1 if password_everywhere else cint(step.require_password),
				"signature_meaning": step.signature_meaning or "Approved",
			},
		)
	if not any(s.status == "Waiting" for s in request.steps):
		frappe.throw(_("Nobody can approve: every step of {0} resolves to no one.").format(route))
	request.flags.from_engine = True
	request.insert(ignore_permissions=True)
	v.db_set({"status": "In Review", "approval_request": request.name})
	if doc.status in ("Draft", "Approved"):
		doc.db_set("status", "In Review")
	activate_next(request)
	return request


# ------------------------------------------------------------------ steps


def due_date_for(days: int):
	start_day = getdate(today())
	if cint(get_settings().skip_weekends):
		return calc.add_business_days(start_day, cint(days))
	return add_days(start_day, cint(days))


def activate_next(request):
	route_steps = {s.idx: s for s in frappe.get_doc("DMS Approval Route", request.route).steps}
	for step in request.steps:
		if step.status != "Waiting":
			continue
		step.status = "Active"
		step.started_on = now()
		route_step = route_steps.get(step.step_no)
		step.due_on = due_date_for(route_step.due_days if route_step else 3)
		step.last_reminder_on = getdate(today())
		request.current_step = step.step_no
		_save(request)
		people = approvers_of(step)
		for user in people:
			_todo(request, user, step)
		from docu_flow.utils.notify import approval_requested

		approval_requested(request, people, step)
		return step
	finish(request, "Approved")
	return None


def _todo(request, user: str, step):
	if frappe.db.exists(
		"ToDo",
		{"reference_type": REFERENCE, "reference_name": request.name, "allocated_to": user, "status": "Open"},
	):
		return
	frappe.get_doc(
		{
			"doctype": "ToDo",
			"allocated_to": user,
			"reference_type": REFERENCE,
			"reference_name": request.name,
			"description": _("Approve {0} (step {1}: {2})").format(
				request.title, step.step_no, step.step_name
			),
			"date": step.due_on,
			"assigned_by": request.requested_by,
			"priority": "Medium",
		}
	).insert(ignore_permissions=True)


def _close_todos(request, user: str | None = None):
	filters = {"reference_type": REFERENCE, "reference_name": request.name, "status": "Open"}
	if user:
		filters["allocated_to"] = user
	for name in frappe.get_all("ToDo", filters=filters, pluck="name"):
		frappe.db.set_value("ToDo", name, "status", "Closed")


def _save(request):
	request.flags.from_engine = True
	request.flags.ignore_permissions = True
	request.save()


def active_step(request):
	return next((s for s in request.steps if s.status == "Active"), None)


# ------------------------------------------------------------------ decisions


def needs_password(step) -> bool:
	return bool(cint(step.require_password))


def decide(request_name: str, decision: str, comment: str = "", password: str | None = None):
	if decision not in (calc.APPROVE, calc.REJECT, calc.CHANGES):
		frappe.throw(_("Unknown decision {0}.").format(decision))
	request = frappe.get_doc(REFERENCE, request_name)
	if request.status != "Pending":
		frappe.throw(_("This request is already {0}.").format(_(request.status).lower()))
	step = active_step(request)
	if not step:
		frappe.throw(_("No step is waiting for a decision."))
	user = frappe.session.user
	approver = acting_for(approvers_of(step), user)
	if not approver:
		frappe.throw(_("You are not an approver of this step."), frappe.PermissionError)
	if any(a.step_no == step.step_no and (a.on_behalf_of or a.user) == approver for a in request.actions):
		frappe.throw(_("This decision was already made for {0}.").format(approver))
	if decision != calc.APPROVE and not (comment or "").strip():
		frappe.throw(_("Say why, so the author knows what to change."))
	verified = 0
	if needs_password(step) and not frappe.flags.docu_flow_demo:
		if not password:
			frappe.throw(_("Confirm the decision with your password."))
		from frappe.utils.password import check_password

		try:
			check_password(user, password)
		except frappe.AuthenticationError:
			frappe.throw(_("The password is not right."), frappe.AuthenticationError)
		verified = 1
	request.append(
		"actions",
		{
			"step_no": step.step_no,
			"user": user,
			"on_behalf_of": approver if approver != user else None,
			"decision": decision,
			"comment": (comment or "").strip(),
			"signature_meaning": step.signature_meaning if verified else None,
			"password_verified": verified,
			"action_time": now(),
			"ip_address": request_ip(),
		},
	)
	decisions = {(a.on_behalf_of or a.user): a.decision for a in request.actions if a.step_no == step.step_no}
	outcome = calc.step_outcome(step.mode, approvers_of(step), decisions, cint(step.min_approvals) or 1)
	_close_todos(request, user)
	if approver != user:
		_close_todos(request, approver)
	if outcome == "Pending":
		_save(request)
		return request
	step.status = outcome
	step.completed_on = now()
	_close_todos(request)
	_save(request)
	if outcome == "Approved":
		activate_next(request)
	else:
		finish(request, outcome)
	return request


def finish(request, outcome: str):
	request.status = outcome
	request.completed_on = now()
	for step in request.steps:
		if step.status in ("Waiting", "Active"):
			step.status = "Skipped"
	_save(request)
	_close_todos(request)
	version = frappe.get_doc("DMS Document Version", request.version)
	doc = frappe.get_doc("DMS Document", request.document)
	from docu_flow.utils import library

	if outcome == "Approved":
		version.db_set({"status": "Approved", "approved_on": now()})
		library.publish(version.name, effective_from=version.effective_from)
	else:
		version.db_set("status", "Rejected" if outcome == "Rejected" else "Draft")
		if doc.status == "In Review":
			doc.db_set("status", "Published" if doc.published_version else "Draft")
	from docu_flow.utils.notify import approval_decided

	approval_decided(request)


def cancel(request_name: str, reason: str = ""):
	request = frappe.get_doc(REFERENCE, request_name)
	if request.status != "Pending":
		frappe.throw(_("Only pending requests can be cancelled."))
	if frappe.session.user != request.requested_by and not access.is_manager():
		frappe.throw(
			_("Only {0} or a DocuFlow Manager can cancel this request.").format(request.requested_by),
			frappe.PermissionError,
		)
	request.status = "Cancelled"
	request.completed_on = now()
	for step in request.steps:
		if step.status in ("Waiting", "Active"):
			step.status = "Skipped"
	_save(request)
	_close_todos(request)
	frappe.db.set_value("DMS Document Version", request.version, "status", "Draft")
	doc = frappe.get_doc("DMS Document", request.document)
	if doc.status == "In Review":
		doc.db_set("status", "Published" if doc.published_version else "Draft")
	if reason:
		request.add_comment("Info", _("Cancelled: {0}").format(reason))
	return request


# ------------------------------------------------------------------ daily


def remind_and_escalate() -> dict:
	"""Remind approvers who have not decided; hand overdue steps to the escalation contact."""
	every = setting_int("approval_reminder_days", 2)
	day = getdate(today())
	reminded = escalated = 0
	from docu_flow.utils.notify import approval_requested

	for name in frappe.get_all(REFERENCE, filters={"status": "Pending"}, pluck="name"):
		request = frappe.get_doc(REFERENCE, name)
		step = active_step(request)
		if not step:
			continue
		decided = {(a.on_behalf_of or a.user) for a in request.actions if a.step_no == step.step_no}
		waiting = [u for u in approvers_of(step) if u not in decided]
		if step.due_on and getdate(step.due_on) < day and step.escalate_to and not step.escalated:
			if step.escalate_to not in approvers_of(step):
				step.approvers = "\n".join([*approvers_of(step), step.escalate_to])
			step.escalated = 1
			_save(request)
			_todo(request, step.escalate_to, step)
			approval_requested(request, [step.escalate_to], step, escalated=True)
			escalated += 1
		elif (
			every
			and waiting
			and (not step.last_reminder_on or (day - getdate(step.last_reminder_on)).days >= every)
		):
			step.last_reminder_on = day
			_save(request)
			approval_requested(request, waiting, step, reminder=True)
			reminded += 1
	return {"reminded": reminded, "escalated": escalated}


def my_pending(user: str | None = None) -> list[dict]:
	"""Steps waiting for a user's decision (directly or as a delegate)."""
	user = user or frappe.session.user
	delegations = active_delegations()
	day = getdate(today())
	delegators = [d.user for d in delegations if calc.resolve_delegate(d.user, delegations, day) == user]
	out = []
	for name in frappe.get_all(
		REFERENCE, filters={"status": "Pending"}, pluck="name", order_by="requested_on asc"
	):
		request = frappe.get_doc(REFERENCE, name)
		step = active_step(request)
		if not step:
			continue
		people = approvers_of(step)
		approver = user if user in people else next((d for d in delegators if d in people), None)
		if not approver:
			continue
		if any(a.step_no == step.step_no and (a.on_behalf_of or a.user) == approver for a in request.actions):
			continue
		out.append(
			{
				"request": request.name,
				"title": request.title,
				"document": request.document,
				"version": request.version,
				"step": step.step_name,
				"step_no": step.step_no,
				"due_on": step.due_on,
				"requested_by": request.requested_by,
				"note": request.note,
				"needs_password": needs_password(step),
				"meaning": step.signature_meaning,
				"on_behalf_of": approver if approver != user else None,
			}
		)
	return out
