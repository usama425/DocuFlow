frappe.query_reports["DMS Retention Schedule"] = {
	filters: [
		{ fieldname: "document_type", label: __("Document Type"), fieldtype: "Link", options: "DMS Document Type" },
		{ fieldname: "state", label: __("State"), fieldtype: "Select", options: "\nDue\nKeep\nOn Legal Hold" },
	],
};
