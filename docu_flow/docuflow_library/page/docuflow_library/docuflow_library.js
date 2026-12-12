frappe.pages["docuflow-library"].on_page_load = (wrapper) => {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Library"), single_column: true });
	wrapper.library = new docu_flow.Library(page);
};

frappe.pages["docuflow-library"].on_page_show = (wrapper) => {
	const options = frappe.route_options || {};
	frappe.route_options = null;
	const query = new URLSearchParams(window.location.search);
	wrapper.library.open(options.folder || query.get("folder") || wrapper.library.folder || null);
};

docu_flow.Library = class Library {
	constructor(page) {
		this.page = page;
		this.folder = null;
		this.data = null;
		this.$root = $(`<div class="df-library"></div>`).appendTo(page.main);
		this.search = page.add_field({
			fieldname: "search",
			fieldtype: "Data",
			label: __("Search documents and their text"),
			change: () => this.run_search(),
		});
		this.obsolete = page.add_field({
			fieldname: "show_obsolete",
			fieldtype: "Check",
			label: __("Show Obsolete"),
			change: () => this.open(this.folder),
		});
		page.set_primary_action(__("Upload"), () => this.upload(), "upload");
		page.add_inner_button(__("New Folder"), () => this.new_folder());
		page.add_inner_button(__("Folder Settings"), () => this.folder && frappe.set_route("Form", "DMS Folder", this.folder));
		page.add_inner_button(__("Inbox"), () => frappe.set_route("docuflow-inbox"));
		page.add_inner_button(__("Folder Tree"), () => frappe.set_route("Tree", "DMS Folder"));
		this.bind_drop();
	}

	open(folder) {
		docu_flow.call("library_folder", { folder, show_obsolete: this.obsolete.get_value() ? 1 : 0 }).then((data) => {
			this.data = data;
			this.folder = data.folder ? data.folder.name : null;
			this.render();
		});
	}

	render() {
		const d = this.data;
		const e = docu_flow.e;
		if (!d.folder) {
			this.$root.html(`<div class="df-empty">${__("No folders yet. A DocuFlow Manager can create the first one in the Folder Tree.")}</div>`);
			return;
		}
		this.page.set_title(d.folder.folder_name);
		const crumbs = d.breadcrumbs
			.map((c) => `<a class="df-folder-link" data-folder="${e(c.name)}">${e(c.title)}</a> / `)
			.join("");
		const folders = d.folders
			.map(
				(f) => `<a class="df-folder df-folder-link" data-folder="${e(f.name)}">
					<span class="df-folder-icon">${docu_flow.FOLDER_ICON}</span>
					<span><b>${e(f.folder_name)}</b><div class="df-muted">${__("{0} documents", [f.count])}</div></span>
				</a>`
			)
			.join("");
		const reviewBadge = (state) =>
			state === "Overdue"
				? `<span class="indicator-pill red">${__("Review overdue")}</span>`
				: state === "Due Soon"
				? `<span class="indicator-pill orange">${__("Review due")}</span>`
				: "";
		const rows = d.documents
			.map(
				(doc) => `<tr>
					<td><a href="${docu_flow.route("DMS Document", doc.name)}"><b>${e(doc.title)}</b></a>
						<div class="df-muted">${e(doc.name)} · ${e(doc.document_type)}${doc.confidentiality && doc.confidentiality !== "Internal" ? " · " + e(__(doc.confidentiality)) : ""}</div></td>
					<td>${e(doc.current_version || "—")}</td>
					<td>${docu_flow.pill(doc.status)} ${reviewBadge(doc.review_state)}
						${doc.checked_out_by ? `<div class="df-muted">${__("Checked out by {0}", [e(doc.checked_out_by)])}</div>` : ""}</td>
					<td class="num">${doc.file_size ? docu_flow.size(doc.file_size) : ""}<div class="df-muted">${e((doc.file_type || "").toUpperCase())}</div></td>
					<td class="num">${
						doc.current_version && doc.status !== "Disposed"
							? `<a class="df-open" data-name="${e(doc.name)}">${__("View")}</a> · <a class="df-get" data-name="${e(doc.name)}">${__("Download")}</a>`
							: ""
					}</td>
				</tr>`
			)
			.join("");
		this.$root.html(`
			<div class="df-panel">
				<div class="df-muted" style="margin-bottom: 8px;">${crumbs}<b>${e(d.folder.folder_name)}</b>
					<span class="indicator-pill ${d.can_write ? "green" : "gray"}" style="margin-left: 8px;">${e(__(d.level))}</span></div>
				${d.folder.description ? `<p class="df-muted">${e(d.folder.description)}</p>` : ""}
				${folders ? `<div class="df-folders">${folders}</div>` : ""}
			</div>
			<div class="df-panel df-dropzone">
				<table class="df-table">
					<thead><tr><th>${__("Document")}</th><th>${__("Version")}</th><th>${__("Status")}</th><th class="num">${__("Size")}</th><th></th></tr></thead>
					<tbody>${rows || `<tr><td colspan="5" class="df-empty">${d.can_write ? __("No documents here yet. Drop files on this page or click Upload.") : __("No documents here.")}</td></tr>`}</tbody>
				</table>
			</div>`);
		this.$root.find(".df-folder-link").on("click", (ev) => this.open($(ev.currentTarget).data("folder")));
		this.$root.find(".df-open").on("click", (ev) => docu_flow.open_file($(ev.currentTarget).data("name")));
		this.$root.find(".df-get").on("click", (ev) => docu_flow.download_file($(ev.currentTarget).data("name")));
	}

	run_search() {
		const query = (this.search.get_value() || "").trim();
		if (!query) return this.render();
		docu_flow.call("search", { query, folder: this.folder, include_obsolete: this.obsolete.get_value() ? 1 : 0 }).then((results) => {
			const e = docu_flow.e;
			const rows = results
				.map(
					(r) => `<div class="df-result">
						<a href="${docu_flow.route("DMS Document", r.name)}"><b>${e(r.title)}</b></a>
						${docu_flow.pill(r.status)} <span class="df-muted">${e(r.name)} · ${e(r.document_type)} · v${e(r.version || "—")} · ${e(r.folder_name || "")}</span>
						${r.snippet ? `<div class="df-snippet">${e(r.snippet)}</div>` : ""}
					</div>`
				)
				.join("");
			this.$root.html(`<div class="df-panel">
				<h5>${__("{0} results for {1} in this folder and below", [results.length, `<b>${e(query)}</b>`])}</h5>
				${rows || `<div class="df-empty">${__("Nothing found.")}</div>`}
				<p><a class="df-clear-search">${__("Back to the folder")}</a></p></div>`);
			this.$root.find(".df-clear-search").on("click", () => {
				this.search.set_value("");
				this.render();
			});
		});
	}

	upload(files) {
		if (!this.data || !this.data.can_write) {
			frappe.msgprint(__("You need Write access to this folder to upload."));
			return;
		}
		const folder = this.folder;
		new frappe.ui.FileUploader({
			files,
			allow_multiple: true,
			make_attachments_public: false,
			dialog_title: __("Upload to {0}", [this.data.folder.folder_name]),
			on_success: (file) =>
				docu_flow.call("upload_document", { folder, file_url: file.file_url }).then((r) => {
					frappe.show_alert({ message: __("Added {0}", [r.document]), indicator: "green" });
					this.open(folder);
				}),
		});
	}

	bind_drop() {
		const root = this.page.main.get(0);
		root.addEventListener("dragover", (ev) => {
			if (ev.dataTransfer && Array.from(ev.dataTransfer.types || []).includes("Files")) ev.preventDefault();
		});
		root.addEventListener("drop", (ev) => {
			if (!ev.dataTransfer || !ev.dataTransfer.files.length) return;
			ev.preventDefault();
			this.upload(Array.from(ev.dataTransfer.files));
		});
	}

	new_folder() {
		if (!this.data || !this.data.can_write) {
			frappe.msgprint(__("You need Write access to this folder to add folders."));
			return;
		}
		frappe.prompt(
			{ fieldname: "folder_name", fieldtype: "Data", label: __("Folder Name"), reqd: 1 },
			(v) => docu_flow.call("create_folder", { parent: this.folder, folder_name: v.folder_name }).then((name) => this.open(name)),
			__("New Folder in {0}", [this.data.folder.folder_name])
		);
	}
};
