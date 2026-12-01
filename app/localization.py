"""Organization-level localization: language and translated strings.

Organization.language ("en"/"es") drives which strings the PDF and email
templates use. Adding a new language means adding one more dict below —
call sites don't change.
"""

from typing import TYPE_CHECKING

from app.payment_status import PaymentStatus
from app.quote_status import QuoteStatus

if TYPE_CHECKING:
    from app.models import Invoice, Organization, Quote, User

DEFAULT_LANGUAGE = "en"
SUPPORTED_LANGUAGES = ("en", "es")

_TRANSLATIONS: dict[str, dict[str, str]] = {
    "en": {
        "invoice_title": "Invoice",
        "invoice_no_label": "Invoice No.",
        "created_label": "Issue Date",
        "due_date_label": "Due Date",
        "payment_status_label": "Payment Status",
        "from_label": "From",
        "bill_to_label": "Bill To",
        "line_description_label": "Description",
        "line_quantity_label": "Quantity",
        "line_unit_price_label": "Unit Price",
        "line_total_label": "Line Total",
        "subtotal_label": "Subtotal",
        "tax_amount_label": "Tax",
        # Phase 28 -- a 0% tax group is "Exempt", never "Tax 0%".
        "tax_exempt_label": "Exempt",
        "notif_credit_note_kind": "Credit note",
        "notif_debit_note_kind": "Debit note",
        "notif_adjustment_note_created_title": "{kind} created",
        "notif_adjustment_note_created_body": "{note_number} was created as a draft.",
        "notif_adjustment_note_issued_title": "{kind} issued",
        "notif_adjustment_note_issued_body": "{note_number} was issued for {currency} {total}.",
        "notif_adjustment_note_voided_title": "{kind} voided",
        "notif_adjustment_note_voided_body": "{note_number} was voided and no longer affects the invoice.",
        "notif_adjustment_note_sent_title": "{kind} sent",
        "notif_adjustment_note_sent_body": "{note_number} was emailed to the customer.",
        # Phase 34 -- payments ledger: notifications (event copy) and the
        # messages of the errors the payment endpoints return.
        "notif_payment_recorded_title": "Payment recorded",
        "notif_payment_recorded_body": "{currency} {amount} was recorded for invoice {invoice_number}. Balance due: {currency} {balance_due}.",
        "notif_payment_voided_title": "Payment voided",
        "notif_payment_voided_body": "A payment of {currency} {amount} on invoice {invoice_number} was voided. Balance due: {currency} {balance_due}.",
        "payment_error_exceeds_balance": "This payment of {currency} {requested} is more than the balance due of {currency} {balance_due}.",
        "payment_error_currency_mismatch": "The payment currency ({payment_currency}) must match the invoice currency ({invoice_currency}).",
        "payment_error_future_date": "A payment cannot be dated in the future.",
        "payment_error_date_required": "A payment date is required.",
        "payment_error_invalid_amount": "The payment amount must be greater than zero and have at most two decimal places.",
        "payment_error_already_void": "This payment is already void.",
        "payment_error_payments_exist": "This invoice has payments recorded by hand. Void them individually instead of marking the invoice unpaid.",
        "payment_error_not_found": "Payment not found.",
        # Phase 35 -- receivables reports: error messages.
        "report_error_invalid_date": "The report date cannot be in the future.",
        "report_error_invalid_period": "The statement period is invalid: it must end today or earlier, and not start after it ends.",
        "report_error_customer_not_found": "Customer not found.",
        "report_error_currency_required": "This organization has invoices in more than one currency; choose which one to export.",
        # Phase 35 -- customer statement PDF and the aging report's CSV.
        "stmt_title": "STATEMENT OF ACCOUNT",
        "stmt_customer_label": "Customer",
        "stmt_period_label": "Period",
        "stmt_currency_label": "Currency",
        "stmt_generated_label": "Generated",
        "stmt_col_date": "Date",
        "stmt_col_description": "Description",
        "stmt_col_charges": "Charges",
        "stmt_col_credits": "Credits and payments",
        "stmt_col_balance": "Balance",
        "stmt_opening": "Opening balance",
        "stmt_closing": "Closing balance",
        "stmt_no_activity": "No activity in this period.",
        "stmt_kind_invoice": "Invoice",
        "stmt_kind_debit_note": "Debit note",
        "stmt_kind_credit_note": "Credit note",
        "stmt_kind_payment": "Payment",
        "stmt_related_invoice": "invoice {invoice}",
        "stmt_summary_title": "Summary",
        "stmt_total_invoiced": "Invoiced and debited",
        "stmt_total_credited": "Credit notes",
        "stmt_total_paid": "Payments received",
        "stmt_aging_title": "Balance by age",
        "stmt_undated_note": "{count} payment(s) totalling {amount} have no recorded date (they predate the payments ledger) and are included in the opening balance.",
        "stmt_disclaimer": "Management document generated from the invoicing records. It is not a tax document.",
        "method_cash": "Cash",
        "method_bank_transfer": "Bank transfer",
        "method_card": "Card",
        "method_other": "Other",
        "aging_bucket_not_yet_due": "Not yet due",
        "aging_bucket_overdue_1_30": "1-30 days past due",
        "aging_bucket_overdue_31_60": "31-60 days past due",
        "aging_bucket_overdue_61_90": "61-90 days past due",
        "aging_bucket_overdue_90_plus": "90+ days past due",
        "aging_no_due_date": "No due date",
        "aging_total": "Total outstanding",
        "aging_open_invoices": "Open invoices",
        "aging_credits": "Credits / overpaid",
        "aging_customer": "Customer",
        "aging_total_row": "Total",
        "aging_no_customer": "(No customer)",
        "credit_note_title": "CREDIT NOTE",
        "debit_note_title": "DEBIT NOTE",
        "note_no_label": "Note #",
        "related_invoice_label": "Related invoice",
        "note_reason_label": "Reason",
        "note_email_body": "Attached is {note_number} from {organization}.",
        "tax_base_label": "base",
        "total_label": "Total",
        "no_customer": "No customer on file",
        "status_pending": "Pending",
        "status_paid": "Paid",
        "status_overdue": "Overdue",
        "email_subject": "Invoice {invoice_number}",
        "email_greeting": "Hello {name},",
        "email_intro": "Please find your invoice attached.",
        "email_invoice_number_label": "Invoice Number:",
        "email_due_date_label": "Due Date:",
        "email_total_label": "Total:",
        "email_payment_status_label": "Payment Status:",
        "email_thanks": "Thank you.",
        "password_reset_subject": "Reset your password",
        "password_reset_greeting": "Hello,",
        "password_reset_instructions": "We received a request to reset your password.",
        "password_reset_link_label": "Reset your password:",
        "password_reset_expiry": "This link expires in 30 minutes.",
        "password_reset_ignore": (
            "If you did not request this, you can safely ignore this email."
        ),
        "verification_subject": "Verify your email address",
        "verification_greeting": "Hello,",
        "verification_instructions": (
            "Please confirm your email address to finish setting up your account."
        ),
        "verification_link_label": "Verify your email:",
        "verification_expiry": "This link expires in 24 hours.",
        "verification_ignore": (
            "If you did not create an account, you can safely ignore this email."
        ),
        "assistant_no_data_note": "This organization has no invoices or customers yet.",
        "assistant_org_label": "Organization",
        "assistant_total_invoices_label": "Total Invoices",
        "assistant_total_customers_label": "Total Customers",
        "assistant_revenue_heading": "Revenue by Currency",
        "assistant_no_exchange_rate_note": (
            "No exchange-rate conversion has been performed between currencies "
            "— amounts in different currencies are never added together."
        ),
        "assistant_this_month_label": "this month",
        "assistant_last_month_label": "last month",
        "assistant_growth_label": "growth",
        "assistant_invoice_status_heading": "Invoices by Status",
        "assistant_recent_invoices_heading": "Recent Invoices",
        "assistant_overdue_invoices_heading": "Overdue Invoices",
        "assistant_no_overdue_invoices": "No overdue invoices.",
        "assistant_due_soon_invoices_heading": "Invoices Due Soon",
        "assistant_no_due_soon_invoices": "No invoices due soon.",
        "assistant_reminders_sent_label": (
            "{count} payment reminders sent in the last {days} days"
        ),
        "assistant_top_customers_heading": "Top Customers by Revenue",
        "assistant_top_products_heading": "Top Products & Services by Revenue",
        "assistant_products_label": "Products",
        "assistant_services_label": "Services",
        "assistant_dormant_products_heading": "Products That Stopped Selling",
        "assistant_no_dormant_products": "No products have stopped selling recently.",
        "assistant_days_since_last_sale": "{days} days since last sale",
        "assistant_stale_customers_heading": "Customers Not Invoiced Recently",
        "assistant_no_stale_customers": "All customers have been invoiced recently.",
        "assistant_never_invoiced": "never invoiced",
        "assistant_days_since_invoice": "{days} days since last invoice",
        "assistant_monthly_revenue_heading": "Monthly Revenue (last 6 months, by currency)",
        "assistant_monthly_volume_heading": (
            "Monthly Invoice Volume (last 6 months, all currencies combined — a count, not money)"
        ),
        "import_template_name_label": "Name",
        "import_template_email_label": "Email",
        "import_template_phone_label": "Phone",
        "import_template_address_label": "Address",
        "import_template_example_name": "Acme Inc.",
        "import_template_example_email": "billing@example.com",
        "import_template_example_phone": "+1 555 0100",
        "import_template_example_address": "123 Main St, Springfield",
        "import_template_example_tax_id": "12-3456789",
        "import_product_template_name_label": "Name",
        "import_product_template_description_label": "Description",
        "import_product_template_type_label": "Type",
        "import_product_template_sku_label": "SKU",
        "import_product_template_price_label": "Default Price",
        "import_product_template_currency_label": "Currency",
        "import_product_template_tax_rate_label": "Default Tax Rate",
        "import_product_template_example_name": "Hosting - Premium",
        "import_product_template_example_description": "Monthly premium hosting plan",
        "import_product_template_example_type": "service",
        "import_product_template_example_sku": "HOST-PREM",
        "import_product_template_example_price": "49.00",
        "import_product_template_example_tax_rate": "0.10",
        "insight_no_invoices_title": "No invoices yet",
        "insight_no_invoices_message": (
            "You haven't created any invoices yet — once you do, you'll see insights "
            "about revenue, overdue payments, and your customers here."
        ),
        "insight_no_invoices_suggestion": "Create your first invoice to get started.",
        "insight_first_invoice_title": "First invoice created",
        "insight_first_invoice_message": (
            "You've created your first invoice. As you add more, you'll start seeing "
            "trends and comparisons here."
        ),
        "insight_revenue_first_month_title": "First month with {currency} revenue",
        "insight_revenue_first_month_message": (
            "You've recorded {currency} {amount} in revenue this month — there's no "
            "prior month yet to compare it to."
        ),
        "insight_revenue_increase_title": "{currency} revenue up {percentage}%",
        "insight_revenue_increase_message": (
            "{currency} revenue this month is {this_month}, up from {last_month} "
            "last month ({percentage}%)."
        ),
        "insight_revenue_decline_title": "{currency} revenue down {percentage}%",
        "insight_revenue_decline_message": (
            "{currency} revenue this month is {this_month}, down from {last_month} "
            "last month ({percentage}%)."
        ),
        "insight_revenue_stable_title": "{currency} revenue holding steady",
        "insight_revenue_stable_message": (
            "{currency} revenue this month is {this_month}, close to last month's {last_month}."
        ),
        "insight_revenue_decline_suggestion": (
            "Review recent invoices and customer activity to understand the change."
        ),
        "insight_revenue_ask_question": "Explain why {currency} revenue changed this month.",
        "insight_overdue_title": "{count} overdue invoices in {currency}",
        "insight_overdue_message": (
            "{count} invoices totaling {currency} {amount} are overdue. The oldest, "
            "{oldest_invoice}, is {oldest_days} days overdue; the largest is "
            "{largest_invoice} at {currency} {largest_amount}."
        ),
        "insight_overdue_suggestion": "Follow up on the oldest or largest overdue invoices first.",
        "insight_pending_title": "High pending balance in {currency}",
        "insight_pending_message": (
            "{currency} {amount} is still pending payment — {percentage}% of this "
            "currency's total revenue."
        ),
        "insight_pending_suggestion": (
            "Review pending invoices and consider following up with customers."
        ),
        "insight_concentration_title": "Revenue concentrated in one customer ({currency})",
        "insight_concentration_message": (
            "{customer} accounts for {percentage}% of your {currency} revenue."
        ),
        "insight_concentration_suggestion": (
            "Consider diversifying your customer base to reduce this risk."
        ),
        "insight_concentration_ask_question": "Help me reduce customer concentration risk.",
        "insight_inactivity_title": "{count} customers gone quiet",
        "insight_inactivity_message": (
            "{count} previously active customers haven't been invoiced in a while — "
            "{customer} the longest, at {days} days."
        ),
        "insight_inactivity_suggestion": "Consider reaching out to check in.",
        "insight_inactivity_ask_question": (
            "Which inactive customers should I follow up with, starting with {customer}?"
        ),
        "insight_volume_first_month_title": "First month with invoices",
        "insight_volume_first_month_message": (
            "You created {count} invoices this month — there's no prior month yet to "
            "compare it to."
        ),
        "insight_volume_increase_title": "Invoice volume up {percentage}%",
        "insight_volume_decrease_title": "Invoice volume down {percentage}%",
        "insight_volume_message": (
            "You created {this_month} invoices this month, versus {last_month} last month."
        ),
        "insight_status_high_overdue_title": "High share of overdue invoices",
        "insight_status_high_overdue_message": (
            "{overdue} of your {total} invoices ({percentage}%) are overdue."
        ),
        "insight_status_all_pending_title": "All invoices still pending",
        "insight_status_all_pending_message": "All {count} of your invoices are still pending payment.",
        "insight_status_no_paid_title": "No invoices paid yet",
        "insight_status_no_paid_message": (
            "None of your invoices have been paid yet, and {overdue} are overdue."
        ),
        "insight_status_mostly_paid_title": "Most invoices paid",
        "insight_status_mostly_paid_message": (
            "{paid} of your {total} invoices ({percentage}%) are paid."
        ),
        "insight_multi_currency_title": "Tracking revenue in {count} currencies",
        "insight_multi_currency_message": (
            "You have revenue in {currencies}. Figures are always tracked separately "
            "per currency and never combined."
        ),
        "insight_data_quality_title": "A few things worth tidying up",
        "insight_data_quality_invoices_without_customer_message": (
            "{count} invoices have no customer attached."
        ),
        "insight_data_quality_customers_missing_phone_message": (
            "{count} customers have no phone number on file."
        ),
        "insight_data_quality_customers_never_invoiced_message": (
            "{count} customers have never been invoiced."
        ),
        "insight_data_quality_invoices_missing_due_date_message": (
            "{count} invoices have no due date on file."
        ),
        "insight_data_quality_products_never_invoiced_message": (
            "{count} products have never been invoiced."
        ),
        "insight_data_quality_products_dormant_message": (
            "{count} products haven't sold in over 90 days."
        ),
        "insight_top_product_title": "{product} is your top performer in {currency}",
        "insight_top_product_message": (
            "{product} generated {currency} {amount} in total revenue across "
            "{count} invoices."
        ),
        "insight_product_decline_title": "{product} revenue down {percentage}%",
        "insight_product_decline_message": (
            "{product} generated {currency} {this_month} this month, down from "
            "{currency} {last_month} last month ({percentage}%)."
        ),
        "insight_product_decline_suggestion": (
            "Consider checking in with customers who used to buy {product}."
        ),
        "insight_product_growth_title": "{product} revenue up {percentage}%",
        "insight_product_growth_message": (
            "{product} generated {currency} {this_month} this month, up from "
            "{currency} {last_month} last month ({percentage}%)."
        ),
        "insight_due_soon_title": "{count} invoices due soon in {currency}",
        "insight_due_soon_message": (
            "{count} invoices totaling {currency} {amount} are due within the next "
            "{days} days. The soonest, {soonest_invoice}, is due {soonest_due_date}."
        ),
        "insight_due_soon_suggestion": (
            "Consider sending a payment reminder before these come due."
        ),
        "payment_terms_label": "Payment Terms",
        "payment_terms_on_receipt": "Due on receipt",
        "payment_terms_net_days": "Net {days} days",
        "payment_terms_none": "—",
        "reminder_before_due_subject": "Reminder: Invoice {invoice_number} due soon",
        "reminder_before_due_greeting": "Hello {name},",
        "reminder_before_due_intro": (
            "This is a friendly reminder that your invoice is due in {days} day(s)."
        ),
        "reminder_due_today_subject": "Reminder: Invoice {invoice_number} due today",
        "reminder_due_today_greeting": "Hello {name},",
        "reminder_due_today_intro": "This is a friendly reminder that your invoice is due today.",
        "reminder_after_due_subject": "Overdue: Invoice {invoice_number}",
        "reminder_after_due_greeting": "Hello {name},",
        "reminder_after_due_intro": (
            "Our records show this invoice is now {days} day(s) past its due date."
        ),
        "reminder_invoice_number_label": "Invoice Number:",
        "reminder_due_date_label": "Due Date:",
        "reminder_total_label": "Amount Due:",
        "reminder_paid_so_far_label": "Already paid:",
        "reminder_closing": "Please let us know if you have any questions.",
        "reminder_thanks": "Thank you.",
        "quote_title": "Quote",
        "quote_no_label": "Quote No.",
        "quote_expiry_date_label": "Expiry Date",
        "quote_status_label": "Status",
        "status_draft": "Draft",
        "status_sent": "Sent",
        "status_accepted": "Accepted",
        "status_rejected": "Rejected",
        "status_expired": "Expired",
        "status_converted": "Converted",
        "quote_email_subject": "Quote {quote_number}",
        "quote_email_intro": "Please find your quote attached.",
        "quote_email_number_label": "Quote Number:",
        "quote_email_expiry_date_label": "Expiry Date:",
        "quote_email_accept_label": "Accept this quote:",
        "quote_email_reject_label": "Reject this quote:",
        "quote_reminder_before_expiry_subject": "Reminder: Quote {quote_number} expires soon",
        "quote_reminder_before_expiry_greeting": "Hello {name},",
        "quote_reminder_before_expiry_intro": (
            "This is a friendly reminder that your quote expires in {days} day(s)."
        ),
        "insight_quotes_pending_title": "{count} quotes awaiting response",
        "insight_quotes_pending_message": (
            "{count} quotes totaling {currency} {amount} have been sent and are "
            "still awaiting a response."
        ),
        "insight_quotes_pending_suggestion": "Consider following up with these customers.",
        "insight_quotes_expiring_title": "{count} quotes expiring soon in {currency}",
        "insight_quotes_expiring_message": (
            "{count} quotes totaling {currency} {amount} expire within the next "
            "{days} days."
        ),
        "insight_quotes_expiring_suggestion": "Follow up before these quotes expire.",
        "insight_quote_acceptance_rate_title": "Quote acceptance rate: {percentage}%",
        "insight_quote_acceptance_rate_message": (
            "Of your decided quotes, {percentage}% have been accepted."
        ),
        "insight_quote_rejection_trend_title": "Rising quote rejections",
        "insight_quote_rejection_trend_message": (
            "{count} quotes were rejected this month, more than usual."
        ),
        "insight_quote_rejection_trend_suggestion": (
            "Consider reviewing your recent quote pricing or terms."
        ),
        "insight_quotes_converted_title": "{count} quotes converted to invoices this month",
        "insight_quotes_converted_message": (
            "{count} accepted quotes were converted into invoices this month."
        ),
        "insight_repeated_rejections_title": "Repeated rejections from {customer}",
        "insight_repeated_rejections_message": (
            "{customer} has rejected {count} quotes."
        ),
        "insight_repeated_rejections_suggestion": (
            "Consider reaching out to understand their concerns before quoting again."
        ),
        "assistant_quotes_pending_heading": "Quotes Awaiting Response",
        "assistant_no_quotes_pending": "No quotes are currently awaiting a response.",
        "assistant_quotes_expired_heading": "Expired Quotes",
        "assistant_no_quotes_expired": "No expired quotes.",
        "assistant_quote_conversion_rate_label": (
            "Quote conversion rate: {percentage}% of decided quotes (accepted vs. rejected) have been accepted"
        ),

        "membership_role_owner": "Owner",
        "membership_role_admin": "Admin",
        "membership_role_member": "Member",
        "membership_role_viewer": "Viewer",

        "invitation_subject": "You've been invited to join {organization}",
        "invitation_greeting": "Hello,",
        "invitation_intro": "{inviter} has invited you to join {organization} as a {role}.",
        "invitation_accept_label": "Accept Invitation:",
        "invitation_expiry": "This invitation expires in 7 days.",
        "invitation_ignore": "If you weren't expecting this invitation, you can safely ignore this email.",
        "invitation_accepted_subject": "{organization}: your invitation was accepted",
        "invitation_accepted_greeting": "Hello,",
        "invitation_accepted_body": "{email} has accepted your invitation to join {organization} as a {role}.",

        "insight_team_summary_title": "{count} team members",
        "insight_team_summary_message": "Your team has {count} members: {breakdown}.",
        "insight_team_pending_invitations_title": "{count} invitations awaiting response",
        "insight_team_pending_invitations_message": "{count} invitations have been sent and are still awaiting a response.",
        "insight_team_pending_invitations_suggestion": "Consider resending or following up on invitations that have been pending a while.",
        "insight_team_only_one_owner_title": "You're the only owner",
        "insight_team_only_one_owner_message": "This organization currently has only one owner. Consider granting a trusted teammate admin access for redundancy.",
        "insight_team_recent_joins_title": "{count} new team members recently",
        "insight_team_recent_joins_message": "{count} new team members joined in the last 30 days.",

        "assistant_team_heading": "Team",
        "assistant_team_size_label": "Team size",
        "assistant_team_owners_label": "Owners",
        "assistant_team_admins_label": "Admins",
        "assistant_team_pending_invitations_heading": "Pending Invitations",
        "assistant_no_pending_invitations": "No pending invitations.",
        "assistant_team_recent_members_heading": "Recent Team Members",
        "assistant_no_recent_members": "No members have joined recently.",
        "assistant_invited_by_label": "invited by",

        # Phase 23 -- the experimental WhatsApp assistant's channel-
        # specific reply text (app.whatsapp.service). Kept alongside the
        # existing assistant_* context strings above since both are
        # organization-language-aware backend copy, distinct from the
        # frontend's own translations.ts.
        "whatsapp_help_message": (
            "Available commands:\n"
            "- Search customer/product/quote/invoice\n"
            "- List pending/overdue invoices\n"
            "- Check invoice status\n"
            "- Show this month's sales/revenue\n"
            "- Show business summary\n"
            "- \"Send invoice INV-...\" / \"Send quote QUO-...\"\n"
            "- Create customer/product/quote/invoice\n"
            "- Mark invoice as paid\n"
            "- Send quote/invoice\n\n"
            "Reply CONFIRM to approve a pending action, CANCEL to stop it, "
            "or \"forget context\" to start a new conversation."
        ),
        "whatsapp_context_forgotten": "Okay, I've forgotten our previous conversation.",
        "whatsapp_not_linked": (
            "This number isn't linked to an account yet. Open Settings -> WhatsApp "
            "in the app to link it."
        ),
        "whatsapp_link_expired_or_invalid": (
            "That code isn't valid or has expired. Request a new one from Settings -> WhatsApp."
        ),
        "whatsapp_link_too_many_attempts": (
            "Too many incorrect codes. Request a new one from Settings -> WhatsApp."
        ),
        "whatsapp_link_confirmed": "Your number is linked. You can now use the assistant here.",
        "whatsapp_access_revoked": "You no longer have access to this organization from WhatsApp.",
        "whatsapp_transport_disabled": "The WhatsApp assistant is currently unavailable.",
        "whatsapp_plan_restricted": "WhatsApp isn't included in your organization's current plan.",
        "whatsapp_voice_plan_restricted": "Voice messages aren't included in your organization's current plan.",
        "whatsapp_quota_exceeded": "This organization has reached its monthly WhatsApp usage limit.",
        "whatsapp_no_pending_action": "There's no pending action to confirm or cancel.",
        "whatsapp_action_cancelled": "Cancelled.",
        "whatsapp_transcription_unavailable": "Voice transcription isn't configured yet. Please type your message instead.",
        "whatsapp_audio_too_large": "That voice message is too long or too large. Please send a shorter one.",
        "whatsapp_audio_invalid_format": "That audio format isn't supported.",
        "whatsapp_transcript_prefix": "I heard:",
        "whatsapp_document_not_found": "I couldn't find that invoice or quote.",
        "whatsapp_document_sent": "Sending it now — you'll receive it here shortly.",
        "whatsapp_generic_error": "Something went wrong processing that. Please try again.",

        # Phase 25 -- in-app/email notification copy (app.notifications.copy),
        # one title/body pair per app.webhook_event_type.WebhookEventType.
        # Rendered per-recipient in each recipient's own resolved language
        # (see app.localization.resolve_recipient_language) -- the same
        # `t(language, key).format(**kwargs)` convention every email
        # template above already uses.
        "notif_customer_created_title": "Customer created",
        "notif_customer_created_body": "{name} was added as a customer.",
        "notif_customer_updated_title": "Customer updated",
        "notif_customer_updated_body": "{name}'s details were updated.",
        "notif_customer_deleted_title": "Customer deleted",
        "notif_customer_deleted_body": "{name} was deleted.",
        "notif_product_created_title": "Product created",
        "notif_product_created_body": "{name} was added to your catalog.",
        "notif_product_updated_title": "Product updated",
        "notif_product_updated_body": "{name} was updated.",
        "notif_product_archived_title": "Product archived",
        "notif_product_archived_body": "{name} was archived.",
        "notif_product_restored_title": "Product restored",
        "notif_product_restored_body": "{name} was restored.",
        "notif_quote_created_title": "Quote created",
        "notif_quote_created_body": "Quote {quote_number} was created.",
        "notif_quote_updated_title": "Quote updated",
        "notif_quote_updated_body": "Quote {quote_number} was updated.",
        "notif_quote_deleted_title": "Quote deleted",
        "notif_quote_deleted_body": "Quote {quote_number} was deleted.",
        "notif_quote_sent_title": "Quote sent",
        "notif_quote_sent_body": "Quote {quote_number} was sent to {customer}.",
        "notif_quote_accepted_title": "Quote accepted",
        "notif_quote_accepted_body": "Quote {quote_number} was accepted.",
        "notif_quote_rejected_title": "Quote rejected",
        "notif_quote_rejected_body": "Quote {quote_number} was rejected.",
        "notif_quote_converted_title": "Quote converted",
        "notif_quote_converted_body": "Quote {quote_number} was converted into an invoice.",
        "notif_invoice_created_title": "Invoice created",
        "notif_invoice_created_body": "Invoice {invoice_number} was created.",
        "notif_invoice_updated_title": "Invoice updated",
        "notif_invoice_updated_body": "Invoice {invoice_number} was updated.",
        "notif_invoice_sent_title": "Invoice sent",
        "notif_invoice_sent_body": "Invoice {invoice_number} was sent to {customer}.",
        "notif_organization_plan_changed_title": "Plan changed",
        "notif_organization_plan_changed_body": "Your organization's plan changed to {plan_label}.",
        "notif_financial_insight_requested_title": "Financial analysis requested",
        "notif_financial_insight_requested_body": "An AI financial analysis was requested for your organization.",
        "notif_financial_insight_generated_title": "Financial analysis ready",
        "notif_financial_insight_generated_body": "Your AI financial analysis report is ready to view.",
        "notif_financial_insight_failed_title": "Financial analysis failed",
        "notif_financial_insight_failed_body": (
            "We couldn't generate your AI financial analysis this time. "
            "You can try again from the Financial Dashboard."
        ),
        "notif_generic_fallback_body": "An event occurred in your organization.",
        "notif_default_customer_label": "A customer",
        "notif_default_product_label": "A product",
        "notif_default_quote_label": "A quote",
        "notif_default_invoice_label": "An invoice",
        "notif_default_customer_reference": "the customer",
        "notif_default_plan_label": "a new plan",
    },
    "es": {
        "invoice_title": "Factura",
        "invoice_no_label": "Nº de factura",
        "created_label": "Fecha de emisión",
        "due_date_label": "Fecha de vencimiento",
        "payment_status_label": "Estado",
        "from_label": "Emisor",
        "bill_to_label": "Cliente",
        "line_description_label": "Descripción",
        "line_quantity_label": "Cantidad",
        "line_unit_price_label": "Precio unitario",
        "line_total_label": "Total de línea",
        "subtotal_label": "Subtotal",
        "tax_amount_label": "Impuesto",
        "tax_exempt_label": "Exento",
        "notif_credit_note_kind": "Nota de cr\u00e9dito",
        "notif_debit_note_kind": "Nota de d\u00e9bito",
        "notif_adjustment_note_created_title": "{kind} creada",
        "notif_adjustment_note_created_body": "Se cre\u00f3 {note_number} como borrador.",
        "notif_adjustment_note_issued_title": "{kind} emitida",
        "notif_adjustment_note_issued_body": "Se emiti\u00f3 {note_number} por {currency} {total}.",
        "notif_adjustment_note_voided_title": "{kind} anulada",
        "notif_adjustment_note_voided_body": "Se anul\u00f3 {note_number} y ya no afecta la factura.",
        "notif_adjustment_note_sent_title": "{kind} enviada",
        "notif_adjustment_note_sent_body": "Se envi\u00f3 {note_number} por correo al cliente.",
        # Phase 34 -- libro de pagos: notificaciones y mensajes de error.
        "notif_payment_recorded_title": "Pago registrado",
        "notif_payment_recorded_body": "Se registr\u00f3 un pago de {currency} {amount} en la factura {invoice_number}. Saldo pendiente: {currency} {balance_due}.",
        "notif_payment_voided_title": "Pago anulado",
        "notif_payment_voided_body": "Se anul\u00f3 un pago de {currency} {amount} en la factura {invoice_number}. Saldo pendiente: {currency} {balance_due}.",
        "payment_error_exceeds_balance": "Este pago de {currency} {requested} supera el saldo pendiente de {currency} {balance_due}.",
        "payment_error_currency_mismatch": "La moneda del pago ({payment_currency}) debe coincidir con la de la factura ({invoice_currency}).",
        "payment_error_future_date": "Un pago no puede tener fecha futura.",
        "payment_error_date_required": "Se requiere la fecha del pago.",
        "payment_error_invalid_amount": "El monto del pago debe ser mayor que cero y tener como m\u00e1ximo dos decimales.",
        "payment_error_already_void": "Este pago ya est\u00e1 anulado.",
        "payment_error_payments_exist": "Esta factura tiene pagos registrados a mano. An\u00fadelos individualmente en lugar de marcar la factura como no pagada.",
        "payment_error_not_found": "Pago no encontrado.",
        # Phase 35 -- reportes de cuentas por cobrar: mensajes de error.
        "report_error_invalid_date": "La fecha del reporte no puede ser futura.",
        "report_error_invalid_period": "El per\u00edodo del estado de cuenta no es v\u00e1lido: debe terminar hoy o antes, y no empezar despu\u00e9s de su fin.",
        "report_error_customer_not_found": "Cliente no encontrado.",
        "report_error_currency_required": "Esta organizaci\u00f3n tiene facturas en m\u00e1s de una moneda; eleg\u00ed cu\u00e1l exportar.",
        # Phase 35 -- PDF del estado de cuenta y CSV del reporte de antigüedad.
        "stmt_title": "ESTADO DE CUENTA",
        "stmt_customer_label": "Cliente",
        "stmt_period_label": "Per\u00edodo",
        "stmt_currency_label": "Moneda",
        "stmt_generated_label": "Generado",
        "stmt_col_date": "Fecha",
        "stmt_col_description": "Descripci\u00f3n",
        "stmt_col_charges": "Cargos",
        "stmt_col_credits": "Cr\u00e9ditos y pagos",
        "stmt_col_balance": "Saldo",
        "stmt_opening": "Saldo anterior",
        "stmt_closing": "Saldo final",
        "stmt_no_activity": "Sin movimientos en este per\u00edodo.",
        "stmt_kind_invoice": "Factura",
        "stmt_kind_debit_note": "Nota de d\u00e9bito",
        "stmt_kind_credit_note": "Nota de cr\u00e9dito",
        "stmt_kind_payment": "Pago",
        "stmt_related_invoice": "factura {invoice}",
        "stmt_summary_title": "Resumen",
        "stmt_total_invoiced": "Facturado y debitado",
        "stmt_total_credited": "Notas de cr\u00e9dito",
        "stmt_total_paid": "Pagos recibidos",
        "stmt_aging_title": "Antig\u00fcedad del saldo",
        "stmt_undated_note": "{count} pago(s) por un total de {amount} no tienen fecha registrada (son anteriores al registro de pagos) y est\u00e1n incluidos en el saldo anterior.",
        "stmt_disclaimer": "Documento de gesti\u00f3n generado a partir de los registros de facturaci\u00f3n. No es un documento tributario.",
        "method_cash": "Efectivo",
        "method_bank_transfer": "Transferencia bancaria",
        "method_card": "Tarjeta",
        "method_other": "Otro",
        "aging_bucket_not_yet_due": "Sin vencer",
        "aging_bucket_overdue_1_30": "Vencido 1-30 d\u00edas",
        "aging_bucket_overdue_31_60": "Vencido 31-60 d\u00edas",
        "aging_bucket_overdue_61_90": "Vencido 61-90 d\u00edas",
        "aging_bucket_overdue_90_plus": "Vencido m\u00e1s de 90 d\u00edas",
        "aging_no_due_date": "Sin fecha de vencimiento",
        "aging_total": "Total pendiente",
        "aging_open_invoices": "Facturas abiertas",
        "aging_credits": "Cr\u00e9ditos / pagado de m\u00e1s",
        "aging_customer": "Cliente",
        "aging_total_row": "Total",
        "aging_no_customer": "(Sin cliente)",
        "credit_note_title": "NOTA DE CR\u00c9DITO",
        "debit_note_title": "NOTA DE D\u00c9BITO",
        "note_no_label": "Nota N\u00b0",
        "related_invoice_label": "Factura relacionada",
        "note_reason_label": "Motivo",
        "note_email_body": "Adjunto encontrar\u00e1s {note_number} de {organization}.",
        "tax_base_label": "base",
        "total_label": "Total",
        "no_customer": "Sin cliente registrado",
        "status_pending": "Pendiente",
        "status_paid": "Pagada",
        "status_overdue": "Vencida",
        "email_subject": "Factura {invoice_number}",
        "email_greeting": "Hola {name},",
        "email_intro": "Adjuntamos su factura.",
        "email_invoice_number_label": "Número de factura:",
        "email_due_date_label": "Fecha de vencimiento:",
        "email_total_label": "Total:",
        "email_payment_status_label": "Estado de pago:",
        "email_thanks": "Gracias.",
        "password_reset_subject": "Restablece tu contraseña",
        "password_reset_greeting": "Hola,",
        "password_reset_instructions": "Recibimos una solicitud para restablecer tu contraseña.",
        "password_reset_link_label": "Restablece tu contraseña:",
        "password_reset_expiry": "Este enlace expira en 30 minutos.",
        "password_reset_ignore": (
            "Si no solicitaste esto, puedes ignorar este correo de forma segura."
        ),
        "verification_subject": "Verifica tu dirección de correo",
        "verification_greeting": "Hola,",
        "verification_instructions": (
            "Por favor confirma tu dirección de correo para terminar de configurar tu cuenta."
        ),
        "verification_link_label": "Verifica tu correo:",
        "verification_expiry": "Este enlace expira en 24 horas.",
        "verification_ignore": (
            "Si no creaste una cuenta, puedes ignorar este correo de forma segura."
        ),
        "assistant_no_data_note": "Esta empresa aún no tiene facturas ni clientes.",
        "assistant_org_label": "Empresa",
        "assistant_total_invoices_label": "Facturas totales",
        "assistant_total_customers_label": "Clientes totales",
        "assistant_revenue_heading": "Ingresos por moneda",
        "assistant_no_exchange_rate_note": (
            "No se ha realizado ninguna conversión de tipo de cambio entre monedas: "
            "los montos en distintas monedas nunca se suman entre sí."
        ),
        "assistant_this_month_label": "este mes",
        "assistant_last_month_label": "mes anterior",
        "assistant_growth_label": "crecimiento",
        "assistant_invoice_status_heading": "Facturas por estado",
        "assistant_recent_invoices_heading": "Facturas recientes",
        "assistant_overdue_invoices_heading": "Facturas vencidas",
        "assistant_no_overdue_invoices": "No hay facturas vencidas.",
        "assistant_due_soon_invoices_heading": "Facturas que vencen pronto",
        "assistant_no_due_soon_invoices": "No hay facturas que venzan pronto.",
        "assistant_reminders_sent_label": (
            "{count} recordatorios de pago enviados en los últimos {days} días"
        ),
        "assistant_top_customers_heading": "Mejores clientes por ingresos",
        "assistant_top_products_heading": "Mejores productos y servicios por ingresos",
        "assistant_products_label": "Productos",
        "assistant_services_label": "Servicios",
        "assistant_dormant_products_heading": "Productos que dejaron de venderse",
        "assistant_no_dormant_products": "Ningún producto ha dejado de venderse recientemente.",
        "assistant_days_since_last_sale": "{days} días desde la última venta",
        "assistant_stale_customers_heading": "Clientes sin facturar recientemente",
        "assistant_no_stale_customers": "Todos los clientes han sido facturados recientemente.",
        "assistant_never_invoiced": "nunca facturado",
        "assistant_days_since_invoice": "{days} días desde la última factura",
        "assistant_monthly_revenue_heading": "Ingresos mensuales (últimos 6 meses, por moneda)",
        "assistant_monthly_volume_heading": (
            "Volumen mensual de facturas (últimos 6 meses, todas las monedas combinadas — es un conteo, no dinero)"
        ),
        "import_template_name_label": "Nombre",
        "import_template_email_label": "Correo electrónico",
        "import_template_phone_label": "Teléfono",
        "import_template_address_label": "Dirección",
        "import_template_example_name": "Acme S.A.",
        "import_template_example_email": "facturacion@ejemplo.com",
        "import_template_example_phone": "+598 99 123 456",
        "import_template_example_address": "Av. Principal 123, Montevideo",
        "import_template_example_tax_id": "12345678-9",
        "import_product_template_name_label": "Nombre",
        "import_product_template_description_label": "Descripción",
        "import_product_template_type_label": "Tipo",
        "import_product_template_sku_label": "SKU",
        "import_product_template_price_label": "Precio predeterminado",
        "import_product_template_currency_label": "Moneda",
        "import_product_template_tax_rate_label": "Impuesto predeterminado",
        "import_product_template_example_name": "Hosting - Premium",
        "import_product_template_example_description": "Plan de hosting premium mensual",
        "import_product_template_example_type": "servicio",
        "import_product_template_example_sku": "HOST-PREM",
        "import_product_template_example_price": "49.00",
        "import_product_template_example_tax_rate": "0.10",
        "insight_no_invoices_title": "Aún no hay facturas",
        "insight_no_invoices_message": (
            "Todavía no has creado ninguna factura — cuando lo hagas, aquí verás "
            "información sobre ingresos, pagos vencidos y tus clientes."
        ),
        "insight_no_invoices_suggestion": "Crea tu primera factura para comenzar.",
        "insight_first_invoice_title": "Primera factura creada",
        "insight_first_invoice_message": (
            "Creaste tu primera factura. A medida que agregues más, aquí comenzarás "
            "a ver tendencias y comparaciones."
        ),
        "insight_revenue_first_month_title": "Primer mes con ingresos en {currency}",
        "insight_revenue_first_month_message": (
            "Registraste {currency} {amount} en ingresos este mes — todavía no hay "
            "un mes anterior con el que compararlo."
        ),
        "insight_revenue_increase_title": "Los ingresos en {currency} subieron {percentage}%",
        "insight_revenue_increase_message": (
            "Los ingresos en {currency} este mes son {this_month}, frente a "
            "{last_month} el mes pasado ({percentage}%)."
        ),
        "insight_revenue_decline_title": "Los ingresos en {currency} bajaron {percentage}%",
        "insight_revenue_decline_message": (
            "Los ingresos en {currency} este mes son {this_month}, frente a "
            "{last_month} el mes pasado ({percentage}%)."
        ),
        "insight_revenue_stable_title": "Los ingresos en {currency} se mantienen estables",
        "insight_revenue_stable_message": (
            "Los ingresos en {currency} este mes son {this_month}, cerca de los "
            "{last_month} del mes pasado."
        ),
        "insight_revenue_decline_suggestion": (
            "Revisa las facturas recientes y la actividad de los clientes para entender el cambio."
        ),
        "insight_revenue_ask_question": "Explica por qué cambiaron los ingresos en {currency} este mes.",
        "insight_overdue_title": "{count} facturas vencidas en {currency}",
        "insight_overdue_message": (
            "{count} facturas por un total de {currency} {amount} están vencidas. "
            "La más antigua, {oldest_invoice}, lleva {oldest_days} días vencida; la "
            "más grande es {largest_invoice} por {currency} {largest_amount}."
        ),
        "insight_overdue_suggestion": (
            "Da seguimiento primero a las facturas vencidas más antiguas o más grandes."
        ),
        "insight_pending_title": "Saldo pendiente alto en {currency}",
        "insight_pending_message": (
            "{currency} {amount} sigue pendiente de pago — el {percentage}% de los "
            "ingresos totales en esta moneda."
        ),
        "insight_pending_suggestion": (
            "Revisa las facturas pendientes y considera dar seguimiento a los clientes."
        ),
        "insight_concentration_title": "Ingresos concentrados en un cliente ({currency})",
        "insight_concentration_message": (
            "{customer} representa el {percentage}% de tus ingresos en {currency}."
        ),
        "insight_concentration_suggestion": (
            "Considera diversificar tu base de clientes para reducir este riesgo."
        ),
        "insight_concentration_ask_question": "Ayúdame a reducir el riesgo de concentración de clientes.",
        "insight_inactivity_title": "{count} clientes sin actividad reciente",
        "insight_inactivity_message": (
            "{count} clientes antes activos no han sido facturados en un tiempo — "
            "{customer} es quien más tiempo lleva, con {days} días."
        ),
        "insight_inactivity_suggestion": "Considera contactarlos para saber cómo están.",
        "insight_inactivity_ask_question": (
            "¿A qué clientes inactivos debería dar seguimiento, empezando por {customer}?"
        ),
        "insight_volume_first_month_title": "Primer mes con facturas",
        "insight_volume_first_month_message": (
            "Creaste {count} facturas este mes — todavía no hay un mes anterior con "
            "el que compararlo."
        ),
        "insight_volume_increase_title": "El volumen de facturas subió {percentage}%",
        "insight_volume_decrease_title": "El volumen de facturas bajó {percentage}%",
        "insight_volume_message": (
            "Creaste {this_month} facturas este mes, frente a {last_month} el mes pasado."
        ),
        "insight_status_high_overdue_title": "Alta proporción de facturas vencidas",
        "insight_status_high_overdue_message": (
            "{overdue} de tus {total} facturas ({percentage}%) están vencidas."
        ),
        "insight_status_all_pending_title": "Todas las facturas siguen pendientes",
        "insight_status_all_pending_message": (
            "Las {count} facturas que tienes siguen pendientes de pago."
        ),
        "insight_status_no_paid_title": "Aún no se ha pagado ninguna factura",
        "insight_status_no_paid_message": (
            "Ninguna de tus facturas se ha pagado todavía, y {overdue} están vencidas."
        ),
        "insight_status_mostly_paid_title": "La mayoría de las facturas están pagadas",
        "insight_status_mostly_paid_message": (
            "{paid} de tus {total} facturas ({percentage}%) están pagadas."
        ),
        "insight_multi_currency_title": "Ingresos registrados en {count} monedas",
        "insight_multi_currency_message": (
            "Tienes ingresos en {currencies}. Los montos siempre se registran por "
            "separado en cada moneda y nunca se combinan."
        ),
        "insight_data_quality_title": "Algunos detalles para ordenar",
        "insight_data_quality_invoices_without_customer_message": (
            "{count} facturas no tienen un cliente asociado."
        ),
        "insight_data_quality_customers_missing_phone_message": (
            "{count} clientes no tienen un teléfono registrado."
        ),
        "insight_data_quality_customers_never_invoiced_message": (
            "{count} clientes nunca han sido facturados."
        ),
        "insight_data_quality_invoices_missing_due_date_message": (
            "{count} facturas no tienen una fecha de vencimiento registrada."
        ),
        "insight_data_quality_products_never_invoiced_message": (
            "{count} productos nunca han sido facturados."
        ),
        "insight_data_quality_products_dormant_message": (
            "{count} productos no se han vendido en más de 90 días."
        ),
        "insight_top_product_title": "{product} es tu producto más vendido en {currency}",
        "insight_top_product_message": (
            "{product} generó {currency} {amount} en ingresos totales en "
            "{count} facturas."
        ),
        "insight_product_decline_title": "Los ingresos de {product} bajaron {percentage}%",
        "insight_product_decline_message": (
            "{product} generó {currency} {this_month} este mes, frente a "
            "{currency} {last_month} el mes pasado ({percentage}%)."
        ),
        "insight_product_decline_suggestion": (
            "Considera contactar a los clientes que solían comprar {product}."
        ),
        "insight_product_growth_title": "Los ingresos de {product} subieron {percentage}%",
        "insight_product_growth_message": (
            "{product} generó {currency} {this_month} este mes, frente a "
            "{currency} {last_month} el mes pasado ({percentage}%)."
        ),
        "insight_due_soon_title": "{count} facturas vencen pronto en {currency}",
        "insight_due_soon_message": (
            "{count} facturas por un total de {currency} {amount} vencen dentro de los "
            "próximos {days} días. La más próxima, {soonest_invoice}, vence el {soonest_due_date}."
        ),
        "insight_due_soon_suggestion": (
            "Considera enviar un recordatorio de pago antes de que venzan."
        ),
        "payment_terms_label": "Términos de pago",
        "payment_terms_on_receipt": "Pago al recibir",
        "payment_terms_net_days": "Neto {days} días",
        "payment_terms_none": "—",
        "reminder_before_due_subject": "Recordatorio: Factura {invoice_number} vence pronto",
        "reminder_before_due_greeting": "Hola {name},",
        "reminder_before_due_intro": (
            "Este es un recordatorio de que su factura vence en {days} día(s)."
        ),
        "reminder_due_today_subject": "Recordatorio: Factura {invoice_number} vence hoy",
        "reminder_due_today_greeting": "Hola {name},",
        "reminder_due_today_intro": "Este es un recordatorio de que su factura vence hoy.",
        "reminder_after_due_subject": "Vencida: Factura {invoice_number}",
        "reminder_after_due_greeting": "Hola {name},",
        "reminder_after_due_intro": (
            "Nuestros registros muestran que esta factura lleva {days} día(s) vencida."
        ),
        "reminder_invoice_number_label": "Número de factura:",
        "reminder_due_date_label": "Fecha de vencimiento:",
        "reminder_total_label": "Monto adeudado:",
        "reminder_paid_so_far_label": "Ya pagado:",
        "reminder_closing": "No dude en contactarnos si tiene alguna pregunta.",
        "reminder_thanks": "Gracias.",
        "quote_title": "Presupuesto",
        "quote_no_label": "Nº de presupuesto",
        "quote_expiry_date_label": "Fecha de vencimiento",
        "quote_status_label": "Estado",
        "status_draft": "Borrador",
        "status_sent": "Enviado",
        "status_accepted": "Aceptado",
        "status_rejected": "Rechazado",
        "status_expired": "Vencido",
        "status_converted": "Convertido",
        "quote_email_subject": "Presupuesto {quote_number}",
        "quote_email_intro": "Adjuntamos su presupuesto.",
        "quote_email_number_label": "Número de presupuesto:",
        "quote_email_expiry_date_label": "Fecha de vencimiento:",
        "quote_email_accept_label": "Aceptar este presupuesto:",
        "quote_email_reject_label": "Rechazar este presupuesto:",
        "quote_reminder_before_expiry_subject": "Recordatorio: El presupuesto {quote_number} vence pronto",
        "quote_reminder_before_expiry_greeting": "Hola {name},",
        "quote_reminder_before_expiry_intro": (
            "Este es un recordatorio de que su presupuesto vence en {days} día(s)."
        ),
        "insight_quotes_pending_title": "{count} presupuestos esperando respuesta",
        "insight_quotes_pending_message": (
            "{count} presupuestos por un total de {currency} {amount} fueron enviados "
            "y siguen esperando una respuesta."
        ),
        "insight_quotes_pending_suggestion": "Considera dar seguimiento a estos clientes.",
        "insight_quotes_expiring_title": "{count} presupuestos vencen pronto en {currency}",
        "insight_quotes_expiring_message": (
            "{count} presupuestos por un total de {currency} {amount} vencen dentro "
            "de los próximos {days} días."
        ),
        "insight_quotes_expiring_suggestion": "Da seguimiento antes de que venzan estos presupuestos.",
        "insight_quote_acceptance_rate_title": "Tasa de aceptación de presupuestos: {percentage}%",
        "insight_quote_acceptance_rate_message": (
            "De tus presupuestos decididos, el {percentage}% fueron aceptados."
        ),
        "insight_quote_rejection_trend_title": "Aumento de presupuestos rechazados",
        "insight_quote_rejection_trend_message": (
            "Se rechazaron {count} presupuestos este mes, más de lo habitual."
        ),
        "insight_quote_rejection_trend_suggestion": (
            "Considera revisar los precios o condiciones de tus presupuestos recientes."
        ),
        "insight_quotes_converted_title": "{count} presupuestos convertidos a facturas este mes",
        "insight_quotes_converted_message": (
            "{count} presupuestos aceptados se convirtieron en facturas este mes."
        ),
        "insight_repeated_rejections_title": "Rechazos repetidos de {customer}",
        "insight_repeated_rejections_message": (
            "{customer} ha rechazado {count} presupuestos."
        ),
        "insight_repeated_rejections_suggestion": (
            "Considera contactarlo para entender sus inquietudes antes de volver a cotizar."
        ),
        "assistant_quotes_pending_heading": "Presupuestos Esperando Respuesta",
        "assistant_no_quotes_pending": "No hay presupuestos esperando respuesta actualmente.",
        "assistant_quotes_expired_heading": "Presupuestos Vencidos",
        "assistant_no_quotes_expired": "No hay presupuestos vencidos.",
        "assistant_quote_conversion_rate_label": (
            "Tasa de conversión de presupuestos: {percentage}% de los presupuestos decididos "
            "(aceptados vs. rechazados) fueron aceptados"
        ),

        "membership_role_owner": "Propietario",
        "membership_role_admin": "Administrador",
        "membership_role_member": "Miembro",
        "membership_role_viewer": "Espectador",

        "invitation_subject": "Te han invitado a unirte a {organization}",
        "invitation_greeting": "Hola,",
        "invitation_intro": "{inviter} te ha invitado a unirte a {organization} como {role}.",
        "invitation_accept_label": "Aceptar invitación:",
        "invitation_expiry": "Esta invitación vence en 7 días.",
        "invitation_ignore": "Si no esperabas esta invitación, puedes ignorar este correo de forma segura.",
        "invitation_accepted_subject": "{organization}: tu invitación fue aceptada",
        "invitation_accepted_greeting": "Hola,",
        "invitation_accepted_body": "{email} aceptó tu invitación para unirse a {organization} como {role}.",

        "insight_team_summary_title": "{count} miembros del equipo",
        "insight_team_summary_message": "Tu equipo tiene {count} miembros: {breakdown}.",
        "insight_team_pending_invitations_title": "{count} invitaciones esperando respuesta",
        "insight_team_pending_invitations_message": "{count} invitaciones fueron enviadas y siguen esperando una respuesta.",
        "insight_team_pending_invitations_suggestion": "Considera reenviar o dar seguimiento a las invitaciones que llevan tiempo pendientes.",
        "insight_team_only_one_owner_title": "Eres el único propietario",
        "insight_team_only_one_owner_message": "Esta organización actualmente tiene un solo propietario. Considera otorgar acceso de administrador a un colaborador de confianza como respaldo.",
        "insight_team_recent_joins_title": "{count} nuevos miembros del equipo recientemente",
        "insight_team_recent_joins_message": "{count} nuevos miembros del equipo se unieron en los últimos 30 días.",

        "assistant_team_heading": "Equipo",
        "assistant_team_size_label": "Tamaño del equipo",
        "assistant_team_owners_label": "Propietarios",
        "assistant_team_admins_label": "Administradores",
        "assistant_team_pending_invitations_heading": "Invitaciones Pendientes",
        "assistant_no_pending_invitations": "No hay invitaciones pendientes.",
        "assistant_team_recent_members_heading": "Miembros Recientes del Equipo",
        "assistant_no_recent_members": "Ningún miembro se ha unido recientemente.",
        "assistant_invited_by_label": "invitado por",

        "whatsapp_help_message": (
            "Comandos disponibles:\n"
            "- Buscar cliente/producto/presupuesto/factura\n"
            "- Listar facturas pendientes/vencidas\n"
            "- Consultar estado de factura\n"
            "- Mostrar ventas/ingresos del mes\n"
            "- Mostrar resumen del negocio\n"
            "- \"Mandame la factura INV-...\" / \"Mandame el presupuesto QUO-...\"\n"
            "- Crear cliente/producto/presupuesto/factura\n"
            "- Marcar factura como pagada\n"
            "- Enviar presupuesto/factura\n\n"
            "Respondé CONFIRMAR para aprobar una acción pendiente, CANCELAR para detenerla, "
            "o \"olvidar contexto\" para empezar una conversación nueva."
        ),
        "whatsapp_context_forgotten": "Listo, olvidé nuestra conversación anterior.",
        "whatsapp_not_linked": (
            "Este número todavía no está vinculado a ninguna cuenta. Abrí Configuración -> "
            "WhatsApp en la aplicación para vincularlo."
        ),
        "whatsapp_link_expired_or_invalid": (
            "Ese código no es válido o ya venció. Solicitá uno nuevo desde Configuración -> WhatsApp."
        ),
        "whatsapp_link_too_many_attempts": (
            "Demasiados códigos incorrectos. Solicitá uno nuevo desde Configuración -> WhatsApp."
        ),
        "whatsapp_link_confirmed": "Tu número quedó vinculado. Ya podés usar el asistente desde acá.",
        "whatsapp_access_revoked": "Ya no tenés acceso a esta organización desde WhatsApp.",
        "whatsapp_transport_disabled": "El asistente de WhatsApp no está disponible en este momento.",
        "whatsapp_plan_restricted": "WhatsApp no está incluido en el plan actual de tu organización.",
        "whatsapp_voice_plan_restricted": "Los mensajes de voz no están incluidos en el plan actual de tu organización.",
        "whatsapp_quota_exceeded": "Esta organización alcanzó su límite mensual de uso de WhatsApp.",
        "whatsapp_no_pending_action": "No hay ninguna acción pendiente para confirmar o cancelar.",
        "whatsapp_action_cancelled": "Cancelado.",
        "whatsapp_transcription_unavailable": "La transcripción de voz todavía no está configurada. Escribí tu mensaje en su lugar.",
        "whatsapp_audio_too_large": "Ese audio es demasiado largo o pesado. Enviá uno más corto.",
        "whatsapp_audio_invalid_format": "Ese formato de audio no es compatible.",
        "whatsapp_transcript_prefix": "Escuché:",
        "whatsapp_document_not_found": "No encontré esa factura o presupuesto.",
        "whatsapp_document_sent": "Enviándolo ahora — lo vas a recibir acá en breve.",
        "whatsapp_generic_error": "Algo salió mal al procesar eso. Intentá de nuevo.",

        "notif_customer_created_title": "Cliente creado",
        "notif_customer_created_body": "{name} fue agregado como cliente.",
        "notif_customer_updated_title": "Cliente actualizado",
        "notif_customer_updated_body": "Se actualizaron los datos de {name}.",
        "notif_customer_deleted_title": "Cliente eliminado",
        "notif_customer_deleted_body": "{name} fue eliminado.",
        "notif_product_created_title": "Producto creado",
        "notif_product_created_body": "{name} fue agregado a tu catálogo.",
        "notif_product_updated_title": "Producto actualizado",
        "notif_product_updated_body": "{name} fue actualizado.",
        "notif_product_archived_title": "Producto archivado",
        "notif_product_archived_body": "{name} fue archivado.",
        "notif_product_restored_title": "Producto restaurado",
        "notif_product_restored_body": "{name} fue restaurado.",
        "notif_quote_created_title": "Presupuesto creado",
        "notif_quote_created_body": "El presupuesto {quote_number} fue creado.",
        "notif_quote_updated_title": "Presupuesto actualizado",
        "notif_quote_updated_body": "El presupuesto {quote_number} fue actualizado.",
        "notif_quote_deleted_title": "Presupuesto eliminado",
        "notif_quote_deleted_body": "El presupuesto {quote_number} fue eliminado.",
        "notif_quote_sent_title": "Presupuesto enviado",
        "notif_quote_sent_body": "El presupuesto {quote_number} fue enviado a {customer}.",
        "notif_quote_accepted_title": "Presupuesto aceptado",
        "notif_quote_accepted_body": "El presupuesto {quote_number} fue aceptado.",
        "notif_quote_rejected_title": "Presupuesto rechazado",
        "notif_quote_rejected_body": "El presupuesto {quote_number} fue rechazado.",
        "notif_quote_converted_title": "Presupuesto convertido",
        "notif_quote_converted_body": "El presupuesto {quote_number} fue convertido en una factura.",
        "notif_invoice_created_title": "Factura creada",
        "notif_invoice_created_body": "La factura {invoice_number} fue creada.",
        "notif_invoice_updated_title": "Factura actualizada",
        "notif_invoice_updated_body": "La factura {invoice_number} fue actualizada.",
        "notif_invoice_sent_title": "Factura enviada",
        "notif_invoice_sent_body": "La factura {invoice_number} fue enviada a {customer}.",
        "notif_organization_plan_changed_title": "Plan cambiado",
        "notif_organization_plan_changed_body": "El plan de tu organización cambió a {plan_label}.",
        "notif_financial_insight_requested_title": "Análisis financiero solicitado",
        "notif_financial_insight_requested_body": "Se solicitó un análisis financiero con IA para tu organización.",
        "notif_financial_insight_generated_title": "Análisis financiero listo",
        "notif_financial_insight_generated_body": "Tu informe de análisis financiero con IA ya está listo para ver.",
        "notif_financial_insight_failed_title": "El análisis financiero falló",
        "notif_financial_insight_failed_body": (
            "No pudimos generar tu análisis financiero con IA esta vez. "
            "Podés intentarlo de nuevo desde el Panel Financiero."
        ),
        "notif_generic_fallback_body": "Ocurrió un evento en tu organización.",
        "notif_default_customer_label": "Un cliente",
        "notif_default_product_label": "Un producto",
        "notif_default_quote_label": "Un presupuesto",
        "notif_default_invoice_label": "Una factura",
        "notif_default_customer_reference": "el cliente",
        "notif_default_plan_label": "un nuevo plan",
    },
}


def resolve_recipient_language(
    user: "User | None", organization: "Organization | None"
) -> str:
    """The one place a NOTIFICATION recipient's language is resolved --
    Phase 25's "user language -> organization language -> application
    default" chain. `user.language` (a personal preference, see
    app.models.User.language's own docstring) wins when set; otherwise
    falls through to get_language(organization) exactly as every email
    template already resolves language today. A user with no personal
    preference recorded (the common case for every account that existed
    before this column did) sees identical behavior to before this
    function existed."""
    user_language = getattr(user, "language", None) if user is not None else None
    if user_language in SUPPORTED_LANGUAGES:
        return user_language
    return get_language(organization)


def get_language(organization: "Organization | Invoice | None" = None) -> str:
    """Returns the language code to use. Accepts either an Organization
    (its configured default) or an Invoice (its permanently-pinned
    language) — both just need a .language attribute, so this one function
    serves both without duplication. Falls back to the safe default if
    nothing is given, or the value is somehow unrecognized."""
    language = getattr(organization, "language", None) if organization is not None else None
    return language if language in SUPPORTED_LANGUAGES else DEFAULT_LANGUAGE


def t(language: str, key: str) -> str:
    """Looks up a translated string, falling back to English if the key or
    language is somehow missing (shouldn't happen for supported languages)."""
    table = _TRANSLATIONS.get(language, _TRANSLATIONS[DEFAULT_LANGUAGE])
    return table.get(key, _TRANSLATIONS[DEFAULT_LANGUAGE].get(key, key))


def payment_status_label(language: str, status: PaymentStatus) -> str:
    return t(language, f"status_{status.value}")


def quote_status_label(language: str, status: QuoteStatus) -> str:
    return t(language, f"status_{status.value}")
