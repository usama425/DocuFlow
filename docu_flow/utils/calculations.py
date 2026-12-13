"""Pure DocuFlow logic: no database, no Frappe imports, so every rule here is unit tested.

Versions, folder access, approval outcomes, delegation, signing order, one-time codes,
verification codes, the audit hash chain, review and retention dates, search ranking,
signature placement on PDF pages and signature stroke clean-up.
"""

from __future__ import annotations

import calendar
import hashlib
import hmac
import itertools
import json
import re
from datetime import date, datetime, timedelta

# ------------------------------------------------------------------ versions


def parse_version(label: str) -> tuple[int, int]:
	"""'2.10' → (2, 10). Anything unreadable counts as 0.0."""
	match = re.match(r"^\s*v?(\d+)(?:\.(\d+))?", str(label or ""))
	if not match:
		return (0, 0)
	return (int(match.group(1)), int(match.group(2) or 0))


def format_version(major: int, minor: int) -> str:
	return f"{major}.{minor}"


def next_version(current: str | None, major: bool = False, draft: bool = False) -> str:
	"""The label after `current`.

	The first version is 1.0 (or 0.1 while it is a draft); a minor change adds 0.1
	(1.9 → 1.10, not 2.0) and a major change goes to the next whole number.
	"""
	if not current:
		return "0.1" if draft else "1.0"
	ma, mi = parse_version(current)
	if major:
		return format_version(ma + 1, 0)
	return format_version(ma, mi + 1)


def version_key(label: str) -> tuple[int, int]:
	"""Sort key so that 1.10 comes after 1.9."""
	return parse_version(label)


def bump_to_release(current: str) -> str:
	"""A draft line (0.x) becomes 1.0 when first released; released versions keep their label."""
	ma, _mi = parse_version(current)
	return "1.0" if ma == 0 else current


# ------------------------------------------------------------------ access

NONE, READ, WRITE, MANAGE = 0, 1, 2, 3
LEVELS = {"None": NONE, "Read": READ, "Write": WRITE, "Manage": MANAGE}
LEVEL_NAMES = {v: k for k, v in LEVELS.items()}


def level_of(name: str | None) -> int:
	return LEVELS.get(name or "None", NONE)


def rule_matches(rule: dict, user: str, roles: set[str]) -> bool:
	applies_to = rule.get("applies_to") or "User"
	if applies_to == "Everyone":
		return True
	if applies_to == "User":
		return bool(rule.get("user")) and rule.get("user") == user
	if applies_to == "Role":
		return bool(rule.get("role")) and rule.get("role") in roles
	return False


def folder_access(chain: list[dict], user: str, roles: set[str]) -> int:
	"""Access level a user has in a folder.

	`chain` lists the folder first, then its parent, up to the root. Each item has
	`rules` (applies_to/user/role/access), `owner_user` and `inherit` (take the parent's
	rules too). Rules add up: the highest matching level wins. A folder that stops
	inheritance cuts the walk after itself. The folder owner always manages it.
	"""
	best = NONE
	for folder in chain:
		if folder.get("owner_user") and folder.get("owner_user") == user:
			best = MANAGE
		for rule in folder.get("rules") or []:
			if rule_matches(rule, user, roles):
				best = max(best, level_of(rule.get("access")))
		if not folder.get("inherit", True):
			break
	return best


def document_access(
	folder_level: int,
	*,
	is_owner: bool = False,
	confidentiality: str = "Internal",
	extra_read: bool = False,
) -> int:
	"""Access to one document from its folder level.

	The document owner manages it. Restricted documents need Write on the folder to be
	seen at all. `extra_read` covers people asked to approve, sign or acknowledge it.
	"""
	if is_owner:
		return MANAGE
	level = folder_level
	if confidentiality == "Restricted" and level < WRITE:
		level = NONE
	if extra_read:
		level = max(level, READ)
	return level


# ------------------------------------------------------------------ approvals

APPROVE, REJECT, CHANGES = "Approve", "Reject", "Request Changes"


def step_outcome(mode: str, approvers: list[str], decisions: dict[str, str], min_approvals: int = 1) -> str:
	"""Result of one approval step so far: Pending, Approved, Rejected or Changes Requested.

	mode: "Any" (first approval wins), "All" (everybody) or "Minimum" (at least
	`min_approvals`). A rejection ends the step at once; so does a request for changes.
	A Minimum step also fails when the remaining approvers can no longer reach the quorum.
	"""
	approvers = list(dict.fromkeys(a for a in approvers if a))
	relevant = {u: d for u, d in decisions.items() if u in approvers}
	if any(d == REJECT for d in relevant.values()):
		return "Rejected"
	if any(d == CHANGES for d in relevant.values()):
		return "Changes Requested"
	approved = sum(1 for d in relevant.values() if d == APPROVE)
	if not approvers:
		return "Approved"
	if mode == "Any":
		needed = 1
	elif mode == "Minimum":
		needed = max(1, min(int(min_approvals or 1), len(approvers)))
	else:
		needed = len(approvers)
	if approved >= needed:
		return "Approved"
	return "Pending"


def resolve_delegate(user: str, delegations: list[dict], on: date, depth: int = 5) -> str:
	"""Who acts for `user` on a date, following chains (A → B → C) but never looping."""
	seen = {user}
	current = user
	for _i in range(depth):
		nxt = None
		for d in delegations:
			if d.get("user") != current or not d.get("delegate"):
				continue
			start, end = _d(d.get("from_date")), _d(d.get("to_date"))
			if (start is None or start <= on) and (end is None or on <= end):
				nxt = d["delegate"]
				break
		if not nxt or nxt in seen:
			break
		seen.add(nxt)
		current = nxt
	return current


def add_business_days(start: date, days: int, holidays: set[date] | None = None) -> date:
	"""`days` working days after `start`, skipping weekends and holidays (0 → start)."""
	holidays = holidays or set()
	current = start
	left = int(days or 0)
	while left > 0:
		current += timedelta(days=1)
		if current.weekday() < 5 and current not in holidays:
			left -= 1
	return current


def turnaround_hours(start: datetime | None, end: datetime | None) -> float | None:
	if not start or not end:
		return None
	return round((end - start).total_seconds() / 3600, 2)


# ------------------------------------------------------------------ signing order

SIGNING_ROLES = ("Signer", "Approver", "Witness")


def is_signing(signer: dict) -> bool:
	return (signer.get("role") or "Signer") in SIGNING_ROLES


def current_group(signers: list[dict]) -> list[int]:
	"""Indexes of the signers whose turn it is: the lowest signing order still unsigned.

	Signers with the same order sign in parallel. Carbon copies never wait.
	"""
	open_orders = [
		int(s.get("signing_order") or 1)
		for s in signers
		if is_signing(s) and s.get("status") not in ("Signed", "Declined")
	]
	if not open_orders:
		return []
	order = min(open_orders)
	return [
		i
		for i, s in enumerate(signers)
		if is_signing(s) and int(s.get("signing_order") or 1) == order and s.get("status") != "Signed"
	]


def envelope_status(signers: list[dict], current: str = "Sent") -> str:
	"""Draft / Sent / Partially Signed / Completed / Declined from the signer rows."""
	if current in ("Draft", "Voided", "Expired"):
		return current
	signing = [s for s in signers if is_signing(s)]
	if any(s.get("status") == "Declined" for s in signing):
		return "Declined"
	if signing and all(s.get("status") == "Signed" for s in signing):
		return "Completed"
	if any(s.get("status") == "Signed" for s in signing):
		return "Partially Signed"
	return "Sent"


# ------------------------------------------------------------------ secrets


def sha256_hex(data: bytes | str) -> str:
	if isinstance(data, str):
		data = data.encode()
	return hashlib.sha256(data).hexdigest()


def hash_token(token: str) -> str:
	"""Tokens in links are stored only as hashes, so a database leak does not leak links."""
	return sha256_hex("docuflow:" + (token or ""))


def otp_hash(salt: str, code: str) -> str:
	return sha256_hex(f"{salt}:{(code or '').strip()}")


def check_otp(
	stored_hash: str | None,
	salt: str,
	code: str,
	expires_at: datetime | None,
	now: datetime,
	attempts: int,
	max_attempts: int = 5,
) -> str:
	"""ok / expired / locked / wrong / missing for a one-time code."""
	if not stored_hash or not expires_at:
		return "missing"
	if attempts >= max_attempts:
		return "locked"
	if now > expires_at:
		return "expired"
	if hmac.compare_digest(stored_hash, otp_hash(salt, code)):
		return "ok"
	return "wrong"


CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def _check_char(body: str) -> str:
	total = 0
	for i, ch in enumerate(reversed(body)):
		value = CROCKFORD.index(ch)
		total += value * (i + 2)
	return CROCKFORD[(32 - total % 32) % 32]


def make_code(random_bytes: bytes, length: int = 11) -> str:
	"""A readable verification code like DF-7KQ2-9XWM-B4T plus a check character.

	Crockford base 32 (no I, L, O, U), so codes survive being read aloud or typed.
	"""
	number = int.from_bytes(random_bytes, "big")
	body = ""
	for _i in range(length):
		body += CROCKFORD[number % 32]
		number //= 32
	body += _check_char(body)
	groups = [body[i : i + 4] for i in range(0, len(body), 4)]
	return "DF-" + "-".join(groups)


def normalize_code(code: str) -> str:
	code = re.sub(r"^\s*DF[\s\-_:]+", "", (code or "").upper())
	code = re.sub(r"[^0-9A-Z]", "", code)
	if len(code) == 14 and code.startswith("DF"):
		code = code[2:]
	return code.translate(str.maketrans({"O": "0", "I": "1", "L": "1"}))


def valid_code(code: str) -> bool:
	body = normalize_code(code)
	if len(body) < 4 or any(ch not in CROCKFORD for ch in body):
		return False
	return _check_char(body[:-1]) == body[-1]


def pretty_code(code: str) -> str:
	body = normalize_code(code)
	return "DF-" + "-".join(body[i : i + 4] for i in range(0, len(body), 4))


# ------------------------------------------------------------------ audit chain

CHAIN_FIELDS = ("request", "event", "signer_email", "at", "ip_address", "detail")


def event_payload(event: dict) -> str:
	parts = {}
	for key in CHAIN_FIELDS:
		value = event.get(key)
		if isinstance(value, datetime):
			value = value.replace(microsecond=0).isoformat(sep=" ")
		parts[key] = "" if value is None else str(value)
	return json.dumps(parts, sort_keys=True, separators=(",", ":"))


def chain_hash(prev_hash: str | None, event: dict) -> str:
	"""Each audit event hashes the previous hash plus its own fields: edit one, break all after."""
	return sha256_hex((prev_hash or "") + "|" + event_payload(event))


def verify_chain(events: list[dict]) -> tuple[bool, int | None]:
	"""(True, None) when every event's hash is right, else (False, index of the first bad one)."""
	prev = ""
	for i, event in enumerate(events):
		if (event.get("prev_hash") or "") != prev or event.get("hash") != chain_hash(prev, event):
			return False, i
		prev = event["hash"]
	return True, None


# ------------------------------------------------------------------ dates


def _d(value) -> date | None:
	if value in (None, ""):
		return None
	if isinstance(value, datetime):
		return value.date()
	if isinstance(value, date):
		return value
	return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()


def add_months(start: date, months: int) -> date:
	"""Same day `months` later, clamped to the month end (31 Jan + 1 → 28/29 Feb)."""
	start = _d(start)
	index = start.month - 1 + int(months)
	year, month = start.year + index // 12, index % 12 + 1
	return date(year, month, min(start.day, calendar.monthrange(year, month)[1]))


def review_due(effective: date | None, cycle_months: int) -> date | None:
	if not effective or not cycle_months:
		return None
	return add_months(_d(effective), cycle_months)


def review_state(due: date | None, today: date, warn_days: int = 30) -> str:
	"""Not Scheduled / OK / Due Soon / Overdue."""
	due = _d(due)
	if not due:
		return "Not Scheduled"
	if due < today:
		return "Overdue"
	if (due - today).days <= warn_days:
		return "Due Soon"
	return "OK"


def disposal_date(trigger_date: date | None, years: int, months: int = 0) -> date | None:
	"""When a record may be disposed of: retention starts at the trigger date."""
	if not trigger_date or (not years and not months):
		return None
	return add_months(_d(trigger_date), int(years or 0) * 12 + int(months or 0))


def retention_trigger(policy_trigger: str, doc: dict) -> date | None:
	"""The date retention counts from: creation, publication, obsolescence or the last change."""
	field = {
		"Created": "creation",
		"Published": "effective_date",
		"Made Obsolete": "obsolete_on",
		"Last Modified": "modified",
	}.get(policy_trigger or "Made Obsolete", "obsolete_on")
	return _d(doc.get(field))


def disposal_state(due: date | None, today: date, legal_hold: bool = False) -> str:
	if legal_hold:
		return "On Legal Hold"
	due = _d(due)
	if not due:
		return "Keep"
	return "Due" if due <= today else "Keep"


# ------------------------------------------------------------------ search

WORD = re.compile(r"[\w\-]+", re.UNICODE)


def terms_of(query: str) -> list[str]:
	return [t.lower() for t in WORD.findall(query or "") if len(t) > 1][:8]


def rank(query: str, fields: dict) -> float:
	"""Relevance of one document for a query.

	Every term must appear somewhere (AND). Matches in the number or title weigh most,
	then tags and metadata, then the extracted text; a whole-phrase title match is a bonus.
	"""
	terms = terms_of(query)
	if not terms:
		return 0.0
	weights = {"number": 8, "title": 6, "tags": 4, "metadata": 3, "description": 2, "content": 1}
	text = {k: (fields.get(k) or "").lower() for k in weights}
	score = 0.0
	for term in terms:
		hit = 0.0
		for key, weight in weights.items():
			if term in text[key]:
				count = text[key].count(term)
				hit += weight * (1 + min(count, 10) / 10 if key == "content" else 1)
		if not hit:
			return 0.0
		score += hit
	phrase = " ".join(terms)
	if len(terms) > 1 and phrase in text["title"]:
		score += 5
	if text["number"] and text["number"] == (query or "").strip().lower():
		score += 20
	return round(score, 2)


def snippet(text: str, query: str, width: int = 160) -> str:
	"""A slice of `text` around the first matching term, with ellipses."""
	text = re.sub(r"\s+", " ", text or "").strip()
	if not text:
		return ""
	lower = text.lower()
	positions = [lower.find(t) for t in terms_of(query) if lower.find(t) >= 0]
	if not positions:
		return text[:width] + ("…" if len(text) > width else "")
	start = max(0, min(positions) - width // 3)
	end = min(len(text), start + width)
	return ("…" if start else "") + text[start:end] + ("…" if end < len(text) else "")


# ------------------------------------------------------------------ files

MAGIC = [
	(b"%PDF-", "pdf"),
	(b"\x89PNG\r\n\x1a\n", "png"),
	(b"\xff\xd8\xff", "jpg"),
	(b"GIF8", "gif"),
	(b"PK\x03\x04", "zip"),
	(b"\xd0\xcf\x11\xe0", "ole"),
]
ZIP_KINDS = {"docx", "xlsx", "pptx", "odt", "ods", "odp", "zip"}
OLE_KINDS = {"doc", "xls", "ppt", "msg"}
TEXT_KINDS = {"txt", "md", "csv", "json", "xml", "html", "htm", "log"}


def extension_of(file_name: str) -> str:
	name = (file_name or "").rsplit("/", 1)[-1]
	return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def sniff(content: bytes) -> str:
	head = content[:16] if content else b""
	for magic, kind in MAGIC:
		if head.startswith(magic):
			return kind
	try:
		content[:2048].decode("utf-8")
	except (UnicodeDecodeError, AttributeError):
		return "binary"
	else:
		return "text"


def content_matches_extension(file_name: str, content: bytes) -> bool:
	"""Refuse renamed files: a .pdf must start like a PDF, a .docx must be a zip, and so on."""
	ext = extension_of(file_name)
	kind = sniff(content)
	if ext == "pdf":
		return kind == "pdf"
	if ext in ("png", "gif"):
		return kind == ext
	if ext in ("jpg", "jpeg"):
		return kind == "jpg"
	if ext in ZIP_KINDS:
		return kind == "zip"
	if ext in OLE_KINDS:
		return kind == "ole"
	if ext in TEXT_KINDS:
		return kind == "text"
	return True


def allowed_extension(file_name: str, allowed: str | None) -> bool:
	"""`allowed` is a comma or space separated list ("pdf, docx"); empty allows everything."""
	wanted = {e.strip().lstrip(".").lower() for e in re.split(r"[,\s]+", allowed or "") if e.strip()}
	return not wanted or extension_of(file_name) in wanted


# ------------------------------------------------------------------ placement


def page_box(mediabox: tuple[float, float, float, float], rotate: int = 0) -> tuple[float, float]:
	"""Width and height of the page as the reader sees it."""
	x0, y0, x1, y1 = mediabox
	width, height = abs(x1 - x0), abs(y1 - y0)
	return (height, width) if int(rotate or 0) % 180 else (width, height)


def display_matrix(mediabox: tuple[float, float, float, float], rotate: int = 0) -> tuple:
	"""PDF matrix (a b c d e f) from display space to user space.

	Display space has its origin at the bottom left of the page as shown (after /Rotate),
	so content drawn in it comes out upright whatever the page rotation.
	"""
	x0, y0, x1, y1 = (
		min(mediabox[0], mediabox[2]),
		min(mediabox[1], mediabox[3]),
		max(mediabox[0], mediabox[2]),
		max(mediabox[1], mediabox[3]),
	)
	w, h = x1 - x0, y1 - y0
	rotate = int(rotate or 0) % 360
	if rotate == 90:
		return (0, 1, -1, 0, x0 + w, y0)
	if rotate == 180:
		return (-1, 0, 0, -1, x0 + w, y0 + h)
	if rotate == 270:
		return (0, -1, 1, 0, x0, y0 + h)
	return (1, 0, 0, 1, x0, y0)


def apply_matrix(m: tuple, u: float, v: float) -> tuple[float, float]:
	a, b, c, d, e, f = m
	return (round(a * u + c * v + e, 4), round(b * u + d * v + f, 4))


def field_rect(
	page_size: tuple[float, float], x_pct: float, y_pct: float, w_pct: float, h_pct: float
) -> tuple:
	"""A box given in percent from the top left (as a person places it) → display-space (x, y, w, h)."""
	pw, ph = page_size
	x_pct = min(max(float(x_pct or 0), 0), 100)
	y_pct = min(max(float(y_pct or 0), 0), 100)
	w = pw * min(max(float(w_pct or 25), 1), 100 - x_pct) / 100
	h = ph * min(max(float(h_pct or 6), 1), 100 - y_pct) / 100
	x = pw * x_pct / 100
	y = ph - ph * y_pct / 100 - h
	return (round(x, 2), round(y, 2), round(w, 2), round(h, 2))


PRESETS = {
	"Bottom Left": (8, 84, 30, 8),
	"Bottom Center": (35, 84, 30, 8),
	"Bottom Right": (62, 84, 30, 8),
	"Top Right": (62, 6, 30, 8),
}


def page_index(page: int | None, page_count: int) -> int:
	"""Page numbers count from 1; 0 or empty means the last page; -1 the one before it."""
	page = int(page or 0)
	if page_count <= 0:
		return 0
	if page <= 0:
		return max(0, page_count - 1 + page)
	return min(page, page_count) - 1


# ------------------------------------------------------------------ signature strokes


def _perp_distance(p, a, b) -> float:
	(x, y), (x1, y1), (x2, y2) = p, a, b
	dx, dy = x2 - x1, y2 - y1
	if dx == 0 and dy == 0:
		return ((x - x1) ** 2 + (y - y1) ** 2) ** 0.5
	t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy)))
	px, py = x1 + t * dx, y1 + t * dy
	return ((x - px) ** 2 + (y - py) ** 2) ** 0.5


def simplify(points: list, epsilon: float = 0.004) -> list:
	"""Ramer-Douglas-Peucker: drop points closer than `epsilon` to the line through their neighbours."""
	if len(points) < 3:
		return list(points)
	stack = [(0, len(points) - 1)]
	keep = {0, len(points) - 1}
	while stack:
		start, end = stack.pop()
		best, index = 0.0, None
		for i in range(start + 1, end):
			dist = _perp_distance(points[i], points[start], points[end])
			if dist > best:
				best, index = dist, i
		if index is not None and best > epsilon:
			keep.add(index)
			stack.append((start, index))
			stack.append((index, end))
	return [points[i] for i in sorted(keep)]


def clean_strokes(raw, max_strokes: int = 60, max_points: int = 4000) -> list[list[list[float]]]:
	"""Validate signature strokes from the browser: points in 0..1, simplified and capped.

	Raises ValueError for anything that is not a list of strokes of [x, y] pairs, or for a
	signature with too little ink to count as one.
	"""
	if isinstance(raw, str):
		raw = json.loads(raw or "[]")
	if not isinstance(raw, list):
		raise ValueError("strokes must be a list")
	strokes = []
	total = 0
	for stroke in raw[:max_strokes]:
		if not isinstance(stroke, list):
			raise ValueError("a stroke must be a list of points")
		points = []
		for point in stroke:
			if not isinstance(point, (list, tuple)) or len(point) < 2:
				raise ValueError("a point must be [x, y]")
			x, y = float(point[0]), float(point[1])
			points.append([round(min(max(x, 0.0), 1.0), 4), round(min(max(y, 0.0), 1.0), 4)])
		points = simplify(points)
		if points:
			strokes.append(points)
			total += len(points)
		if total > max_points:
			break
	if ink_length(strokes) < 0.15:
		raise ValueError("signature too short")
	return strokes


def ink_length(strokes) -> float:
	total = 0.0
	for stroke in strokes or []:
		for (x1, y1), (x2, y2) in itertools.pairwise(stroke):
			total += ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
	return total


def strokes_svg_path(strokes, width: float, height: float) -> str:
	"""SVG path data for strokes scaled into a width x height box (y grows downwards)."""
	parts = []
	for stroke in strokes or []:
		if not stroke:
			continue
		x, y = stroke[0]
		parts.append(f"M{x * width:.1f} {y * height:.1f}")
		if len(stroke) == 1:
			parts.append("l0.1 0.1")
		for x, y in stroke[1:]:
			parts.append(f"L{x * width:.1f} {y * height:.1f}")
	return " ".join(parts)
