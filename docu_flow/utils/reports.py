"""Small helpers shared by the DocuFlow script reports."""

from frappe import _

from docu_flow.utils import access


def col(
	label: str, fieldname: str, fieldtype: str = "Data", width: int = 120, options: str | None = None
) -> dict:
	column = {"label": _(label), "fieldname": fieldname, "fieldtype": fieldtype, "width": width}
	if options:
		column["options"] = options
	return column


def doc_permission(alias: str = "d") -> str:
	"""' and <condition>' limiting rows to documents the user may read ('' for managers and auditors)."""
	cond = access.document_condition(table=alias)
	return f" and {cond}" if cond else ""
