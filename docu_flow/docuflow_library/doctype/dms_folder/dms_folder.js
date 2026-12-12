frappe.ui.form.on("DMS Folder", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Open in Library"), () =>
			frappe.set_route("docuflow-library", { folder: frm.doc.name })
		);
		frm.add_custom_button(__("Folder Tree"), () => frappe.set_route("Tree", "DMS Folder"));
	},
});

frappe.ui.form.on("DMS Folder Access", {
	applies_to(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (row.applies_to !== "User") frappe.model.set_value(cdt, cdn, "user", null);
		if (row.applies_to !== "Role") frappe.model.set_value(cdt, cdn, "role", null);
	},
});
