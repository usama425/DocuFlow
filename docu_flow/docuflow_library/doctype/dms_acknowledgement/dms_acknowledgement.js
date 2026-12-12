frappe.ui.form.on("DMS Acknowledgement", {
	refresh(frm) {
		if (frm.doc.status === "Pending" && frm.doc.user === frappe.session.user) {
			frm.add_custom_button(__("Open the Document"), () => docu_flow.open_file(frm.doc.document, frm.doc.version));
			frm.add_custom_button(__("I Have Read and Understood It"), () => {
				frappe.prompt(
					{ fieldname: "comment", fieldtype: "Small Text", label: __("Comment (optional)") },
					(v) =>
						docu_flow.call("acknowledge", { name: frm.doc.name, comment: v.comment }).then(() => frm.reload_doc()),
					__("Confirm")
				);
			}).addClass("btn-primary");
		}
	},
});
