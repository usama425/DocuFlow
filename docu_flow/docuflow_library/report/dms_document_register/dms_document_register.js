frappe.query_reports["DMS Document Register"] = {
	filters: [
		{ fieldname: "document_type", label: __("Document Type"), fieldtype: "Link", options: "DMS Document Type" },
		{ fieldname: "folder", label: __("Folder"), fieldtype: "Link", options: "DMS Folder" },
		{ fieldname: "status", label: __("Status"), fieldtype: "Select", options: "\nDraft\nIn Review\nApproved\nPublished\nObsolete\nArchived\nDisposed" },
		{ fieldname: "document_owner", label: __("Owner"), fieldtype: "Link", options: "User" },
	],
};
