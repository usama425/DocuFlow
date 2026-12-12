frappe.ui.form.on("DMS Document", {
	setup(frm) {
		frm.set_query("document_type", () => ({ filters: { is_active: 1 } }));
	},

	refresh(frm) {
		if (frm.is_new()) return;
		const doc = frm.doc;
		const live = !["Obsolete", "Archived", "Disposed"].includes(doc.status);
		frm.page.set_indicator(__(doc.status), docu_flow.COLORS[doc.status] || "gray");
		if (doc.checked_out_by) {
			frm.dashboard.set_headline_alert(
				__("Checked out by {0} since {1}. {2}", [
					docu_flow.e(doc.checked_out_by),
					docu_flow.when(doc.checked_out_on),
					docu_flow.e(doc.checkout_note || ""),
				]),
				"orange"
			);
		}
		if (doc.legal_hold) {
			frm.dashboard.add_comment(__("On legal hold: {0}", [docu_flow.e(doc.legal_hold_reason)]), "red", true);
		}

		if (doc.latest_version && doc.status !== "Disposed") {
			frm.add_custom_button(__("View"), () => docu_flow.open_file(doc.name));
			frm.add_custom_button(__("Download"), () => docu_flow.download_file(doc.name));
		}
		if (live) {
			if (!doc.checked_out_by || doc.checked_out_by === frappe.session.user) {
				frm.add_custom_button(__("Upload New Version"), () => docu_flow.upload_version(frm), __("Versions"));
			}
			if (!doc.checked_out_by) {
				frm.add_custom_button(__("Check Out"), () => docu_flow.check_out(frm), __("Versions"));
			} else {
				frm.add_custom_button(__("Cancel Check-out"), () =>
					docu_flow.call("cancel_check_out", { document: doc.name }).then(() => frm.reload_doc())
				, __("Versions"));
			}
			frm.add_custom_button(__("Share Link"), () => docu_flow.share_dialog(frm), __("Share"));
			if (doc.file_type === "pdf") {
				frm.add_custom_button(__("Send for Signature"), () =>
					docu_flow
						.call("new_signature_request", { document: doc.name })
						.then((name) => frappe.set_route("Form", "DMS Signature Request", name))
				, __("Share"));
			}
			frm.add_custom_button(__("Shared Links"), () =>
				frappe.set_route("List", "DMS Share Link", { document: doc.name })
			, __("Share"));
		}
		if (doc.status === "Published") {
			frm.add_custom_button(__("Mark as Reviewed"), () => {
				frappe.prompt(
					{ fieldname: "note", fieldtype: "Small Text", label: __("Review Note") },
					(v) =>
						docu_flow.call("mark_reviewed", { document: doc.name, note: v.note }).then((next) => {
							frappe.show_alert({ message: __("Next review {0}", [docu_flow.when(next)]), indicator: "green" });
							frm.reload_doc();
						}),
					__("Reviewed without changes")
				);
			}, __("Life Cycle"));
		}
		if (["Draft", "Published", "Approved"].includes(doc.status)) {
			frm.add_custom_button(__("Make Obsolete"), () => {
				frappe.prompt(
					{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 },
					(v) => docu_flow.call("make_obsolete", { document: doc.name, reason: v.reason }).then(() => frm.reload_doc()),
					__("Make Obsolete")
				);
			}, __("Life Cycle"));
		}
		if (["Published", "Obsolete"].includes(doc.status) && !doc.legal_hold) {
			frm.add_custom_button(__("Archive"), () =>
				frappe.confirm(__("Archive {0}? It leaves the library but keeps its history.", [doc.name]), () =>
					docu_flow.call("archive", { document: doc.name }).then(() => frm.reload_doc())
				)
			, __("Life Cycle"));
		}
		if (["Obsolete", "Archived"].includes(doc.status)) {
			frm.add_custom_button(__("Restore"), () =>
				docu_flow.call("restore", { document: doc.name }).then(() => frm.reload_doc())
			, __("Life Cycle"));
			if (frappe.user.has_role("DocuFlow Manager") && !doc.legal_hold) {
				frm.add_custom_button(__("Dispose"), () => {
					frappe.prompt(
						{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 },
						(v) =>
							frappe.confirm(__("Delete every file of {0}? This cannot be undone.", [doc.name]), () =>
								docu_flow.call("dispose", { document: doc.name, reason: v.reason }).then(() => frm.reload_doc())
							),
						__("Dispose of the files")
					);
				}, __("Life Cycle"));
			}
		}
		if (live && doc.latest_version && !doc.checked_out_by) {
			Promise.all([
				frappe.db.get_value("DMS Document Type", doc.document_type, "requires_approval"),
				frappe.db.get_value("DMS Document Version", doc.latest_version, "status"),
			]).then(([type, version]) => {
				const draft = ["Draft", "Rejected"].includes((version.message || {}).status);
				if (!draft) return;
				if ((type.message || {}).requires_approval) {
					frm.add_custom_button(__("Submit for Approval"), () => docu_flow.submit_for_approval(frm)).addClass("btn-primary");
				} else {
					frm.add_custom_button(__("Publish"), () =>
						frappe.confirm(__("Publish version {0}?", [doc.current_version]), () =>
							docu_flow.call("publish_now", { document: doc.name }).then(() => frm.reload_doc())
						)
					).addClass("btn-primary");
				}
			});
		}
		frm.add_custom_button(__("Library"), () => frappe.set_route("docuflow-library", { folder: doc.folder }));
		frm.trigger("render_history");
	},

	document_type(frm) {
		if (!frm.doc.document_type) return;
		frappe.model.with_doc("DMS Document Type", frm.doc.document_type, () => {
			const type = frappe.get_doc("DMS Document Type", frm.doc.document_type);
			const have = new Set((frm.doc.metadata || []).map((r) => (r.field_label || "").toLowerCase()));
			(type.fields || []).forEach((f) => {
				if (!have.has(f.field_label.toLowerCase())) {
					frm.add_child("metadata", { field_label: f.field_label, field_type: f.field_type });
				}
			});
			frm.refresh_field("metadata");
			if (frm.is_new()) {
				frm.set_value("confidentiality", frm.doc.confidentiality || type.default_confidentiality);
				frm.set_value("review_cycle_months", type.review_cycle_months);
			}
		});
	},

	render_history(frm) {
		const wrapper = frm.get_field("history_html").$wrapper;
		wrapper.html(`<div class="df-muted">${__("Loading…")}</div>`);
		docu_flow.call("document_history", { document: frm.doc.name }).then((h) => {
			const e = docu_flow.e;
			const versions = h.versions
				.map(
					(v) => `<tr>
					<td><a href="${docu_flow.route("DMS Document Version", v.name)}"><b>${e(v.version_label)}</b></a>
						${v.is_signed_copy ? `<span class="df-muted">${__("signed copy")}</span>` : ""}</td>
					<td>${docu_flow.pill(v.status)}</td>
					<td>${e(v.change_summary || "")}</td>
					<td>${e(v.uploaded_by || "")}<div class="df-muted">${docu_flow.when(v.uploaded_on)}</div></td>
					<td class="num">${docu_flow.size(v.file_size)}</td>
					<td class="num"><a class="df-view" data-version="${e(v.name)}">${__("View")}</a></td>
				</tr>`
				)
				.join("");
			const approvals = h.approvals
				.map(
					(a) => `<tr><td><a href="${docu_flow.route("DMS Approval Request", a.name)}">${e(a.name)}</a></td>
					<td>${e(a.version)}</td><td>${docu_flow.pill(a.status)}</td>
					<td>${e(a.requested_by)}</td><td>${docu_flow.when(a.completed_on || a.requested_on)}</td></tr>`
				)
				.join("");
			const signatures = h.signatures
				.map(
					(s) => `<tr><td><a href="${docu_flow.route("DMS Signature Request", s.name)}">${e(s.name)}</a></td>
					<td>${e(s.title)}</td><td>${docu_flow.pill(s.status)}</td>
					<td>${docu_flow.when(s.completed_on || s.sent_on)}</td></tr>`
				)
				.join("");
			wrapper.html(`
				<div class="df-kpis">
					<div class="df-kpi"><div class="df-kpi-value">${e(h.level)}</div><div class="df-kpi-label">${__("Your Access")}</div></div>
					<div class="df-kpi"><div class="df-kpi-value">${e(__(h.review_state))}</div><div class="df-kpi-label">${__("Review")}</div></div>
					<div class="df-kpi"><div class="df-kpi-value">${h.acknowledged} / ${h.acknowledged + h.pending_acknowledgements}</div><div class="df-kpi-label">${__("Read and Confirmed")}</div></div>
					${h.views == null ? "" : `<div class="df-kpi"><div class="df-kpi-value">${h.views}</div><div class="df-kpi-label">${__("Access Log Entries")}</div></div>`}
				</div>
				<h5>${__("Versions")}</h5>
				<table class="df-table"><thead><tr><th>${__("Version")}</th><th>${__("Status")}</th><th>${__("Change")}</th><th>${__("Uploaded")}</th><th class="num">${__("Size")}</th><th></th></tr></thead>
				<tbody>${versions || `<tr><td colspan="6" class="df-empty">${__("No file yet.")}</td></tr>`}</tbody></table>
				${approvals ? `<h5 class="mt-4">${__("Approvals")}</h5><table class="df-table"><tbody>${approvals}</tbody></table>` : ""}
				${signatures ? `<h5 class="mt-4">${__("Signatures")}</h5><table class="df-table"><tbody>${signatures}</tbody></table>` : ""}
			`);
			wrapper.find(".df-view").on("click", (ev) => docu_flow.open_file(frm.doc.name, $(ev.currentTarget).data("version")));
		});
	},
});

frappe.ui.form.on("DMS Document Reference", {
	link_doctype(frm, cdt, cdn) {
		frappe.model.set_value(cdt, cdn, "link_name", null);
	},
});
