frappe.query_reports["DMS Review Schedule"] = {
	filters: [
		{ fieldname: "days", label: __("Due within (days)"), fieldtype: "Int", default: 60 },
		{ fieldname: "document_type", label: __("Document Type"), fieldtype: "Link", options: "DMS Document Type" },
		{ fieldname: "document_owner", label: __("Owner"), fieldtype: "Link", options: "User" },
	],
};
