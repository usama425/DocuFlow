frappe.query_reports["DMS Access Activity"] = {
	filters: [
		{ fieldname: "from_date", label: __("From"), fieldtype: "Date", default: frappe.datetime.add_days(frappe.datetime.get_today(), -90), reqd: 1 },
		{ fieldname: "to_date", label: __("To"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
		{ fieldname: "document", label: __("Document"), fieldtype: "Link", options: "DMS Document" },
		{ fieldname: "user", label: __("User"), fieldtype: "Link", options: "User" },
		{ fieldname: "action", label: __("Action"), fieldtype: "Select", options: "\nView\nDownload\nShare Download\nSigning Download\nCheck Out\nCheck In" },
	],
};
