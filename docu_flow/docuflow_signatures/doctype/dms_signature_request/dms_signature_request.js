frappe.ui.form.on("DMS Signature Request", {
	setup(frm) {
		frm.set_query("version", () => ({ filters: { document: frm.doc.document, file_type: "pdf" } }));
		frm.set_query("print_format", () => ({ filters: { doc_type: frm.doc.reference_doctype, disabled: 0 } }));
	},

	refresh(frm) {
		const doc = frm.doc;
		if (frm.is_new()) return;
		frm.page.set_indicator(__(doc.status), docu_flow.COLORS[doc.status] || "gray");
		if (doc.status === "Draft") {
			frm.add_custom_button(__("Send for Signature"), () => {
				if (frm.is_dirty()) return frappe.msgprint(__("Save first."));
				frappe.confirm(__("Send {0} to {1} signer(s)? The PDF is locked from now on.", [docu_flow.e(doc.title), (doc.signers || []).filter((s) => s.role !== "CC").length]), () =>
					docu_flow.call("send_signature_request", { name: doc.name }).then(() => frm.reload_doc())
				);
			}).addClass("btn-primary");
			frm.add_custom_button(__("Place Signatures at the Bottom"), () => {
				(doc.signers || [])
					.filter((s) => s.role !== "CC" && s.email && !(doc.fields || []).some((f) => f.signer_email === s.email))
					.forEach((s, i) => {
						const presets = ["Bottom Right", "Bottom Left", "Bottom Center", "Top Right"];
						frm.add_child("fields", { signer_email: s.email, kind: "Signature", page: 0, position: presets[i % presets.length] });
					});
				frm.refresh_field("fields");
				frm.dirty();
			});
		}
		if (doc.source_file && doc.status !== "Completed") {
			frm.add_custom_button(__("Preview PDF"), () => window.open(doc.source_file, "_blank"));
		}
		if (["Sent", "Partially Signed"].includes(doc.status)) {
			frm.add_custom_button(__("Send Reminder"), () =>
				docu_flow.call("remind_signers", { name: doc.name }).then((list) =>
					frappe.show_alert({ message: __("Reminded: {0}", [list.join(", ") || __("nobody")]), indicator: "green" })
				)
			);
			const mine = (doc.signers || []).find((s) => s.user === frappe.session.user && ["Sent", "Viewed"].includes(s.status));
			if (mine) {
				frm.add_custom_button(__("Sign Now"), () =>
					docu_flow.call("desk_signing_link", { name: doc.name }).then((url) => window.open(url, "_blank"))
				).addClass("btn-primary");
			}
		}
		if (["Draft", "Sent", "Partially Signed"].includes(doc.status)) {
			frm.add_custom_button(__("Withdraw"), () => {
				frappe.prompt(
					{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 },
					(v) => docu_flow.call("void_signature_request", { name: doc.name, reason: v.reason }).then(() => frm.reload_doc()),
					__("Withdraw the request")
				);
			});
		}
		if (doc.status === "Completed") {
			const url = (inline) => `/api/method/docu_flow.api.download_signed?name=${encodeURIComponent(doc.name)}&inline=${inline}`;
			frm.add_custom_button(__("View Signed PDF"), () => window.open(url(1), "_blank")).addClass("btn-primary");
			frm.add_custom_button(__("Download Signed PDF"), () => (window.location.href = url(0)));
			frm.add_custom_button(__("Verification Page"), () => window.open(`/verify?code=${encodeURIComponent(doc.verification_code)}`, "_blank"));
		}
		if (doc.reference_doctype && doc.reference_name) {
			frm.add_custom_button(__(doc.reference_doctype), () => frappe.set_route("Form", doc.reference_doctype, doc.reference_name));
		}
		if (doc.document) {
			frm.add_custom_button(__("Document"), () => frappe.set_route("Form", "DMS Document", doc.document));
		}
		frm.trigger("render_audit");
	},

	document(frm) {
		if (!frm.doc.document) return;
		frappe.db.get_value("DMS Document", frm.doc.document, ["published_version", "latest_version", "title"]).then((r) => {
			const d = r.message || {};
			frm.set_value("version", d.published_version || d.latest_version);
			if (!frm.doc.title) frm.set_value("title", d.title);
		});
	},

	version(frm) {
		if (!frm.doc.version) return;
		frappe.db.get_value("DMS Document Version", frm.doc.version, "file").then((r) => frm.set_value("source_file", (r.message || {}).file));
	},

	render_audit(frm) {
		const wrapper = frm.get_field("audit_html").$wrapper;
		if (frm.doc.status === "Draft") return wrapper.empty();
		docu_flow.call("signature_audit", { name: frm.doc.name }).then((a) => {
			const rows = a.events
				.map(
					(e) => `<tr><td>${docu_flow.when(e.at)}</td><td>${docu_flow.e(__(e.event))}</td><td>${docu_flow.e(e.signer_email || "")}</td>
					<td>${docu_flow.e(e.ip_address || "")}</td><td>${docu_flow.e(e.detail || "")}</td><td class="df-mono">${docu_flow.e((e.hash || "").slice(0, 12))}…</td></tr>`
				)
				.join("");
			wrapper.html(`
				<p>${a.chain_ok ? `<span class="indicator-pill green">${__("Audit chain intact")}</span>` : `<span class="indicator-pill red">${__("Audit chain broken at entry {0}", [a.broken_at + 1])}</span>`}</p>
				<table class="df-table"><thead><tr><th>${__("Time")}</th><th>${__("Event")}</th><th>${__("Signer")}</th><th>${__("IP Address")}</th><th>${__("Detail")}</th><th>${__("Hash")}</th></tr></thead>
				<tbody>${rows}</tbody></table>`);
		});
	},
});

frappe.ui.form.on("DMS Signer", {
	email(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (row.email) frappe.model.set_value(cdt, cdn, "email", row.email.trim().toLowerCase());
	},
});
