frappe.ui.form.on("DMS Share Link", {
	refresh(frm) {
		frm.disable_save();
		if (frm.doc.status === "Active" && !frm.is_new()) {
			frm.add_custom_button(__("Withdraw Link"), () =>
				frappe.confirm(__("Withdraw this link? It stops working at once."), () =>
					docu_flow.call("revoke_share", { name: frm.doc.name }).then(() => frm.reload_doc())
				)
			);
		}
		frm.set_intro(__("The link itself was shown once when it was created; only a fingerprint is stored. Create a new link if it was lost."));
	},
});
