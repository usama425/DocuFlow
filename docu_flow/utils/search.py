"""Library search: SQL narrows the candidates, pure ranking orders them."""

import frappe

from docu_flow.utils import access
from docu_flow.utils import calculations as calc


def search(
	query: str,
	folder: str | None = None,
	document_type: str | None = None,
	include_obsolete: int = 0,
	limit: int = 50,
) -> list[dict]:
	terms = calc.terms_of(query)
	if not terms:
		return []
	where, params = [], {}
	for i, term in enumerate(terms):
		key = f"t{i}"
		params[key] = f"%{term}%"
		where.append(
			f"""(d.name like %({key})s or d.title like %({key})s or d.keywords like %({key})s
			or d.description like %({key})s or d.content_text like %({key})s
			or exists (select 1 from `tabDMS Document Metadata` m
				where m.parent = d.name and m.parenttype = 'DMS Document' and m.value like %({key})s))"""
		)
	if not include_obsolete:
		where.append("d.status not in ('Obsolete', 'Archived', 'Disposed')")
	if document_type:
		where.append("d.document_type = %(document_type)s")
		params["document_type"] = document_type
	if folder:
		bounds = frappe.db.get_value("DMS Folder", folder, ["lft", "rgt"], as_dict=True)
		if bounds:
			where.append("f.lft >= %(lft)s and f.rgt <= %(rgt)s")
			params.update(bounds)
	permission = access.document_condition(table="d")
	if permission:
		where.append(permission)
	rows = frappe.db.sql(
		f"""select d.name, d.title, d.document_type, d.status, d.current_version, d.folder,
			f.folder_name, d.keywords, d.description, d.content_text, d.modified,
			(select group_concat(m.value separator ' ') from `tabDMS Document Metadata` m
				where m.parent = d.name and m.parenttype = 'DMS Document') as metadata
		from `tabDMS Document` d
		left join `tabDMS Folder` f on f.name = d.folder
		where {" and ".join(where)}
		order by d.modified desc
		limit 300""",
		params,
		as_dict=True,
	)
	results = []
	for row in rows:
		score = calc.rank(
			query,
			{
				"number": row.name,
				"title": row.title,
				"tags": row.keywords,
				"metadata": row.metadata,
				"description": row.description,
				"content": row.content_text,
			},
		)
		if score <= 0:
			continue
		results.append(
			{
				"name": row.name,
				"title": row.title,
				"document_type": row.document_type,
				"status": row.status,
				"version": row.current_version,
				"folder": row.folder,
				"folder_name": row.folder_name,
				"score": score,
				"snippet": calc.snippet(row.content_text or row.description or "", query),
			}
		)
	results.sort(key=lambda r: (-r["score"], r["title"] or ""))
	return results[:limit]
