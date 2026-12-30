"""The complement of `test_mcp_invoice_ban.py`, and the half of the product's central
claim that had no test at all.

That file proves a list of named operations is **not** reachable as MCP tools. Nothing
proved the other direction: that every *other* public service method is. The claim the
product actually makes is "an agent can do anything a user can, minus a deliberate,
named, tested list of exclusions", and a ban list on its own only tests the subtraction.
A service method added without a tool is a silent hole -- the ban list stays honest while
the coverage quietly rots, and nobody finds out, because the only artefact that would
have noticed is a list somebody has to remember to update.

So this is mechanical on both sides. The **inventory** is an AST sweep of every
`*Service` class under `packages/core`, and the **reachability** is an AST walk of every
call in `tools/` and `resources/`, resolved back to the class that receives it. Neither
is a list. What is a list -- deliberately, and in one place -- is the *taxonomy of
exclusions* below: each unexposed method carries the category it belongs to and the
reason it is in that category, because "there is no tool for this" and "there must never
be a tool for this" are different statements and only one of them is a policy.

Adding a public service method therefore fails this file until somebody either writes
the tool or writes down why not. That is the entire point: the decision is forced at the
moment it is cheap, and it is recorded next to the refusals it has to live beside.

Two properties of the walk are worth stating, because they are what makes the result
trustworthy rather than merely green:

  * reachability resolves the *receiver*, not the method name. `.create(` appears in the
    tool modules a dozen times over six different services, so a substring scan would
    call every `create` in the codebase covered. The walk binds `ServiceClass(...)`,
    `x = ServiceClass(...)` and the module-private factories (`_invoices(context) ->
    InvoiceService`) that `tools/invoices.py` and `tools/documents.py` actually use, and
    attributes each call to the class it lands on.
  * it covers `resources/` as well as `tools/`. The ban test scans only `tools/`, which
    is right for its question -- `@mcp.tool()` decorators exist nowhere else -- but wrong
    for this one: a resource read is agent-reachable too, and `PipelineService.get` is
    reachable *only* from there. The same breadth also closes a gap in the ban itself,
    asserted below: a forbidden method reached from a resource template would evade a
    tools-only scan while being just as callable by an agent.
"""

import ast
from pathlib import Path

import pytest
from test_mcp_invoice_ban import FORBIDDEN_QUALIFIED_CALLS, FORBIDDEN_SERVICE_CALLS

MCP_SRC = Path(__file__).resolve().parents[1] / "src" / "pigrocrm_mcp"
TOOLS_DIR = MCP_SRC / "tools"
RESOURCES_DIR = MCP_SRC / "resources"
# Skipped by `_reachable`, so that "reachable" here means "reachable on a default
# installation". Both modules are registered only when `mcp_full_access` is on
# (`tools/drive_privileged.py` needs a configured Google client as well), so counting
# their calls would make the banned operations look reachable everywhere -- including on
# the installations the exclusions below exist to describe.
# `test_mcp_invoice_ban.py` owns the other half: that those calls appear in one of those
# files and nowhere unconditional, and that `server.py` reaches each only behind the
# guard.
PRIVILEGED_MODULES = (TOOLS_DIR / "privileged.py", TOOLS_DIR / "drive_privileged.py")
CORE_DIR = Path(__file__).resolve().parents[3] / "packages" / "core" / "src" / "pigrocrm" / "core"

Method = tuple[str, str]


# --- the taxonomy ------------------------------------------------------------------
#
# Six categories, because there are six genuinely different reasons a public service
# method has no tool, and collapsing them into one regex or one "unexposed" set would
# hide the only distinction that matters: which of these are decisions and which are
# accidents. Every entry is keyed by `(service class, method)` -- never by the bare
# method name, which `create`, `get`, `list`, `update` and `restore` all share across
# half a dozen services.


# 1. Forbidden. The banned operations of `test_mcp_invoice_ban.py`, which owns the
#    policy; they appear here only so that the sweep's arithmetic accounts for them, and
#    a test below asserts this block names exactly the same methods that file bans. If
#    the two ever disagree, one of them is out of date and neither can be trusted.
#    A ban expressed as a `(service, method)` pair rather than by bare name (as
#    `FiscalProfileService.upsert` was until ORB-188: `LegalEntityService` has an
#    `upsert` too) is the shape this table has used all along, and the reason the
#    comparison test below compares the qualified bans as pairs and the rest as names.
_FORBIDDEN: dict[Method, str] = {
    ("InvoiceService", "issue"): "atto fiscale irreversibile (slice 3 §11)",
    ("InvoiceService", "issue_and_render"): (
        "`issue` followed by its artefacts: the one door a privileged tool and the REST route call"
    ),
    ("InvoiceService", "annul"): "atto fiscale irreversibile (slice 3 §11)",
    ("InvoiceService", "mark_transmitted_externally"): "atto fiscale (slice 3 §11)",
    ("InvoiceService", "export_xml"): "esiste solo per una fattura emessa (slice 3 §11)",
    (
        "InvoiceService",
        "import_issued",
    ): "scrive nel registro fiscale un numero deciso altrove (slice 9 §3)",
    (
        "InvoiceService",
        "issue_externally",
    ): "scrive nel registro fiscale il numero con cui un sistema esterno ha emesso una proforma",
    ("InvoiceService", "declare_gaps"): "dichiara i buchi del registro fiscale (slice 9 §3.2)",
    (
        "InvoiceService",
        "review_import",
    ): (
        "REB-365: legge i byte gia' archiviati di un documento e classifica cosa "
        "succederebbe, senza scrivere nulla -- vietata come le due scritture che "
        "affianca perche' espone gli stessi fatti (fattura di un fornitore, conflitto "
        "col registro) prima che una persona confermi"
    ),
    (
        "InvoiceService",
        "confirm_import",
    ): (
        "REB-366: converge sulla scrittura esatta di `import_issued` per ogni fattura "
        "che la revisione classifica pronta -- la scrittura vera che il passo di "
        "revisione sopra si limita a riportare"
    ),
    ("TimeEntryService", "recalculate_rates"): "riscrive il passato (slice 4 §11)",
    ("TimeEntryService", "update_user_rates"): "configurazione tariffaria (slice 4 §11)",
    ("TimeEntryService", "update_deal_rate"): "configurazione tariffaria (slice 4 §11)",
    ("CostCategoryService", "create_cost_category"): "configurazione (slice 4 §11)",
    ("CostCategoryService", "update_cost_category"): "configurazione (slice 4 §11)",
    ("CostCategoryService", "archive_cost_category"): "configurazione (slice 4 §11)",
    ("CostCategoryService", "unarchive_cost_category"): (
        "configurazione: e' `archive_cost_category` nel verso opposto, e slice 4 §11 "
        "non l'aveva elencata per omissione, non per distinzione"
    ),
    ("PeriodLockService", "close_period"): "chiusura di periodo (slice 4 §11)",
    ("PeriodLockService", "reopen_period"): "riapertura di periodo (slice 4 §11)",
    ("IvaPeriodLockService", "close_iva_period"): (
        "REB-1036: `close_iva_period`, as `close_period` is: an act on the whole space, so a "
        "`full_access` token's"
    ),
    ("IvaPeriodLockService", "reopen_iva_period"): "REB-1036: `reopen_iva_period`, as above",
    ("AnalyticsService", "get_fiscal_estimate"): "posizione fiscale del titolare (slice 4 §11)",
    (
        "IvaSettlementService",
        "list_iva_settlements",
    ): "REB-1021: the tax position, as `get_tax_calendar`",
    (
        "IvaRegisterService",
        "list_periods",
    ): "REB-1024: the tax position, as `list_iva_settlements`",
    (
        "IvaRegisterService",
        "read_sales_register",
    ): "REB-1024: the tax position, as `list_iva_settlements`",
    (
        "IvaRegisterService",
        "read_purchase_register",
    ): "REB-1024: the tax position, as `list_iva_settlements`",
    ("AnalyticsService", "get_tax_calendar"): "REB-1004: tax position, like the estimate",
    ("FeeBillingService", "bill"): (
        "REB-1032: `bill_contract_fee`, the draft of a contract's recurring fee: the bridge from "
        "a contract to an invoice line, as `bind_time_to_invoice`, so a `full_access` token's"
    ),
    ("GmailSyncService", "discover"): (
        "interroga Gmail sul dominio del cliente a carico della quota e del consenso "
        "del titolare, come `sync` e `backfill`; a differenza loro l'installazione puo' "
        "aprirla con `mcp_full_access`"
    ),
    ("GmailSyncService", "suggest_organizations"): (
        "propone come clienti i domini della posta inviata dal titolare (REB-223): "
        "interroga Gmail a carico della sua quota e del suo consenso come `discover`, e "
        "come lei l'installazione puo' aprirla con `mcp_full_access`"
    ),
    ("GmailAttachmentService", "attachment_text"): (
        "scarica da Gmail l'allegato che la sincronizzazione non salva mai, a carico "
        "della quota e del consenso del titolare, e ne restituisce il testo senza "
        "archiviare niente; l'installazione puo' aprirla con `mcp_full_access`"
    ),
    ("AccountantExportService", "build_accountant_export"): (
        "REB-1012: every fiscal figure of an entity in one stored export (accountant export "
        "design § 5); the tool is on a `full_access` token's surface only"
    ),
    ("AccountantExportService", "get_export_download_url"): "REB-1012: same as the build",
    ("AccountantExportService", "get_export_checklist"): (
        "REB-1048: counts and the first names of what waits across the books of a company (the "
        "accountant export design § 2 and § 5); the tool is on a `full_access` token's surface "
        "only"
    ),
    ("ExportShareService", "create_export_share_link"): (
        "REB-1047: a link anybody holding it opens with no account is the credential itself "
        "(accountant export design § 3 and § 5); the tool is on a `full_access` token's surface "
        "only, and answers the link, never the file"
    ),
    ("DeclaredTaxFigureService", "set_declared_tax_figure"): (
        "REB-1006: the accountant's declared tax figures are the most sensitive data the "
        "product holds (taxes design § 5); the tool is on a `full_access` token's surface only"
    ),
    ("TaxLossService", "set_tax_loss"): (
        "REB-1088: a loss typed from the return moves the estimates and the tax due items, "
        "which are the fiscal position (taxes design § 5); the tool is on a `full_access` "
        "token's surface only"
    ),
    ("TaxLossService", "delete_tax_loss"): "REB-1088: as `set_tax_loss`",
    ("TaxAdvanceMethodService", "set_tax_advance_method"): (
        "REB-1074: the advance method moves the tax due items, which are the fiscal position "
        "(taxes design § 5); the tool is on a `full_access` token's surface only"
    ),
    ("TaxInstalmentPlanService", "set_tax_instalment_plan"): (
        "REB-1075: an instalment plan moves the tax due items, which are the fiscal position "
        "(taxes design § 5); the tool is on a `full_access` token's surface only"
    ),
    ("TaxNoticePlanService", "create_tax_notice_plan"): (
        "REB-1075: what the tax office asks is the fiscal position (taxes design § 5); the tool "
        "is on a `full_access` token's surface only"
    ),
    ("TaxNoticePlanService", "update_tax_notice_plan"): "REB-1075: as `create_tax_notice_plan`",
    ("TaxNoticePlanService", "delete_tax_notice_plan"): "REB-1075: as `create_tax_notice_plan`",
    ("TaxNoticePlanService", "list_tax_plans"): (
        "REB-1075: the tax position, as `get_tax_calendar`"
    ),
    ("F24GroupService", "group_f24"): (
        "REB-1076: groups the day's tax due items, credits included, into one F24: the fiscal "
        "position and the shape of a payment (taxes design § 5); the tool is on a `full_access` "
        "token's surface only"
    ),
    ("F24GroupService", "ungroup_f24"): "REB-1076: same as `group_f24`",
    ("F24GroupService", "list_f24_groups"): "REB-1076: same as `group_f24`",
    ("StaffService", "create_staff_member"): (
        "REB-977: pay is the most personal data the product holds (staff design § 4); the tool "
        "exists only on an administrator's `full_access` token"
    ),
    ("StaffService", "update_staff_member"): "REB-977: same as `create_staff_member`",
    ("StaffService", "get_staff_member"): "REB-977: same as `create_staff_member`",
    ("StaffService", "list_staff"): "REB-977: same as `create_staff_member`",
    ("PayrollService", "get_payroll_month"): "REB-1008: same as `create_staff_member`",
    ("ExpenseNoteService", "approve_expense_note"): (
        "REB-1046: deciding on a staff member's expense (staff design § 4); the tool exists only "
        "on an administrator's `full_access` token, and never on the token owner's own note"
    ),
    ("ExpenseNoteService", "reject_expense_note"): "REB-1046: same as `approve_expense_note`",
    ("ExpenseNoteService", "reimburse_expense_note"): "REB-1046: same as `approve_expense_note`",
    ("StaffService", "close_payroll_month"): (
        "REB-1045: closing a payroll month locks its payslips and estimates (staff design § 4); "
        "the tool exists only on an administrator's `full_access` token"
    ),
    ("BankAccountService", "list_bank_accounts"): (
        "REB-1025: the company's accounts and balances (cash design § 2); the tool exists only "
        "on an administrator's `full_access` token"
    ),
    ("BankAccountService", "create_bank_account"): "REB-1025: same as `list_bank_accounts`",
    ("BankAccountService", "update_bank_account"): "REB-1025: same as `list_bank_accounts`",
    ("BankAccountService", "archive_bank_account"): "REB-1025: same as `list_bank_accounts`",
    ("BankStatementReadService", "list_statements"): "REB-1025: same as `list_bank_accounts`",
    ("BankStatementReadService", "list_movements"): "REB-1025: same as `list_bank_accounts`",
    ("MovementMatchService", "get_movement"): "REB-1042: same as `list_bank_accounts`",
    ("MovementMatchService", "propose_match"): (
        "REB-1042: same as `list_bank_accounts`; the tool `propose_movement_match` settles "
        "nothing, a person confirms in «Cassa»"
    ),
    ("DocumentService", "import_bytes"): (
        "archivia byte che il CRM non ha prodotto, presi dal Drive del titolare a "
        "carico della sua quota e del suo consenso (slice 9 §4.2: `import_drive_file`); "
        "raggiungibile solo da `tools/drive_privileged.py`, cioe' dietro "
        "`mcp_full_access` **e** un client Google configurato"
    ),
}


# 1b. Forbidden, but on a receiver this file's sweep cannot see. `_service_methods`
#     enumerates classes whose name ends in `Service`, which is this codebase's own rule
#     for "a domain service" and the reason the inventory is mechanical rather than a
#     list. `DriveReader` is not one: it is a confined *capability object* built by
#     `drive_reader_for`, holding a transport and a tuple of roots, with no session and
#     no actor -- and it is deliberately not a service, because whether this credential
#     may be used at all was decided before it was constructed.
#
#     So its methods can be neither swept nor excluded above: `_VIETATE` is keyed by
#     `(service, method)` and `test_every_declared_exclusion_still_names_a_real_method`
#     asserts the service half is really in `SERVICES`, which would fail for every
#     `DriveReader` pair. They are recorded here instead, with the same obligation --
#     each name must be in `FORBIDDEN_SERVICE_CALLS`, and `test_the_forbidden_block_
#     names_exactly_what_the_ban_test_bans` counts these alongside `_VIETATE` so the two
#     files still cannot drift.
#
#     `is_within_roots` is the one `DriveReader` method that is *not* here, and it is not
#     an omission: no tool calls it, so putting it in `FORBIDDEN_SERVICE_CALLS` would
#     fail the ban test's "and it appears in a privileged module" half. It needs no ban
#     of its own regardless -- it is the guard `list_children` and the two `read_*` apply
#     internally, and reaching it would require the very `DriveReader` that
#     `test_no_unconditional_module_can_even_obtain_a_drive_reader` denies.
_OUTSIDE_FROM_SIEVE: dict[Method, str] = {
    ("TimeBilling", "bind_to_invoice"): "precede l'emissione (slice 4 §11); not a `*Service` class",
    ("DriveReader", "list_children"): (
        "elenca una cartella del Drive personale del titolare (slice 9 §4.2)"
    ),
    ("DriveReader", "read_text"): (
        "restituisce il contenuto di un file del titolare: dato non attendibile, a "
        "carico della sua quota Drive (slice 9 §4.2)"
    ),
    ("DriveReader", "read_bytes"): (
        "come `read_text`, in byte: e' cio' che `import_drive_file` archivia (slice 9 §4.2)"
    ),
    ("DriveReader", "describe_roots"): (
        "nomina le radici configurate, il punto d'ingresso di `list_drive_files` (slice 9 §4.1)"
    ),
}


# 2. Internal. Called by other code inside `packages/core`, not by an adapter: none of
#    them takes an `actor`, which is the mechanical signature of "this is not an
#    operation somebody performs" -- there is no permission to check because there is no
#    caller with a role. `TimeReportService.variables_for` is the one exception to the
#    no-actor rule and is listed for the same reason: it is the intermediate step of
#    `render_pdf`, not an operation of its own.
_INTERNE: dict[Method, str] = {
    ("PayrollService", "staff_pay_in_range"): (
        "REB-1092: the pay of each person over a range, the base of the IRAP split between "
        "regions, read inside `get_fiscal_estimate`; no actor, no tool of its own"
    ),
    ("TaxDueItemService", "refresh_tax_due_items"): (
        "REB-1074: the writer of the tax due items, called by the tools that move their "
        "figures (`set_declared_tax_figure`, `set_tax_loss`, `set_tax_advance_method`) and by "
        "the daily pass; no actor, no tool of its own"
    ),
    ("TaxDueItemService", "instalments_touched"): (
        "REB-1075: whether a payment is on an instalment of a plan, read inside "
        "`set_tax_instalment_plan` to refuse changing it; no actor, no tool of its own"
    ),
    ("AnalyticsService", "estimated_taxes"): (
        "REB-1074: the estimate the tax due items stand on, `get_fiscal_estimate`'s figures with "
        "no role check; read inside the writer, which is `full_access` only"
    ),
    ("AnalyticsService", "estimated_inps_income"): (
        "REB-1097: the income the INPS advances of the next year are computed on, read inside the "
        "tax due items' writer, which is `full_access` only; no tool of its own"
    ),
    ("TaxLossService", "losses_for_entity"): (
        "REB-1088: read inside `get_fiscal_estimate`, which is `full_access` only; no tool of "
        "its own"
    ),
    ("DeclaredTaxFigureService", "declared_for_year"): (
        "REB-1006: read inside `get_fiscal_estimate`, which is `full_access` only; no tool of "
        "its own"
    ),
    (
        "AnalyticsService",
        "freeze_fiscal_estimates",
    ): (
        "REB-974: written by `FiscalProfileService.upsert` inside the profile change that moves "
        "a legal entity to another pack, which `update_fiscal_profile` covers: not an operation"
    ),
    (
        "GmailOAuthService",
        "account_for_user",
    ): "hook of `GoogleConsentFlow`, called by the flow itself with no actor: not an operation",
    (
        "GmailOAuthService",
        "sibling_account",
    ): "hook of `GoogleConsentFlow`, called by the flow itself with no actor: not an operation",
    (
        "GmailOAuthService",
        "new_account",
    ): "hook of `GoogleConsentFlow`, called by the flow itself with no actor: not an operation",
    (
        "GmailOAuthService",
        "already_connected",
    ): "hook of `GoogleConsentFlow`, called by the flow itself with no actor: not an operation",
    (
        "GmailOAuthService",
        "sibling_mismatch",
    ): "hook of `GoogleConsentFlow`, called by the flow itself with no actor: not an operation",
    (
        "GmailOAuthService",
        "on_identity_changed",
    ): "hook of `GoogleConsentFlow`, called by the flow itself with no actor: not an operation",
    (
        "GoogleDriveOAuthService",
        "account_for_user",
    ): "hook of `GoogleConsentFlow`, called by the flow itself with no actor: not an operation",
    (
        "GoogleDriveOAuthService",
        "sibling_account",
    ): "hook of `GoogleConsentFlow`, called by the flow itself with no actor: not an operation",
    (
        "GoogleDriveOAuthService",
        "new_account",
    ): "hook of `GoogleConsentFlow`, called by the flow itself with no actor: not an operation",
    (
        "GoogleDriveOAuthService",
        "already_connected",
    ): "hook of `GoogleConsentFlow`, called by the flow itself with no actor: not an operation",
    (
        "GoogleDriveOAuthService",
        "sibling_mismatch",
    ): "hook of `GoogleConsentFlow`, called by the flow itself with no actor: not an operation",
    (
        "GoogleDriveOAuthService",
        "on_identity_changed",
    ): "hook of `GoogleConsentFlow`, called by the flow itself with no actor: not an operation",
    (
        "GoogleDriveOAuthService",
        "exchange_code",
    ): (
        "the Drive flow's own token exchange, called by "
        "`GoogleConsentFlow.complete` after the person's redirect: not an operation"
    ),
    ("ActivityService", "record"): "scrive la timeline per conto di un altro servizio",
    ("CostCategoryService", "require_active"): "validazione interna di PurchaseService",
    ("DealService", "set_stage_in_transaction"): (
        "e' la meta' di sola mutazione di `move_stage`, introdotta dalla convenzione "
        "`*_in_transaction` della fetta 6 (§9.3): muta, non registra, non committa e non "
        "controlla l'autorizzazione, perche' gira dentro la transazione del *trigger* che "
        "l'autorizzazione l'ha gia' fatta. Non prende `actor` -- la firma meccanica di "
        "\"non e' un'operazione che qualcuno compie\" -- e non avrebbe niente da "
        "controllare se lo prendesse. L'unico chiamante e' `core/automations/runner.py`, e "
        "`packages/core/tests/test_in_transaction_callers.py` lo impone sull'AST di ogni "
        "sito di chiamata dei tre pacchetti: un tool che la esponesse sarebbe esattamente "
        "il bypass di autorizzazione che quella guardia esiste per impedire. Lo spostamento "
        "di stage resta raggiungibile dall'agente sotto il suo name vero, `move_deal`, "
        "che autorizza, registra e committa"
    ),
    ("LegalEntityService", "as_template_values"): "alimenta il renderer dei template",
    ("LegalEntityService", "inherited"): (
        "lettura interna: l'azienda che un deal, un contratto, un documento o una fattura "
        "eredita dal genitore, rifiutata se disattivata; la chiamano i servizi che creano, "
        "non e' un'azione a se'"
    ),
    ("LegalEntityService", "resolve"): (
        "lettura interna: la riga che un `legal_entity_id` nomina, o la is_default quando e' "
        "`None`; e' cio' che ogni servizio chiama per se', e `describe_legal_entity` la espone"
    ),
    ("LegalEntityService", "single"): (
        "lettura interna (REB-630): l'unica azienda attiva, o `None` quando lo spazio ne "
        "ha piu' di una e il chiamante non l'ha indicata; la chiamano la stima fiscale e "
        "le soglie per risolvere il proprio `legal_entity_id`, non e' un'azione a se'"
    ),
    ("LegalEntityService", "require_single"): (
        "lettura interna (REB-630): `single`, o il rifiuto che nomina `legal_entity_id`; la "
        "chiamano `get_fiscal_estimate`, `ceiling_headroom` e `simulate_ceiling`, i cui "
        "tool espongono gia' il parametro"
    ),
    ("FieldDefinitionService", "specs_for"): "alimenta la validazione dei campi custom",
    ("FiscalProfileService", "snapshot"): "lettura interna del regime, senza actor",
    ("FiscalProfileService", "check"): (
        "validazione interna, senza actor (REB-630): i rifiuti che un corpo di profilo "
        "puo' meritare, chiamata da `upsert` e da `LegalEntityService.create` prima di "
        "toccare una riga; non e' un'azione, e i due tool che scrivono la espongono gia'"
    ),
    ("InvoiceService", "undeclared_gaps"): (
        "lettura interna, senza actor: `issue` la chiama per rifiutare l'emissione "
        "nativa finche' un buco del registro non e' stato importato o dichiarato "
        "(slice 9 §3.2 regola 4). Gli altri due chiamanti sono adapter, non "
        "`packages/core`, ma nessuno dei due e' un tool o una resource di questa "
        "scansione: `import_issued_invoice` la usa per comporre "
        "`undeclared_gaps`, e vive in `privileged.py`, esente da questa scansione "
        "come il resto degli atti fiscali; `POST /api/invoices/import` la usa per lo "
        "stesso campo nella sua risposta REST, un adapter che questa scansione non "
        "copre affatto"
    ),
    ("PeriodLockService", "assert_writable"): "guardia invocata dagli altri servizi",
    ("PeriodLockService", "is_closed"): "guardia invocata dagli altri servizi",
    ("IvaPeriodLockService", "assert_writable"): "guardia invocata dagli altri servizi",
    ("IvaPeriodLockService", "is_closed"): "lettura per le pagine, invocata dagli altri servizi",
    ("PipelineService", "default_stage"): "risolve lo stage iniziale di un nuovo deal",
    ("TemplateService", "declared_variables"): "parsing interno usato da describe",
    ("EmailDraftService", "repo_draft"): "restituisce la riga ORM al percorso di invio "
    "(B2-5) e alla riconciliazione (B2-6), che scrivono `send_state` e "
    "`sent_gmail_message_id`: colonne che nessuno schema accetta in ingresso perche' "
    "sono fatti, non input. Non prende `actor`, che e' la firma di \"non e' "
    "un'operazione che qualcuno compie\"",
    ("ContractRegisterService", "variables_for"): "passo intermedio di render_pdf",
    ("TimeReportService", "variables_for"): "passo intermedio di render_pdf/build_xlsx",
    ("UserService", "count"): "conta gli utenti per il bootstrap del primo admin",
    # REB-362: none of these three takes an actor -- the mechanical signature this
    # category is named for. `ProposalService` is the real MCP-facing read (spec §10,
    # "agents propose, humans confirm"): a proposal already carries `proposed_fields`/
    # `excerpt` for review, and once accepted, `result_id` names the row it
    # produced -- so `get_proposal` is what an agent actually calls, never a direct
    # read of the `work_unit`/`approval` row underneath.
    ("WorkUnitService", "get"): "nessun actor: lettura interna dietro get_proposal",
    ("WorkUnitService", "transitions_for"): (
        "nessun actor: la cronologia di un day non ha una superficie propria -- "
        "get_proposal espone l'esito di una proposta accettata, non il registro delle "
        "transizioni del work_unit che ne e' risultato"
    ),
    ("ApprovalService", "get"): "nessun actor: lettura interna dietro get_proposal",
    # REB-967: the writer's half of `DueItemService`. The service that owns a source (an
    # invoice, a purchase, a tax) calls these inside its own transaction after its own
    # authorisation; none takes an actor or commits. Settling and undoing a payment, and the
    # two reads, are the tools.
    ("DueItemService", "create"): "the writer's half: the owner of a source writes its item",
    ("DueItemService", "drop"): "the writer's half: a credit note or an ended contract drops it",
    ("DueItemService", "attach_dependency"): "the writer's half: links a waiting item",
    ("DueItemService", "repoint_dependency"): "the writer's half: moves a followed item",
    ("DueItemService", "reschedule"): "the writer's half: the owner of an outgoing item moves it",
    # REB-1008: the payroll source's writer's half and the P&L's read of the personnel line,
    # neither takes an actor: `StaffService` and `AnalyticsService` authorise first.
    ("PayrollService", "reference_monthly_cost"): (
        "REB-1009: the month an hourly cost is taken from; no actor, `StaffService` authorises"
    ),
    ("PayrollService", "refresh_payroll_forecasts"): (
        "the writer's half: the staff service refreshes the payroll items it just changed"
    ),
    ("PayrollService", "lock_legal_entity"): (
        "REB-1030: the writer's half: takes the legal entity's row so payroll writers queue"
    ),
    ("PayrollService", "restate_payslip_items"): (
        "REB-1030: the writer's half: `correct_staff_payslip`, a person's act, restates the "
        "items the payslip wrote; no actor, `StaffService` authorises"
    ),
    ("PayrollService", "live_month"): (
        "REB-1045: the month as the inputs say now, with no role check: `StaffService` freezes "
        "it when a person closes the month, and `get_payroll_month` starts from it after its own"
    ),
    ("PayrollService", "closure_read"): (
        "REB-1045: shapes a closure the staff service already authorised and wrote"
    ),
    ("PayrollService", "personnel_cost_in_range"): (
        "the P&L's own read; the actor is checked by `period_pnl`, a tool"
    ),
    ("PayrollService", "personnel_cost_by_kind"): (
        "REB-1071: the same read told apart by employees and directors, for the year basis "
        "(`fiscal/basis.py`) that `get_fiscal_estimate` reads; the actor is checked there"
    ),
    ("IvaSettlementService", "settle_elapsed_periods"): (
        "REB-1021: the daily pass's step, with no actor; the tool that reads its result is "
        "`list_iva_settlements`"
    ),
    ("DueItemService", "restate"): "the writer's half: a recomputed settlement corrects its item",
    ("DueItemService", "settle_remaining"): (
        "REB-1046: the writer's half: an expense note pays its own item (a transfer already made, "
        "or the payslip that paid it) after `ExpenseNoteService` and `StaffService` authorised"
    ),
    ("PurchaseService", "register_expense_note"): (
        "REB-1046: the writer's half: the approval of an expense note writes its purchase; no "
        "actor, `ExpenseNoteService` authorised"
    ),
    ("IvaSettlementService", "settle_iva_period"): (
        "REB-1021: the IVA settlement is the legal entity's fiscal position, so only a "
        "`full_access` token may ever run it; its tool arrives with the IVA page's card and "
        "until then only a service call reaches it"
    ),
    # REB-998: the writer's half of the bank data, no actor and no commit. The tools that read
    # and import statements and match movements come with the cards that add them, with their own
    # authorisation (spec 2026-11-09, § 5).
    ("BankStatementService", "import_statement"): "the seam a statement reader plugs into",
    ("BankStatementService", "revert_statement"): "the writer's half of the revert, REST only",
    ("OrganizationIbanService", "add"): "the writer's half: supplier XML and movements add IBANs",
    ("OrganizationIbanService", "accept"): "a person accepts a proposed IBAN, from the app",
    ("OrganizationIbanService", "list_for"): "read through the organisation, once surfaced",
    # REB-968: the invoice's half of the same writer. Emission, import, annulment and the
    # invoice payment tool (`set_invoice_payment_state`) call these inside their own
    # transaction; the tool is the door, never these.
    ("DueItemService", "open_for_invoice"): "the writer's half: emission and import write the item",
    ("DueItemService", "reconcile_invoice"): "the boot step gives an old invoice its item",
    ("DueItemService", "record_invoice_payment"): "behind the tool set_invoice_payment_state",
    (
        "DueItemService",
        "repair_invoice",
    ): "the boot step brings an item back in step with its invoice",
    ("DueItemService", "drop_for_invoice"): "the writer's half: annulment drops the item",
    # REB-1003: the forecasts of what an engagement pays the freelancer. The engagement's own
    # transitions and updates, the client invoice's emission and the cron write them: nobody
    # asks for one, a person changes the engagement and the forecast follows.
    ("EngagementForecastService", "sync"): "behind the engagement's updates and state changes",
    ("EngagementForecastService", "pair"): "behind sync and the invoice's emission",
    ("EngagementForecastService", "pair_invoice"): "the writer's half: emission and import pair",
    ("EngagementForecastService", "refresh_all"): "the cron step of reconcile-due-items",
    # REB-997: the forecasts of money in. Materialised by the daily job and by the services that
    # own a contract, a rate card, a day or an invoice, inside their own transaction; a person
    # or an agent reads them as due items (`list_due_items`), and nothing writes one by hand.
    ("DueItemService", "revise_forecast"): "the writer's half: a forecast follows its rule",
    ("ForecastService", "refresh_all"): "the daily job, behind `pigrocrm automations`",
    ("ForecastService", "refresh_contract"): "a change to a contract, a card or a day calls it",
    ("ForecastService", "sync_invoice"): "a change to a draft or an invoice calls it",
    ("ForecastService", "refresh_recurring_expense"): (
        "a change to a recurrence rule calls it; the tools that write one are `create_recurring_"
        "expense` and `stop_recurring_expense`"
    ),
    ("ForecastService", "refresh_supplier_rules"): "a purchase write rereads its supplier's rules",
    ("ForecastService", "billed_contracts"): "internal read behind sync_invoice",
    ("ForecastService", "lock_contracts"): "the lock order of the writers of a day",
}


# 3. Credentials and accounts. The one category where exposure would be a privilege
#    escalation *by construction* rather than by degree: the agent's own key is a PAT,
#    which inherits its owner's full role and never expires (residuo R10), so a tool that
#    minted or revoked one would let a token extend or destroy its own access. Creating
#    users is the same hole with a longer fuse.
#    All of Gmail, except the three reads, is here -- and the decision was taken in B1-14,
#    which owns 5B's MCP surface. The line that divides it is not "read versus write" but
#    *whose resource this is, and whose decision*:
#
#      * what the agent may do is read the mirror already archived in `gmail_messages` and
#        the state of the credential (`list_gmail_messages`, `get_gmail_message`,
#        `describe_gmail_account`). None of the three calls Google, none spends anybody's
#        Gmail quota, none exercises a consent: they read rows this CRM already decided
#        to keep;
#      * what it may not do is *fetch* the mail (`sync`, `backfill`), connect or
#        disconnect a mailbox, decide what the CRM keeps, and send. In each case the
#        resource or the decision belongs to the person, not to the agent.
#
#    `start` returns a consent URL that only a human browser can walk -- an agent that
#    received it could do nothing but hand it to somebody -- and `complete` needs a `code`
#    that exists only inside that redirect, so neither can be run from a tool channel.
#    `disconnect` is the opposite direction: it destroys a credential towards a *third*
#    service and, with `delete_messages`, the archived correspondence.
#
#    The absence of sending is not recorded here because in 5B-1 there is no service that
#    sends yet: the structural ban on tool names lives in `test_mcp_invoice_ban.py`, which
#    owns the bans by construction.
_CREDENZIALI: dict[Method, str] = {
    ("UserService", "reset_password"): (
        "cambia la credenziale di una persona: e' l'operatore al terminale del server "
        "(`pigrocrm resetpassword`) a farlo, mai un agente, per la stessa ragione per cui "
        "`create` non e' un tool"
    ),
    ("PushSubscriptionService", "mine"): (
        "elenca i browser su cui la persona ha attivato le notifiche push (REB-738): sono "
        "dispositivi suoi, e l'endpoint di ciascuno e' un indirizzo capace di far "
        "comparire una notifica su quello schermo, che un agente non ha motivo di leggere"
    ),
    ("PushSubscriptionService", "subscribe"): (
        "iscrive un browser, e il browser e' un oggetto che solo il browser puo' fabbricare "
        "(chiavi e endpoint nascono dal suo `pushManager.subscribe`, dopo il permesso che "
        "la persona da' davanti allo schermo): nessun agente potrebbe fornirne uno vero, e "
        "uno falso farebbe chiamare al server un indirizzo scelto da chi lo scrive"
    ),
    ("PushSubscriptionService", "unsubscribe"): (
        "toglie un browser: il verso opposto di `subscribe`, della persona per la stessa ragione"
    ),
    ("GmailOAuthService", "complete"): "il `code` esiste solo dentro il redirect di "
    "Google verso il callback: nessun agente puo' averlo",
    ("GmailOAuthService", "disconnect"): "revocare l'accesso a una casella di terzi (e "
    "cancellarne la corrispondenza) e' una decisione della persona",
    ("GoogleDriveOAuthService", "complete"): "stessa ragione di "
    "`GmailOAuthService.complete`: il `code` esiste solo dentro il redirect di Google "
    "verso il callback, nessun agente puo' averlo",
    ("GoogleDriveOAuthService", "disconnect"): "stessa ragione di "
    "`GmailOAuthService.disconnect`: revocare l'accesso a un servizio di terzi e' una "
    "decisione della persona",
    ("SlackOAuthService", "start"): "same reason as `GmailOAuthService.start` (REB-739): "
    "installing the Slack app is consent given from a browser, not from a tool; an agent "
    "cannot follow the authorization URL",
    ("SlackOAuthService", "complete"): "same reason as `GmailOAuthService.complete`: the "
    "`code` exists only inside Slack's redirect to the callback, no agent can have it",
    ("SlackOAuthService", "disconnect"): "same reason as `GmailOAuthService.disconnect`: "
    "removing the workspace (and with it the bot token and the matches) is a person's "
    "decision",
    ("SlackOAuthService", "redirect_uri"): "the fixed URL Slack compares with the ones "
    "registered on the app, not an operation (REB-739)",
    ("ImapMailboxService", "connect"): "typing the password of a third-party mailbox is a person's "
    "act, like every credential (REB-880, REB-1015): an agent has no password of its own to give "
    "and must not be handed one",
    ("ImapMailboxService", "change_password"): "same reason as `ImapMailboxService.connect`: a new "
    "password is a credential a person types",
    ("ImapMailboxService", "disconnect"): "same reason as `GmailOAuthService.disconnect`: stopping "
    "the read of a mailbox and forgetting its password is a person's decision",
    ("ImapMailboxService", "list"): "the page of mailboxes and their health is the web's; a tool "
    "for it is a later card",
    ("ImapSyncService", "sync"): "same reason as `GmailSyncService.sync`: it is the cron's, and "
    "it spends a person's login on a third-party server",
    ("GmailSyncService", "sync"): (
        "il consenso a leggere la casella e' della persona, e lo e' anche il momento in "
        "cui viene esercitato: `sync` va a prendere posta da un servizio terzo, sotto "
        "l'autorizzazione OAuth di quella persona e a carico della sua quota Gmail, "
        "quindi un agente che lo invocasse (o lo ritentasse) spenderebbe una risorsa "
        "che non e' sua. Non toglie nulla all'agente: quello che serve leggere e' la "
        "copia gia' archiviata in `gmail_messages`, che il pulsante o il cron della "
        "persona tengono aggiornata, ed e' su quella che B1-14 ha costruito "
        "`list_gmail_messages` e `get_gmail_message`"
    ),
    ("GmailSyncService", "backfill"): (
        "stessa ragione di `sync`, e con una scala diversa: `backfill(full=True)` "
        "rilegge una casella dall'inizio, quindi e' la richiesta piu' costosa che "
        "questa fetta sappia fare sulla quota Gmail di quella persona, e la spec 4.4 la "
        "vuole esplicita e iniziata da un umano proprio per questo. B1-14 aveva "
        "previsto un `backfill_gmail` e ha deciso di non scriverlo: esporre la "
        "richiesta *piu'* costosa mentre `sync` -- la meno costosa, e per la stessa "
        "ragione -- resta chiusa non e' una superficie che qualcuno possa spiegare. "
        "L'esclusione e' quindi permanente come le tre di `GmailOAuthService`, non piu' "
        "provvisoria"
    ),
    ("GoogleAccountService", "usable"): (
        "non e' un'operazione ma un cancello: lo chiamano `sync` e il percorso di invio "
        "*prima* di comporre qualsiasi cosa. Un tool che lo esponesse offrirebbe "
        "all'agente di chiedere un permesso invece di esercitarlo"
    ),
    ("GoogleAccountService", "mark_revoked"): (
        "registra un fatto che comunica Google, non una decisione di qualcuno: la "
        "chiama il solo punto che puo' apprenderlo, il rinnovo del token che riceve "
        "`invalid_grant`. Un agente che potesse marcare revocata una credenziale sana "
        "spegnerebbe Gmail a una persona senza che nulla sia successo"
    ),
    ("GoogleAccountService", "set_store_bodies"): (
        "decide se il CRM conserva il *corpo* della corrispondenza di qualcuno: e' la "
        "stessa famiglia di `disconnect`, una scelta della persona sui propri dati e "
        "non un'operazione che l'agente compie al posto suo"
    ),
    ("GoogleDriveAccountService", "usable"): (
        "stessa ragione di `GoogleAccountService.usable` (spec 9 sec 5.5): non e' "
        "un'operazione ma un cancello, chiamato prima di comporre qualsiasi lettura o "
        "scrittura Drive. Un tool che lo esponesse offrirebbe all'agente di chiedere un "
        "permesso invece di esercitarlo"
    ),
    ("GoogleDriveAccountService", "mark_revoked"): (
        "stessa ragione di `GoogleAccountService.mark_revoked`: registra un fatto che "
        "comunica Google, non una decisione di qualcuno, e lo chiama il solo punto che "
        "puo' apprenderlo -- il rinnovo del token che riceve `invalid_grant`"
    ),
    ("GoogleDriveAccountService", "set_roots"): (
        "quali cartelle il CRM legge e in quale scrive e' una scelta della persona sui "
        "propri dati, stessa famiglia di `GoogleAccountService.set_store_bodies`: non "
        "un'operazione che un agente compie al posto suo. Verificare che la cartella di "
        "scrittura sia davvero scrivibile e' compito di 9D, alla prima chiamata vera"
    ),
    ("EmailSendService", "send"): (
        "**l'invio non sara' mai un tool**, ed e' la decisione permanente di questa "
        "fetta: B2-10 l'ha confermata invece di riaprirla. Un'email che parte "
        "dall'indirizzo del titolare parla in suo name a un cliente, non si richiama, e "
        "il destinatario e' una persona esterna al CRM: stessa famiglia di "
        "`GmailOAuthService.disconnect`, con in piu' che un agente che tenesse la "
        "*lettura* della posta e l'*invio* sullo stesso canale avrebbe la sorgente di "
        "injection e il canale di esfiltrazione insieme. Il divieto per costruzione sui "
        "nomi degli strumenti vive in `test_mcp_invoice_ban.py`, che possiede i divieti"
    ),
    ("EmailSendService", "reconcile"): (
        "stessa ragione di `sync`, in piccolo, e B2-10 ha deciso di non esporla: va a "
        "chiedere a Gmail, sotto il consenso OAuth della persona e a carico della sua "
        "quota, se un messaggio partito dalla sua casella e' arrivato -- e poi *scrive* "
        "`send_state` su un valore terminale. E' la meta' di riparazione dell'invio -- "
        "il pulsante «verifica» accanto a «esito da verificare» -- quindi appartiene a "
        "chi ha premuto Invia. La domanda che l'esclusione doveva reggere era: perche' "
        "un agente potrebbe interrogare una casella che non puo' sincronizzare? Non "
        "puo': e' la stessa quota e lo stesso consenso, e in piu' qui l'esito di quella "
        "interrogazione decide se una bozza risulta partita o no"
    ),
    ("EmailSendService", "reconcile_all"): (
        "non e' un'operazione che qualcuno compie: la chiama `GmailSyncService._run_cycle` "
        "all'inizio di ogni ciclo, sotto il consenso gia' verificato li'. Esporla "
        "significherebbe offrire all'agente il ciclo di sync per un'altra porta"
    ),
    ("PatService", "create"): "un agente non conia le proprie credenziali",
    ("PatService", "list_own"): "l'elenco dei token e' materiale di sicurezza",
    ("PatService", "revoke"): "revocare token e' amministrazione dell'account",
    ("PatService", "set_full_access"): (
        "un token non apre da solo i propri strumenti privilegiati: lo decide una persona (REB-810)"
    ),
    ("PatService", "list_team"): "l'elenco dei token dei colleghi e' materiale di sicurezza",
    ("PatService", "revoke_all_for"): "e' l'effetto della disattivazione, non un'operazione",
    ("PatService", "resolve"): "e' il passo di autenticazione, non un'operazione",
    ("RefreshTokenService", "issue"): "sessione del browser, non superficie agentica",
    ("RefreshTokenService", "consume"): "sessione del browser, non superficie agentica",
    ("RefreshTokenService", "rotate"): "sessione del browser, non superficie agentica",
    ("RefreshTokenService", "revoke_all"): "sessione del browser, non superficie agentica",
    ("RefreshTokenService", "is_live"): "sessione del browser, non superficie agentica",
    ("MagicLinkService", "request"): "e' il passo di login via mail, non un'operazione",
    ("MagicLinkService", "enter"): "e' il passo di login via mail, non un'operazione",
    # REB-376 (design 2026-09-23 §1-2): `IdentityService` lives in the registry, not in
    # a single CRM -- the MCP server is started for one space only (`ScopedSessionProvider`)
    # and never has a session on the registry database, so none of these
    # methods is reachable from a tool even in principle.
    ("IdentityService", "request"): "e' il passo di login via mail, un layer sopra -- come sopra",
    ("IdentityService", "enter"): "e' il passo di login via mail, un layer sopra -- come sopra",
    ("IdentityService", "upsert_and_issue"): (
        "e' l'effetto collaterale del login (`login`, `enter_with_link`, `accept_invite`), "
        "non un'operazione che qualcuno compie di per se'"
    ),
    ("IdentityService", "revoke_all"): (
        "sessione del browser, non superficie agentica -- come sopra"
    ),
    ("IdentityService", "get_or_create"): (
        "e' il primitivo del backfill da riga di comando (`pigrocrm "
        "rebuild-identity-index`, REB-379), mai una chiamata di un agente: crea una "
        "riga in `identities` per un indirizzo che nessuno ha ancora provato, "
        "l'esatto contrario del principio 'prova prima, elenco poi' che regge tutto "
        "questo modulo (design 2026-09-23 §0) -- oltre a vivere nel registro, come "
        "sopra"
    ),
    ("IdentityService", "resolve"): (
        "e' la verifica di liveness dietro il cookie del chooser (REB-377), sullo stesso "
        "registro senza sessione MCP -- come sopra"
    ),
    # REB-290 (spec 2026-09-17 §6): every method of `InvitationService` is declared,
    # not exposed. Inviting people is administration of the space, the same reason
    # that already keeps `UserService` out of the tools; on top of that there is the raw
    # token, which `create` and `resend` return only because the caller is the rail that
    # puts it in an email, and an agentic channel would read it in its context.
    ("InvitationService", "create"): (
        "invitare una persona e' amministrazione dello spazio (come `UserService."
        "create`), e il token grezzo della risposta esiste solo per finire in una "
        "mail: un tool lo porterebbe nel contesto dell'agente"
    ),
    ("InvitationService", "list"): "gli inviti in attesa sono materiale amministrativo",
    ("InvitationService", "resend"): (
        "stessa ragione di `create`: rigenera una credenziale durevole e la manda "
        "via mail, e chi la manda e' una persona"
    ),
    ("InvitationService", "revoke"): "revocare un invito e' amministrare lo spazio",
    (
        "InvitationService",
        "peek",
    ): "e' la pagina d'accettazione che legge l'invito, non un'operazione",
    ("InvitationService", "accept"): "e' il passo d'ingresso dell'invitato, non un'operazione",
    # REB-678: l'esito della mail di un invito e l'invito ritrovato dal chooser.
    ("InvitationService", "record_mail"): (
        "scrive la risposta del provider sulla riga dell'invito che la rotaia ha appena "
        "spedito: nessuno la chiama a mano"
    ),
    ("InvitationService", "refresh_mail_status"): (
        "legge il provider e aggiorna la lista degli inviti: e' parte della lettura di "
        "`list`, che e' amministrativa"
    ),
    ("InvitationService", "offer_for"): (
        "e' la riga che il chooser mostra a chi ha provato l'indirizzo, non un'operazione"
    ),
    ("InvitationService", "open_for"): (
        "rigenera il token grezzo dell'invito per chi ha provato l'indirizzo: come "
        "`resend`, il token esiste solo per la pagina d'accettazione"
    ),
    ("UserService", "create"): "creare utenti e' amministrazione dell'account",
    ("UserService", "create_scoped"): (
        "la variante di `create` che un invito accettato usa per scrivere l'ambito "
        "nella stessa transazione della riga: amministrazione dell'account, come `create`"
    ),
    ("UserService", "update"): "cambiare ruoli e' amministrazione dell'account",
    ("UserService", "update_own_digest"): (
        "e' la preferenza di una persona sulla mail che riceve il lunedi' (REB-221), "
        "scelta dal suo profilo: un agente non decide che cosa arriva nella casella di "
        "chi lo ha collegato"
    ),
    (
        "UserService",
        "list",
    ): "the full user register (rates, scope, last login) is the admin's Team page",
    ("UserService", "members"): (
        "the picker's names for the web app (`/api/users/directory`); `list_members` reads "
        "the same active users through `directory`, which adds the role, and the email "
        "for an administrator (REB-809)"
    ),
    ("UserService", "authenticate"): "e' il passo di login, non un'operazione",
}


# 4. Configuration. These change the *shape* of the CRM -- which stages exist, which
#    custom fields exist, which templates exist, who the issuer is -- rather than its
#    content. The line is the same one slice 4 §11 already drew for cost categories and
#    rates: an agent records and reads within a configuration, and a person decides what
#    the configuration is. Exposing them would also mean an agent could rewrite the field
#    definitions its own `describe_schema` output is derived from.
_CONFIGURATION: dict[Method, str] = {
    ("LegalEntitySiteService", "add_legal_entity_site"): (
        "REB-1092: the places of business of an srl split its IRAP between regions: a tax fact "
        "of the company, stated from Impostazioni → Aziende by an administrator "
        "(`update_legal_entity_sites` is person-only)"
    ),
    ("LegalEntitySiteService", "update_legal_entity_site"): (
        "REB-1092: same act as `add_legal_entity_site`, person-only"
    ),
    ("LegalEntitySiteService", "remove_legal_entity_site"): (
        "REB-1092: same act as `add_legal_entity_site`, person-only"
    ),
    ("LegalEntitySiteService", "list_legal_entity_sites"): (
        "REB-1092: the read side of the Sedi section of Impostazioni → Aziende, which only the "
        "writer's administrator uses; the split an agent can read is in `get_fiscal_estimate`"
    ),
    ("LegalEntitySiteService", "list_irap_regions"): (
        "REB-1092: the options of the region picker in the Sedi section; no agent states a site"
    ),
    ("StaffService", "set_payroll_pay_day"): (
        "REB-977, staff design § 4: the day net pay leaves for a whole legal entity is set from "
        "the staff page by a person; `update_staff_member`'s own override is the agent's"
    ),
    ("StaffService", "record_staff_payslip"): (
        "REB-1008: accepting a payslip is a person's act (frame A4): a person types the figures "
        "on the staff page, and the inbox's proposal, later, is accepted by a person too"
    ),
    ("StaffService", "correct_staff_payslip"): (
        "REB-1030: correcting a recorded payslip is the same person's act as recording it, from "
        "the staff page; a token reads the month's figures and never rewrites a payslip"
    ),
    ("StaffService", "file_proposed_payslip"): (
        "REB-1045: accepting the payslip the inbox read is a person's act (frame A4): "
        "`ProposalService.accept` (person-only) calls it, and no token reaches it"
    ),
    ("StaffService", "propose_staff_hourly_cost"): (
        "REB-1009, staff design § 5: the hourly cost a person's pay gives is offered to an "
        "administrator by the staff page's button; it is no agent's read"
    ),
    ("StaffService", "adopt_staff_hourly_cost"): (
        "REB-1009: adopting it changes every future entry's value, so a person confirms the "
        "figure; `update_user_rates` is the full-access tool for a rate typed by hand"
    ),
    ("StaffService", "get_payroll_pay_day"): (
        "REB-977: the legal entity's pay day is read with the staff page; the effective one is "
        "on every staff member `get_staff_member` and `list_staff` answer"
    ),
    ("AiModelService", "get"): (
        "Impostazioni > Modelli AI (REB-972): the provider, the model, the spend cap and the "
        "notice of what the model receives are the admin's, read from the panel; the key is "
        "never returned and a token never reads this configuration"
    ),
    ("AiModelService", "update"): (
        "Impostazioni > Modelli AI: the key, the provider, the cap and the switch are a "
        "credential and money, like every credential (REB-880): a person's act, never an agent's"
    ),
    ("AiModelService", "test"): (
        "Impostazioni > Modelli AI: «Prova» spends the space's model on the saved settings; "
        "a person's button, and an agent that read hostile text must not be able to press it"
    ),
    ("SlackService", "rematch"): (
        "Impostazioni > Slack (REB-739): asks Slack, with the space's bot token, who each user "
        "is. Who receives a message in a third party's workspace is a person's decision made "
        "from the panel; an agent reads the state with `describe_slack`"
    ),
    ("SlackService", "link"): (
        "Impostazioni > Slack: saying by hand who a user is in Slack changes who receives "
        "their reminders in a third party's workspace; same reason as `rematch`"
    ),
    ("SlackService", "unlink"): ("Impostazioni > Slack: the way back from `link`, same reason"),
    ("SlackService", "set_channel"): (
        "Impostazioni > Slack: the channel the space's reminders are posted to is the admin's "
        "choice from the panel, who first read the list from Slack (`channels`); same "
        "reason as `rematch`"
    ),
    ("SlackService", "channels"): (
        "Impostazioni > Slack: the list of channels the panel's picker reads from Slack, with "
        "the bot token, to choose the channel (`set_channel`); it is not CRM data and an "
        "agent does not choose the channel"
    ),
    ("SlackService", "mine"): (
        'the hint on the Notifiche page ("your address was not found on Slack"): the same '
        "fact, for every user, is what `describe_slack` reads"
    ),
    ("LegalEntityService", "set_default"): (
        "Impostazioni → Aziende: quale azienda e' la is_default decide a chi vanno le "
        "letture implicite di tutto lo spazio (REB-616, spec 2026-10-03 §3); una scelta "
        "dell'amministratore dal pannello, non di un agente"
    ),
    ("LegalEntityService", "deactivate"): (
        "Impostazioni → Aziende: spegnere un'azienda la toglie da ogni selettore; stessa "
        "ragione di `set_default`"
    ),
    ("SpaceSettingsService", "read"): (
        "Impostazioni → Spazio: le variabili che uno spazio decide per se' (client Google, "
        "storage, accesso completo dell'agente, soglie dei solleciti). Configurazione "
        "dell'installazione, e per di piu' cio' che decide *se* un agente ha accesso "
        "completo: non puo' essere l'agente a leggerla o a cambiarla"
    ),
    ("SpaceSettingsService", "update"): (
        "stessa ragione di `read`, al quadrato: scrive `mcp_full_access` e il client Google"
    ),
    ("SpaceSettingsService", "overrides"): (
        "lettura interna: e' cio' che `deps.get_request_settings` posa sopra l'ambiente a "
        "ogni richiesta, prima che esista un actor"
    ),
    ("SpaceSettingsService", "effective"): "come `overrides`, gia' applicate a `Settings`",
    ("SpaceSettingsService", "write_shape"): (
        "the one writer of the profile and module rows (spec 2026-11-09, B1), called only by "
        "`SpaceModulesService`; it does no authorisation of its own and has no tool"
    ),
    ("SpaceSettingsService", "lock"): (
        "the advisory lock a settings write takes, called by `SpaceModulesService` before it "
        "reads the state it changes; no authorisation, no data, no tool"
    ),
    ("SpaceModulesService", "set_profile"): (
        "`set_space_profile` is a tool, in `tools/privileged.py` (an administrator's token with "
        "`full_access`: the sweep does not read that module, `test_module_guard.py` does)"
    ),
    ("SpaceModulesService", "skip_onboarding"): (
        "`skip_space_onboarding`, privileged as `set_space_profile` is"
    ),
    ("SpaceModulesService", "set_modules"): (
        "`set_space_modules`, privileged as `set_space_profile` is"
    ),
    ("SpaceModulesService", "ensure_profile"): (
        "the boot's and the engagements door's own write of a profile for a space that has none "
        "(REB-955): it is no person's or agent's act, and an agent changes the profile with "
        "`set_space_profile`"
    ),
    ("SpaceModulesService", "keep_on_with_data"): (
        "the boot's own step that writes `on` for a module that holds records and has no row, so a "
        "module split off another (`days`) never hides what a space already stores: it is no "
        "person's or agent's act, and an agent switches modules with `set_space_modules`"
    ),
    ("SpaceSettingsService", "version"): (
        "an internal read (REB-622): the newest override row's `updated_at`, which `read` "
        "answers and `update` checks a save against; no actor, and nothing an agent would "
        "do with it, since no tool writes these settings"
    ),
    ("AutomationConfigService", "update_automation_config"): (
        "decide che cosa il CRM fa **da solo** ai dati futuri, senza nessuno nel mezzo: "
        "e' la stessa famiglia di `PipelineService.update`, un grado piu' seria. Un agente "
        "che potesse spegnere A1 e poi spostare un deal non lascerebbe traccia della "
        "differenza fra «l'automazione non e' scattata» e «l'ho disattivata io». "
        "L'esclusione non e' cautela di questo file: e' l'unico name di "
        "`MCP_EXCLUDED_SLICE6` (packages/core/tests/test_architecture.py), che la spec "
        "§11.1 fissa a esattamente uno, e la lettura corrispondente -- "
        "`describe_automations` -- ha un tool, quindi all'agente resta visibile tutto "
        "quello che il sistema fa per conto suo. Il divieto e' strutturale e non un "
        "controllo di permesso perche' residuo R10 lascia un PAT con il ruolo pieno del "
        "proprietario: il token di un admin passerebbe qualunque check"
    ),
    ("CostCategoryService", "seed_defaults"): "installa le categorie iniziali",
    ("FieldDefinitionService", "create"): "definisce lo schema, non lo popola",
    ("FieldDefinitionService", "update"): "definisce lo schema, non lo popola",
    ("FieldDefinitionService", "archive"): "definisce lo schema, non lo popola",
    ("FieldDefinitionService", "unarchive"): "definisce lo schema, non lo popola",
    ("FieldDefinitionService", "list"): "describe_schema espone gia' i campi vivi",
    ("PipelineService", "create"): "la forma della pipeline e' una decisione umana",
    ("PipelineService", "update"): "la forma della pipeline e' una decisione umana",
    ("PipelineService", "delete"): "la forma della pipeline e' una decisione umana",
    ("PipelineService", "seed_defaults"): "installa la pipeline iniziale",
    ("TemplateService", "create"): "i template sono configurazione documentale",
    ("TemplateService", "update"): "i template sono configurazione documentale",
    ("TemplateService", "activate"): "i template sono configurazione documentale",
    ("TemplateService", "deactivate"): "i template sono configurazione documentale",
    ("TemplateService", "seed_defaults"): "installa i template iniziali",
}


# 5. Bytes. The MCP surface returns identifiers and URLs, never file content (spec slice
#    2 §7): an agent that could pull a PDF or an XLSX down a tool channel would be moving
#    the artefact out of the storage layer that versions and audits it.
_BYTE: dict[Method, str] = {
    ("AnalyticsService", "build_year_csv"): "l'MCP restituisce URL, mai byte",
    ("AccountantExportService", "download_part"): "l'MCP restituisce URL, mai byte",
    ("DocumentService", "download"): "l'MCP restituisce URL, mai byte",
    ("InvoiceService", "download"): "l'MCP restituisce URL, mai byte",
    # REB-1188: the live preview is PDF bytes for the page's pane, of edits not saved yet;
    # an agent writes a proforma and renders it with `render_proforma_pdf`.
    ("InvoiceService", "preview_pdf"): "MCP returns URLs, never bytes",
    ("ContractRegisterService", "build_csv"): "l'MCP restituisce URL, mai byte",
    ("ContractRegisterService", "render_pdf"): "l'MCP restituisce URL, mai byte",
    ("TimeReportService", "build_xlsx"): "l'MCP restituisce URL, mai byte",
    # REB-758: the page sends the bytes of a FatturaPA file; an agent hands the same
    # file over as a document, which `review_invoice_import` and `confirm_invoice_import`
    # already read and write.
    ("InvoiceService", "review_upload"): "l'MCP non porta mai byte: parte da un documento",
    ("InvoiceService", "confirm_upload"): "l'MCP non porta mai byte: parte da un documento",
    ("TimeReportService", "render_pdf"): "l'MCP restituisce URL, mai byte",
    # REB-1025: a statement file is read from bytes, over REST only (bytes never cross MCP), and
    # so is the undoing of that import. A `full_access` token reaches both over REST.
    ("StatementImportService", "import_file"): "l'MCP non porta mai byte: il file arriva dal web",
    ("StatementImportService", "revert_statement"): (
        "annulla un'importazione che l'MCP non puo' fare: solo il web e REST"
    ),
}


# 6. Reached under another name, or reserved for the person. The residue: operations an
#    existing tool already covers through a different service method, and the handful
#    that are deliberately the human's half of a two-step. They are not forbidden -- a
#    future slice could expose any of them -- which is exactly why they are not in the
#    ban list and why each has to say so out loud.
#
#    Ten entries have left this block, and they are the reason it must stay small.
#    `PeriodLockService.list_locks`, `TemplateService.preview`,
#    `DocumentService.regenerate`, `soft_delete` and `restore` were all recorded here as
#    "non ha ancora un tool" / "e' una decisione della persona" -- and each turned out to
#    be a plain read, or a reversible audited write whose inverse this surface already
#    exposes for organizations, deals, people, costs and time entries. `EmailDraftService.
#    create` and `SollecitiService.candidates` left the same way at B2-10, as
#    `draft_email` and `list_payment_reminder_candidates`. `InvoiceService.soft_delete`
#    left at ORB-37 as `discard_proforma`: "a person's decision" had described a draft
#    the same surface already creates and rewrites line by line, and the service plus
#    the table CHECK refuse the delete for anything that consumed a number. It is the
#    one removal on this surface without an inverse, and it is allowed where
#    `EmailDraftService.delete` below is not because nothing is lost with it: a proforma
#    never took a number, its reference sequence tolerates a gap, and `get_invoice`
#    showed everything needed to recreate it. `InvoiceService.update` left at ORB-61 as
#    `update_proforma`: its reason here was "internal notes and custom fields, frozen
#    after issuance: no agentic audience", and it was true of the two fields the
#    method carried when it was written. The method now also moves a proforma's own
#    document date (ORB-63) and its accrual period, the two header facts an agent that
#    composes "la proforma di agosto" has to be able to state, and both are frozen by the
#    service itself once the proforma is consumed. The tool is guarded like
#    `replace_proforma_lines` (a proforma only, never a fattura) and passes only the keys
#    it was given, so the notes and the custom fields the old reason named are still not
#    reachable through it. `InvoiceService.confirm_proforma` left at ORB-132 as
#    `confirm_proforma`: "l'agente prepara, la persona conferma" was the last place this
#    surface stopped an agent short of a proforma it had itself created, rewritten line
#    by line and rendered, and Ivan asked for the whole path on 2026-09-10. Confirming
#    consumes nothing and forecloses nothing: a confirmed proforma stays editable
#    (`_is_editable`) and discardable, so it sits on the default surface with the other
#    proforma tools; the step that does consume a number, `issue_invoice`, is untouched
#    and stays behind `mcp_full_access`.
#    The decision is a row in `docs/design/DECISIONS.md`. A reason that only says
#    "nobody wrote the tool" is a
#    placeholder wearing the clothes of a decision; this category is for the ones that
#    survive being asked why, and the only way to keep that true is to delete the ones
#    that do not the moment the tool is written.
_COVERED_OR_HUMAN: dict[Method, str] = {
    ("F24GroupService", "get_f24_group"): (
        "REB-1076: one group is the page's panel; `list_f24_groups` answers every field of it"
    ),
    ("F24GroupService", "attach_f24_receipt"): (
        "REB-1076: a receipt is a file in the inbox, which bytes never enter over MCP, and the "
        "link to the group is a person's step; `list_f24_groups` reads the receipts attached"
    ),
    ("F24GroupService", "detach_f24_receipt"): "REB-1076: same as `attach_f24_receipt`",
    ("F24GroupService", "file_f24"): (
        "REB-1093: saying that an F24 with nothing to pay was filed settles its lines and spends "
        "its credits, as confirming a bank match does, so it is a person's act with no agent "
        "credential (`confirm_movement_match`'s position); `list_f24_groups` reads the result"
    ),
    (
        "F24GroupService",
        "reopen_f24",
    ): "REB-1093: same as `file_f24`, the way `undo_movement_match` is",
    ("DueItemService", "confirm_tax_carry"): (
        "REB-1079: confirming a tax item's carried difference is the fiscal position (taxes "
        "design § 5); REST only, an administrator's act from «Tasse», no tool"
    ),
    ("ExpenseNoteService", "get_expense_note"): (
        "REB-1046: one note is the page's panel; `list_expense_notes` answers every field of it"
    ),
    ("ExpenseNoteService", "summarize_expense_notes"): (
        "REB-1046: the page's tab counts and whether the caller is a staff member (the staff "
        "routes refuse a non-administrator); an agent counts from `list_expense_notes`"
    ),
    ("BankAccountService", "get_bank_account"): (
        "REB-1025: one account is read through `list_bank_accounts`; `update_bank_account` reads "
        "it to report what changed"
    ),
    ("BankAccountService", "get_coverage"): (
        "REB-1025: the account page's twelve months; an agent reads the same facts as the "
        "`check` of each `list_statements` row and the periods it holds"
    ),
    ("AccountantExportService", "list_exports"): (
        "REB-1012: the export page lists the stored exports; an agent gets the id of the one it "
        "needs from `build_accountant_export`, and the download path from "
        "`get_export_download_url`"
    ),
    (
        "AccountantExportService",
        "count_exports",
    ): "REB-1028: the export page's list says how many there are; same as `list_exports`",
    ("AccountantExportService", "describe_parts"): (
        "REB-1028: the export page lists the parts a build would hold before it is made; an agent "
        "reads the index of the export it built, which names every part and every omission"
    ),
    ("ExportShareService", "list_export_share_links"): (
        "REB-1047: who holds a link and when it was opened is read by a person on the export "
        "page; the agent that made a link has its answer"
    ),
    ("ExportShareService", "get_export_share_link"): "REB-1047: same as `list_export_share_links`",
    ("ExportShareService", "revoke_export_share_link"): (
        "REB-1047: ending a link is a person's act, from the export page, in one click; "
        "`Actor.require_admin` refuses every agent credential for it, over REST too"
    ),
    ("ExportDriveService", "write_export_to_drive"): (
        "REB-1047: writing an export to the space's Drive is a person's act (accountant export "
        "design § 5): no tool, and `require_admin` refuses every agent credential, over REST too"
    ),
    ("ExportDriveService", "list_drive_writes"): "REB-1047: the export page's Drive copies",
    ("MovementMatchService", "confirm"): (
        "REB-1042: confirming settles the items with the movement as evidence, a person's act "
        "like `accept_proposal`: the token that proposed it, or read the bank's text, must not "
        "close the chain. `Actor.require_person` refuses every agent credential, over REST too"
    ),
    ("MovementMatchService", "undo"): (
        "REB-1042: reopening what a person confirmed is a person's act, as confirming it was"
    ),
    ("MovementMatchService", "list_open_items"): (
        "REB-1042: the panel's search of open items; an agent reads `get_bank_movement`'s "
        "candidates and `list_due_items` for the rest"
    ),
    ("MovementMatchService", "preview"): (
        "REB-1042: the panel's sums for a selection a person is about to confirm; an agent's "
        "proposal is checked by `propose_movement_match` itself, which refuses what does not cover"
    ),
    ("MovementMatchService", "propose_for_import"): (
        "REB-1042: the importer's step, with no actor: a new movement with one fit beyond doubt "
        "gets a proposal; it settles nothing and an agent has no statement to import"
    ),
    ("DueItemService", "settle_from_movement"): (
        "REB-1042: the writer's half of confirming a match, which `MovementMatchService` "
        "authorises as a person's act; `settle_due_item` is the tool for a payment by hand"
    ),
    ("DueItemService", "adopt_for_movement"): "REB-1042: same as `settle_from_movement`",
    ("DueItemService", "settle_by_filing"): (
        "REB-1093: the writer's half of filing an F24 with nothing to pay, which "
        "`F24GroupService.file_f24` authorises as a person's act, like `settle_from_movement`"
    ),
    ("DueItemService", "release_for_movement"): (
        "REB-1042: the writer's half of undoing a match, same as `settle_from_movement`"
    ),
    ("ProposalService", "accept"): "REB-806: deciding a proposal is a person's act. The "
    "token that read the mail (text written by somebody else) would also have proposed it, "
    "and proposing then accepting in one turn closes the chain. `Actor.require_person` "
    "refuses every agent credential, over REST too, with or without `mcp_full_access`",
    ("ProposalService", "reject"): "same as accept: rejecting is a person's decision too",
    (
        "ProposalService",
        "reject_without_commit",
    ): "the step of `reject` that an inbox act (REB-984) "
    "runs inside its own transaction when a person discards an item with a proposal waiting; it is "
    "person-only like `reject`, and an agent's act on such an item is refused before it",
    ("DealService", "attach_rebase_ref"): (
        "the leads route of the hub's door, under PIGROCRM_ENGAGEMENTS_TOKEN: it stamps a "
        "request's reference on a deal the CRM already had, so the hub's link to it is found "
        "again. A reference of the hub's own bookkeeping, set by the hub when it links a "
        "request and never by an agent inside the space"
    ),
    ("NoteService", "revisions"): (
        "the text a note had before each edit is read on the page; an agent reads the thread's "
        "current text through the `get_*` tools, and the replaced one has no use for it"
    ),
    ("DealService", "get_many"): (
        "read by the `hours_to_log` prompt to name the deals of the recent feed; a prompt "
        "is not a tool, and an agent already reads a deal through `get_deal` and `search_deals`"
    ),
    ("InvoiceService", "unpaid_for_customer"): (
        "read by the `status_organization` prompt for the receivables of one customer; an agent "
        "already reads them through `list_invoices` and `get_receivables_dashboard`"
    ),
    ("ContractEmailService", "create"): "il testo che esce a name del titolare lo salva la "
    "persona dalla pagina del contratto; l'agente scrive bozze con draft_email",
    ("ContractEmailService", "update"): "come create: il testo di un modello e' della persona",
    ("ContractEmailService", "prepare"): "prepara una bozza con gli allegati d'archivio e "
    "precede l'invio, che non ha un tool MCP e non lo avra' mai (routers/email_drafts.py)",
    ("ContractRegisterService", "csv_filename"): "il name del file che build_csv consegna",
    ("OrganizationService", "create_from_suggestions"): (
        "crea insieme, in una transazione, i clienti spuntati nella lista delle proposte "
        "Gmail della Home e di Clienti (REB-223): un agente crea gli stessi clienti e le "
        "stesse persone con `create_organization` e `create_person`, e il confine della "
        "transazione e' quello della lista di caselle, che un agente non ha"
    ),
    ("OrganizationService", "share"): (
        "makes an organization shared across the legal entities (REB-970): an agent with "
        "`full_access` does it with `update_organization` and a null `legal_entity_id`, or "
        "while confirming an invoice import; this is the person's button, and the service "
        "refuses any other agent credential"
    ),
    ("OrganizationService", "add_person_from_mail"): (
        "adds an address found at the customer's domain as a person of that customer "
        "(REB-766): an agent finds the same addresses with "
        "`discover_gmail_correspondents` and saves them with `create_person`; this "
        "button only avoids copying the name and address"
    ),
    ("DigestService", "build"): (
        "compone il resoconto settimanale che `pigrocrm digest` manda per mail il lunedi' "
        "(REB-221): ogni numero che contiene e' gia' un tool o una resource (i tre "
        "cruscotti, le fatture, le ore, la pipeline), e un agente che vuole la settimana "
        "la legge da li' invece di ricevere una pagina di prosa"
    ),
    ("DigestService", "task_of"): (
        "the Monday digest's «Da fare» section (REB-726): one person's overdue "
        "activities and those due this week. An agent reads the same date windows "
        "through `get_tasks_today` and `list_tasks`, without using email"
    ),
    ("AnalyticsService", "economic_overview"): (
        "la scheda economica della dashboard porta con se' la stima fiscale calcolata su "
        "incassato e proiettato: valgono le ragioni di `get_fiscal_estimate`, che non e' "
        "e non sara' un tool. Raggiungibile solo da `GET /api/analytics/overview`"
    ),
    ("AnalyticsService", "cash_overview"): (
        "la meta' senza fisco della stessa scheda (incassato, da incassare, bozze, costi, "
        "per mese): un agente ha gia' `get_economic_dashboard` e `get_period_pnl` per le "
        "cifre riportabili, e questa vista di cassa esiste per i grafici della pagina"
    ),
    ("TenantService", "provision"): (
        "e' la persona che crea il *proprio* spazio dal login pubblico (spec 2026-09-08): "
        "una scelta su di se', come l'iscrizione a rebase, non un'operazione che un "
        "agente compie per conto del titolare. Il registro degli spazi e' un database di "
        "servizio, non il CRM, e l'unico adapter che vi arriva e' `POST /api/tenants`"
    ),
    ("TenantService", "availability"): (
        "la domanda che la pagina di iscrizione fa mentre la persona scrive il name: senza "
        "actor, sul registro degli spazi, non sul CRM"
    ),
    ("TenantService", "get"): (
        "lettura interna del registro: e' come `deps.py` traduce il prefisso dell'URL nel "
        "database dello spazio, prima che esista un actor"
    ),
    ("TenantService", "list"): (
        "the registry of spaces read by another product, the rebase hub, through "
        "`GET /api/tenants/` with `PIGROCRM_REGISTRY_TOKEN` (ORB-142): the installation's "
        "spaces are not the titolare's CRM data, and an agent acting in one space has no "
        "business listing everybody else's"
    ),
    ("LetterService", "create_letter"): (
        "REB-1018: writes the engagement's letter as a legal document after a person has reviewed "
        "the preview; an agent's route to it is `send_engagement_for_signature` (REB-1019)"
    ),
    ("LetterService", "create_framework_agreement"): (
        "REB-1018: same as `create_letter`, for the freelancer's framework agreement"
    ),
    ("LetterService", "create_draft"): (
        "the unsigned draft of a framework agreement, a retainer contract or an engagement letter: "
        "the body of `create_document_from_template` on a letter template, which an agent calls"
    ),
    ("LetterService", "freelancer"): (
        "REB-1019: the freelancer's organization row, read by the signing service for the letter "
        "it sends: a lookup inside `send_engagement_for_signature`, no act of its own"
    ),
    ("LetterService", "template"): (
        "REB-1019: the text a document is written from, read by the signing service to refuse a "
        "draft before anything leaves: a step of `send_engagement_for_signature`"
    ),
    ("LetterService", "require_party_data"): (
        "REB-1019: refuses a send while a party's data is blank: a step of "
        "`send_engagement_for_signature`, whose refusal an agent reads"
    ),
    ("LetterService", "render_for_signing"): (
        "REB-1019: typesets the document as it leaves, a step of "
        "`send_engagement_for_signature` and of the webhook; it writes no document by itself"
    ),
    ("SigningService", "get"): (
        "REB-1019: one document's signature state: `refresh_document_signature` answers the same "
        "`SignatureRead` and `send_engagement_for_signature` the state of every document of the "
        "engagement, so no separate read tool is spent on it"
    ),
    ("SigningService", "upload_signed_copy"): (
        "REB-1019: records a signature no signing site witnessed (a letter signed by hand, its PDF "
        "uploaded): a person's act (`upload_signed_document` is person-only, collaborators design "
        "§ 2), no tool with or without `full_access`"
    ),
    ("SigningService", "apply"): (
        "REB-1019: the outcome of an envelope applied to its document, run by Documenso's webhook, "
        "the sweep and `refresh_document_signature`, never asked for by name"
    ),
    ("SigningService", "cancel_letters_of"): (
        "REB-1019: the hook of `EngagementService`'s cancellation that cancels the engagement's "
        "letters and their envelopes: `cancel_engagement` is the tool, this is the step behind it"
    ),
    ("SigningService", "dispatch"): (
        "REB-1019: hands one typeset document to Documenso inside the caller's transaction, a step "
        "of `send_engagement_for_signature` and of the sweep that releases waiting letters"
    ),
    ("SigningService", "refuse_drafts"): (
        "REB-1019: refuses a text still marked draft before anything leaves: a step of "
        "`send_engagement_for_signature`"
    ),
    ("SigningService", "mail_signing_request"): (
        "REB-1019: the mail with the signing link, sent by `send_engagement_for_signature` and "
        "`resend_signing_mail` after their commit, never a tool of its own"
    ),
    ("SigningService", "freelancer_contact"): (
        "REB-1019: whom the signing mail goes to, read by the steps that mail the freelancer"
    ),
    ("SigningService", "issuer_of"): (
        "REB-1019: who issued a document, as the signing mails and the signing site name it: a "
        "lookup behind the steps that mail the freelancer"
    ),
    ("SigningService", "number_of"): (
        "REB-1019: a document's letter number for the signature read: a lookup behind "
        "`refresh_document_signature` and `send_engagement_for_signature`"
    ),
    ("SigningService", "document"): (
        "REB-1019: loads a framework agreement or a letter by id for the steps above: a lookup, "
        "reached through every signing tool"
    ),
    ("SigningService", "read"): (
        "REB-1019: the `SignatureRead` of a document with no actor check, called by the steps that "
        "have already checked it and by the webhook: `refresh_document_signature` is the tool"
    ),
    ("SigningService", "lock_document"): (
        "REB-1019: row lock inside the steps that move a document: a transaction detail"
    ),
    ("SigningService", "lock_engagement"): (
        "REB-1019: row lock inside the steps that move an engagement: a transaction detail"
    ),
    ("SigningService", "require_documenso"): (
        "REB-1019: refuses with `signing_unavailable` when the installation has no Documenso: a "
        "precondition of every signing tool, not an operation"
    ),
    ("SigningService", "require_sender"): (
        "REB-1019: refuses with `signing_unavailable` when the installation has no mail provider: "
        "a precondition of the tools that mail the freelancer, not an operation"
    ),
    ("LeadService", "file"): (
        "the leads route of the same hub door (spec 2026-10-30 § 2, REB-866), under the "
        "same PIGROCRM_ENGAGEMENTS_TOKEN: filing a company's request in rebase's space is "
        "the hub's own act when the request is completed, in one space the installation "
        "names (PIGROCRM_LEADS_SPACE), never something an agent inside a space decides, "
        "and creating the customer, contact and deal is what `create_organization`, "
        "`create_person` and `create_deal` already are for an agent"
    ),
    ("MonthlyReportService", "request"): (
        "REB-1002: recording that a month's report reached rebase starts the clock after which it "
        "counts as approved: a person's act (`record_monthly_report` is person-only), never an "
        "agent's"
    ),
    ("MonthlyReportService", "approve"): (
        "REB-1002: approving a month's report is what makes its days payable, a person's act "
        "(collaborators design § 4, frame A4): no tool, with or without `full_access`"
    ),
    ("MonthlyReportService", "for_engagement"): (
        "REB-1002: the list of an engagement's monthly reports; `get_engagement_report` reads "
        "each month's report with the days it makes payable"
    ),
    ("EngagementPaymentService", "for_engagement"): (
        "REB-1035: the engagement page's read of what the engagement pays, with the month each "
        "item pays for; an agent reads the same items with `list_due_items` (`source_kind` "
        "engagement and `source_id`, a full-access administrator's, as any fiscal due item)"
    ),
    ("OwnEngagementService", "for_contract"): (
        "REB-1035: a freelancer reads their own engagement with rebase across spaces, a person's "
        "read (`read_rebase_engagement` is person-only): the engagement is rebase's data, and an "
        "agent in the freelancer's space has no reason to hold it"
    ),
    ("EngagementService", "report"): (
        "reads a hub-era match's deal hours with the invoices they sit on, for the "
        "collaborators' days report only (`get_engagement_report` is the agent's read of it): "
        "the deal's own hours are already `list_time_entries`, and this reads nothing else of "
        "the space -- not its organizations, not its other deals, not an invoice these hours "
        "do not sit on"
    ),
    ("HubDoorService", "availability"): (
        "REB-1107: the hub's read of a freelancer's committed days by hub id, through the root "
        "door under the engagements token and for the hub's service alone; an agent reads the "
        "same weeks with `get_freelancer_availability`"
    ),
    ("HubDoorService", "commitments"): (
        "REB-1120: the hub's read of every committed freelancer at once, for its talent lists, "
        "through the root door under the engagements token and for the hub's service alone; an "
        "agent reads one freelancer's weeks with `get_freelancer_availability`"
    ),
    ("HubDoorService", "contracts"): (
        "REB-1107: the hub's read of a member's contracts for its member area, through the root "
        "door under the engagements token and for the hub's service alone, authorised by the "
        "hub's own session identity: no agent holds that identity, and an agent reads documents "
        "with the document tools"
    ),
    ("HubDoorService", "signed_pdf"): (
        "REB-1107: the signed PDF the hub serves to the member it belongs to, through the root "
        "door under the engagements token and for the hub's service alone: bytes for a member's "
        "download, never an agent's"
    ),
    ("HubDoorService", "fiscal_identifiers"): (
        "REB-1107: the tax code, VAT number and PEC the hub redacts from an anonymous CV, through "
        "the root door under the engagements token and for the hub's service alone: personal "
        "identifiers that no agent needs to read in bulk by hub id"
    ),
    ("HubDoorService", "merge_check"): (
        "REB-1107: the hub's question before it merges two freelancer cards, through the root "
        "door under the engagements token and for the hub's service alone"
    ),
    ("HubDoorService", "ensure_freelancer"): (
        "REB-1105: the hub's «Crea match» finds or creates the freelancer organization by hub id, "
        "through the root door under the engagements token and for the hub's service alone; an "
        "agent does it with `create_organization` and `update_organization`"
    ),
    ("FreelancerService", "weeks_of"): (
        "REB-1107: the computation behind `get_freelancer_availability` and the hub's door, with "
        "no permission check of its own: the caller's own (an administrator's, or the door's "
        "token), so it is not a surface"
    ),
    ("FreelancerService", "window"): (
        "REB-1120: the date window `weeks_of` and the hub's commitments read share, a pure "
        "computation with no data of its own, so it is not a surface"
    ),
    ("TenantService", "get_by_id"): (
        "REB-1019: the registry's lookup of a space by id, which the Documenso webhook runs on the "
        "envelope's `externalId` to find the space it belongs to, before any actor exists: "
        "the registry of spaces is not a space's own surface"
    ),
    ("TenantService", "count_for_owner"): (
        "il registro degli spazi non e' superficie di uno spazio: lo legge la registrazione "
        "(`POST /api/tenants/member`, ORB-173) per dire a chi torna che ha gia' aperto degli "
        "spazi, prima che esista un actor; un agente dentro uno spazio non ha motivo di leggerlo"
    ),
    ("TenantService", "count"): (
        "the size of the registry of spaces, read by the public signup to enforce "
        "`Settings.max_spaces`, before there is an actor: not a space's CRM data"
    ),
    ("DocumentService", "create"): "create_document_from_template e' l'unica creazione "
    "che non richieda di caricare byte",
    ("DocumentService", "update"): "titolo e campi custom: nessun agente ha motivo di "
    "riscriverli su un documento gia' reso",
    ("DocumentService", "add_version"): "richiede byte gia' resi, che l'MCP non produce",
    ("FiscalProfileService", "get"): "describe_fiscal_profile espone gia' il regime",
    ("ContractService", "simulate_cap"): "lo raggiunge `simulate_ceiling` quando riceve un "
    "`contract_id`: il tetto del contratto e' una parte della stessa risposta (REB-761)",
    (
        "ContractCapService",
        "concentration_cap",
    ): (
        "reached through the `ContractService` facade, which keeps the method "
        "name: `get_contract_concentration`"
    ),
    (
        "ContractCapService",
        "simulate_cap",
    ): (
        "reached through the `ContractService` facade, which keeps the method "
        "name: `simulate_ceiling`"
    ),
    (
        "ContractRenewalService",
        "renew",
    ): (
        "reached through the `ContractService` facade, which keeps the method "
        "name: `renew_contract`"
    ),
    (
        "ContractConversionService",
        "create",
    ): (
        "reached through the `ContractService` facade, which names it `create_from_deal`: "
        "`convert_deal_to_contract`"
    ),
    (
        "ContractConversionService",
        "propose",
    ): (
        "reached through the `ContractService` facade, which names it `proposal_from_deal`: "
        "`preview_deal_contract`"
    ),
    ("TemplateService", "get"): "describe_template espone gia' il template",
    ("GoogleDriveAccountService", "space_storage"): (
        "read only by the admin's Drive page as part of Drive health; "
        "describe_drive_account already exposes its result through health (REB-562)"
    ),
    # The five rows below are what is left of 5B-2 after **B2-10 decided the MCP
    # surface of this slice**, as B1-14 had decided that of 5B-1.
    # `EmailDraftService.create` and `PaymentRemindersService.candidates` were here and
    # are gone: they are `draft_email` and `list_payment_reminder_candidates`. The
    # dividing line is not read versus write, and it is worth stating in full because it
    # is the only thing holding the remaining exclusions together:
    #
    #   * what is exposed is the *preparation* of a neutral text that someone asked for.
    #     The draft is inert -- no tool on this surface can send it -- and the
    #     missing half is a person who reads it before it goes out. That it is half an
    #     operation is the design: review is what makes sending acceptable, and
    #     a draft is the artifact that makes review cheap;
    #   * nothing is exposed that *touches a draft the agent did not write*, and
    #     nothing that writes a request for money in the owner's name.
    ("EmailDraftService", "update"): "riscrivere una bozza che l'agente non ha scritto "
    "romperebbe l'unica garanzia su cui poggia `draft_email`: che il testo che parte sia "
    "il testo che una persona ha letto. Un agente che potesse riscrivere una bozza gia' "
    "rivista, fra la revisione e Invia, renderebbe la revisione una formalita' -- e la "
    "revisione e' tutta la sicurezza di questa meta' della superficie. Non e' cautela: e' "
    "che `draft_email` restituisce gia' cio' che ha scritto, quindi l'unica capacita' che "
    "`update` aggiungerebbe e' proprio quella che va negata",
    ("EmailDraftService", "get"): "leggere una bozza che l'agente non ha scritto e' "
    "leggere corrispondenza privata non ancora partita. `draft_email` restituisce id, "
    "oggetto e stato di cio' che ha appena preparato, quindi non c'e' niente che un "
    "agente debba rileggere per lavorare; `list_gmail_messages` espone la corrispondenza "
    "gia' archiviata, che e' l'altra meta' di cui ha bisogno",
    ("EmailDraftService", "delete"): "cancellare il testo non spedito di qualcuno e' "
    "una decisione della persona, e non ha inverso: la riga sparisce davvero. E' l'unica "
    "operazione di questa fetta che distrugge qualcosa senza lasciare traccia da cui "
    "tornare indietro",
    ("EmailDraftService", "list"): "e' l'indice della corrispondenza privata non ancora "
    "partita di tutti -- inclusi i solleciti, che hanno l'IBAN del titolare dentro. Un "
    "agente non ne ha bisogno per preparare una bozza, che e' l'unica scrittura che gli "
    "e' concessa qui",
    ("PaymentRemindersService", "create_reminder"): "**preparare un sollecito non e' preparare "
    "un'email**, ed e' qui che passa la riga fra questa esclusione e `draft_email`. Il "
    "testo non e' neutro: e' una richiesta di denaro a name del titolare, con il suo IBAN "
    "dentro. E prepararlo *consuma* una delle tre posizioni che il registro concede per "
    "fattura (spec 7.3): un agente che preparasse solleciti spenderebbe il tetto che "
    "impedisce a una fattura contestata di diventare una persecuzione automatica, senza "
    "che nessuno abbia deciso di sollecitare quella fattura. Elencare cosa si potrebbe "
    "sollecitare non e' una decisione, e infatti `list_payment_reminder_candidates` "
    "esiste; prepararlo lo e'",
    # REB-362 lands the real "agents propose, humans confirm" surface for the day
    # lifecycle: `propose_day`/`propose_contract` write a `proposals` row,
    # `accept_proposal` is what actually creates the `approval`+`work_unit` pair (or
    # the `contract`+`rate_card` pair), inside one transaction with the proposal's
    # own decision. These four methods stay unreachable on purpose, not because
    # nobody wrote a tool: exposing any of them directly would let an agent write
    # the state-machine row, or manufacture approval evidence, with no proposal and
    # no human decision in between -- exactly what invariant 3 forbids. This
    # replaces the provisional `_IN_ATTESA_DI_REB_362` block below (deleted, not
    # updated, the same discipline `_IN_ATTESA_DI_DECISIONE`/`_IN_ATTESA_DI_DRIVE_T7`
    # were held to).
    ("WorkUnitService", "create"): (
        "would let an agent write a work_unit directly, skipping the proposal a "
        "human has to confirm first (spec §0's invariant 3); `accept_proposal`'s "
        "'giornata' branch is the only legitimate caller, and it writes through "
        "WorkUnitRepository, not this method, so the accept and the approval it "
        "pairs with stay one transaction"
    ),
    ("WorkUnitService", "transition"): (
        "moving a day through the state graph directly is exactly what invariant 3 "
        "denies an agent; its only caller is the web app's day page, over "
        "`POST /api/work-units/{id}/transitions`, and `FULL_ACCESS_ACTIONS` refuses "
        "it to any agent credential on that route too (REB-745)"
    ),
    ("WorkUnitService", "move"): (
        "the person's door to `transition`, refused to any agent credential "
        "(`transition_work_unit`); its only caller is `POST /api/work-units/{id}/transitions` "
        "(REB-746)"
    ),
    ("ApprovalService", "record"): (
        "records a client's approval and moves the days it names in one write: "
        "exactly the evidence an agent must not manufacture (invariant 3). A person "
        "records it from the contract page over `POST /api/approvals`, refused to any "
        "agent credential there too (REB-747); an agent's path is `propose_day`"
    ),
    ("ApprovalRequestService", "compose"): (
        "writes the request for a client's approval, which only a person sends; "
        "an agent proposes a day (`propose_day`) and never prepares mail to a client "
        "(REB-749)"
    ),
    ("ApprovalRequestService", "prepare"): (
        "records named days as proposed and files a draft to the client in one write: "
        "refused to any agent credential (`request_approval`), and the send is "
        "`POST /api/email-drafts/{id}/send`, which has no tool either (REB-749)"
    ),
    ("ApprovalService", "create"): (
        "recording an approval detached from the day it evidences is exactly what "
        "`accept_proposal`'s 'giornata' branch already does atomically with the "
        "work_unit; a standalone tool would let an agent manufacture approval "
        "evidence with no day and no human review attached"
    ),
    # REB-1025: the payables mirror and the phone's figures are screens over what the tools
    # already return.
    ("CashScheduleService", "get_payables"): (
        "the payables card; an agent lists the same rows with `list_due_items` (`direction` "
        "`out`) and reads the late payable figure in `get_cash_schedule`"
    ),
    ("CashScheduleService", "get_summary"): (
        "the phone Home's figures, all of them in `get_cash_schedule` (balance, late figures, "
        "alert) and `get_receivables_dashboard`"
    ),
}


# No seventh category of *definitive* exclusions. Task A8 had opened one --
# `_IN_ATTESA_DI_DECISIONE`, a single entry, `SearchService.search_everything` --
# declaring it provisional and writing that A11 should have to **delete** it, not
# update it. A11 registered the `search_everything` tool (`tools/families/shared.py`),
# so the method is now reachable and the row disappeared together with its
# category. Had it stayed, `test_no_declared_exclusion_is_actually_reachable` would
# have gone red: that test is what makes it impossible to leave here an exclusion that
# no longer excludes anything.
#
# It is worth saying because an empty category left standing "for the next one that
# needs it" is exactly the place where a decision not taken hides: the list above
# only holds definitive choices, and whoever adds a provisional one must open a
# separate block of its own with its own name, not fill one that is already ready.
#
# Task 4 of this same slice (9B) had opened a block like that, `_IN_ATTESA_
# DI_DRIVE_T7`, with a single entry, `("GoogleDriveAccountService", "health")`: the
# `health` write already existed but the tool that makes it reachable by an
# agent, `describe_drive_account`, did not yet. Task 7 (`tools/drive.py`) registered
# that tool, so the method is now reachable and the row disappeared together with
# its category -- the same deletion, not an update, that A11 applied to
# `_IN_ATTESA_DI_DECISIONE`.
# ha applicato a `_IN_ATTESA_DI_DECISIONE`.
# Provisional, like `_IN_ATTESA_DI_DECISIONE`/`_IN_ATTESA_DI_DRIVE_T7` before it, REB-359
# left one: `_IN_ATTESA_DI_REB_362`, seven entries on `WorkUnitService`/`ApprovalService`,
# declaring that REB-362 would either register a tool for each or say why not, and that
# it must **delete** the block, not update it, the same discipline as the two above.
# REB-362 registered `propose_contract`, `propose_day`, `get_proposal`, `list_proposals`,
# `accept_proposal` and `reject_proposal` (`tools/families/proposals.py`). Of
# the seven: `WorkUnitService.get`/`transitions_for` and `ApprovalService.get` take no
# `actor` and moved to `_INTERNE` above, next to every other no-actor read; the four
# writes (`WorkUnitService.create`/`transition`,
# `ApprovalService.create`) moved to `_COPERTE_O_UMANE` above, because REB-362's own
# answer to "why no tool" is a permanent one, not "nobody wrote it yet" -- exposing any
# of them would let an agent write the ledger directly, which is exactly what invariant
# 3 forbids. So the block is gone, the same cancellazione as `_IN_ATTESA_DI_DECISIONE`.


EXCLUSIONS: dict[Method, str] = {
    **_FORBIDDEN,
    **_INTERNE,
    **_CREDENZIALI,
    **_CONFIGURATION,
    **_BYTE,
    **_COVERED_OR_HUMAN,
}


# --- the sweep ---------------------------------------------------------------------


def _service_methods() -> dict[str, list[str]]:
    """Every `*Service` class under `packages/core`, with its public methods.

    The naming convention is the enumeration: a class ending in `Service` is a domain
    service by this codebase's own rule, and every adapter reaches the domain through
    one. Methods starting with `_` are private by the same convention and are not part
    of anybody's surface.
    """
    found: dict[str, list[str]] = {}
    for path in sorted(CORE_DIR.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.ClassDef) and node.name.endswith("Service")):
                continue
            found[node.name] = sorted(
                member.name
                for member in node.body
                if isinstance(member, ast.FunctionDef | ast.AsyncFunctionDef)
                and not member.name.startswith("_")
            )
    return found


def _produced_by(func: ast.expr, known: set[str], factories: dict[str, str]) -> str | None:
    """Which service class a call expression yields: the class itself when the callee is
    one, and the class a module-private factory declares as its return type otherwise."""
    if not isinstance(func, ast.Name):
        return None
    return func.id if func.id in known else factories.get(func.id)


def _own_nodes(scope: ast.AST) -> list[ast.AST]:
    """The nodes of one function (or module) body, without entering the functions defined
    inside it: those are scopes of their own. A nested `def` is itself returned, so the
    caller can recurse into it."""
    nodes: list[ast.AST] = []
    todo = list(ast.iter_child_nodes(scope))
    while todo:
        node = todo.pop()
        nodes.append(node)
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            todo.extend(ast.iter_child_nodes(node))
    return nodes


def _calls_in_scope(
    scope: ast.AST, inherited: dict[str, str], known: set[str], factories: dict[str, str]
) -> set[Method]:
    """The `(service class, method)` pairs called in `scope`, with `svc = ServiceClass(...)`
    bindings resolved per function and not per module (REB-807).

    A name is bound in the function that assigns it, visible to the functions defined
    inside, and shadowed by an assignment of the same name there. Module-wide, `service`
    in `tools/contracts.py` was whichever of `ContractService`, `RateCardService` and
    `ClauseNoteService` was assigned last, so a call on the other two read as a call on
    the wrong class and a service method that is reachable looked like a hole.
    """
    nodes = _own_nodes(scope)
    bindings = dict(inherited)
    for node in nodes:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            produced = _produced_by(node.value.func, known, factories)
            if produced is not None:
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        bindings[target.id] = produced
    found: set[Method] = set()
    for node in nodes:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            found |= _calls_in_scope(node, bindings, known, factories)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            receiver = node.func.value
            owner = None
            if isinstance(receiver, ast.Call):
                owner = _produced_by(receiver.func, known, factories)
            elif isinstance(receiver, ast.Name):
                owner = bindings.get(receiver.id)
            if owner is not None:
                found.add((owner, node.func.attr))
    return found


def _reachable(known: set[str]) -> set[Method]:
    """Every `(service class, method)` an agent can reach through `tools/` or
    `resources/`.

    Resolves the receiver rather than matching the method name, which is what makes the
    answer usable: the three call shapes this package actually uses are
    `ServiceClass(context.session).m(...)`, `svc = ServiceClass(...)` followed by
    `svc.m(...)`, and the module-private factories `_invoices(context)` /
    `_documents(context)` whose return annotation names the class. A name-only scan
    would report `OrganizationService.create` as covered because *some* `.create(` exists
    somewhere under `tools/`, which is precisely the false green this file exists to
    avoid.
    """
    found: set[Method] = set()
    for base in (TOOLS_DIR, RESOURCES_DIR):
        for path in sorted(base.rglob("*.py")):
            if path in PRIVILEGED_MODULES:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

            factories: dict[str, str] = {}
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                    returns = node.returns
                    if isinstance(returns, ast.Name) and returns.id in known:
                        factories[node.name] = returns.id

            found |= _calls_in_scope(tree, {}, known, factories)
    return found


SERVICES = _service_methods()
REACHABLE = _reachable(set(SERVICES))
PUBLIC_METHODS = [(cls, method) for cls, methods in SERVICES.items() for method in methods]


# --- guards on the guard -----------------------------------------------------------
#
# Both halves of this file are AST walks over paths built from `__file__`. Either one
# returning an empty set would make every assertion below pass while checking nothing,
# and an empty set is exactly what a moved directory or a renamed convention produces.


def test_the_service_sweep_finds_the_services_it_should() -> None:
    assert {"OrganizationService", "InvoiceService", "TimeEntryService"} <= set(SERVICES)
    assert len(SERVICES) > 15
    assert "create" in SERVICES["OrganizationService"]
    # Private helpers stay out: `_check_owner` is not part of anybody's surface.
    assert not [m for methods in SERVICES.values() for m in methods if m.startswith("_")]


def test_the_reachability_walk_resolves_all_three_call_shapes() -> None:
    """One assertion per shape, named after the module that uses it. If the resolver
    silently stopped understanding the factory shape, every method of `InvoiceService`
    and `DocumentService` would look unexposed and this file would demand exclusions for
    operations that have working tools."""
    assert ("OrganizationService", "create") in REACHABLE  # ServiceClass(...).m(...)
    assert ("OrganizationService", "list") in REACHABLE  # svc = ServiceClass(...); svc.m()
    assert ("InvoiceService", "create") in REACHABLE  # _invoices(context).m(...)
    assert ("PipelineService", "get") in REACHABLE  # reached only from resources/


def test_the_walk_attributes_a_call_to_its_own_receiver() -> None:
    """The property that separates this from a substring scan. `.create(` appears under
    `tools/` for organizations, people, deals, costs, time entries and invoices -- and for
    none of the four services below, each of which defines a `create` of its own. A
    name-only scan would report all four as covered."""
    for service in ("UserService", "PatService", "PipelineService", "FieldDefinitionService"):
        assert "create" in SERVICES[service]
        assert (service, "create") not in REACHABLE


# --- the claim ---------------------------------------------------------------------


@pytest.mark.parametrize(("service", "method"), PUBLIC_METHODS, ids=lambda p: p)
def test_every_public_service_method_is_a_tool_or_a_named_exclusion(
    service: str, method: str
) -> None:
    """The half of the product's claim that had no test. A new service method fails here
    until it has a tool or a reason -- which is the only moment at which writing the
    reason is cheap."""
    assert (service, method) in REACHABLE or (service, method) in EXCLUSIONS, (
        f"'{service}.{method}' non e' raggiungibile da nessun tool o resource MCP e non "
        "compare fra le esclusioni dichiarate in questo file. Il prodotto promette che "
        "un agente possa fare tutto quello che puo' fare una persona, meno un elenco "
        "deliberato: o esiste un tool, o esiste una riga che dice perche' no. Scegliere "
        "la categoria e' la decisione; lasciarla implicita e' il buco."
    )


@pytest.mark.parametrize(("service", "method"), sorted(EXCLUSIONS), ids=lambda p: p)
def test_every_declared_exclusion_still_names_a_real_method(service: str, method: str) -> None:
    """The other direction, which is what keeps the taxonomy from becoming folklore: a
    renamed or deleted service method must not leave a reason behind explaining why
    something that no longer exists is not exposed."""
    assert service in SERVICES, f"'{service}' non e' piu' un servizio di packages/core"
    assert method in SERVICES[service], (
        f"'{service}.{method}' non esiste piu': l'esclusione va rimossa insieme al metodo"
    )


@pytest.mark.parametrize(("service", "method"), sorted(EXCLUSIONS), ids=lambda p: p)
def test_no_declared_exclusion_is_actually_reachable(service: str, method: str) -> None:
    """An exclusion that is reachable is a false statement, and the most expensive kind:
    it reads as a considered refusal while the operation is in fact exposed. This is what
    catches somebody adding a tool for a method and forgetting the table -- including,
    and especially, one of the forbidden ones."""
    assert (service, method) not in REACHABLE, (
        f"'{service}.{method}' e' dichiarato non esposto ma un tool o una resource lo "
        "chiama davvero"
    )


def test_the_forbidden_block_names_exactly_what_the_ban_test_bans() -> None:
    """The two files must not drift. `test_mcp_invoice_ban.py` owns the policy; this file
    re-states it as a category so that the arithmetic of the sweep adds up, and
    re-stating a list is how lists diverge. Compared the way each half of the ban is
    written: the bare-name bans on names, and the qualified ones as the `(service,
    method)` pairs they are -- comparing those on the name alone would accept
    `LegalEntityService.upsert` standing in for `FiscalProfileService.upsert`, which
    is the exact confusion the qualified list exists to prevent.

    `_OUTSIDE_FROM_SIEVE` counts on the same side of the equality as `_VIETATE`, which
    is what keeps it from becoming a place to hide a ban: a name moved there to avoid
    writing a category still has to appear in `FORBIDDEN_SERVICE_CALLS`, and
    `test_nothing_hides_in_the_out_of_sweep_block` checks its receivers really are
    outside the sweep rather than merely declared to be."""
    declared = {method for _, method in _FORBIDDEN} | {method for _, method in _OUTSIDE_FROM_SIEVE}
    assert declared == set(FORBIDDEN_SERVICE_CALLS) | {
        method for _, method in FORBIDDEN_QUALIFIED_CALLS
    }
    assert set(FORBIDDEN_QUALIFIED_CALLS) <= set(_FORBIDDEN)


def test_nothing_hides_in_the_out_of_sweep_block() -> None:
    """`_OUTSIDE_FROM_SIEVE` is an escape hatch, so it needs a lock.

    Its whole justification is that the receiver is not a class this file's inventory
    can enumerate. A `*Service` method listed there would be excluded from the
    taxonomy's arithmetic *and* from
    `test_every_declared_exclusion_still_names_a_real_method`'s check that the method
    still exists -- a reason with nothing holding it to reality, which is precisely what
    the six categories above were built to avoid.
    """
    for service, method in _OUTSIDE_FROM_SIEVE:
        assert service not in SERVICES, (
            f"'{service}' e' un servizio di packages/core: la sua esclusione va in una "
            "delle sei categorie sopra, dove il metodo viene verificato ancora esistente"
        )
        assert (service, method) not in EXCLUSIONS
    # And the block is not vacuous. That each name is a real method of a real class is
    # already proved elsewhere and better: `test_mcp_invoice_ban.py`'s
    # `test_the_privileged_module_is_the_only_place_they_appear` requires every one of
    # them to be *called* from a privileged module, which a deleted or renamed method
    # cannot be. This file stays a pure AST walk with no import from `packages/core`.
    assert ("DriveReader", "read_text") in _OUTSIDE_FROM_SIEVE


def test_no_qualified_ban_is_reachable_from_a_resource_either() -> None:
    """The same extension for the qualified half, asserted on the pair: a resource that
    called a banned `(service, method)` would be as agent-reachable as a tool that did,
    while the ban test's own scan reads `tools/` only. A loop, not a parametrisation:
    the tuple is empty since ORB-188 and must assert nothing rather than skip."""
    for service, method in FORBIDDEN_QUALIFIED_CALLS:
        assert (service, method) not in REACHABLE, (
            f"'{service}.{method}' e' raggiungibile attraverso tools/ o resources/, ma e' "
            "una delle operazioni escluse per costruzione dalla superficie MCP"
        )


@pytest.mark.parametrize("method", sorted(set(FORBIDDEN_SERVICE_CALLS)))
def test_no_forbidden_operation_is_reachable_from_a_resource_either(method: str) -> None:
    """Extends the ban's guarantee by the one directory the ban test does not read.
    `test_mcp_invoice_ban.py` scans `tools/` only, which is right for its own question --
    `@mcp.tool()` decorators live nowhere else -- but a resource template that called
    `.issue(...)` would be just as reachable by an agent while leaving no trace under
    `tools/` at all. `REACHABLE` covers both directories, so asserting against it closes
    that gap without duplicating the ban."""
    offenders = [service for service, reached in REACHABLE if reached == method]
    assert not offenders, (
        f"'.{method}(' e' raggiungibile da {offenders} attraverso tools/ o resources/, "
        "ma e' una delle operazioni escluse per costruzione dalla superficie MCP"
    )
