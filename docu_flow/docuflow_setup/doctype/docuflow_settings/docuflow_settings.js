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
		if (frappe.user.has_role("DocuFlow Manager") || frappe.user.has_role("System Manager")) {
			frm.add_custom_button(__("Load Demo Data"), () =>
				frappe.confirm(
					__("Create demo users, folders, documents, approvals and signed envelopes? Use a test site."),
					() =>
						frappe
							.call({ method: "docu_flow.api.load_demo", freeze: true, freeze_message: __("Creating demo data…") })
							.then((r) => {
								frappe.msgprint({
									title: __("Demo data loaded"),
									indicator: "green",
									message: __("{0} documents. Open the Library to look around.", [r.message.documents]),
								});
							})
				)
			);
		}
	},
});
