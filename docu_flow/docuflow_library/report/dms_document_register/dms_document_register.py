import frappe

from docu_flow.utils.reports import col, doc_permission


def execute(filters=None):
	filters = frappe._dict(filters or {})
	where, params = ["1=1"], {}
	for key in ("document_type", "status", "document_owner"):
		if filters.get(key):
			where.append(f"d.{key} = %({key})s")
			params[key] = filters[key]
	if filters.folder:
		bounds = frappe.db.get_value("DMS Folder", filters.folder, ["lft", "rgt"], as_dict=True)
		where.append("f.lft >= %(lft)s and f.rgt <= %(rgt)s")
		params.update(bounds)
	rows = frappe.db.sql(
		f"""select d.name, d.title, d.document_type, f.folder_name, d.status, d.current_version,
			d.document_owner, d.confidentiality, d.effective_date, d.next_review_date, d.file_type, d.legal_hold
		from `tabDMS Document` d left join `tabDMS Folder` f on f.name = d.folder
		where {" and ".join(where)}{doc_permission("d")}
		order by d.document_type, d.name""",
		params,
		as_dict=True,
	)
	columns = [
		col("Document", "name", "Link", 120, "DMS Document"),
		col("Title", "title", "Data", 240),
		col("Type", "document_type", "Link", 120, "DMS Document Type"),
		col("Folder", "folder_name", "Data", 140),
		col("Status", "status", "Data", 100),
		col("Version", "current_version", "Data", 70),
		col("Owner", "document_owner", "Link", 150, "User"),
		col("Confidentiality", "confidentiality", "Data", 110),
		col("Effective", "effective_date", "Date", 100),
		col("Next Review", "next_review_date", "Date", 100),
		col("File", "file_type", "Data", 60),
		col("Legal Hold", "legal_hold", "Check", 80),
	]
	by_status = {}
	for r in rows:
		by_status[r.status] = by_status.get(r.status, 0) + 1
	chart = {
		"data": {
			"labels": list(by_status),
			"datasets": [{"name": "Documents", "values": list(by_status.values())}],
		},
		"type": "donut",
	}
	return columns, rows, None, chart
