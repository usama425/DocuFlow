"""Integration tests for DocuFlow (need a site): bench --site <site> run-tests --module docu_flow.tests.test_docuflow"""

import frappe
from frappe.utils import add_days, getdate, nowdate
from frappe.utils.password import update_password

try:
	from frappe.tests import IntegrationTestCase
except ImportError:  # Frappe v14
	from frappe.tests.utils import FrappeTestCase as IntegrationTestCase

from docu_flow.utils import access, approvals, library, search, sharing, signing
from docu_flow.utils import calculations as calc
from docu_flow.utils.acknowledgements import acknowledge
from docu_flow.utils.pdfgen import text_document_pdf
from docu_flow.utils.settings import clear_cache

PASSWORD = "Df!test-2026-pass"
PEOPLE = {
	"boss": ["DocuFlow Manager", "DocuFlow User"],
	"author": ["DocuFlow User"],
	"reviewer": ["DocuFlow User"],
	"reader": ["DocuFlow User"],
	"outsider": ["DocuFlow User"],
	"auditor": ["DocuFlow Auditor"],
}


def mail(key: str) -> str:
	return f"df-{key}@test.example.com"


def make_user(key: str, roles: list[str]) -> str:
	email = mail(key)
	if not frappe.db.exists("User", email):
		user = frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": key.title(), "send_welcome_email": 0}
		)
		user.insert(ignore_permissions=True)
		user.add_roles(*roles)
		update_password(email, PASSWORD)
	return email


def pdf_url(title: str, text: str = "Body text") -> str:
	file = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": f"{title}.pdf",
			"is_private": 1,
			"content": text_document_pdf(title, [("Section", text)]),
		}
	)
	file.insert(ignore_permissions=True)
	return file.file_url


class DocuFlowTestCase(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.flags.mute_emails = True
		frappe.flags.docu_flow_links = {}
		clear_cache()
		self.users = {key: make_user(key, roles) for key, roles in PEOPLE.items()}
		root = frappe.db.get_single_value("DocuFlow Settings", "root_folder")
		self.folder = self.make_folder(
			f"Test QA {frappe.generate_hash(length=6)}",
			root,
			owner_user=self.users["reviewer"],
			inherit_permissions=0,  # the installed top folder gives every DocuFlow User write access
			access=[{"applies_to": "User", "user": self.users["author"], "access": "Write"}],
		)
		self.private = self.make_folder(
			f"Test HR {frappe.generate_hash(length=6)}",
			root,
			inherit_permissions=0,
			owner_user=self.users["boss"],
		)
		self.route = self.make_route()
		self.type = self.make_type()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.flags.docu_flow_links = None
		frappe.flags.docu_flow_today = None
		frappe.db.rollback()
		clear_cache()

	def make_folder(self, name, parent, **extra):
		doc = frappe.get_doc(
			{"doctype": "DMS Folder", "folder_name": name, "parent_dms_folder": parent, **extra}
		)
		doc.flags.ignore_permissions = True
		doc.insert(ignore_permissions=True)
		access.clear_access_cache()
		return doc.name

	def make_route(self):
		name = f"Test Route {frappe.generate_hash(length=6)}"
		frappe.get_doc(
			{
				"doctype": "DMS Approval Route",
				"route_name": name,
				"steps": [
					{"step_name": "Review", "approver_type": "Folder Owner", "mode": "Any", "due_days": 2},
					{
						"step_name": "Approve",
						"approver_type": "User",
						"user": self.users["boss"],
						"mode": "Any",
						"due_days": 2,
						"require_password": 1,
						"escalate_to": self.users["boss"],
					},
				],
			}
		).insert(ignore_permissions=True)
		return name

	def make_type(self, **extra):
		name = f"Test SOP {frappe.generate_hash(length=4)}"
		frappe.get_doc(
			{
				"doctype": "DMS Document Type",
				"type_name": name,
				"abbreviation": "T" + frappe.generate_hash(length=4).upper(),
				"requires_approval": 1,
				"approval_route": self.route,
				"review_cycle_months": 12,
				"require_acknowledgement": 1,
				"readers": [{"role": "DocuFlow User"}],
				**extra,
			}
		).insert(ignore_permissions=True)
		return name

	def new_document(
		self, title="Calibration", folder=None, user=None, text="Weigh the balance daily", **extra
	):
		frappe.set_user(user or self.users["author"])
		doc = frappe.get_doc(
			{
				"doctype": "DMS Document",
				"title": title,
				"document_type": self.type,
				"folder": folder or self.folder,
				**extra,
			}
		)
		doc.insert()
		library.add_version(doc.name, pdf_url(title, text), "First version")
		return frappe.get_doc("DMS Document", doc.name)

	def approve(self, request_name):
		request = frappe.get_doc("DMS Approval Request", request_name)
		frappe.set_user(self.users["reviewer"])
		approvals.decide(request.name, "Approve", "")
		frappe.set_user(self.users["boss"])
		approvals.decide(request.name, "Approve", "", password=PASSWORD)
		return frappe.get_doc("DMS Approval Request", request_name)


class TestLibrary(DocuFlowTestCase):
	def test_numbering_versions_and_integrity(self):
		doc = self.new_document()
		abbr = frappe.db.get_value("DMS Document Type", self.type, "abbreviation")
		self.assertTrue(doc.name.startswith(abbr + "-"))
		self.assertEqual(doc.current_version, "1.0")
		version = frappe.get_doc("DMS Document Version", doc.latest_version)
		self.assertEqual(len(version.sha256), 64)
		self.assertEqual(version.file_type, "pdf")
		self.assertEqual(version.page_count, 1)
		self.assertIn("Weigh the balance", frappe.db.get_value("DMS Document", doc.name, "content_text"))
		second = library.add_version(doc.name, pdf_url("v2"), "Typos", major=False)
		self.assertEqual(second.version_label, "1.1")
		third = library.add_version(doc.name, pdf_url("v3"), "Rewrite", major=True)
		self.assertEqual(third.version_label, "2.0")
		third.file = pdf_url("swap")
		with self.assertRaises(frappe.ValidationError):
			third.save()

	def test_renamed_file_is_refused(self):
		doc = self.new_document()
		fake = frappe.get_doc(
			{"doctype": "File", "file_name": "evil.pdf", "is_private": 1, "content": b"MZ\x90\x00 not a pdf"}
		).insert(ignore_permissions=True)
		with self.assertRaises(frappe.ValidationError):
			library.add_version(doc.name, fake.file_url, "bad")

	def test_check_out_blocks_others(self):
		doc = self.new_document()
		library.check_out(doc.name, "editing")
		frappe.set_user(self.users["boss"])
		with self.assertRaises(frappe.ValidationError):
			library.add_version(doc.name, pdf_url("other"), "sneaky")
		frappe.set_user(self.users["author"])
		library.add_version(doc.name, pdf_url("mine"), "done")
		self.assertFalse(frappe.db.get_value("DMS Document", doc.name, "checked_out_by"))
		self.assertTrue(frappe.db.exists("DMS Access Log", {"document": doc.name, "action": "Check In"}))

	def test_folder_access_and_restricted_documents(self):
		doc = self.new_document(confidentiality="Restricted")
		reader = self.users["reader"]
		self.assertEqual(access.document_level_by_name(doc.name, reader), calc.NONE)
		self.assertEqual(access.folder_level(self.folder, self.users["reviewer"]), calc.MANAGE)
		frappe.set_user(reader)
		self.assertNotIn(doc.name, frappe.get_list("DMS Document", pluck="name"))
		frappe.set_user("Administrator")
		frappe.get_doc("DMS Document", doc.name).db_set("confidentiality", "Internal")
		folder = frappe.get_doc("DMS Folder", self.folder)
		folder.append("access", {"applies_to": "Role", "role": "DocuFlow User", "access": "Read"})
		folder.save(ignore_permissions=True)
		clear_cache()
		self.assertEqual(access.document_level_by_name(doc.name, reader), calc.READ)
		self.assertEqual(access.folder_level(self.private, reader), calc.NONE)
		self.assertEqual(access.folder_level(self.private, self.users["auditor"]), calc.READ)

	def test_search_ranks_and_respects_access(self):
		doc = self.new_document(title="Torque wrench calibration", text="Use the torque analyser every month")
		frappe.set_user(self.users["author"])
		results = search.search("torque analyser")
		self.assertEqual(results[0]["name"], doc.name)
		self.assertIn("analyser", results[0]["snippet"])
		frappe.set_user(self.users["outsider"])
		self.assertFalse([r for r in search.search("torque analyser") if r["name"] == doc.name])


class TestApprovals(DocuFlowTestCase):
	def test_two_steps_publish_and_acknowledge(self):
		doc = self.new_document()
		request = approvals.start(doc.name, note="please")
		self.assertEqual(request.steps[0].approvers, self.users["reviewer"])
		self.assertTrue(
			frappe.db.exists(
				"ToDo",
				{"reference_name": request.name, "allocated_to": self.users["reviewer"], "status": "Open"},
			)
		)
		self.assertEqual(frappe.db.get_value("DMS Document", doc.name, "status"), "In Review")
		frappe.set_user(self.users["boss"])
		with self.assertRaises(frappe.PermissionError):
			approvals.decide(request.name, "Approve", "")  # not this step's approver yet
		request = self.approve(request.name)
		self.assertEqual(request.status, "Approved")
		self.assertEqual(request.actions[1].password_verified, 1)
		self.assertEqual(request.actions[1].signature_meaning, "Approved")
		doc.reload()
		self.assertEqual(doc.status, "Published")
		self.assertEqual(doc.published_version, request.version)
		self.assertEqual(getdate(doc.next_review_date), calc.review_due(getdate(nowdate()), 12))
		ack = frappe.db.get_value("DMS Acknowledgement", {"document": doc.name, "user": self.users["reader"]})
		self.assertTrue(ack)
		frappe.set_user(self.users["reader"])
		acknowledge(ack)
		self.assertEqual(frappe.db.get_value("DMS Acknowledgement", ack, "status"), "Acknowledged")

	def test_wrong_password_and_missing_reason(self):
		doc = self.new_document()
		request = approvals.start(doc.name)
		frappe.set_user(self.users["reviewer"])
		with self.assertRaises(frappe.ValidationError):
			approvals.decide(request.name, "Reject", "")  # a rejection needs a reason
		approvals.decide(request.name, "Approve", "")
		frappe.set_user(self.users["boss"])
		with self.assertRaises(frappe.AuthenticationError):
			approvals.decide(request.name, "Approve", "", password="wrong")

	def test_changes_requested_returns_to_draft(self):
		doc = self.new_document()
		request = approvals.start(doc.name)
		frappe.set_user(self.users["reviewer"])
		approvals.decide(request.name, "Request Changes", "Add the table")
		self.assertEqual(
			frappe.db.get_value("DMS Approval Request", request.name, "status"), "Changes Requested"
		)
		self.assertEqual(frappe.db.get_value("DMS Document Version", request.version, "status"), "Draft")
		self.assertEqual(frappe.db.get_value("DMS Document", doc.name, "status"), "Draft")
		self.assertFalse(frappe.db.exists("ToDo", {"reference_name": request.name, "status": "Open"}))

	def test_self_approval_goes_to_managers(self):
		doc = self.new_document(user=self.users["reviewer"])  # the folder owner is the author
		frappe.set_user(self.users["reviewer"])
		request = approvals.start(doc.name)
		self.assertNotIn(self.users["reviewer"], request.steps[0].approvers.splitlines())
		self.assertIn(self.users["boss"], request.steps[0].approvers.splitlines())

	def test_delegation(self):
		frappe.get_doc(
			{
				"doctype": "DMS Delegation",
				"user": self.users["reviewer"],
				"delegate": self.users["reader"],
				"from_date": add_days(nowdate(), -1),
				"to_date": add_days(nowdate(), 5),
			}
		).insert(ignore_permissions=True)
		doc = self.new_document()
		request = approvals.start(doc.name)
		self.assertEqual(request.steps[0].approvers, self.users["reader"])
		frappe.set_user(self.users["reader"])
		self.assertEqual(len(approvals.my_pending()), 1)
		self.assertEqual(access.document_level_by_name(doc.name, self.users["reader"]) >= calc.READ, True)

	def test_escalation_when_overdue(self):
		doc = self.new_document()
		request = approvals.start(doc.name)
		frappe.set_user(self.users["reviewer"])
		approvals.decide(request.name, "Approve", "")
		frappe.flags.docu_flow_today = add_days(nowdate(), 10)
		frappe.set_user("Administrator")
		self.assertEqual(approvals.remind_and_escalate()["escalated"], 1)


class TestSharing(DocuFlowTestCase):
	def test_password_limits_and_revoke(self):
		doc = self.new_document()
		link = sharing.create_share(doc.name, password="s3cret", max_downloads=1, send_email=0)
		token = link["url"].rsplit("/", 1)[-1]
		frappe.set_user("Guest")
		with self.assertRaises(frappe.AuthenticationError):
			sharing.download(token, "nope")
		_name, content = sharing.download(token, "s3cret")
		self.assertTrue(content.startswith(b"%PDF"))
		with self.assertRaises(frappe.PermissionError):
			sharing.download(token, "s3cret")  # one download allowed
		self.assertIsNone(sharing.find("not-a-token"))
		self.assertTrue(
			frappe.db.exists("DMS Access Log", {"document": doc.name, "action": "Share Download"})
		)


class TestSignatures(DocuFlowTestCase):
	def envelope(self, doc, signers, fields=None, **extra):
		frappe.set_user(self.users["author"])
		request = frappe.get_doc("DMS Signature Request", signing.new_from_document(doc.name))
		request.update({"signers": signers, "fields": fields or [], **extra})
		request.save()
		signing.send(request.name)
		return request.name

	def token(self, email):
		return frappe.flags.docu_flow_links[email].rsplit("/", 1)[-1]

	def test_sequential_signing_certificate_and_verification(self):
		doc = self.new_document(title="Service Agreement")
		name = self.envelope(
			doc,
			[
				{"signer_name": "Nancy", "email": "nancy@example.com", "role": "Signer", "signing_order": 1},
				{"signer_name": "Bob", "email": "bob@example.com", "role": "Signer", "signing_order": 2},
				{"signer_name": "Archive", "email": "archive@example.com", "role": "CC", "signing_order": 3},
			],
			[
				{
					"signer_email": "nancy@example.com",
					"kind": "Signature",
					"page": 0,
					"position": "Bottom Left",
				}
			],
		)
		self.assertIn("nancy@example.com", frappe.flags.docu_flow_links)
		self.assertNotIn("bob@example.com", frappe.flags.docu_flow_links)
		frappe.set_user("Guest")
		with self.assertRaises(frappe.ValidationError):
			signing.sign(self.token("nancy@example.com"), "Typed", typed_name="Nancy", consent=0)
		signing.sign(
			self.token("nancy@example.com"),
			"Drawn",
			frappe.as_json([[[0, 0.5], [0.5, 0.2], [1, 0.6]]]),
			consent=1,
		)
		self.assertEqual(frappe.db.get_value("DMS Signature Request", name, "status"), "Partially Signed")
		signing.sign(self.token("bob@example.com"), "Typed", typed_name="Bob Builder", consent=1)
		request = frappe.get_doc("DMS Signature Request", name)
		self.assertEqual(request.status, "Completed")
		self.assertTrue(request.signed_file and len(request.signed_hash) == 64)
		self.assertEqual(signing.chain_status(name), (True, None))
		signed = frappe.get_all(
			"DMS Document Version", filters={"document": doc.name, "is_signed_copy": 1}, pluck="name"
		)
		self.assertEqual(len(signed), 1)
		from docu_flow.api import verify_document

		result = verify_document(request.verification_code, request.signed_hash)
		self.assertEqual(result["match"], "signed")
		self.assertEqual(verify_document(request.verification_code, request.source_hash)["match"], "original")
		self.assertFalse(verify_document("DF-0000-0000-0001")["found"])

	def test_tampered_trail_is_detected(self):
		doc = self.new_document()
		name = self.envelope(
			doc, [{"signer_name": "N", "email": "n@example.com", "role": "Signer", "signing_order": 1}]
		)
		event = frappe.get_all(
			"DMS Signature Event", filters={"request": name}, pluck="name", order_by="creation asc"
		)[0]
		frappe.db.set_value("DMS Signature Event", event, "ip_address", "6.6.6.6")
		self.assertEqual(signing.chain_status(name), (False, 0))

	def test_email_code_is_required(self):
		doc = self.new_document()
		self.envelope(
			doc,
			[{"signer_name": "N", "email": "n@example.com", "role": "Signer", "signing_order": 1}],
			require_otp=1,
		)
		token = self.token("n@example.com")
		frappe.set_user("Guest")
		with self.assertRaises(frappe.ValidationError):
			signing.sign(token, "Typed", typed_name="N N", consent=1)
		self.assertEqual(signing.verify_code(token, "000000"), "missing")
		signing.send_code(token)
		self.assertEqual(signing.verify_code(token, "999999x"), "wrong")

	def test_decline_void_and_expiry(self):
		doc = self.new_document()
		name = self.envelope(
			doc, [{"signer_name": "N", "email": "n@example.com", "role": "Signer", "signing_order": 1}]
		)
		frappe.set_user("Guest")
		signing.decline(self.token("n@example.com"), "Wrong price")
		self.assertEqual(frappe.db.get_value("DMS Signature Request", name, "status"), "Declined")
		frappe.flags.docu_flow_links = {}
		other = self.envelope(
			doc, [{"signer_name": "M", "email": "m@example.com", "role": "Signer", "signing_order": 1}]
		)
		signing.void(other, "Sent by mistake")
		request, _signer = signing.find(self.token("m@example.com"))
		self.assertIsNone(request)
		third = self.envelope(
			doc, [{"signer_name": "O", "email": "o@example.com", "role": "Signer", "signing_order": 1}]
		)
		frappe.flags.docu_flow_today = add_days(nowdate(), 400)
		frappe.set_user("Administrator")
		signing.daily()
		self.assertEqual(frappe.db.get_value("DMS Signature Request", third, "status"), "Expired")


class TestLifeCycle(DocuFlowTestCase):
	def test_obsolete_legal_hold_and_disposal(self):
		doc = self.new_document()
		self.approve(approvals.start(doc.name).name)
		frappe.set_user(self.users["boss"])
		library.make_obsolete(doc.name, "Replaced")
		doc.reload()
		doc.legal_hold = 1
		doc.legal_hold_reason = "Customer dispute"
		doc.save()
		with self.assertRaises(frappe.ValidationError):
			library.dispose(doc.name, "End of retention")
		doc.reload()
		doc.legal_hold = 0
		doc.save()
		library.dispose(doc.name, "End of retention")
		self.assertEqual(frappe.db.get_value("DMS Document", doc.name, "status"), "Disposed")
		versions = frappe.get_all("DMS Document Version", filters={"document": doc.name}, pluck="name")
		self.assertFalse(
			frappe.db.exists(
				"File", {"attached_to_doctype": "DMS Document Version", "attached_to_name": ("in", versions)}
			)
		)

	def test_published_version_files_are_protected(self):
		doc = self.new_document()
		self.approve(approvals.start(doc.name).name)
		published = frappe.db.get_value("DMS Document", doc.name, "published_version")
		file = frappe.db.get_value(
			"File", {"attached_to_doctype": "DMS Document Version", "attached_to_name": published}
		)
		frappe.set_user("Administrator")
		with self.assertRaises(frappe.ValidationError):
			frappe.delete_doc("File", file)
