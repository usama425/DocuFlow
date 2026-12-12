import frappe
from frappe import _

from docu_flow.utils.settings import brand_name

no_cache = 1


def get_context(context):
	context.no_cache = 1
	context.brand = brand_name()
	context.title = _("Verify a signed document")
	context.code = (frappe.form_dict.code or "")[:40]
	return context
