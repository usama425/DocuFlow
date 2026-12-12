"""Assemble the signed PDF: signatures stamped where they were placed, then the certificate."""

import json

import frappe
from frappe.utils import format_datetime, get_fullname, get_url

from docu_flow.utils import calculations as calc
from docu_flow.utils import pdfgen
from docu_flow.utils.files import file_name_of, read_file, stamp_pdf
from docu_flow.utils.settings import brand_name


def _when(value) -> str:
	if not value:
		return ""
	try:
		from frappe.utils import get_system_timezone

		zone = get_system_timezone()
	except Exception:
		zone = ""
	return f"{format_datetime(value, 'yyyy-MM-dd HH:mm:ss')} {zone}".strip()


def signer_view(signer) -> dict:
	strokes = None
	if signer.signature_type == "Drawn" and signer.signature_data:
		try:
			strokes = json.loads(signer.signature_data)
		except ValueError:
			strokes = None
	return {
		"name": signer.signer_name,
		"email": signer.email,
		"role": signer.role,
		"status": signer.status,
		"strokes": strokes,
		"typed": signer.typed_name,
		"signed_at": _when(signer.signed_at),
		"signed_date": str(signer.signed_at.date()) if signer.signed_at else "",
		"ip": signer.ip_address,
		"method": signer.verification_method,
		"signature_type": signer.signature_type,
		"consented_at": _when(signer.consented_at),
	}


def field_box(field, width: float, height: float) -> tuple:
	if (field.position or "Bottom Right") == "Custom":
		box = (field.x_pct, field.y_pct, field.width_pct or 30, field.height_pct or 8)
	else:
		box = calc.PRESETS.get(field.position, calc.PRESETS["Bottom Right"])
	return calc.field_rect((width, height), *box)


def page_draws(request, page_count: int) -> dict:
	"""{page index: draw(canvas)} for every placed field of a signer who signed."""
	signers = {s.email.lower(): signer_view(s) for s in request.signers if s.status == "Signed"}
	by_page: dict[int, list] = {}
	for field in request.fields:
		signer = signers.get((field.signer_email or "").lower())
		if signer:
			by_page.setdefault(calc.page_index(field.page, page_count), []).append((field, signer))

	def make(items):
		def draw(canvas):
			for field, signer in items:
				pdfgen.draw_field(
					canvas, field.as_dict(), field_box(field, canvas.width, canvas.height), signer
				)

		return draw

	return {index: make(items) for index, items in by_page.items()}


def certificate_data(request, events: list[dict]) -> dict:
	from docu_flow.utils.signing import chain_status

	ok, _bad = chain_status(request.name)
	return {
		"brand": brand_name(),
		"title": request.title,
		"name": request.name,
		"code": request.verification_code,
		"sender": f"{get_fullname(request.sender)} ({request.sender})" if request.sender else "",
		"sent_on": _when(request.sent_on),
		"completed_on": _when(request.completed_on),
		"status": request.status,
		"file_name": file_name_of(request.source_file),
		"page_count": request.page_count,
		"source_hash": request.source_hash,
		"signers": [signer_view(s) for s in request.signers if s.role != "CC"],
		"events": [
			{
				"at": _when(e["at"]),
				"event": e["event"],
				"who": e.get("signer_email") or "",
				"ip": e.get("ip_address") or "",
				"detail": e.get("detail") or "",
			}
			for e in events
		],
		"chain_ok": ok,
		"chain_hash": request.last_event_hash,
		"verify_url": get_url("/verify"),
	}


def build(request) -> bytes:
	from docu_flow.utils.signing import events_of

	content = read_file(request.source_file)
	if calc.sha256_hex(content) != request.source_hash:
		frappe.throw(frappe._("The PDF changed after it was sent for signature; it cannot be completed."))
	certificate = pdfgen.certificate_pdf(certificate_data(request, events_of(request.name)))
	return stamp_pdf(
		content,
		page_draws(request, int(request.page_count or 0) or 1),
		append=certificate,
		metadata={"DocuFlowCode": request.verification_code, "DocuFlowEnvelope": request.name},
	)
