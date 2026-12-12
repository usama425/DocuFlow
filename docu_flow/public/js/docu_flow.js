frappe.provide("docu_flow");

// where the desk lives: /desk from Frappe v16, /app before
docu_flow.desk = "/desk";

docu_flow.COLORS = {
	Draft: "gray",
	"In Review": "orange",
	Approved: "blue",
	Published: "green",
	Superseded: "gray",
	Obsolete: "red",
	Archived: "gray",
	Disposed: "darkgrey",
	Pending: "orange",
	Rejected: "red",
	"Changes Requested": "yellow",
	Cancelled: "gray",
	Waiting: "gray",
	Active: "orange",
	Skipped: "gray",
	Sent: "blue",
	Viewed: "cyan",
	"Partially Signed": "orange",
	Signed: "green",
	Completed: "green",
	Declined: "red",
	Expired: "gray",
	Voided: "gray",
	Revoked: "gray",
	Acknowledged: "green",
};

docu_flow.e = (value) => frappe.utils.escape_html(value == null ? "" : String(value));

docu_flow.call = (method, args) => frappe.xcall(`docu_flow.api.${method}`, args || {});

docu_flow.route = (doctype, name) =>
	`${docu_flow.desk}/${frappe.router.slug(doctype)}${name ? "/" + encodeURIComponent(name) : ""}`;

docu_flow.pill = (status) =>
	`<span class="indicator-pill ${docu_flow.COLORS[status] || "gray"}">${docu_flow.e(__(status))}</span>`;

docu_flow.size = (bytes) => {
	bytes = cint(bytes);
	if (bytes < 1024) return `${bytes} B`;
	if (bytes < 1024 * 1024) return `${flt(bytes / 1024, 1)} KB`;
	return `${flt(bytes / 1024 / 1024, 1)} MB`;
};

docu_flow.when = (value) => (value ? frappe.datetime.str_to_user(value) : "—");

docu_flow.copy = (text) => frappe.utils.copy_to_clipboard(text);

docu_flow.file_url = (document, version, inline) => {
	const args = { document, inline: inline ? 1 : 0 };
	if (version) args.version = version;
	return `/api/method/docu_flow.api.download?${new URLSearchParams(args).toString()}`;
};

docu_flow.open_file = (document, version) => window.open(docu_flow.file_url(document, version, true), "_blank");

docu_flow.download_file = (document, version) => {
	window.location.href = docu_flow.file_url(document, version, false);
};

docu_flow.upload_version = (frm) => {
	const d = new frappe.ui.Dialog({
		title: __("Upload a New Version of {0}", [frm.doc.name]),
		fields: [
			{ fieldname: "file", fieldtype: "Attach", label: __("File"), reqd: 1 },
			{
				fieldname: "change_type",
				fieldtype: "Select",
				label: __("Change"),
				options: [
					{ value: "Minor", label: __("Minor (1.0 → 1.1)") },
					{ value: "Major", label: __("Major (1.1 → 2.0)") },
				],
				default: "Minor",
			},
			{ fieldname: "change_summary", fieldtype: "Small Text", label: __("What Changed"), reqd: 1 },
			{
				fieldname: "effective_from",
				fieldtype: "Date",
				label: __("Effective From"),
				description: __("Empty: published as soon as it is approved."),
			},
		],
		primary_action_label: __("Upload"),
		primary_action(v) {
			d.disable_primary_action();
			docu_flow
				.call("add_version", {
					document: frm.doc.name,
					file_url: v.file,
					change_summary: v.change_summary,
					major: v.change_type === "Major" ? 1 : 0,
					effective_from: v.effective_from || null,
				})
				.then((name) => {
					d.hide();
					frappe.show_alert({ message: __("Uploaded {0}", [name]), indicator: "green" });
					frm.reload_doc();
				})
				.finally(() => d.enable_primary_action());
		},
	});
	d.show();
};

docu_flow.check_out = (frm) => {
	frappe.prompt(
		{ fieldname: "note", fieldtype: "Data", label: __("Why (optional)") },
		(v) =>
			docu_flow.call("check_out", { document: frm.doc.name, note: v.note }).then(() => {
				frm.reload_doc();
				docu_flow.download_file(frm.doc.name);
			}),
		__("Check out to edit"),
		__("Check Out and Download")
	);
};

docu_flow.share_dialog = (frm) => {
	const d = new frappe.ui.Dialog({
		title: __("Share {0}", [frm.doc.name]),
		fields: [
			{ fieldname: "recipient_email", fieldtype: "Data", options: "Email", label: __("Recipient Email") },
			{
				fieldname: "send_email",
				fieldtype: "Check",
				label: __("Email the Link"),
				default: 1,
				depends_on: "eval:doc.recipient_email",
			},
			{ fieldname: "expires_on", fieldtype: "Date", label: __("Expires On"), reqd: 1, default: frappe.datetime.add_days(frappe.datetime.get_today(), 7) },
			{ fieldname: "cb", fieldtype: "Column Break" },
			{ fieldname: "password", fieldtype: "Password", label: __("Password (optional)") },
			{ fieldname: "max_downloads", fieldtype: "Int", label: __("Allowed Downloads"), description: __("0 means no limit.") },
			{ fieldname: "watermark", fieldtype: "Check", label: __("Watermark PDFs"), default: 1 },
			{ fieldname: "sb", fieldtype: "Section Break" },
			{ fieldname: "message", fieldtype: "Small Text", label: __("Message") },
		],
		primary_action_label: __("Create Link"),
		primary_action(v) {
			docu_flow.call("create_share", { document: frm.doc.name, ...v }).then((r) => {
				d.hide();
				const box = frappe.msgprint({
					title: __("Share link created"),
					indicator: "green",
					message: `<p>${__("Copy the link now: it is shown only once.")}</p>
						<p class="df-mono">${docu_flow.e(r.url)}</p>
						<button class="btn btn-sm btn-primary df-copy">${__("Copy Link")}</button>`,
				});
				box.$wrapper.find(".df-copy").on("click", () => docu_flow.copy(r.url));
			});
		},
	});
	d.show();
};

// Approve / reject / request changes, with the password as an electronic signature when the step asks for it
docu_flow.decide = (request, decision, ctx, done) => {
	const fields = [
		{
			fieldname: "comment",
			fieldtype: "Small Text",
			label: decision === "Approve" ? __("Comment (optional)") : __("What needs to change"),
			reqd: decision === "Approve" ? 0 : 1,
		},
	];
	if (ctx.needs_password) {
		fields.push(
			{
				fieldname: "meaning",
				fieldtype: "HTML",
				options: `<p class="df-muted">${__("By entering your password you sign this decision electronically. Meaning of signature: <b>{0}</b>.", [docu_flow.e(__(ctx.meaning || "Approved"))])}</p>`,
			},
			{ fieldname: "password", fieldtype: "Password", label: __("Your Password"), reqd: 1 }
		);
	}
	const d = new frappe.ui.Dialog({
		title: __(decision),
		fields,
		primary_action_label: __(decision),
		primary_action(v) {
			d.disable_primary_action();
			docu_flow
				.call("decide", { request, decision, comment: v.comment || "", password: v.password || null })
				.then(() => {
					d.hide();
					frappe.show_alert({ message: __("Decision recorded"), indicator: "green" });
					done && done();
				})
				.finally(() => d.enable_primary_action());
		},
	});
	d.show();
};

docu_flow.submit_for_approval = (frm) => {
	frappe.db.get_value("DMS Document Type", frm.doc.document_type, "approval_route").then((r) => {
		const d = new frappe.ui.Dialog({
			title: __("Submit {0} for Approval", [frm.doc.name]),
			fields: [
				{
					fieldname: "route",
					fieldtype: "Link",
					options: "DMS Approval Route",
					label: __("Approval Route"),
					reqd: 1,
					default: (r.message || {}).approval_route,
					get_query: () => ({ filters: { is_active: 1 } }),
				},
				{ fieldname: "note", fieldtype: "Small Text", label: __("Message to Approvers") },
			],
			primary_action_label: __("Submit"),
			primary_action(v) {
				docu_flow.call("start_approval", { document: frm.doc.name, route: v.route, note: v.note }).then((name) => {
					d.hide();
					frappe.show_alert({ message: __("Approval {0} started", [name]), indicator: "green" });
					frm.reload_doc();
				});
			},
		});
		d.show();
	});
};

// "Send for Signature" on the forms chosen in DocuFlow Settings (quotations, orders, contracts, offer letters...)
$(document).on("form-refresh", (e, frm) => {
	const signable = ((frappe.boot && frappe.boot.docu_flow) || {}).signable || [];
	if (!frm || !frm.doc || frm.is_new() || frm.doc.docstatus === 2 || !signable.includes(frm.doctype)) return;
	frm.add_custom_button(
		__("Send for Signature"),
		() =>
			docu_flow
				.call("new_signature_request", { reference_doctype: frm.doctype, reference_name: frm.doc.name })
				.then((name) => frappe.set_route("Form", "DMS Signature Request", name)),
		__("DocuFlow")
	);
	frm.add_custom_button(
		__("Signature Requests"),
		() => frappe.set_route("List", "DMS Signature Request", { reference_doctype: frm.doctype, reference_name: frm.doc.name }),
		__("DocuFlow")
	);
});

docu_flow.FOLDER_ICON = `<svg width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M3 6.5A1.5 1.5 0 0 1 4.5 5h4.2l2 2h8.8A1.5 1.5 0 0 1 21 8.5v9a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5v-11z" fill="#c7d2fe" stroke="#4338ca" stroke-width="1.3"/></svg>`;
