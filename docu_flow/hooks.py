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

# Installation
after_install = "docu_flow.install.after_install"
after_migrate = "docu_flow.install.after_migrate"
before_uninstall = "docu_flow.install.before_uninstall"
before_tests = "docu_flow.install.before_tests"
