"""Pull searchable text out of uploaded files without extra dependencies.

Office files (docx, xlsx, pptx, odt/ods/odp) are zip archives of XML; plain text formats
are decoded; PDFs are read with pypdf (Frappe ships it; Frappe v14 ships PyPDF2).
"""

from __future__ import annotations

import html
import io
import re
import zipfile
from xml.etree import ElementTree

from docu_flow.utils.calculations import TEXT_KINDS, extension_of

MAX_CHARS = 200_000
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
ODF_TEXT = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"


def _xml(archive: zipfile.ZipFile, name: str):
	with archive.open(name) as fh:
		return ElementTree.parse(fh).getroot()


def docx_text(content: bytes) -> str:
	with zipfile.ZipFile(io.BytesIO(content)) as archive:
		parts = sorted(n for n in archive.namelist() if re.match(r"word/(header|footer)\d*\.xml$", n))
		names = ["word/document.xml", *parts]
		paragraphs = []
		for name in names:
			if name not in archive.namelist():
				continue
			for para in _xml(archive, name).iter(W + "p"):
				text = "".join(
					node.text or ("\t" if node.tag == W + "tab" else "")
					for node in para.iter()
					if node.tag in (W + "t", W + "tab")
				)
				if text.strip():
					paragraphs.append(text)
	return "\n".join(paragraphs)


def pptx_text(content: bytes) -> str:
	with zipfile.ZipFile(io.BytesIO(content)) as archive:
		slides = sorted(
			(n for n in archive.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
			key=lambda n: int(re.findall(r"\d+", n)[-1]),
		)
		out = []
		for name in slides:
			words = [node.text for node in _xml(archive, name).iter(A + "t") if node.text]
			if words:
				out.append(" ".join(words))
	return "\n".join(out)


def xlsx_text(content: bytes) -> str:
	with zipfile.ZipFile(io.BytesIO(content)) as archive:
		shared = []
		if "xl/sharedStrings.xml" in archive.namelist():
			for item in _xml(archive, "xl/sharedStrings.xml").iter(S + "si"):
				shared.append("".join(node.text or "" for node in item.iter(S + "t")))
		out = []
		for name in sorted(n for n in archive.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n)):
			for row in _xml(archive, name).iter(S + "row"):
				cells = []
				for cell in row.iter(S + "c"):
					value = cell.find(S + "v")
					if cell.get("t") == "s" and value is not None and value.text and value.text.isdigit():
						index = int(value.text)
						cells.append(shared[index] if index < len(shared) else "")
					elif cell.get("t") == "inlineStr":
						cells.append("".join(node.text or "" for node in cell.iter(S + "t")))
					elif value is not None and value.text:
						cells.append(value.text)
				if any(cells):
					out.append("\t".join(cells))
	return "\n".join(out)


def odf_text(content: bytes) -> str:
	with zipfile.ZipFile(io.BytesIO(content)) as archive:
		root = _xml(archive, "content.xml")
		out = []
		for node in root.iter():
			if node.tag in (ODF_TEXT + "p", ODF_TEXT + "h"):
				text = "".join(node.itertext())
				if text.strip():
					out.append(text)
	return "\n".join(out)


def plain_text(content: bytes, ext: str) -> str:
	text = content.decode("utf-8", errors="replace")
	if ext in ("html", "htm", "xml"):
		text = html.unescape(re.sub(r"<[^>]+>", " ", text))
	return text


def pdf_text(content: bytes, max_pages: int = 200) -> str:
	try:
		from pypdf import PdfReader
	except ImportError:  # Frappe v14
		from PyPDF2 import PdfReader
	reader = PdfReader(io.BytesIO(content))
	if reader.is_encrypted:
		return ""
	out = []
	for page in reader.pages[:max_pages]:
		out.append(page.extract_text() or "")
	return "\n".join(out)


EXTRACTORS = {
	"docx": docx_text,
	"pptx": pptx_text,
	"xlsx": xlsx_text,
	"odt": odf_text,
	"ods": odf_text,
	"odp": odf_text,
	"pdf": pdf_text,
}


def extract_text(file_name: str, content: bytes) -> str:
	"""Searchable text of a file, cut to MAX_CHARS. Unknown or broken files give ''."""
	if not content:
		return ""
	ext = extension_of(file_name)
	try:
		if ext in EXTRACTORS:
			text = EXTRACTORS[ext](content)
		elif ext in TEXT_KINDS:
			text = plain_text(content, ext)
		else:
			return ""
	except Exception:
		return ""
	text = re.sub(r"[ \t\r\f\v]+", " ", text)
	text = re.sub(r"\n\s*\n+", "\n", text).strip()
	return text[:MAX_CHARS]
