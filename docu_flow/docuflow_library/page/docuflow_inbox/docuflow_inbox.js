frappe.pages["docuflow-inbox"].on_page_load = (wrapper) => {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("My DocuFlow Inbox"), single_column: true });
	wrapper.inbox = new docu_flow.Inbox(page);
	page.set_primary_action(__("Refresh"), () => wrapper.inbox.load(), "refresh");
	page.add_inner_button(__("Library"), () => frappe.set_route("docuflow-library"));
	page.add_inner_button(__("Delegate My Approvals"), () => frappe.new_doc("DMS Delegation", { user: frappe.session.user }));
};

frappe.pages["docuflow-inbox"].on_page_show = (wrapper) => wrapper.inbox && wrapper.inbox.load();

docu_flow.Inbox = class Inbox {
	constructor(page) {
		this.page = page;
		this.$root = $(`<div></div>`).appendTo(page.main);
	}

	load() {
		docu_flow.call("inbox").then((d) => this.render(d));
	}

	section(title, items, render, empty) {
		const e = docu_flow.e;
		return `<div class="df-panel df-inbox-section">
			<h5>${e(title)} <span class="badge badge-pill ${items.length ? "badge-primary" : "badge-light"}">${items.length}</span></h5>
			${items.length ? items.map(render).join("") : `<div class="df-muted">${e(empty)}</div>`}
		</div>`;
	}

	render(d) {
		const e = docu_flow.e;
		const due = (date) => (date ? __("due {0}", [frappe.datetime.str_to_user(date)]) : "");
		const late = (date) => date && date < frappe.datetime.get_today();
		const total = d.approvals.length + d.signatures.length + d.acknowledgements.length;
		this.page.set_indicator(total ? __("{0} to do", [total]) : __("All done"), total ? "orange" : "green");
		this.$root.html(`
			${this.section(
				__("Approvals waiting for you"),
				d.approvals,
				(a) => `<div class="df-inbox-item">
					<div><a href="${docu_flow.route("DMS Approval Request", a.request)}"><b>${e(a.title)}</b></a>
						<div class="df-muted">${__("Step {0}: {1}", [a.step_no, e(a.step)])} · ${__("from {0}", [e(a.requested_by)])}
						· <span class="${late(a.due_on) ? "text-danger" : ""}">${due(a.due_on)}</span>
						${a.on_behalf_of ? " · " + __("for {0}", [e(a.on_behalf_of)]) : ""}</div>
						${a.note ? `<div class="df-snippet">${e(a.note)}</div>` : ""}</div>
					<div class="df-inbox-actions">
						<button class="btn btn-xs btn-default" data-action="view" data-document="${e(a.document)}" data-version="${e(a.version)}">${__("View")}</button>
						<button class="btn btn-xs btn-primary" data-action="Approve" data-request="${e(a.request)}" data-index="${d.approvals.indexOf(a)}">${__("Approve")}</button>
						<button class="btn btn-xs btn-default" data-action="Request Changes" data-request="${e(a.request)}" data-index="${d.approvals.indexOf(a)}">${__("Changes")}</button>
						<button class="btn btn-xs btn-danger" data-action="Reject" data-request="${e(a.request)}" data-index="${d.approvals.indexOf(a)}">${__("Reject")}</button>
					</div></div>`,
				__("Nothing to approve.")
			)}
			${this.section(
				__("Waiting for your signature"),
				d.signatures,
				(s) => `<div class="df-inbox-item">
					<div><a href="${docu_flow.route("DMS Signature Request", s.name)}"><b>${e(s.title)}</b></a>
						<div class="df-muted">${__("from {0}", [e(s.sender)])} · ${s.expires_on ? __("open until {0}", [frappe.datetime.str_to_user(s.expires_on)]) : ""}</div></div>
					<div class="df-inbox-actions"><button class="btn btn-xs btn-primary" data-action="sign" data-request="${e(s.name)}">${__("Sign")}</button></div>
				</div>`,
				__("Nothing to sign.")
			)}
			${this.section(
				__("To read and confirm"),
				d.acknowledgements,
				(a) => `<div class="df-inbox-item">
					<div><a href="${docu_flow.route("DMS Document", a.document)}"><b>${e(a.title)}</b></a>
						<div class="df-muted">${e(a.document)} · <span class="${late(a.due_date) ? "text-danger" : ""}">${due(a.due_date)}</span></div></div>
					<div class="df-inbox-actions">
						<button class="btn btn-xs btn-default" data-action="view" data-document="${e(a.document)}" data-version="${e(a.version || "")}">${__("Read")}</button>
						<button class="btn btn-xs btn-primary" data-action="ack" data-name="${e(a.name)}">${__("I have read it")}</button>
					</div></div>`,
				__("Nothing to read.")
			)}
			<div class="row">
				<div class="col-md-6">${this.section(
					__("Your documents due for review"),
					d.reviews,
					(r) => `<div class="df-inbox-item"><div><a href="${docu_flow.route("DMS Document", r.name)}"><b>${e(r.title)}</b></a>
						<div class="df-muted">${e(r.name)} · <span class="${r.state === "Overdue" ? "text-danger" : ""}">${e(__(r.state))}, ${frappe.datetime.str_to_user(r.next_review_date)}</span></div></div></div>`,
					__("No reviews due.")
				)}</div>
				<div class="col-md-6">${this.section(
					__("Checked out by you"),
					d.checked_out,
					(c) => `<div class="df-inbox-item"><div><a href="${docu_flow.route("DMS Document", c.name)}"><b>${e(c.title)}</b></a>
						<div class="df-muted">${__("since {0}", [docu_flow.when(c.checked_out_on)])}</div></div></div>`,
					__("Nothing checked out.")
				)}</div>
			</div>
			<div class="row">
				<div class="col-md-6">${this.section(
					__("Your approval requests in progress"),
					d.requested,
					(r) => `<div class="df-inbox-item"><div><a href="${docu_flow.route("DMS Approval Request", r.name)}"><b>${e(r.title)}</b></a>
						<div class="df-muted">${__("at step {0}", [r.current_step])}</div></div></div>`,
					__("None.")
				)}</div>
				<div class="col-md-6">${this.section(
					__("Envelopes you sent"),
					d.sent,
					(s) => `<div class="df-inbox-item"><div><a href="${docu_flow.route("DMS Signature Request", s.name)}"><b>${e(s.title)}</b></a>
						<div class="df-muted">${docu_flow.pill(s.status)} ${s.expires_on ? __("open until {0}", [frappe.datetime.str_to_user(s.expires_on)]) : ""}</div></div></div>`,
					__("None.")
				)}</div>
			</div>`);

		this.$root.find("[data-action]").on("click", (ev) => {
			const $b = $(ev.currentTarget);
			const action = $b.data("action");
			if (action === "view") return docu_flow.open_file($b.data("document"), $b.data("version") || null);
			if (action === "sign")
				return docu_flow.call("desk_signing_link", { name: $b.data("request") }).then((url) => window.open(url, "_blank"));
			if (action === "ack")
				return frappe.confirm(__("Confirm that you have read and understood this document?"), () =>
					docu_flow.call("acknowledge", { name: $b.data("name") }).then(() => this.load())
				);
			const item = d.approvals[cint($b.data("index"))];
			docu_flow.decide($b.data("request"), action, { needs_password: item.needs_password, meaning: item.meaning }, () => this.load());
		});
	}
};
