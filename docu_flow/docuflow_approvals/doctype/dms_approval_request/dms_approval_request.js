frappe.ui.form.on("DMS Approval Request", {
	refresh(frm) {
		frm.disable_save();
		frm.page.set_indicator(__(frm.doc.status), docu_flow.COLORS[frm.doc.status] || "gray");
		if (frm.is_new()) return;
		frm.add_custom_button(__("View Version"), () => docu_flow.open_file(frm.doc.document, frm.doc.version));
		frm.add_custom_button(__("Document"), () => frappe.set_route("Form", "DMS Document", frm.doc.document));
		if (frm.doc.status !== "Pending") return;
		docu_flow.call("approval_context", { request: frm.doc.name }).then((ctx) => {
			if (ctx.can_decide) {
				if (ctx.on_behalf_of) {
					frm.dashboard.set_headline_alert(__("You decide for {0}, who delegated to you.", [docu_flow.e(ctx.on_behalf_of)]), "blue");
				}
				frm.add_custom_button(__("Approve"), () => docu_flow.decide(frm.doc.name, "Approve", ctx, () => frm.reload_doc()), __("Decide"));
				frm.add_custom_button(__("Request Changes"), () => docu_flow.decide(frm.doc.name, "Request Changes", ctx, () => frm.reload_doc()), __("Decide"));
				frm.add_custom_button(__("Reject"), () => docu_flow.decide(frm.doc.name, "Reject", ctx, () => frm.reload_doc()), __("Decide"));
			}
			if (ctx.can_cancel) {
				frm.add_custom_button(__("Cancel Request"), () => {
					frappe.prompt(
						{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason") },
						(v) => docu_flow.call("cancel_approval", { request: frm.doc.name, reason: v.reason }).then(() => frm.reload_doc()),
						__("Cancel the approval")
					);
				});
			}
		});
	},
});
