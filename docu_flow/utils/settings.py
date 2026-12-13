"""DocuFlow Settings, cached for the request, and a few site-wide helpers."""

import frappe
from frappe import _
from frappe.utils import cint, get_url, now_datetime, nowdate

SETTINGS = "DocuFlow Settings"

# Where the desk lives: /desk from Frappe v16, /app before
DESK = "/desk"


def get_settings():
	return frappe.get_cached_doc(SETTINGS)


def setting(fieldname: str, default=None):
	value = get_settings().get(fieldname)
	return default if value in (None, "") else value


def setting_int(fieldname: str, default: int = 0) -> int:
	value = get_settings().get(fieldname)
	return default if value in (None, "") else cint(value)


def desk_url(path: str = "", full: bool = False) -> str:
	"""A link into the desk, e.g. desk_url("dms-document/DOC-0001") → /desk/dms-document/DOC-0001."""
	url = DESK + ("/" + path.lstrip("/") if path else "")
	return get_url(url) if full else url


def form_url(doctype: str, name: str, full: bool = False) -> str:
	return desk_url("{}/{}".format(doctype.lower().replace(" ", "-"), name), full=full)


def settings_link() -> str:
	url = desk_url("docuflow-settings")
	label = _("DocuFlow Settings")
	return f'<a href="{url}">{label}</a>'


def erpnext_installed() -> bool:
	return "erpnext" in frappe.get_installed_apps()


def brand_name() -> str:
	return setting("brand_name") or "DocuFlow"


def today():
	"""Today's date; tests and the demo can move the clock with frappe.flags.docu_flow_today."""
	return frappe.flags.docu_flow_today or nowdate()


def now():
	return frappe.flags.docu_flow_now or now_datetime()


def request_ip() -> str:
	return getattr(frappe.local, "request_ip", None) or ""


def user_agent() -> str:
	request = getattr(frappe.local, "request", None)
	if not request:
		return ""
	return (request.headers.get("User-Agent") or "")[:240]


def keep_writes():
	"""Frappe rolls back GET requests; logging a view or expiring a link must still be saved."""
	if getattr(frappe.local, "request", None):
		frappe.local.flags.commit = True


def _cache() -> dict:
	if not hasattr(frappe.local, "docu_flow_cache"):
		frappe.local.docu_flow_cache = {}
	return frappe.local.docu_flow_cache


def request_cache(key: str) -> dict:
	"""A dict that lives for the current request (or test), for lookups done many times."""
	return _cache().setdefault(key, {})


def clear_cache():
	if hasattr(frappe.local, "docu_flow_cache"):
		del frappe.local.docu_flow_cache
