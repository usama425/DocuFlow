frappe.ui.form.on("DMS Document Version", {
	setup(frm) {
		frm.set_query("document", () => ({ filters: { status: ["not in", ["Obsolete", "Archived", "Disposed"]] } }));
	},
	refresh(frm) {
		if (frm.is_new()) return;
		frm.page.set_indicator(__(frm.doc.status), docu_flow.COLORS[frm.doc.status] || "gray");
		frm.add_custom_button(__("View"), () => docu_flow.open_file(frm.doc.document, frm.doc.name));
		frm.add_custom_button(__("Download"), () => docu_flow.download_file(frm.doc.document, frm.doc.name));
		frm.add_custom_button(__("Document"), () => frappe.set_route("Form", "DMS Document", frm.doc.document));
		frm.set_df_property("file", "read_only", 1);
	},
});
