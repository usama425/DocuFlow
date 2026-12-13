"""Unit tests for DocuFlow's pure logic and PDF writer (no database needed).

Run with: bench --site <site> run-tests --module docu_flow.tests.test_calculations
"""

import io
import json
import re
import unittest
import zipfile
import zlib
from datetime import date, datetime, timedelta

from docu_flow.utils import calculations as calc
from docu_flow.utils import pdfgen, textract


class TestVersions(unittest.TestCase):
	def test_first_and_next(self):
		self.assertEqual(calc.next_version(None), "1.0")
		self.assertEqual(calc.next_version(None, draft=True), "0.1")
		self.assertEqual(calc.next_version("1.9"), "1.10")
		self.assertEqual(calc.next_version("1.10", major=True), "2.0")

	def test_sorting_and_release(self):
		labels = ["1.10", "1.2", "2.0", "1.9", "0.3"]
		self.assertEqual(sorted(labels, key=calc.version_key), ["0.3", "1.2", "1.9", "1.10", "2.0"])
		self.assertEqual(calc.bump_to_release("0.4"), "1.0")
		self.assertEqual(calc.bump_to_release("1.3"), "1.3")
		self.assertEqual(calc.parse_version("v3"), (3, 0))
		self.assertEqual(calc.parse_version("junk"), (0, 0))


class TestAccess(unittest.TestCase):
	def setUp(self):
		self.root = {"rules": [{"applies_to": "Role", "role": "Employee", "access": "Read"}], "inherit": True}
		self.hr = {
			"rules": [{"applies_to": "User", "user": "hr@x.com", "access": "Write"}],
			"inherit": True,
			"owner_user": "boss@x.com",
		}

	def test_inherits_and_takes_highest(self):
		chain = [self.hr, self.root]
		self.assertEqual(calc.folder_access(chain, "hr@x.com", {"Employee"}), calc.WRITE)
		self.assertEqual(calc.folder_access(chain, "a@x.com", {"Employee"}), calc.READ)
		self.assertEqual(calc.folder_access(chain, "boss@x.com", set()), calc.MANAGE)
		self.assertEqual(calc.folder_access(chain, "a@x.com", set()), calc.NONE)

	def test_broken_inheritance(self):
		private = dict(self.hr, inherit=False)
		self.assertEqual(calc.folder_access([private, self.root], "a@x.com", {"Employee"}), calc.NONE)
		everyone = {"rules": [{"applies_to": "Everyone", "access": "Read"}], "inherit": False}
		self.assertEqual(calc.folder_access([everyone, self.root], "z@x.com", set()), calc.READ)

	def test_document_rules(self):
		self.assertEqual(calc.document_access(calc.READ, confidentiality="Restricted"), calc.NONE)
		self.assertEqual(calc.document_access(calc.WRITE, confidentiality="Restricted"), calc.WRITE)
		self.assertEqual(calc.document_access(calc.NONE, extra_read=True), calc.READ)
		self.assertEqual(
			calc.document_access(calc.NONE, is_owner=True, confidentiality="Restricted"), calc.MANAGE
		)


class TestApprovals(unittest.TestCase):
	A = ["a", "b", "c"]

	def test_modes(self):
		self.assertEqual(calc.step_outcome("Any", self.A, {"b": "Approve"}), "Approved")
		self.assertEqual(calc.step_outcome("All", self.A, {"a": "Approve", "b": "Approve"}), "Pending")
		self.assertEqual(calc.step_outcome("All", self.A, dict.fromkeys(self.A, "Approve")), "Approved")
		self.assertEqual(
			calc.step_outcome("Minimum", self.A, {"a": "Approve", "c": "Approve"}, 2), "Approved"
		)
		self.assertEqual(calc.step_outcome("Minimum", self.A, {"a": "Approve"}, 2), "Pending")

	def test_rejections_and_strangers(self):
		self.assertEqual(calc.step_outcome("Any", self.A, {"a": "Approve", "b": "Reject"}), "Rejected")
		self.assertEqual(calc.step_outcome("All", self.A, {"c": "Request Changes"}), "Changes Requested")
		self.assertEqual(calc.step_outcome("Any", self.A, {"zed": "Approve"}), "Pending")
		self.assertEqual(calc.step_outcome("Minimum", ["a"], {"a": "Approve"}, 5), "Approved")
		self.assertEqual(calc.step_outcome("All", [], {}), "Approved")

	def test_delegation_chain_and_loop(self):
		on = date(2026, 6, 10)
		delegations = [
			{"user": "a", "delegate": "b", "from_date": "2026-06-01", "to_date": "2026-06-30"},
			{"user": "b", "delegate": "c", "from_date": None, "to_date": None},
			{"user": "c", "delegate": "a"},
		]
		self.assertEqual(calc.resolve_delegate("a", delegations, on), "c")
		self.assertEqual(calc.resolve_delegate("a", delegations, date(2026, 7, 1)), "a")
		self.assertEqual(calc.resolve_delegate("x", delegations, on), "x")

	def test_business_days(self):
		friday = date(2026, 12, 11)
		self.assertEqual(calc.add_business_days(friday, 1), date(2026, 12, 14))
		self.assertEqual(calc.add_business_days(friday, 3, {date(2026, 12, 15)}), date(2026, 12, 17))
		self.assertEqual(calc.add_business_days(friday, 0), friday)
		start = datetime(2026, 1, 1, 9)
		self.assertEqual(calc.turnaround_hours(start, start + timedelta(hours=26, minutes=30)), 26.5)
		self.assertIsNone(calc.turnaround_hours(start, None))


class TestSigningOrder(unittest.TestCase):
	def rows(self, *spec):
		return [{"role": r, "signing_order": o, "status": s} for r, o, s in spec]

	def test_groups_move_on(self):
		rows = self.rows(
			("Signer", 1, "Sent"), ("Signer", 1, "Signed"), ("Signer", 2, "Waiting"), ("CC", 1, "Waiting")
		)
		self.assertEqual(calc.current_group(rows), [0])
		rows[0]["status"] = "Signed"
		self.assertEqual(calc.current_group(rows), [2])
		rows[2]["status"] = "Signed"
		self.assertEqual(calc.current_group(rows), [])

	def test_status(self):
		rows = self.rows(("Signer", 1, "Signed"), ("Approver", 2, "Sent"), ("CC", 3, "Waiting"))
		self.assertEqual(calc.envelope_status(rows), "Partially Signed")
		rows[1]["status"] = "Signed"
		self.assertEqual(calc.envelope_status(rows), "Completed")
		rows[1]["status"] = "Declined"
		self.assertEqual(calc.envelope_status(rows), "Declined")
		self.assertEqual(calc.envelope_status(rows, "Voided"), "Voided")
		self.assertEqual(calc.envelope_status(self.rows(("Signer", 1, "Sent"))), "Sent")


class TestSecrets(unittest.TestCase):
	def test_otp(self):
		now = datetime(2026, 1, 1, 12)
		stored = calc.otp_hash("salt", "123456")
		later = now + timedelta(minutes=10)
		self.assertEqual(calc.check_otp(stored, "salt", " 123456 ", later, now, 0), "ok")
		self.assertEqual(calc.check_otp(stored, "salt", "000000", later, now, 0), "wrong")
		self.assertEqual(calc.check_otp(stored, "salt", "123456", later, now, 5), "locked")
		self.assertEqual(
			calc.check_otp(stored, "salt", "123456", now - timedelta(seconds=1), now, 0), "expired"
		)
		self.assertEqual(calc.check_otp(None, "salt", "123456", later, now, 0), "missing")
		self.assertEqual(calc.check_otp(stored, "pepper", "123456", later, now, 0), "wrong")

	def test_tokens_are_hashed(self):
		self.assertEqual(len(calc.hash_token("abc")), 64)
		self.assertNotEqual(calc.hash_token("abc"), calc.sha256_hex("abc"))

	def test_codes(self):
		code = calc.make_code(bytes(range(1, 9)))
		self.assertTrue(code.startswith("DF-"))
		self.assertTrue(calc.valid_code(code))
		self.assertTrue(calc.valid_code(code.lower().replace("-", " ")))
		body = calc.normalize_code(code)
		wrong = body[:-2] + ("0" if body[-2] != "0" else "1") + body[-1]
		self.assertFalse(calc.valid_code(wrong))
		self.assertFalse(calc.valid_code("DF-"))
		self.assertEqual(calc.pretty_code(code.replace("-", "")), code)
		# O/I/L typed by mistake read as 0/1
		self.assertEqual(calc.normalize_code("df-oil"), "011")


class TestAuditChain(unittest.TestCase):
	def make(self):
		events, prev = [], ""
		for i, name in enumerate(["Created", "Sent", "Viewed", "Signed"]):
			event = {
				"request": "SIG-1",
				"event": name,
				"signer_email": "a@x.com",
				"at": datetime(2026, 1, 1, 9, i),
				"ip_address": "1.2.3.4",
				"detail": "",
			}
			event["prev_hash"] = prev
			event["hash"] = calc.chain_hash(prev, event)
			prev = event["hash"]
			events.append(event)
		return events

	def test_intact_and_tampered(self):
		events = self.make()
		self.assertEqual(calc.verify_chain(events), (True, None))
		events[1]["ip_address"] = "9.9.9.9"
		self.assertEqual(calc.verify_chain(events), (False, 1))

	def test_removed_event(self):
		events = self.make()
		del events[2]
		self.assertEqual(calc.verify_chain(events), (False, 2))

	def test_microseconds_do_not_matter(self):
		event = {"event": "Sent", "at": datetime(2026, 1, 1, 9, 0, 0, 123456)}
		self.assertEqual(
			calc.chain_hash("", event), calc.chain_hash("", dict(event, at="2026-01-01 09:00:00"))
		)


class TestDates(unittest.TestCase):
	def test_months(self):
		self.assertEqual(calc.add_months(date(2026, 1, 31), 1), date(2026, 2, 28))
		self.assertEqual(calc.add_months("2027-11-30", 3), date(2028, 2, 29))
		self.assertEqual(calc.review_due(date(2026, 3, 15), 12), date(2027, 3, 15))
		self.assertIsNone(calc.review_due(None, 12))
		self.assertIsNone(calc.review_due(date(2026, 3, 15), 0))

	def test_review_state(self):
		today = date(2026, 6, 1)
		self.assertEqual(calc.review_state(date(2026, 5, 31), today), "Overdue")
		self.assertEqual(calc.review_state(date(2026, 6, 20), today), "Due Soon")
		self.assertEqual(calc.review_state(date(2026, 9, 1), today), "OK")
		self.assertEqual(calc.review_state(None, today), "Not Scheduled")

	def test_retention(self):
		doc = {"creation": "2020-02-29 10:00:00", "obsolete_on": "2021-05-01", "effective_date": None}
		self.assertEqual(calc.retention_trigger("Created", doc), date(2020, 2, 29))
		self.assertEqual(
			calc.disposal_date(calc.retention_trigger("Made Obsolete", doc), 5), date(2026, 5, 1)
		)
		self.assertIsNone(calc.disposal_date(calc.retention_trigger("Published", doc), 5))
		self.assertEqual(calc.disposal_date(date(2020, 1, 31), 0, 1), date(2020, 2, 29))
		self.assertEqual(calc.disposal_state(date(2026, 5, 1), date(2026, 5, 1)), "Due")
		self.assertEqual(
			calc.disposal_state(date(2026, 5, 1), date(2026, 5, 1), legal_hold=True), "On Legal Hold"
		)
		self.assertEqual(calc.disposal_state(None, date(2026, 5, 1)), "Keep")


class TestSearch(unittest.TestCase):
	def test_rank_and_and(self):
		sop = {
			"number": "SOP-QA-0001",
			"title": "Calibration of balances",
			"content": "weigh weigh balances daily",
		}
		memo = {"number": "MEMO-1", "title": "Canteen menu", "content": "calibration of the oven"}
		self.assertGreater(calc.rank("calibration", sop), calc.rank("calibration", memo))
		self.assertEqual(calc.rank("calibration pizza", sop), 0)
		self.assertGreater(calc.rank("sop-qa-0001", sop), 20)
		self.assertGreater(
			calc.rank("calibration of balances", sop), calc.rank("balances of calibration", sop)
		)
		self.assertEqual(calc.rank("", sop), 0)

	def test_snippet(self):
		text = "word " * 100 + "needle in the haystack " + "more " * 100
		snip = calc.snippet(text, "needle", 60)
		self.assertIn("needle", snip)
		self.assertTrue(snip.startswith("…") and snip.endswith("…"))
		self.assertEqual(calc.snippet("short", "zzz"), "short")
		self.assertEqual(calc.snippet("", "x"), "")


class TestFiles(unittest.TestCase):
	def test_sniff_and_extension(self):
		self.assertEqual(calc.sniff(b"%PDF-1.7 ..."), "pdf")
		self.assertEqual(calc.sniff(b"hello"), "text")
		self.assertEqual(calc.sniff(b"\xff\xfe\x00\x81\x82"), "binary")
		self.assertTrue(calc.content_matches_extension("a.pdf", b"%PDF-1.4"))
		self.assertFalse(calc.content_matches_extension("a.pdf", b"MZ\x90\x00"))
		self.assertTrue(calc.content_matches_extension("a.docx", b"PK\x03\x04rest"))
		self.assertFalse(calc.content_matches_extension("a.txt", b"\xff\xfe\x00\x81"))
		self.assertTrue(calc.content_matches_extension("drawing.dwg", b"anything"))

	def test_allowed(self):
		self.assertTrue(calc.allowed_extension("A.PDF", "pdf, docx"))
		self.assertFalse(calc.allowed_extension("a.exe", ".pdf .docx"))
		self.assertTrue(calc.allowed_extension("a.exe", ""))
		self.assertEqual(calc.extension_of("/files/x.tar.gz"), "gz")
		self.assertEqual(calc.extension_of("README"), "")


class TestPlacement(unittest.TestCase):
	BOX = (0, 0, 595, 842)

	def test_rotation_maps_display_corners(self):
		for rotate, top_left in ((0, (0, 842)), (90, (0, 0)), (180, (595, 0)), (270, (595, 842))):
			corners = pdfgen.corner_points(self.BOX, rotate)
			self.assertEqual(corners[3], top_left, rotate)
			xs = sorted({round(x) for x, _y in corners})
			ys = sorted({round(y) for _x, y in corners})
			self.assertEqual((xs, ys), ([0, 595], [0, 842]), rotate)

	def test_offset_mediabox(self):
		m = calc.display_matrix((10, 20, 110, 220), 0)
		self.assertEqual(calc.apply_matrix(m, 0, 0), (10, 20))
		self.assertEqual(calc.page_box((10, 20, 110, 220), 90), (200, 100))

	def test_field_rect_from_top_left(self):
		x, y, w, h = calc.field_rect((600, 800), 10, 5, 25, 10)
		self.assertEqual((x, w, h), (60, 150, 80))
		self.assertEqual(y, 800 - 40 - 80)
		# boxes are kept on the page
		x, y, w, h = calc.field_rect((600, 800), 95, 99, 30, 10)
		self.assertLessEqual(x + w, 600.01)
		self.assertGreaterEqual(y, -0.01)

	def test_page_index(self):
		self.assertEqual(calc.page_index(0, 5), 4)
		self.assertEqual(calc.page_index(-1, 5), 3)
		self.assertEqual(calc.page_index(2, 5), 1)
		self.assertEqual(calc.page_index(9, 5), 4)
		self.assertEqual(calc.page_index(1, 0), 0)


class TestStrokes(unittest.TestCase):
	def test_simplify_straight_line(self):
		line = [[i / 100, i / 100] for i in range(101)]
		self.assertEqual(calc.simplify(line), [[0, 0], [1, 1]])
		corner = [[0, 0], [0.5, 0.0], [0.5, 0.5]]
		self.assertEqual(calc.simplify(corner), corner)

	def test_clean(self):
		raw = json.dumps([[[0.1, 0.5], [0.4, 0.2], [0.7, 0.8], [1.4, 0.5]], [[0.2, 0.2]]])
		strokes = calc.clean_strokes(raw)
		self.assertEqual(strokes[0][-1], [1.0, 0.5])
		self.assertEqual(len(strokes), 2)
		with self.assertRaises(ValueError):
			calc.clean_strokes([[[0.1, 0.1], [0.11, 0.1]]])
		with self.assertRaises(ValueError):
			calc.clean_strokes({"x": 1})
		with self.assertRaises(ValueError):
			calc.clean_strokes([[["a"]]])

	def test_svg_path(self):
		path = calc.strokes_svg_path([[[0, 0], [1, 0.5]], [[0.5, 0.5]]], 300, 100)
		self.assertEqual(path, "M0.0 0.0 L300.0 50.0 M150.0 50.0 l0.1 0.1")


def _objects_ok(pdf: bytes) -> bool:
	"""Every xref offset points at 'N 0 obj' and startxref points at the xref table."""
	start = int(re.findall(rb"startxref\n(\d+)", pdf)[-1])
	if not pdf[start:].startswith(b"xref"):
		return False
	header = re.match(rb"xref\n0 (\d+)\n", pdf[start:])
	count = int(header.group(1))
	table = pdf[start + header.end() :].split(b"\n")[:count]
	for number, entry in enumerate(table[1:], start=1):
		offset = int(entry[:10])
		if not pdf[offset:].startswith(f"{number} 0 obj".encode()):
			return False
	return True


def _streams(pdf: bytes) -> bytes:
	out = b""
	for match in re.finditer(rb"stream\n(.*?)\nendstream", pdf, re.DOTALL):
		out += zlib.decompress(match.group(1))
	return out


class TestPdfWriter(unittest.TestCase):
	def test_text_width_and_wrap(self):
		self.assertAlmostEqual(pdfgen.text_width("Hello", "F1", 10), 22.78, places=2)
		self.assertEqual(pdfgen.text_width("abc", "F4", 10), 18)
		lines = pdfgen.wrap("the quick brown fox jumps over the lazy dog", "F1", 10, 60)
		self.assertTrue(all(pdfgen.text_width(line, "F1", 10) <= 60 for line in lines))
		self.assertEqual(" ".join(lines), "the quick brown fox jumps over the lazy dog")
		long = pdfgen.wrap("a" * 200, "F1", 10, 50)
		self.assertEqual("".join(long), "a" * 200)

	def test_escape_and_encode(self):
		self.assertEqual(pdfgen.escape(b"a(b)\\c"), b"a\\(b\\)\\\\c")
		self.assertEqual(pdfgen.encode("Müller ✓"), b"M\xfcller ?")

	def test_document_structure(self):
		pdf = pdfgen.text_document_pdf("Policy", [("Purpose", "x " * 8000)], "footer")
		self.assertTrue(pdf.startswith(b"%PDF-1.4"))
		self.assertTrue(pdf.rstrip().endswith(b"%%EOF"))
		self.assertTrue(_objects_ok(pdf))
		self.assertGreater(int(re.search(rb"/Count (\d+)", pdf).group(1)), 1)
		self.assertIn(b"(Purpose) Tj", _streams(pdf))

	def test_overlay_is_rotated(self):
		pdf = pdfgen.overlay_pdf((0, 0, 595, 842), 90, lambda c: c.text(10, 10, "Signed"))
		self.assertTrue(_objects_ok(pdf))
		content = _streams(pdf)
		self.assertTrue(content.startswith(b"q 0 1 -1 0 595 0 cm"))
		self.assertIn(b"(Signed) Tj", content)

	def test_fields(self):
		signer = {
			"name": "Ada Lovelace",
			"signed_at": "2026-12-12 10:00 UTC",
			"strokes": [[[0, 0.5], [1, 0.5]]],
		}
		pdf = pdfgen.overlay_pdf(
			(0, 0, 595, 842),
			0,
			lambda c: [
				pdfgen.draw_field(c, {"kind": kind}, (50, 50, 200, 40), signer)
				for kind in ("Signature", "Initials", "Full Name", "Date Signed")
			],
		)
		content = _streams(pdf)
		self.assertIn(b"(AL) Tj", content)
		self.assertIn(b"(Ada Lovelace) Tj", content)
		self.assertIn(b" l S", content)
		self.assertEqual(pdfgen.initials_of("jean-luc picard"), "JLP")

	def test_certificate(self):
		data = {
			"title": "NDA",
			"code": "DF-AAAA-BBBB-CCCC",
			"source_hash": "ab" * 32,
			"signers": [
				{"name": "Ada", "email": "ada@x.com", "status": "Signed", "strokes": [[[0, 0], [1, 1]]]},
				{"name": "Bob", "email": "bob@x.com", "status": "Signed", "typed": "Bob B"},
				{"name": "Cy", "email": "cy@x.com", "status": "Declined"},
			],
			"events": [{"at": "2026-12-12 10:00:00", "event": "Sent", "who": "x", "ip": "1.1.1.1"}] * 80,
			"chain_hash": "cd" * 32,
			"verify_url": "https://example.com/verify",
		}
		pdf = pdfgen.certificate_pdf(data)
		self.assertTrue(_objects_ok(pdf))
		content = _streams(pdf)
		self.assertIn(b"(Certificate of Completion) Tj", content)
		self.assertIn(b"(Bob B) Tj", content)
		self.assertIn(b"(Declined) Tj", content)
		self.assertIn(b"Page 1 of", content)
		self.assertIn(b"/Title (Certificate of Completion - NDA)", pdf)


class TestTextExtraction(unittest.TestCase):
	def zip_of(self, files: dict) -> bytes:
		buffer = io.BytesIO()
		with zipfile.ZipFile(buffer, "w") as archive:
			for name, body in files.items():
				archive.writestr(name, body)
		return buffer.getvalue()

	def test_docx(self):
		w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
		xml = f'<w:document xmlns:w="{w}"><w:body><w:p><w:r><w:t>Hello</w:t></w:r><w:r><w:t xml:space="preserve"> world</w:t></w:r></w:p><w:p><w:r><w:t>Second</w:t></w:r></w:p></w:body></w:document>'
		text = textract.extract_text("a.docx", self.zip_of({"word/document.xml": xml}))
		self.assertEqual(text, "Hello world\nSecond")

	def test_xlsx_and_pptx(self):
		s = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
		shared = f'<sst xmlns="{s}"><si><t>Name</t></si><si><t>Qty</t></si></sst>'
		sheet = f'<worksheet xmlns="{s}"><sheetData><row><c t="s"><v>0</v></c><c t="s"><v>1</v></c></row><row><c><v>42</v></c></row></sheetData></worksheet>'
		text = textract.extract_text(
			"a.xlsx", self.zip_of({"xl/sharedStrings.xml": shared, "xl/worksheets/sheet1.xml": sheet})
		)
		self.assertEqual(text, "Name Qty\n42")
		a = "http://schemas.openxmlformats.org/drawingml/2006/main"
		slide = '<p:sld xmlns:p="p" xmlns:a="{0}"><a:t>Title</a:t><a:t>Body</a:t></p:sld>'.format(a)
		self.assertEqual(
			textract.extract_text("a.pptx", self.zip_of({"ppt/slides/slide2.xml": slide})), "Title Body"
		)

	def test_plain_html_and_broken(self):
		self.assertEqual(textract.extract_text("a.html", b"<p>Hi &amp; bye</p>"), "Hi & bye")
		self.assertEqual(textract.extract_text("a.docx", b"not a zip"), "")
		self.assertEqual(textract.extract_text("a.bin", b"\x00\x01"), "")
		self.assertEqual(textract.extract_text("a.txt", b""), "")


if __name__ == "__main__":
	unittest.main()
