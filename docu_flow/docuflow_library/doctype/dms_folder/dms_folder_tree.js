frappe.treeview_settings["DMS Folder"] = {
	breadcrumb: "DocuFlow",
	title: __("Folders"),
	root_label: __("Folders"),
	get_tree_root: false,
	get_tree_nodes: "docu_flow.api.folder_children",
	add_tree_node: "frappe.desk.treeview.add_node",
	fields: [{ fieldtype: "Data", fieldname: "folder_name", label: __("Folder Name"), reqd: 1 }],
	ignore_fields: ["parent_dms_folder"],
	toolbar: [
		{
			label: __("Open in Library"),
			condition: (node) => !node.is_root,
			click: (node) => frappe.set_route("docuflow-library", { folder: node.data.value }),
			btnClass: "hidden-xs",
		},
	],
	extend_toolbar: true,
};
