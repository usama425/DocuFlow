frappe.ui.form.on("DocuFlow Settings", {
	setup(frm) {
		frm.set_query("print_format", "signable_doctypes", (doc, cdt, cdn) => ({
			filters: { doc_type: locals[cdt][cdn].document_type, disabled: 0 },
		}));
		frm.set_query("document_type", "signable_doctypes", () => ({
			filters: { istable: 0, issingle: 0, module: ["not like", "DocuFlow%"] },
		}));
	},
	refresh(frm) {
		frm.add_custom_button(__("Library"), () => frappe.set_route("docuflow-library"));
		frm.add_custom_button(__("Inbox"), () => frappe.set_route("docuflow-inbox"));
	},
});
