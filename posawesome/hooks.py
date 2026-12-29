app_name = "posawesome"
app_title = "POS Awesome"
app_publisher = "defendicon"
app_description = "POS Awesome"
app_icon = "octicon octicon-file-directory"
app_color = "grey"
app_email = "defendicon@github.com"
app_license = "GPLv3"
app_url = "https://github.com/defendicon/POS-Awesome-V15"
app_source_link = "https://github.com/defendicon/POS-Awesome-V15"
source_link = "https://github.com/defendicon/POS-Awesome-V15"

# Shown on the /apps screen, and used as the post-login landing page: the
# add_posawesome_as_default_app patch sets System Settings.default_app to this
# app, so Frappe's get_default_path() sends users here after login.
# The route can't be /app/posapp/overview directly -- frappe.apps.get_route()
# replaces any "/app/<name>" route whose <name> isn't a Workspace with some
# workspace the user can see -- so it points at a short redirect instead.
add_to_apps_screen = [
    {
        "name": "posawesome",
        "logo": "/assets/posawesome/icons/logo-144.png",
        "title": "POS Awesome",
        "route": "/pos-dashboard",
    }
]

website_redirects = [
    # Keep /app/... so v15 works; v16 permanently 301s /app/* -> /desk/*.
    # Do NOT rewrite /desk/<app>/posapp/... -- Frappe v16 puts the default_app
    # shell in the URL on purpose, and stripping it fights write_shell_into_url
    # (hard reload loop with the Vue router).
    {"source": "/pos-dashboard", "target": "/app/posapp/overview", "redirect_http_status": 302},
]

# Includes in <head>
# ------------------

# Early boot cover: hide the empty Frappe desk shell (sidebar + blank page)
# as soon as /posapp is in the URL, before the Vue bundle finishes loading.
app_include_js = ["/assets/posawesome/js/posapp_boot.js?v=2"]
app_include_css = ["/assets/posawesome/css/posapp_boot.css"]

# include js, css files in header of web template
# web_include_css = "/assets/posawesome/css/posawesome.css"
# web_include_js = "/assets/posawesome/js/posawesome.js"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
doctype_js = {
    "POS Profile": "posawesome/api/pos_profile.js",
    "Sales Invoice": "posawesome/api/invoice.js",
    "Company": "posawesome/api/company.js",
}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Website user home page (by function) -- also decides where "/" lands for a
# logged-in Desk user; see www/pos_dashboard.py.
get_website_user_home_page = "posawesome.www.pos_dashboard.get_home_page"

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Installation
# ------------

# before_install = "posawesome.install.before_install"
# after_install = "posawesome.install.after_install"
# before_uninstall = "posawesome.uninstall.before_uninstall"
after_uninstall = "posawesome.uninstall.after_uninstall"
after_migrate = [
    "posawesome.patches.add_pos_cash_movement_settings.execute",
    "posawesome.patches.add_customer_display_settings.execute",
    "posawesome.patches.add_dashboard_settings.execute",
    "posawesome.patches.add_dashboard_global_settings.execute",
    "posawesome.patches.reorganize_pos_profile_sections.execute",
    "posawesome.patches.add_gift_card_pos_profile_settings.execute",
    "posawesome.patches.add_gift_card_invoice_redemption_fields.execute",
    "posawesome.patches.migrate_pos_supervisor_to_role.execute",
    "posawesome.patches.remove_item_barcode_posa_uom.execute",
    "posawesome.patches.add_requisition_support.execute",
    "posawesome.patches.add_material_transfer_support.execute",
    "posawesome.patches.add_warehouse_doc_permissions.execute",
]
# add_cash_movement_to_workspace / add_gift_card_to_workspace /
# add_submission_ledger_to_workspace used to run here on every single
# `bench migrate` (unlike a normal one-time patch), unconditionally
# re-adding their "Cash Movement" / "Gift Cards" / "Submission Ledger" cards
# to the POS Awesome workspace as long as the matching DocType existed --
# which is exactly why removing them by hand never stuck. Deliberately
# removed by request: the workspace should only ever show "POS Awesome App".
# See patches/remove_pos_awesome_workspace_extra_cards.py for the one-time
# cleanup patch that actually strips them back out.

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "posawesome.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

permission_query_conditions = {
    "Requisition": (
        "posawesome.posawesome.utils.warehouse_doc_permissions"
        ".get_requisition_permission_query"
    ),
    "Material Transfer": (
        "posawesome.posawesome.utils.warehouse_doc_permissions"
        ".get_material_transfer_permission_query"
    ),
    "Stock Entry": (
        "posawesome.posawesome.utils.warehouse_doc_permissions"
        ".get_stock_entry_permission_query"
    ),
}

has_permission = {
    "Requisition": (
        "posawesome.posawesome.utils.warehouse_doc_permissions"
        ".has_requisition_permission"
    ),
    "Material Transfer": (
        "posawesome.posawesome.utils.warehouse_doc_permissions"
        ".has_material_transfer_permission"
    ),
    "Stock Entry": (
        "posawesome.posawesome.utils.warehouse_doc_permissions"
        ".has_stock_entry_permission"
    ),
}

# Document Events
# ---------------
# Hook on document methods and events

doc_events = {
    "Sales Invoice": {
        # invoice_warehouse: keep every stock line on the sale's selected
        # warehouse and clear it from non-stock lines, on every save/submit
        # path (see posawesome.posawesome.utils.invoice_warehouse).
        "before_validate": "posawesome.posawesome.utils.invoice_warehouse.capture_sale_warehouse",
        "validate": [
            "posawesome.posawesome.api.invoice.validate",
            "posawesome.posawesome.utils.invoice_warehouse.enforce_sale_warehouse",
        ],
        "before_save": "posawesome.posawesome.utils.invoice_warehouse.enforce_sale_warehouse",
        "before_submit": [
            "posawesome.posawesome.api.invoice.before_submit",
            "posawesome.posawesome.utils.invoice_warehouse.enforce_sale_warehouse",
        ],
        "before_cancel": "posawesome.posawesome.api.invoice.before_cancel",
        "on_cancel": "posawesome.posawesome.api.invoice.on_cancel",
    },
    "POS Invoice": {
        # invoice_warehouse: keep every stock line on the sale's selected
        # warehouse and clear it from non-stock lines, on every save/submit
        # path (see posawesome.posawesome.utils.invoice_warehouse).
        "before_validate": "posawesome.posawesome.utils.invoice_warehouse.capture_sale_warehouse",
        "validate": [
            "posawesome.posawesome.api.invoice.validate",
            "posawesome.posawesome.utils.invoice_warehouse.enforce_sale_warehouse",
        ],
        "before_save": "posawesome.posawesome.utils.invoice_warehouse.enforce_sale_warehouse",
        "before_submit": [
            "posawesome.posawesome.api.invoice.before_submit",
            "posawesome.posawesome.utils.invoice_warehouse.enforce_sale_warehouse",
        ],
        "before_cancel": "posawesome.posawesome.api.invoice.before_cancel",
        "on_cancel": "posawesome.posawesome.api.invoice.on_cancel",
    },
    "Customer": {
        "validate": "posawesome.posawesome.api.customer.validate",
        "after_insert": "posawesome.posawesome.api.customer.after_insert",
    },
    "Bin": {
        "after_insert": "posawesome.posawesome.stock_realtime.publish_bin_stock_change",
        "on_update": "posawesome.posawesome.stock_realtime.publish_bin_stock_change",
    },
}

# Scheduled Tasks
# ---------------

scheduler_events = {
    # Warm today's company-wide overview cache so /overview paints from Redis.
    "cron": {
        "*/10 * * * *": [
            "posawesome.posawesome.api.company_dashboard.warm_company_dashboard_cache",
        ],
    },
}

# Testing
# -------

# before_tests = "posawesome.install.before_tests"

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "posawesome.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "posawesome.task.get_dashboard_data"
# }

# Override standard DocTypes with custom classes
override_doctype_class = {
    "POS Invoice": "posawesome.posawesome.overrides.pos_invoice.CustomPOSInvoice",
    "POS Invoice Merge Log": "posawesome.posawesome.overrides.pos_invoice_merge_log.CustomPOSInvoiceMergeLog",
}

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

fixtures = [
    {
        "doctype": "Custom Field",
        "filters": [
            [
                "name",
                "in",
                (
                    "Sales Invoice-posa_pos_opening_shift",
                    "POS Invoice-posa_pos_opening_shift",
                    "POS Profile-posa_pos_awesome_settings",
                    "POS Profile-posa_section_pricing_controls",
                    "POS Profile-posa_section_sales_returns",
                    "POS Profile-posa_section_sales_purchase",
                    "POS Profile-posa_section_inventory_controls",
                    "POS Profile-posa_section_print_delivery",
                    "POS Profile-posa_section_cash_movement",
                    "POS Profile-posa_allow_delete",
                    "POS Profile-posa_allow_user_to_edit_rate",
                    "POS Profile-posa_allow_user_to_edit_additional_discount",
                    "POS Profile-posa_allow_user_to_edit_item_discount",
                    "POS Profile-posa_display_items_in_stock",
                    "POS Profile-posa_allow_submissions_in_background_job",
                    "POS Profile-posa_allow_partial_payment",
                    "POS Profile-posa_allow_credit_sale",
                    "POS Profile-posa_pos_awesome_advance_settings",
                    "Batch-posa_batch_price",
                    "POS Profile-posa_max_discount_allowed",
                    "POS Profile-posa_allow_return",
                    "POS Profile-posa_allow_return_without_invoice",
                    "POS Profile-posa_allow_free_batch_return",
                    "POS Profile-posa_col_1",
                    "POS Profile-create_pos_invoice_instead_of_sales_invoice",
                    "POS Invoice-posa_is_printed",
                    "Sales Invoice-posa_is_printed",
                    "Sales Invoice Reference-pos_invoice",
                    "POS Profile-posa_local_storage",
                    "POS Profile-posa_force_server_items",
                    "POS Profile-posa_cash_mode_of_payment",
                    "POS Profile-use_customer_credit",
                    "POS Profile-posa_use_gift_cards",
                    "POS Profile-posa_allow_supervisor_manage_gift_cards",
                    "Sales Invoice-gift_card_redemptions",
                    "POS Invoice-gift_card_redemptions",
                    "POS Profile-use_cashback",
                    "POS Profile-posa_hide_closing_shift",
                    "Customer-posa_discount",
                    "POS Profile-posa_apply_customer_discount",
                    "Sales Invoice-posa_offers",
                    "POS Invoice-posa_offers",
                    "Sales Invoice-posa_coupons",
                    "POS Invoice-posa_coupons",
                    "Sales Invoice Item-posa_offers",
                    "POS Invoice Item-posa_offers",
                    "Sales Invoice Item-posa_row_id",
                    "POS Invoice Item-posa_row_id",
                    "Sales Invoice Item-posa_offer_applied",
                    "POS Invoice Item-posa_offer_applied",
                    "Sales Invoice Item-posa_is_offer",
                    "POS Invoice Item-posa_is_offer",
                    "Sales Invoice Item-posa_is_replace",
                    "POS Invoice Item-posa_is_replace",
                    "POS Profile-posa_auto_set_batch",
                    "POS Profile-posa_search_serial_no",
                    "Sales Invoice-posa_additional_notes_section",
                    "POS Invoice-posa_additional_notes_section",
                    "Sales Invoice-posa_notes",
                    "Sales Invoice-posa_authorization_code",
                    "POS Invoice-posa_notes",
                    "POS Invoice-posa_authorization_code",
                    "Sales Invoice-posa_column_break_111",
                    "POS Invoice-posa_column_break_111",
                    "Sales Invoice-posa_delivery_date",
                    "POS Invoice-posa_delivery_date",
                    "Sales Invoice Item-posa_notes",
                    "POS Invoice Item-posa_notes",
                    "Sales Invoice Item-posa_delivery_date",
                    "POS Invoice Item-posa_delivery_date",
                    "Sales Order-posa_additional_notes_section",
                    "Sales Order-posa_notes",
                    "Sales Order Item-posa_notes",
                    "POS Profile-posa_allow_sales_order",
                    "POS Profile-custom_allow_select_sales_order",
                    "POS Profile-posa_create_only_sales_order",
                    "POS Profile-posa_column_break_112",
                    "POS Profile-posa_show_template_items",
                    "POS Profile-posa_hide_variants_items",
                    "Customer-posa_referral_code",
                    "POS Profile-posa_fetch_coupon",
                    "Company-posa_referral_section",
                    "Company-posa_auto_referral",
                    "Company-posa_column_break_22",
                    "Company-posa_customer_offer",
                    "Company-posa_primary_offer",
                    "Company-posa_referral_campaign",
                    "Customer-posa_referral_company",
                    "Customer-posa_referral_section",
                    "Customer-posa_birthday",
                    "Sales Order-posa_offers",
                    "Sales Order-posa_coupons",
                    "Sales Order Item-posa_row_id",
                    "POS Profile-posa_tax_inclusive",
                    "POS Profile-posa_use_percentage_discount",
                    "POS Profile-posa_allow_customer_purchase_order",
                    "POS Profile-posa_allow_purchase_order",
                    "POS Profile-posa_allow_purchase_receipt",
                    "POS Profile-posa_allow_create_purchase_items",
                    "POS Profile-posa_allow_create_purchase_suppliers",
                    "POS Profile-posa_allow_print_last_invoice",
                    "POS Profile-posa_display_additional_notes",
                    "POS Profile-posa_display_authorization_code",
                    "POS Profile-posa_allow_write_off_change",
                    "POS Profile-posa_new_line",
                    "POS Profile-posa_input_qty",
                    "POS Profile-posa_display_item_code",
                    "POS Profile-posa_allow_zero_rated_items",
                    "POS Profile-posa_allow_print_draft_invoices",
                    "POS Profile-posa_allow_select_print_format_in_payments",
                    "Address-posa_delivery_charges",
                    "Sales Invoice-posa_delivery_charges",
                    "Sales Invoice-posa_delivery_charges_rate",
                    "POS Invoice-posa_delivery_charges",
                    "POS Invoice-posa_delivery_charges_rate",
                    "POS Profile-posa_auto_set_delivery_charges",
                    "POS Profile-posa_use_delivery_charges",
                    "POS Profile-hide_expected_amount",
                    "POS Profile-posa_display_discount_percentage",
                    "POS Profile-posa_display_discount_amount",
                    "POS Profile-posa_allow_change_posting_date",
                    "POS Profile-posa_default_card_view",
                    "POS Profile-posa_default_sales_order",
                    "POS Profile-column_break_dqsba",
                    "POS Profile-posa_use_server_cache",
                    "POS Profile-posa_server_cache_duration",
                    "POS Profile-posa_allow_duplicate_customer_names",
                    "POS Profile-column_break_anyol",
                    "POS Profile-pose_use_limit_search",
                    "POS Profile-posa_search_batch_no",
                    "POS Profile-pos_awesome_payments",
                    "POS Profile-posa_use_pos_awesome_payments",
                    "POS Profile-posa_allow_make_new_payments",
                    "POS Profile-posa_allow_reconcile_payments",
                    "POS Profile-column_break_uolvm",
                    "POS Profile-posa_allow_mpesa_reconcile_payments",
                    "POS Profile-posa_enable_camera_scanning",
                    "POS Profile-posa_camera_scan_type",
                    "POS Profile-posa_language",
                    "POS Profile-posa_enable_return_validity",
                    "POS Profile-posa_return_validity_days",
                    "POS Profile-posa_enable_cash_movement",
                    "POS Profile-posa_allow_pos_expense",
                    "POS Profile-posa_allow_cash_deposit",
                    "POS Profile-posa_default_expense_account",
                    "POS Profile-posa_allowed_expense_accounts",
                    "POS Profile-posa_default_source_account",
                    "POS Profile-posa_allow_source_account_override",
                    "POS Profile-posa_allowed_source_accounts",
                    "POS Profile-posa_back_office_cash_account",
                    "POS Profile-posa_allow_cancel_submitted_cash_movement",
                    "POS Profile-posa_allow_delete_cancelled_cash_movement",
                    "POS Profile-posa_require_cash_movement_remarks",
                    "POS Profile-posa_cash_movement_max_amount",
                    "POS Profile-posa_section_awesome_dashboard",
                    "POS Profile-posa_enable_awesome_dashboard",
                    "POS Profile-posa_allow_company_dashboard_scope",
                    "POS Profile-posa_low_stock_alert_threshold",
                    "POS Settings-posa_enable_return_validity",
                    "POS Settings-posa_return_validity_days",
                    "POS Settings-posa_section_dashboard",
                    "POS Settings-posa_enable_awesome_dashboard_global",
                    "POS Settings-posa_dashboard_default_scope",
                    "POS Settings-posa_dashboard_low_stock_alert_threshold",
                    "POS Invoice-posa_return_valid_upto",
                    "Sales Invoice-posa_return_valid_upto",
                    "User-posa_pos_pin",
                ),
            ]
        ],
    },
    {
        "doctype": "Role",
        "filters": [["name", "in", ("POS Awesome Supervisor",)]],
    },
    {
        "doctype": "Property Setter",
        "filters": [
            [
                "name",
                "in",
                (
                    "Sales Invoice-posa_pos_opening_shift-no_copy",
                    "POS Invoice-posa_pos_opening_shift-no_copy",
                    "Sales Invoice Reference-sales_invoice-reqd",
                    "Sales Invoice-update_outstanding_for_self-default",
                ),
            ]
        ],
    },
    {
        "doctype": "Custom Field",
        "filters": [
            [
                "name",
                "in",
                [
                    "POS Profile-posa_allow_multi_currency",
                    "POS Profile-posa_decimal_precision",
                ],
            ]
        ],
    },
]
