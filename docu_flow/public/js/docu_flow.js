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
