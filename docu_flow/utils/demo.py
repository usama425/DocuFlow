"""Demo data made through the real flows: folders with access rules, documents and versions,
approvals (one pending, one sent back), read confirmations, a share link and signed envelopes.

Run it from DocuFlow Settings (Load Demo Data) on a test site. Emails are muted while it runs.
Demo approvals skip the password prompt and are recorded without a password confirmation.
"""

import frappe
from frappe import _
from frappe.utils import add_days, getdate

from docu_flow.utils import approvals, library, sharing, signing
from docu_flow.utils.acknowledgements import acknowledge
from docu_flow.utils.files import save_file
from docu_flow.utils.pdfgen import text_document_pdf
from docu_flow.utils.roles import MANAGER, USER
from docu_flow.utils.settings import clear_cache, get_settings, today

DOMAIN = "docuflow.example.com"
PEOPLE = [
	("quality", "Grace", "Hopper", [MANAGER, USER]),
	("engineer", "Alan", "Turing", [USER]),
	("operator", "Ada", "Lovelace", [USER]),
	("sales", "Katherine", "Johnson", [USER]),
]
SIGNATURE = [
	[[0.04, 0.62], [0.1, 0.3], [0.16, 0.7], [0.22, 0.35], [0.3, 0.66], [0.38, 0.4]],
	[[0.42, 0.55], [0.6, 0.48], [0.78, 0.6], [0.95, 0.42]],
]


def email(key: str) -> str:
	return f"{key}@{DOMAIN}"


def make_users() -> dict:
	users = {}
	for key, first, last, roles in PEOPLE:
		mail = email(key)
		if not frappe.db.exists("User", mail):
			user = frappe.get_doc(
				{
					"doctype": "User",
					"email": mail,
					"first_name": first,
					"last_name": last,
					"send_welcome_email": 0,
					"user_type": "System User",
				}
			)
			user.flags.no_welcome_mail = True
			user.insert(ignore_permissions=True)
			user.add_roles(*roles)
		users[key] = mail
	return users


def folder(name: str, parent: str | None, **extra) -> str:
	existing = frappe.db.get_value(
		"DMS Folder", {"folder_name": name, "parent_dms_folder": parent or ("is", "not set")}
	)
	if existing:
		return existing
	doc = frappe.get_doc({"doctype": "DMS Folder", "folder_name": name, "parent_dms_folder": parent, **extra})
	doc.flags.ignore_permissions = True
	doc.insert(ignore_permissions=True)
	return doc.name


def pdf_file(title: str, sections: list[tuple[str, str]], number: str = "") -> str:
	"""Write a demo PDF as an unattached private file and return its URL."""
	content = text_document_pdf(title, sections, f"{number} · DocuFlow demo")
	file = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": f"{title}.pdf".replace("/", "-"),
			"is_private": 1,
			"content": content,
		}
	)
	file.insert(ignore_permissions=True)
	return file.file_url


def document(title, doc_type, folder_name, owner, sections, metadata=None, **extra):
	frappe.set_user(owner)
	doc = frappe.get_doc(
		{
			"doctype": "DMS Document",
			"title": title,
			"document_type": doc_type,
			"folder": folder_name,
			"document_owner": owner,
			"metadata": [{"field_label": k, "value": v} for k, v in (metadata or {}).items()],
			**extra,
		}
	)
	doc.flags.from_upload = True
	doc.insert(ignore_permissions=True)
	library.add_version(doc.name, pdf_file(title, sections, doc.name), _("First version"))
	return doc.name


def approve_all(request_name: str, users_by_step: dict):
	"""Walk a request through its steps, each step decided by the given user."""
	request = frappe.get_doc("DMS Approval Request", request_name)
	while request.status == "Pending":
		step = approvals.active_step(request)
		frappe.set_user(users_by_step.get(step.step_no) or approvals.approvers_of(step)[0])
		approvals.decide(request.name, "Approve", _("Looks good."))
		request.reload()


def sign_as(email_address: str, kind: str = "Drawn"):
	url = frappe.flags.docu_flow_links[email_address]
	token = url.rsplit("/", 1)[-1]
	frappe.set_user("Guest")
	if kind == "Drawn":
		signing.sign(token, "Drawn", frappe.as_json(SIGNATURE), consent=1)
	else:
		_request, signer = signing.find(token)
		signing.sign(token, "Typed", typed_name=signer.signer_name, consent=1)


def run() -> dict:
	if frappe.db.exists("User", email("quality")) and frappe.db.exists(
		"DMS Document", {"title": "Quality Policy"}
	):
		frappe.throw(_("The demo data is already loaded."))
	original_user = frappe.session.user
	frappe.flags.mute_emails = True
	frappe.flags.docu_flow_demo = True
	frappe.flags.docu_flow_links = {}
	try:
		return _run()
	finally:
		frappe.flags.docu_flow_demo = False
		frappe.flags.docu_flow_links = None
		frappe.flags.mute_emails = False
		frappe.set_user(original_user)
		clear_cache()


def _run() -> dict:
	u = make_users()
	frappe.set_user("Administrator")
	root = get_settings().root_folder
	quality = folder(
		"Quality Management",
		root,
		owner_user=u["quality"],
		description="Policies, procedures and forms of the quality system.",
	)
	procedures = folder("Procedures", quality)
	policies = folder("Policies", quality)
	forms = folder("Forms", quality)
	contracts = folder("Contracts", root, owner_user=u["sales"], default_document_type="Contract")
	folder(
		"Human Resources",
		root,
		inherit_permissions=0,
		owner_user=u["quality"],
		description="Restricted: only the folder owner and managers.",
	)

	# a policy approved through both steps and published
	policy = document(
		"Quality Policy",
		"Policy",
		policies,
		u["engineer"],
		[
			(
				"Purpose",
				"We deliver products that meet customer and legal requirements, first time and on time.",
			),
			(
				"Commitments",
				"We measure what matters, fix causes rather than symptoms, and train everyone who affects quality.",
			),
			("Review", "Top management reviews this policy every year."),
		],
	)
	frappe.set_user(u["engineer"])
	request = approvals.start(policy, note="Annual policy for sign-off.")
	approve_all(request.name, {1: u["quality"]})

	# a procedure that everyone must read; two people confirm it
	sop = document(
		"Calibration of Laboratory Balances",
		"Procedure",
		procedures,
		u["engineer"],
		[
			("Scope", "All analytical balances in the QC laboratory."),
			(
				"Method",
				"Check daily with class F1 weights at 10 g and 100 g. Record the readings on form FRM-0001. Recalibrate when a reading is off by more than 0.1 mg.",
			),
			("Records", "Keep the calibration log for five years."),
		],
	)
	frappe.set_user(u["engineer"])
	approve_all(approvals.start(sop).name, {1: u["quality"]})
	for key in ("operator", "sales"):
		ack = frappe.db.get_value("DMS Acknowledgement", {"document": sop, "user": u[key]})
		if ack:
			frappe.set_user(u[key])
			acknowledge(ack, "Read during the morning briefing.")
	# a revision waiting for approval in Grace's inbox
	frappe.set_user(u["engineer"])
	library.check_out(sop, "Adding the 200 g check weight")
	library.add_version(
		sop,
		pdf_file(
			"Calibration of Laboratory Balances",
			[
				("Method", "Check daily with class F1 weights at 10 g, 100 g and 200 g."),
				("Records", "Keep the log for five years."),
			],
			sop,
		),
		"Added the 200 g check weight.",
	)
	approvals.start(sop, note="Small change after the audit finding.")

	# a procedure sent back with requested changes
	audit = document(
		"Supplier Audit Procedure",
		"Procedure",
		procedures,
		u["engineer"],
		[("Purpose", "How we audit new and critical suppliers."), ("Frequency", "Every two years.")],
	)
	frappe.set_user(u["engineer"])
	request = approvals.start(audit)
	frappe.set_user(u["quality"])
	approvals.decide(
		request.name, "Request Changes", "Add the risk-based frequency table from ISO 9001 clause 8.4."
	)

	# a form published without approval, and an old procedure made obsolete
	form = document(
		"Balance Calibration Log",
		"Form",
		forms,
		u["quality"],
		[
			(
				"Instructions",
				"One line per balance per day: date, balance ID, 10 g reading, 100 g reading, initials.",
			)
		],
	)
	frappe.set_user(u["quality"])
	library.publish_directly(form)
	old = document(
		"Cleaning of Glassware (2019)",
		"Procedure",
		procedures,
		u["engineer"],
		[("Method", "Superseded by the new washer procedure.")],
	)
	frappe.set_user(u["engineer"])
	approve_all(approvals.start(old).name, {1: u["quality"]})
	frappe.set_user("Administrator")
	library.make_obsolete(old, "Replaced by the automatic washer procedure.")
	# one review overdue, one coming up
	frappe.db.set_value("DMS Document", policy, "next_review_date", add_days(getdate(today()), -5))
	frappe.db.set_value("DMS Document", sop, "next_review_date", add_days(getdate(today()), 20))

	# a share link for an auditor
	frappe.set_user(u["quality"])
	share = sharing.create_share(policy, recipient_email="auditor@example.com", max_downloads=3, send_email=0)

	# a contract signed by both parties, in order, with stamped fields
	msa = document(
		"Master Services Agreement - Northwind Traders",
		"Contract",
		contracts,
		u["sales"],
		[
			("Parties", "DocuFlow Demo Ltd and Northwind Traders."),
			("Services", "Calibration and maintenance of laboratory equipment, four visits a year."),
			("Term", "Two years from signature, renewing yearly unless cancelled with 60 days notice."),
			("Signatures", "Signed electronically by both parties."),
		],
	)
	frappe.set_user(u["sales"])
	envelope = frappe.get_doc("DMS Signature Request", signing.new_from_document(msa))
	envelope.update(
		{
			"message": "Please sign the agreement we discussed.",
			"signers": [
				{
					"signer_name": "Nancy Davolio",
					"email": "nancy@northwind.example.com",
					"role": "Signer",
					"signing_order": 1,
				},
				{
					"signer_name": "Katherine Johnson",
					"email": u["sales"],
					"role": "Signer",
					"signing_order": 2,
				},
				{
					"signer_name": "Legal Archive",
					"email": "legal@example.com",
					"role": "CC",
					"signing_order": 3,
				},
			],
			"fields": [
				{
					"signer_email": "nancy@northwind.example.com",
					"kind": "Signature",
					"page": 0,
					"position": "Bottom Left",
				},
				{"signer_email": u["sales"], "kind": "Signature", "page": 0, "position": "Bottom Right"},
				{
					"signer_email": "nancy@northwind.example.com",
					"kind": "Initials",
					"page": 1,
					"position": "Custom",
					"x_pct": 88,
					"y_pct": 3,
					"width_pct": 8,
					"height_pct": 4,
				},
			],
		}
	)
	envelope.save(ignore_permissions=True)
	signing.send(envelope.name)
	sign_as("nancy@northwind.example.com", "Drawn")
	sign_as(u["sales"], "Typed")

	# an envelope half way, and one declined
	frappe.set_user(u["sales"])
	nda = document(
		"Mutual NDA - Contoso",
		"Contract",
		contracts,
		u["sales"],
		[("Purpose", "Exchange of confidential information about a joint bid.")],
	)
	frappe.set_user(u["sales"])
	pending = frappe.get_doc("DMS Signature Request", signing.new_from_document(nda))
	pending.update(
		{
			"signers": [
				{
					"signer_name": "Contoso Legal",
					"email": "legal@contoso.example.com",
					"role": "Signer",
					"signing_order": 1,
				},
				{
					"signer_name": "Contoso CEO",
					"email": "ceo@contoso.example.com",
					"role": "Signer",
					"signing_order": 1,
				},
			]
		}
	)
	pending.save(ignore_permissions=True)
	signing.send(pending.name)
	sign_as("legal@contoso.example.com", "Typed")
	frappe.set_user(u["sales"])
	declined = frappe.get_doc("DMS Signature Request", signing.new_from_document(nda))
	declined.update(
		{
			"title": "Mutual NDA - Contoso (first draft)",
			"signers": [
				{
					"signer_name": "Fabrikam",
					"email": "deals@fabrikam.example.com",
					"role": "Signer",
					"signing_order": 1,
				}
			],
		}
	)
	declined.save(ignore_permissions=True)
	signing.send(declined.name)
	url = frappe.flags.docu_flow_links["deals@fabrikam.example.com"]
	frappe.set_user("Guest")
	signing.decline(url.rsplit("/", 1)[-1], "We need a three-year term.")

	frappe.set_user("Administrator")
	return {
		"users": list(u.values()),
		"documents": frappe.db.count("DMS Document"),
		"signed": envelope.name,
		"share_link": share["url"],
	}


def attach_pdf(doctype: str, name: str, title: str):
	"""Helper for tests: attach a generated PDF to any record."""
	return save_file(f"{title}.pdf", text_document_pdf(title, [("Body", title)]), doctype, name)
