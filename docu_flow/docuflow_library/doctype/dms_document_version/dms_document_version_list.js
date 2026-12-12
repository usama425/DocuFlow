frappe.listview_settings["DMS Document Version"] = {
	add_fields: ["status"],
	get_indicator(doc) {
		return [__(doc.status), (docu_flow.COLORS || {})[doc.status] || "gray", "status,=," + doc.status];
	},
};
