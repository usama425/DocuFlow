app_name = "docu_flow"
app_title = "DocuFlow"
app_publisher = "Usama Abdullah"
app_description = "Document management and e-signatures: folders with permissions, versions, approval routes, read acknowledgements, reviews, retention, share links and signed PDFs with an audit certificate"
app_email = "uabdullah425@gmail.com"
app_license = "MIT"
required_apps = ["frappe"]

add_to_apps_screen = [
	{
		"name": "docu_flow",
		"logo": "/assets/docu_flow/images/docuflow-logo.svg",
		"title": "DocuFlow",
		"route": "/desk/docuflow",
		"has_permission": "docu_flow.utils.roles.has_app_permission",
	}
]

# Assets
app_include_css = "/assets/docu_flow/css/docu_flow.css"
app_include_js = "/assets/docu_flow/js/docu_flow.js"
web_include_css = "/assets/docu_flow/css/docu_flow_web.css"

boot_session = "docu_flow.utils.boot.boot_session"

# Installation
after_install = "docu_flow.install.after_install"
after_migrate = "docu_flow.install.after_migrate"
before_uninstall = "docu_flow.install.before_uninstall"
before_tests = "docu_flow.install.before_tests"

# Row-level access: folder rules, confidentiality and open tasks (see utils/access.py)
permission_query_conditions = {
	"DMS Document": "docu_flow.utils.access.document_query",
	"DMS Document Version": "docu_flow.utils.access.version_query",
	"DMS Folder": "docu_flow.utils.access.folder_query",
	"DMS Share Link": "docu_flow.utils.access.share_query",
	"DMS Acknowledgement": "docu_flow.utils.access.acknowledgement_query",
	"DMS Approval Request": "docu_flow.utils.access.approval_query",
	"DMS Signature Request": "docu_flow.utils.access.signature_query",
	"DMS Signature Event": "docu_flow.utils.access.signature_event_query",
	"DMS Saved Signature": "docu_flow.utils.access.saved_signature_query",
	"DMS Delegation": "docu_flow.utils.access.delegation_query",
}
has_permission = {
	"DMS Document": "docu_flow.utils.access.document_permission",
	"DMS Document Version": "docu_flow.utils.access.version_permission",
	"DMS Folder": "docu_flow.utils.access.folder_permission",
	"DMS Share Link": "docu_flow.utils.access.share_permission",
	"DMS Acknowledgement": "docu_flow.utils.access.acknowledgement_permission",
	"DMS Approval Request": "docu_flow.utils.access.approval_permission",
	"DMS Signature Request": "docu_flow.utils.access.signature_permission",
	"DMS Signature Event": "docu_flow.utils.access.signature_event_permission",
	"DMS Saved Signature": "docu_flow.utils.access.saved_signature_permission",
	"DMS Delegation": "docu_flow.utils.access.delegation_permission",
}

doc_events = {
	# the files behind versions are evidence
	"File": {"on_trash": "docu_flow.utils.library.protect_version_file"},
}

website_route_rules = [
	{"from_route": "/shared/<token>", "to_route": "shared"},
	{"from_route": "/sign/<token>", "to_route": "sign"},
]

scheduler_events = {
	# publish scheduled versions, remind and escalate approvals, expire and remind envelopes,
	# read and review reminders, share link expiry and retention
	"daily": ["docu_flow.tasks.daily"],
}
