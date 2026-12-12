"""Who sees what: folder access rules, document confidentiality and row-level permissions.

Access lives on folders (DMS Folder Access rows) and flows down the tree unless a folder
stops inheriting. Managers manage everything, auditors read everything. Approvers,
internal signers and people asked to acknowledge a document can read it while their
task is open. The same rules drive the desk lists (permission_query_conditions), forms
(has_permission), the library page, search and the reports.
"""

import frappe
from frappe import _

from docu_flow.utils import calculations as calc
from docu_flow.utils.roles import AUDITOR, MANAGER, has_any, roles
from docu_flow.utils.settings import request_cache

READ_PTYPES = {"read", "select", "print", "email", "export", "report", "share"}


def _user(user=None) -> str:
	return user or frappe.session.user


def is_manager(user=None) -> bool:
	user = _user(user)
	return user == "Administrator" or has_any(MANAGER, user=user)


def is_auditor(user=None) -> bool:
	return has_any(AUDITOR, user=_user(user))


# ------------------------------------------------------------------ folders


def _tree() -> dict:
	cache = request_cache("folder_tree")
	if "folders" not in cache:
		folders = frappe.get_all(
			"DMS Folder",
			fields=["name", "parent_dms_folder", "owner_user", "inherit_permissions"],
			limit_page_length=0,
		)
		rules = frappe.get_all(
			"DMS Folder Access",
			filters={"parenttype": "DMS Folder"},
			fields=["parent", "applies_to", "user", "role", "access"],
			limit_page_length=0,
		)
		by_folder = {}
		for rule in rules:
			by_folder.setdefault(rule.parent, []).append(rule)
		cache["folders"] = {
			f.name: {
				"parent": f.parent_dms_folder,
				"owner_user": f.owner_user,
				"inherit": bool(f.inherit_permissions),
				"rules": by_folder.get(f.name, []),
			}
			for f in folders
		}
	return cache["folders"]


def clear_access_cache():
	for key in ("folder_tree", "folder_levels", "extra_documents"):
		request_cache(key).clear()


def chain_of(folder: str) -> list[dict]:
	"""The folder and its ancestors, nearest first (cycles are cut)."""
	tree = _tree()
	chain, seen = [], set()
	while folder and folder in tree and folder not in seen:
		seen.add(folder)
		chain.append(tree[folder])
		folder = tree[folder]["parent"]
	return chain


def ancestors(folder: str) -> list[str]:
	tree = _tree()
	out, seen = [], set()
	folder = tree.get(folder, {}).get("parent")
	while folder and folder in tree and folder not in seen:
		seen.add(folder)
		out.append(folder)
		folder = tree[folder]["parent"]
	return out


def folder_levels(user=None) -> dict[str, int]:
	"""Access level in every folder for a user, computed once per request."""
	user = _user(user)
	cache = request_cache("folder_levels")
	if user not in cache:
		if is_manager(user):
			cache[user] = dict.fromkeys(_tree(), calc.MANAGE)
		else:
			mine = roles(user)
			levels = {name: calc.folder_access(chain_of(name), user, mine) for name in _tree()}
			if is_auditor(user):
				levels = {name: max(level, calc.READ) for name, level in levels.items()}
			cache[user] = levels
	return cache[user]


def folder_level(folder: str | None, user=None) -> int:
	if not folder:
		return calc.MANAGE if is_manager(user) else calc.NONE
	return folder_levels(user).get(folder, calc.NONE)


def folders_with(level: int, user=None) -> list[str]:
	return [name for name, lvl in folder_levels(user).items() if lvl >= level]


def visible_folders(user=None) -> set[str]:
	"""Folders a user can open, plus their ancestors so the tree can be walked down to them."""
	readable = set(folders_with(calc.READ, user))
	out = set(readable)
	for folder in readable:
		out.update(ancestors(folder))
	return out


def require_folder(folder: str, level: int, user=None):
	if folder_level(folder, user) < level:
		frappe.throw(
			_("You need {0} access to the folder {1}.").format(
				_(calc.LEVEL_NAMES[level]), frappe.bold(folder_title(folder))
			),
			frappe.PermissionError,
		)


def folder_title(folder: str) -> str:
	return frappe.db.get_value("DMS Folder", folder, "folder_name") or folder


# ------------------------------------------------------------------ documents


def extra_documents(user=None) -> set[str]:
	"""Documents a user may read because of an open task: approve, sign or acknowledge."""
	user = _user(user)
	cache = request_cache("extra_documents")
	if user in cache:
		return cache[user]
	out = set()
	rows = frappe.db.sql(
		"""select r.document, s.approvers
		from `tabDMS Approval Request Step` s
		join `tabDMS Approval Request` r on r.name = s.parent
		where r.status = 'Pending' and s.status in ('Active', 'Waiting') and s.approvers like %s""",
		("%" + user + "%",),
		as_dict=True,
	)
	out.update(r.document for r in rows if user in (r.approvers or "").splitlines())
	email = frappe.db.get_value("User", user, "email") or user
	out.update(
		frappe.db.sql_list(
			"""select distinct r.document from `tabDMS Signature Request` r
			join `tabDMS Signer` s on s.parent = r.name and s.parenttype = 'DMS Signature Request'
			where r.document is not null and r.document != ''
				and r.status in ('Sent', 'Partially Signed') and (s.user = %s or s.email = %s)""",
			(user, email),
		)
	)
	out.update(
		frappe.get_all("DMS Acknowledgement", filters={"user": user, "status": "Pending"}, pluck="document")
	)
	cache[user] = out
	return out


def document_level(doc, user=None) -> int:
	"""Access level to a DMS Document (a doc or a dict with folder, owner, document_owner...)."""
	user = _user(user)
	if is_manager(user):
		return calc.MANAGE
	level = calc.document_access(
		folder_level(doc.get("folder"), user),
		is_owner=user in (doc.get("owner"), doc.get("document_owner")),
		confidentiality=doc.get("confidentiality") or "Internal",
		extra_read=bool(doc.get("name")) and doc.get("name") in extra_documents(user),
	)
	if is_auditor(user):
		level = max(level, calc.READ)
	return level


def document_level_by_name(name: str, user=None) -> int:
	row = frappe.db.get_value(
		"DMS Document", name, ["name", "folder", "owner", "document_owner", "confidentiality"], as_dict=True
	)
	return document_level(row, user) if row else calc.NONE


def require_document(name: str, level: int, user=None):
	if document_level_by_name(name, user) < level:
		frappe.throw(
			_("You do not have {0} access to {1}.").format(_(calc.LEVEL_NAMES[level]), frappe.bold(name)),
			frappe.PermissionError,
		)


def _in(values) -> str:
	values = [v for v in values if v]
	return "(" + ", ".join(frappe.db.escape(v) for v in values) + ")" if values else "('')"


def document_condition(user=None, table: str = "`tabDMS Document`") -> str:
	"""SQL condition on DMS Document rows a user can read ('' when they read everything)."""
	user = _user(user)
	if is_manager(user) or is_auditor(user):
		return ""
	u = frappe.db.escape(user)
	read = _in(folders_with(calc.READ, user))
	write = _in(folders_with(calc.WRITE, user))
	extra = _in(extra_documents(user))
	return (
		f"({table}.owner = {u} or {table}.document_owner = {u}"
		f" or ({table}.folder in {read} and ifnull({table}.confidentiality, '') != 'Restricted')"
		f" or {table}.folder in {write} or {table}.name in {extra})"
	)


def readable_documents_subquery(user=None) -> str | None:
	cond = document_condition(user)
	if not cond:
		return None
	return f"select `tabDMS Document`.name from `tabDMS Document` where {cond}"


# ------------------------------------------------------------------ permission hooks


def document_query(user=None):
	return document_condition(user)


def document_permission(doc, ptype=None, user=None):
	user = _user(user)
	level = document_level(doc, user)
	if ptype in READ_PTYPES or ptype is None:
		return level >= calc.READ
	if ptype == "create":
		return folder_level(doc.get("folder"), user) >= calc.WRITE or not doc.get("folder")
	if ptype == "delete":
		return level >= calc.MANAGE
	return level >= calc.WRITE and not is_auditor_only(user)


def is_auditor_only(user=None) -> bool:
	return is_auditor(user) and not is_manager(user) and not has_any("DocuFlow User", user=user)


def version_query(user=None):
	sub = readable_documents_subquery(user)
	return f"`tabDMS Document Version`.document in ({sub})" if sub else ""


def version_permission(doc, ptype=None, user=None):
	parent = frappe.db.get_value(
		"DMS Document",
		doc.get("document"),
		["name", "folder", "owner", "document_owner", "confidentiality"],
		as_dict=True,
	)
	if not parent:
		return False
	level = document_level(parent, user)
	if ptype in READ_PTYPES or ptype is None:
		return level >= calc.READ
	return level >= calc.WRITE


def folder_query(user=None):
	user = _user(user)
	if is_manager(user) or is_auditor(user):
		return ""
	return f"`tabDMS Folder`.name in {_in(visible_folders(user))}"


def folder_permission(doc, ptype=None, user=None):
	user = _user(user)
	if is_manager(user):
		return True
	if ptype in READ_PTYPES or ptype is None:
		return is_auditor(user) or doc.get("name") in visible_folders(user)
	if ptype == "create":
		return bool(doc.get("parent_dms_folder")) and folder_level(doc.parent_dms_folder, user) >= calc.WRITE
	return folder_level(doc.get("name"), user) >= calc.MANAGE


def approval_query(user=None):
	user = _user(user)
	if is_manager(user) or is_auditor(user):
		return ""
	u = frappe.db.escape(user)
	like = frappe.db.escape("%" + user + "%")
	sub = readable_documents_subquery(user)
	return (
		f"(`tabDMS Approval Request`.requested_by = {u} or `tabDMS Approval Request`.owner = {u}"
		f" or `tabDMS Approval Request`.name in (select parent from `tabDMS Approval Request Step` where approvers like {like})"
		f" or `tabDMS Approval Request`.document in ({sub}))"
	)


def approval_permission(doc, ptype=None, user=None):
	user = _user(user)
	if is_manager(user):
		return True
	involved = user in (doc.get("requested_by"), doc.get("owner")) or any(
		user in (s.approvers or "").splitlines() for s in doc.get("steps") or []
	)
	if ptype in READ_PTYPES or ptype is None:
		return involved or is_auditor(user) or document_level_by_name(doc.get("document"), user) >= calc.READ
	if ptype == "create":
		return document_level_by_name(doc.get("document"), user) >= calc.WRITE
	return user in (doc.get("requested_by"), doc.get("owner"))


def _email(user) -> str:
	return frappe.db.get_value("User", user, "email") or user


def signature_query(user=None):
	user = _user(user)
	if is_manager(user) or is_auditor(user):
		return ""
	u, e = frappe.db.escape(user), frappe.db.escape(_email(user))
	return (
		f"(`tabDMS Signature Request`.owner = {u} or `tabDMS Signature Request`.sender = {u}"
		f" or `tabDMS Signature Request`.name in (select parent from `tabDMS Signer`"
		f" where parenttype = 'DMS Signature Request' and (user = {u} or email = {e})))"
	)


def signature_permission(doc, ptype=None, user=None):
	user = _user(user)
	if is_manager(user):
		return True
	mine = user in (doc.get("owner"), doc.get("sender")) or doc.is_new()
	if ptype in READ_PTYPES or ptype is None:
		email = _email(user)
		return (
			mine
			or is_auditor(user)
			or any(s.user == user or s.email == email for s in doc.get("signers") or [])
		)
	return mine


def signature_event_query(user=None):
	cond = signature_query(user)
	if not cond:
		return ""
	return f"`tabDMS Signature Event`.request in (select name from `tabDMS Signature Request` where {cond})"


def signature_event_permission(doc, ptype=None, user=None):
	if ptype not in READ_PTYPES and ptype is not None:
		return False
	request = frappe.get_doc("DMS Signature Request", doc.get("request"))
	return signature_permission(request, "read", user)


def acknowledgement_query(user=None):
	user = _user(user)
	if is_manager(user) or is_auditor(user):
		return ""
	u = frappe.db.escape(user)
	return (
		f"(`tabDMS Acknowledgement`.user = {u} or `tabDMS Acknowledgement`.document in"
		f" (select name from `tabDMS Document` where document_owner = {u} or owner = {u}))"
	)


def acknowledgement_permission(doc, ptype=None, user=None):
	user = _user(user)
	if is_manager(user):
		return True
	if ptype in READ_PTYPES or ptype is None:
		if doc.get("user") == user or is_auditor(user):
			return True
		owners = frappe.db.get_value("DMS Document", doc.get("document"), ["owner", "document_owner"]) or ()
		return user in owners
	return False


def share_query(user=None):
	user = _user(user)
	if is_manager(user) or is_auditor(user):
		return ""
	u = frappe.db.escape(user)
	return (
		f"(`tabDMS Share Link`.owner = {u} or `tabDMS Share Link`.document in"
		f" (select name from `tabDMS Document` where document_owner = {u}))"
	)


def share_permission(doc, ptype=None, user=None):
	user = _user(user)
	if is_manager(user):
		return True
	if ptype == "create":
		return document_level_by_name(doc.get("document"), user) >= calc.WRITE
	owner = frappe.db.get_value("DMS Document", doc.get("document"), "document_owner")
	if ptype in READ_PTYPES or ptype is None:
		return user in (doc.get("owner"), owner) or is_auditor(user)
	return user in (doc.get("owner"), owner)


def saved_signature_query(user=None):
	user = _user(user)
	if is_manager(user):
		return ""
	return f"`tabDMS Saved Signature`.user = {frappe.db.escape(user)}"


def saved_signature_permission(doc, ptype=None, user=None):
	user = _user(user)
	return is_manager(user) or doc.get("user") == user or (ptype == "create" and not doc.get("user"))


def delegation_query(user=None):
	user = _user(user)
	if is_manager(user) or is_auditor(user):
		return ""
	u = frappe.db.escape(user)
	return f"(`tabDMS Delegation`.user = {u} or `tabDMS Delegation`.delegate = {u} or `tabDMS Delegation`.owner = {u})"


def delegation_permission(doc, ptype=None, user=None):
	user = _user(user)
	if is_manager(user):
		return True
	if ptype in READ_PTYPES or ptype is None:
		return user in (doc.get("user"), doc.get("delegate"), doc.get("owner")) or is_auditor(user)
	# people delegate their own approvals
	return doc.get("user") == user
