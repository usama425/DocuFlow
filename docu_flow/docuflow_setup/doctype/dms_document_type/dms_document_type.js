frappe.ui.form.on("DMS Document Type", {
	setup(frm) {
		frm.set_query("approval_route", () => ({ filters: { is_active: 1 } }));
	},
	refresh(frm) {
		if (!frm.is_new()) {
			frm.add_custom_button(__("Documents"), () =>
				frappe.set_route("List", "DMS Document", { document_type: frm.doc.name })
			);
		}
	},
	type_name(frm) {
		if (!frm.doc.abbreviation && frm.doc.type_name) {
			const words = frm.doc.type_name.split(/\s+/).filter(Boolean);
			frm.set_value(
				"abbreviation",
				(words.length > 1 ? words.map((w) => w[0]).join("") : words[0].slice(0, 3)).toUpperCase()
			);
		}
	},
});
