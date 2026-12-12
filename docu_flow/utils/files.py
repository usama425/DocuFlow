"""Reading and writing Frappe files, and the PDF operations that need pypdf."""

import io

import frappe
from frappe import _

from docu_flow.utils import calculations as calc
from docu_flow.utils import pdfgen


def pdf_lib():
	"""(PdfReader, PdfWriter) from pypdf, or PyPDF2 on Frappe v14."""
	try:
		from pypdf import PdfReader, PdfWriter
	except ImportError:
		from PyPDF2 import PdfReader, PdfWriter
	return PdfReader, PdfWriter


def file_doc(file_url: str):
	name = frappe.db.get_value(
		"File", {"file_url": file_url, "is_folder": 0}, "name", order_by="creation desc"
	)
	if not name:
		frappe.throw(_("The file {0} was not found.").format(file_url))
	return frappe.get_doc("File", name)


def read_file(file_url: str) -> bytes:
	content = file_doc(file_url).get_content()
	if isinstance(content, str):  # text files come back decoded
		content = content.encode("utf-8")
	return content or b""


def save_file(file_name: str, content: bytes, doctype: str, name: str, is_private: int = 1):
	doc = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": file_name,
			"attached_to_doctype": doctype,
			"attached_to_name": name,
			"is_private": is_private,
			"content": content,
		}
	)
	doc.flags.ignore_permissions = True
	doc.insert(ignore_permissions=True)
	return doc


def file_name_of(file_url: str) -> str:
	return (
		frappe.db.get_value("File", {"file_url": file_url}, "file_name")
		or (file_url or "").rsplit("/", 1)[-1]
	)


def reader(content: bytes):
	PdfReader, _w = pdf_lib()
	return PdfReader(io.BytesIO(content))


def pdf_page_count(content: bytes) -> int | None:
	try:
		pdf = reader(content)
		if pdf.is_encrypted:
			return None
		return len(pdf.pages)
	except Exception:
		return None


def require_signable_pdf(content: bytes):
	if calc.sniff(content) != "pdf":
		frappe.throw(_("Only PDF files can be signed."))
	try:
		pdf = reader(content)
	except Exception:
		frappe.throw(_("This PDF cannot be read. Save it again as a standard PDF and retry."))
	if pdf.is_encrypted:
		frappe.throw(_("This PDF is password protected. Remove the password and retry."))
	if not len(pdf.pages):
		frappe.throw(_("This PDF has no pages."))
	return len(pdf.pages)


def _page_geometry(page) -> tuple[tuple, int]:
	box = tuple(float(v) for v in page.mediabox)
	rotate = int(page.get("/Rotate", 0) or 0)
	return box, rotate


def _write(writer) -> bytes:
	out = io.BytesIO()
	writer.write(out)
	return out.getvalue()


def stamp_pdf(
	content: bytes, draws: dict | None = None, append: bytes | None = None, metadata: dict | None = None
) -> bytes:
	"""Merge drawings onto pages and append another PDF.

	draws: {page index: draw(canvas)} in display space. Pages are added to the writer
	first and merged there (newer pypdf only merges pages that belong to a writer;
	PyPDF2 2.x returns nothing from add_page and merges the page object in place).
	"""
	PdfReader, PdfWriter = pdf_lib()
	source = PdfReader(io.BytesIO(content))
	writer = PdfWriter()
	for index, page in enumerate(source.pages):
		box, rotate = _page_geometry(page)
		added = writer.add_page(page)
		target = added if added is not None else page
		draw = (draws or {}).get(index)
		if draw:
			overlay = PdfReader(io.BytesIO(pdfgen.overlay_pdf(box, rotate, draw)))
			target.merge_page(overlay.pages[0])
	if append:
		for page in PdfReader(io.BytesIO(append)).pages:
			writer.add_page(page)
	if metadata:
		writer.add_metadata({f"/{k}": str(v) for k, v in metadata.items()})
	return _write(writer)


def watermark_pdf(content: bytes, text: str) -> bytes:
	"""Every page gets a faint diagonal line of text; anything that is not a readable PDF passes through."""
	try:
		pdf = reader(content)
		if pdf.is_encrypted:
			return content
		draws = dict.fromkeys(range(len(pdf.pages)), lambda canvas: canvas.watermark(text))
		return stamp_pdf(content, draws)
	except Exception:
		frappe.log_error(title="DocuFlow watermark failed")
		return content
