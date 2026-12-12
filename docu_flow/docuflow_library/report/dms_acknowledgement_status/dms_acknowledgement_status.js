frappe.query_reports["DMS Acknowledgement Status"] = {
	filters: [
		{ fieldname: "group_by", label: __("Group By"), fieldtype: "Select", options: "Document\nPerson", default: "Document" },
		{ fieldname: "document_type", label: __("Document Type"), fieldtype: "Link", options: "DMS Document Type" },
		{ fieldname: "document", label: __("Document"), fieldtype: "Link", options: "DMS Document" },
	],
};
