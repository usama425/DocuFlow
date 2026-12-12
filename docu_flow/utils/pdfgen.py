"""A small pure-Python PDF writer for DocuFlow.

It writes exactly what signing needs and nothing more: pages of text, lines and boxes in
the standard Helvetica/Courier fonts (no embedding), signatures drawn as vector paths, and
a faint watermark. It is used for

- overlays that are merged onto pages of an uploaded PDF (signature fields, watermarks),
- the Certificate of Completion appended to every signed PDF,
- sample documents for the demo.

No Frappe import and no third-party library, so it is fully unit tested.
"""

from __future__ import annotations

import zlib

from docu_flow.utils.calculations import apply_matrix, display_matrix, page_box

A4 = (595.28, 841.89)

FONTS = {
	"F1": "Helvetica",
	"F2": "Helvetica-Bold",
	"F3": "Helvetica-Oblique",
	"F4": "Courier",
}

# Glyph widths (1/1000 em) for character codes 32..126, from the standard Adobe AFM files.
_HELVETICA = [
	278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
	556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
	1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
	667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
	333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
	556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584,
]  # fmt: skip
_HELVETICA_BOLD = [
	278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278,
	556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 333, 333, 584, 584, 584, 611,
	975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722, 778,
	667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556,
	333, 556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611,
	611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584,
]  # fmt: skip
WIDTHS = {"F1": _HELVETICA, "F2": _HELVETICA_BOLD, "F3": _HELVETICA}

SIGNATURE_ASPECT = 3.0  # the signing pad is three times wider than it is high


def encode(text) -> bytes:
	"""Text → WinAnsi bytes (what the standard fonts use); other characters become '?'."""
	return str("" if text is None else text).replace("\n", " ").encode("cp1252", errors="replace")


def escape(data: bytes) -> bytes:
	return data.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)").replace(b"\r", b"")


def text_width(text, font: str = "F1", size: float = 10) -> float:
	if font == "F4":
		return len(encode(text)) * 600 * size / 1000
	table = WIDTHS.get(font, _HELVETICA)
	total = 0
	for code in encode(text):
		total += table[code - 32] if 32 <= code <= 126 else 556
	return total * size / 1000


def wrap(text, font: str = "F1", size: float = 10, max_width: float = 400) -> list[str]:
	"""Greedy word wrap; words longer than a line (hashes, URLs) are broken by character."""
	lines = []
	for paragraph in str(text or "").split("\n"):
		line = ""
		for word in paragraph.split(" "):
			candidate = f"{line} {word}" if line else word
			if text_width(candidate, font, size) <= max_width:
				line = candidate
				continue
			if line:
				lines.append(line)
			line = ""
			while text_width(word, font, size) > max_width:
				cut = len(word)
				while cut > 1 and text_width(word[:cut], font, size) > max_width:
					cut -= 1
				lines.append(word[:cut])
				word = word[cut:]
			line = word
		lines.append(line)
	return lines


def fit_size(text, font: str, max_width: float, max_size: float, min_size: float = 4) -> float:
	width = text_width(text, font, 1) or 1
	return round(max(min_size, min(max_size, max_width / width)), 2)


def _n(value: float) -> str:
	text = f"{value:.2f}".rstrip("0").rstrip(".")
	return "0" if text in ("-0", "") else text


class Canvas:
	"""Drawing operations for one page, in points, origin at the bottom left."""

	def __init__(self, width: float = A4[0], height: float = A4[1]):
		self.width = width
		self.height = height
		self.ops: list[bytes] = []

	def _op(self, text: str):
		self.ops.append(text.encode("latin-1"))

	def color(self, rgb=(0, 0, 0), stroke: bool = False):
		r, g, b = rgb
		self._op(f"{_n(r)} {_n(g)} {_n(b)} {'RG' if stroke else 'rg'}")

	def text(self, x: float, y: float, text, size: float = 10, font: str = "F1", rgb=(0, 0, 0)):
		self._op("BT")
		self.color(rgb)
		self._op(f"/{font} {_n(size)} Tf {_n(x)} {_n(y)} Td")
		self.ops.append(b"(" + escape(encode(text)) + b") Tj")
		self._op("ET")

	def text_right(self, right: float, y: float, text, size: float = 10, font: str = "F1", rgb=(0, 0, 0)):
		self.text(right - text_width(text, font, size), y, text, size, font, rgb)

	def line(self, x1, y1, x2, y2, width: float = 0.5, rgb=(0.8, 0.8, 0.8)):
		self.color(rgb, stroke=True)
		self._op(f"{_n(width)} w {_n(x1)} {_n(y1)} m {_n(x2)} {_n(y2)} l S")

	def rect(self, x, y, w, h, fill=None, stroke=None, width: float = 0.5):
		if fill:
			self.color(fill)
		if stroke:
			self.color(stroke, stroke=True)
			self._op(f"{_n(width)} w")
		op = "B" if fill and stroke else ("f" if fill else "S")
		self._op(f"{_n(x)} {_n(y)} {_n(w)} {_n(h)} re {op}")

	def signature(self, strokes, x, y, w, h, rgb=(0.05, 0.1, 0.45)):
		"""Draw pad strokes (0..1, y down) inside a box, keeping the pad's 3:1 shape."""
		dw = min(w, h * SIGNATURE_ASPECT)
		dh = dw / SIGNATURE_ASPECT
		ox, oy = x, y + (h - dh) / 2
		self._op("q 1 J 1 j")
		self.color(rgb, stroke=True)
		self._op(f"{_n(max(0.6, min(1.8, dh * 0.035)))} w")
		for stroke in strokes or []:
			if not stroke:
				continue
			points = [(ox + px * dw, oy + (1 - py) * dh) for px, py in stroke]
			if len(points) == 1:
				points.append((points[0][0] + 0.2, points[0][1]))
			path = f"{_n(points[0][0])} {_n(points[0][1])} m " + " ".join(
				f"{_n(px)} {_n(py)} l" for px, py in points[1:]
			)
			self._op(path + " S")
		self._op("Q")

	def typed(self, text, x, y, w, h, rgb=(0.05, 0.1, 0.45)):
		"""A typed signature in Helvetica Oblique, as large as fits the box."""
		size = fit_size(text, "F3", w, h * 0.72)
		self.text(x, y + (h - size * 0.7) / 2, text, size, "F3", rgb)

	def watermark(self, text, size: float | None = None):
		"""Large faint diagonal text across the middle of the page."""
		diagonal = (self.width**2 + self.height**2) ** 0.5
		size = size or fit_size(text, "F2", diagonal * 0.7, 64, 10)
		cos = self.width / diagonal
		sin = self.height / diagonal
		half = text_width(text, "F2", size) / 2
		self._op("q /GS1 gs")
		self._op(f"{_n(cos)} {_n(sin)} {_n(-sin)} {_n(cos)} {_n(self.width / 2)} {_n(self.height / 2)} cm")
		self._op("BT")
		self.color((0.55, 0.55, 0.6))
		self._op(f"/F2 {_n(size)} Tf {_n(-half)} {_n(-size / 3)} Td")
		self.ops.append(b"(" + escape(encode(text)) + b") Tj")
		self._op("ET Q")

	def stream(self) -> bytes:
		return b"\n".join(self.ops)


def build_pdf(pages: list[dict], info: dict | None = None) -> bytes:
	"""Write a PDF. Each page: {"mediabox": (x0, y0, x1, y1), "content": bytes}.

	Content is compressed; fonts are the standard ones, so nothing is embedded.
	"""
	objects: list[bytes] = []

	def add(body: bytes) -> int:
		objects.append(body)
		return len(objects)

	catalog = add(b"")  # filled in below
	pages_obj = add(b"")
	font_ids = {}
	for key, base in FONTS.items():
		font_ids[key] = add(
			f"<< /Type /Font /Subtype /Type1 /BaseFont /{base} /Encoding /WinAnsiEncoding >>".encode()
		)
	gs = add(b"<< /Type /ExtGState /ca 0.16 /CA 0.16 >>")
	fonts = " ".join(f"/{k} {v} 0 R" for k, v in font_ids.items())
	resources = f"<< /Font << {fonts} >> /ExtGState << /GS1 {gs} 0 R >> >>"
	kids = []
	for page in pages:
		data = zlib.compress(page.get("content") or b"")
		stream = add(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(data) + data + b"\nendstream")
		box = " ".join(_n(v) for v in page.get("mediabox") or (0, 0, *A4))
		kids.append(
			add(
				f"<< /Type /Page /Parent {pages_obj} 0 R /MediaBox [{box}] /Resources {resources} /Contents {stream} 0 R >>".encode()
			)
		)
	objects[pages_obj - 1] = (
		f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>".encode()
	)
	objects[catalog - 1] = f"<< /Type /Catalog /Pages {pages_obj} 0 R >>".encode()
	info_id = None
	if info:
		entries = b" ".join(b"/" + k.encode() + b" (" + escape(encode(v)) + b")" for k, v in info.items())
		info_id = add(b"<< " + entries + b" >>")

	out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
	offsets = []
	for number, body in enumerate(objects, start=1):
		offsets.append(len(out))
		out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
	xref = len(out)
	out += f"xref\n0 {len(objects) + 1}\n".encode()
	out += b"0000000000 65535 f \n"
	for offset in offsets:
		out += f"{offset:010d} 00000 n \n".encode()
	trailer = f"<< /Size {len(objects) + 1} /Root {catalog} 0 R"
	if info_id:
		trailer += f" /Info {info_id} 0 R"
	out += f"trailer\n{trailer} >>\nstartxref\n{xref}\n%%EOF\n".encode()
	return bytes(out)


# ------------------------------------------------------------------ overlays


def overlay_pdf(mediabox: tuple, rotate: int, draw) -> bytes:
	"""A one-page PDF to merge onto an existing page.

	`draw(canvas)` draws in display space (the page as the reader sees it, origin bottom
	left); the result is transformed so it lands upright on pages with /Rotate.
	"""
	width, height = page_box(mediabox, rotate)
	canvas = Canvas(width, height)
	draw(canvas)
	a, b, c, d, e, f = display_matrix(mediabox, rotate)
	content = f"q {_n(a)} {_n(b)} {_n(c)} {_n(d)} {_n(e)} {_n(f)} cm\n".encode() + canvas.stream() + b"\nQ"
	return build_pdf([{"mediabox": tuple(mediabox), "content": content}])


def initials_of(name: str) -> str:
	parts = [p for p in str(name or "").replace("-", " ").split() if p[:1].isalpha()]
	return "".join(p[0].upper() for p in parts[:3]) or "?"


def draw_field(canvas: Canvas, field: dict, rect: tuple, signer: dict):
	"""Draw one placed field for a signer: Signature, Initials, Full Name or Date Signed."""
	x, y, w, h = rect
	kind = field.get("kind") or "Signature"
	ink = (0.05, 0.1, 0.45)
	if kind == "Signature":
		caption = f"{signer.get('name') or ''}  {signer.get('signed_at') or ''}".strip()
		caption_h = min(9.0, h * 0.24)
		sig_h = h - caption_h - 1
		if signer.get("strokes"):
			canvas.signature(signer["strokes"], x, y + caption_h + 1, w, sig_h, ink)
		else:
			canvas.typed(signer.get("typed") or signer.get("name") or "", x, y + caption_h + 1, w, sig_h, ink)
		canvas.line(x, y + caption_h, x + w, y + caption_h, 0.4, (0.6, 0.62, 0.7))
		size = fit_size(caption, "F1", w, caption_h * 0.8, 3)
		canvas.text(x, y + (caption_h - size) / 2 + 1, caption, size, "F1", (0.35, 0.36, 0.42))
	elif kind == "Initials":
		canvas.typed(initials_of(signer.get("name")), x, y, w, h, ink)
	elif kind == "Full Name":
		size = fit_size(signer.get("name") or "", "F1", w, h * 0.7)
		canvas.text(x, y + (h - size * 0.7) / 2, signer.get("name") or "", size, "F1", (0, 0, 0))
	elif kind == "Date Signed":
		value = str(signer.get("signed_date") or signer.get("signed_at") or "")
		size = fit_size(value, "F1", w, h * 0.7)
		canvas.text(x, y + (h - size * 0.7) / 2, value, size, "F1", (0, 0, 0))


# ------------------------------------------------------------------ certificate

MARGIN = 48
GREY = (0.42, 0.44, 0.5)
INDIGO = (0.26, 0.22, 0.79)


class Flow:
	"""Top-down layout over several A4 pages."""

	def __init__(self, title: str):
		self.title = title
		self.pages: list[Canvas] = []
		self.new_page()

	def new_page(self):
		self.canvas = Canvas(*A4)
		self.pages.append(self.canvas)
		self.y = A4[1] - MARGIN - 34

	@property
	def width(self) -> float:
		return A4[0] - 2 * MARGIN

	def need(self, height: float):
		if self.y - height < MARGIN + 24:
			self.new_page()

	def heading(self, text: str):
		self.need(34)
		self.y -= 10
		self.canvas.text(MARGIN, self.y, text, 12, "F2", INDIGO)
		self.y -= 6
		self.canvas.line(MARGIN, self.y, MARGIN + self.width, self.y, 0.6, (0.82, 0.84, 0.95))
		self.y -= 14

	def para(self, text: str, size: float = 9.5, font: str = "F1", rgb=(0, 0, 0), indent: float = 0):
		for line in wrap(text, font, size, self.width - indent):
			self.need(size + 4)
			self.canvas.text(MARGIN + indent, self.y, line, size, font, rgb)
			self.y -= size + 3.5

	def pairs(self, rows: list[tuple[str, str]], label_width: float = 130, size: float = 9):
		for label, value in rows:
			lines = wrap(value, "F4" if _looks_like_hash(value) else "F1", size, self.width - label_width)
			self.need((size + 3.5) * len(lines))
			self.canvas.text(MARGIN, self.y, label, size, "F2", GREY)
			for line in lines:
				font = "F4" if _looks_like_hash(value) else "F1"
				self.canvas.text(MARGIN + label_width, self.y, line, size, font)
				self.y -= size + 3.5
			self.y -= 1.5

	def table(self, columns: list[tuple[str, float]], rows: list[list[str]], size: float = 8):
		"""columns: (heading, share of the width)."""
		widths = [self.width * share for _h, share in columns]

		def header():
			self.need(size + 10)
			x = MARGIN
			for (heading, _s), w in zip(columns, widths, strict=False):
				self.canvas.text(x, self.y, heading, size, "F2", GREY)
				x += w
			self.y -= 4
			self.canvas.line(MARGIN, self.y, MARGIN + self.width, self.y, 0.5)
			self.y -= size + 4

		header()
		for row in rows:
			cells = [wrap(value, "F1", size, w - 6) for value, w in zip(row, widths, strict=False)]
			height = max(len(c) for c in cells) * (size + 2.5) + 3
			if self.y - height < MARGIN + 24:
				self.new_page()
				header()
			x = MARGIN
			for lines, w in zip(cells, widths, strict=False):
				yy = self.y
				for line in lines:
					self.canvas.text(x, yy, line, size)
					yy -= size + 2.5
				x += w
			self.y -= height
			self.canvas.line(MARGIN, self.y + size, MARGIN + self.width, self.y + size, 0.3, (0.9, 0.9, 0.92))

	def signer_block(self, signer: dict):
		box_h = 64
		self.need(box_h + 12)
		top = self.y + 8
		self.canvas.rect(MARGIN, top - box_h, self.width, box_h, stroke=(0.85, 0.86, 0.92), width=0.6)
		sig_w = 170
		if signer.get("status") == "Signed":
			if signer.get("strokes"):
				self.canvas.signature(signer["strokes"], MARGIN + 10, top - box_h + 14, sig_w, box_h - 22)
			else:
				self.canvas.typed(
					signer.get("typed") or signer.get("name") or "",
					MARGIN + 10,
					top - box_h + 14,
					sig_w,
					box_h - 22,
				)
			self.canvas.line(
				MARGIN + 10, top - box_h + 13, MARGIN + 10 + sig_w, top - box_h + 13, 0.4, (0.6, 0.62, 0.7)
			)
		else:
			self.canvas.text(
				MARGIN + 14, top - box_h / 2, signer.get("status") or "", 11, "F2", (0.7, 0.2, 0.2)
			)
		x = MARGIN + sig_w + 26
		yy = top - 14
		self.canvas.text(x, yy, f"{signer.get('name') or ''}  ({signer.get('role') or 'Signer'})", 10, "F2")
		for line in (
			signer.get("email") or "",
			f"Signed: {signer.get('signed_at') or '-'}   IP: {signer.get('ip') or '-'}",
			f"Verified by: {signer.get('method') or '-'}",
			f"Signature: {signer.get('signature_type') or '-'}   Consent: {signer.get('consented_at') or '-'}",
		):
			yy -= 11.5
			self.canvas.text(x, yy, line, 8, "F1", GREY)
		self.y = top - box_h - 12

	def finish(self, footer_left: str, footer_right_url: str = "") -> list[Canvas]:
		total = len(self.pages)
		for number, canvas in enumerate(self.pages, start=1):
			canvas.rect(0, A4[1] - 8, A4[0], 8, fill=INDIGO)
			canvas.text(MARGIN, A4[1] - MARGIN, self.title, 16, "F2")
			canvas.text_right(A4[0] - MARGIN, A4[1] - MARGIN, f"Page {number} of {total}", 8, "F1", GREY)
			canvas.line(MARGIN, MARGIN, A4[0] - MARGIN, MARGIN, 0.5)
			canvas.text(MARGIN, MARGIN - 12, footer_left, 7.5, "F1", GREY)
			if footer_right_url:
				canvas.text_right(A4[0] - MARGIN, MARGIN - 12, footer_right_url, 7.5, "F1", GREY)
		return self.pages


def _looks_like_hash(value) -> bool:
	value = str(value or "")
	return len(value) >= 40 and all(ch in "0123456789abcdef" for ch in value.lower())


def certificate_pdf(data: dict) -> bytes:
	"""The Certificate of Completion: envelope, document fingerprint, signers and the audit trail."""
	flow = Flow(data.get("heading") or "Certificate of Completion")
	flow.para(
		f"{data.get('brand') or 'DocuFlow'} certifies that the document below was signed electronically "
		"by the people listed, in the order and at the times shown. Every event in the audit trail is "
		"chained by SHA-256 hashes, so a change to any entry would be detected.",
		9,
		"F1",
		GREY,
	)
	flow.y -= 4
	flow.heading("Envelope")
	flow.pairs(
		[
			("Title", data.get("title") or ""),
			("Envelope", data.get("name") or ""),
			("Verification code", data.get("code") or ""),
			("Sent by", data.get("sender") or ""),
			("Sent", data.get("sent_on") or ""),
			("Completed", data.get("completed_on") or ""),
			("Status", data.get("status") or ""),
		]
	)
	flow.heading("Document")
	flow.pairs(
		[
			("File", data.get("file_name") or ""),
			("Pages", str(data.get("page_count") or "")),
			("Original SHA-256", data.get("source_hash") or ""),
		]
	)
	flow.heading("Signers")
	for signer in data.get("signers") or []:
		flow.signer_block(signer)
	events = data.get("events") or []
	if events:
		flow.heading("Audit trail")
		flow.table(
			[("Time (UTC)", 0.2), ("Event", 0.16), ("By", 0.3), ("IP address", 0.14), ("Detail", 0.2)],
			[
				[
					e.get("at") or "",
					e.get("event") or "",
					e.get("who") or "",
					e.get("ip") or "",
					e.get("detail") or "",
				]
				for e in events
			],
		)
		flow.y -= 6
		flow.pairs(
			[
				("Audit chain", "intact" if data.get("chain_ok", True) else "BROKEN"),
				("Last event hash", data.get("chain_hash") or ""),
			]
		)
	if data.get("verify_url"):
		flow.heading("Verify")
		flow.para(
			f"Check this copy at {data['verify_url']} with the code {data.get('code') or ''}. "
			"The page compares the fingerprint of your file with the one recorded at completion.",
			9,
		)
	pages = flow.finish(
		f"{data.get('brand') or 'DocuFlow'} · {data.get('code') or ''}", data.get("verify_url") or ""
	)
	return build_pdf(
		[{"mediabox": (0, 0, *A4), "content": page.stream()} for page in pages],
		info={"Title": f"Certificate of Completion - {data.get('title') or ''}", "Producer": "DocuFlow"},
	)


def text_document_pdf(title: str, sections: list[tuple[str, str]], footer: str = "") -> bytes:
	"""A plain A4 document (title, headed sections). Used for demo documents."""
	flow = Flow(title)
	for heading, body in sections:
		if heading:
			flow.heading(heading)
		flow.para(body, 10)
		flow.y -= 6
	pages = flow.finish(footer)
	return build_pdf(
		[{"mediabox": (0, 0, *A4), "content": page.stream()} for page in pages], info={"Title": title}
	)


def corner_points(mediabox: tuple, rotate: int) -> list[tuple[float, float]]:
	"""Where the display-space corners land in user space (used by tests and debugging)."""
	width, height = page_box(mediabox, rotate)
	m = display_matrix(mediabox, rotate)
	return [apply_matrix(m, u, v) for u, v in ((0, 0), (width, 0), (width, height), (0, height))]
