# CFE / DGI provider research (Phase 30)

**Date:** 2026-11-30
**Type:** Research and decision document. **No code, schema or configuration
was changed.** This is the only file this phase creates.

> **This is technical research, not legal or tax advice.** Every point that
> needs an accountant or DGI confirmation is flagged **[ACCOUNTANT]** or
> **[DGI]** and collected in §9. Nothing here authorises a marketing claim:
> Invoicing still cannot issue a legally valid CFE (see
> `docs/competitive_analysis_uruguay.md` §13, unchanged).

## How to read the evidence

Every external claim carries a source id (`[D1]`, `[B3]` …, full URLs in §10)
and a confidence label. All pages were fetched on **2026-11-30** unless a
different date is stated.

| Label | Meaning |
|---|---|
| **High** | Stated explicitly in a primary source (DGI itself, or the vendor's own public docs/spec) that was read in full text. |
| **Medium** | Stated by a vendor's marketing page or a third party, or read via a model-extracted summary rather than verbatim text. |
| **Low** | Inferred, partly unreadable, or internally inconsistent in the source. |
| **UNVERIFIED** | Could not be confirmed. Never filled in from memory. Carried into the question lists in §8–§9. |

How the research was done, so its limits are visible: pages were read by
page-reading sub-agents; four DGI PDFs that the fetch tool could not render
were saved and text-extracted locally; JavaScript-rendered pages (Biller's
API reference, DGI's provider registry) were opened in a browser pane. I did
**not** speak to any vendor, DGI, or an accountant, and I did **not** create
any sandbox account.

---

## 0. Executive summary

**Decision: integrate with a DGI-habilitated provider through a small
provider-adapter layer. Do not build our own CFE module.** Confidence:
**Medium-High** on the verdict; **Medium** on the provider ranking;
**Low** on commercial terms for a platform in the middle (nothing public).

1. **Primary candidate: Biller** (`biller.uy`). Only candidate with a public
   OpenAPI spec, self-service sandbox, per-company tokens, partial credit
   notes with explicit references, XML/PDF retrieval, and automatic daily
   reports. Verified as a *Proveedor Habilitado* in DGI's own registry today.
   Real gaps: **no webhooks**, **no documented idempotency**, **no API to
   provision client companies**, **no contingency via API**, no published SLA,
   and platform ("facturan para terceros") terms are "ask us".
2. **Second candidate / fallback: Uruware.** The incumbent (also a verified
   *Proveedor Habilitado*), used by Odoo's Uruguay localisation, with
   distributor plans and 24/7 support tier. But **no public API
   documentation was found**; technical fit is UNVERIFIED until an NDA
   conversation.
3. **Not recommended now:** ZenSei (a direct competitor; API "on request"
   only), Edicom (enterprise/sales-led, no public API or prices), Yo Facturo
   (its own blog says Uruguayan CFE issuance is "coming soon"; absent from
   DGI's provider list).
4. **Build-vs-integrate:** building is not defensible. DGI's own FAQ shows
   the surface area (signed XML v25.2, envelopes, two-stage asynchronous
   acknowledgements, daily consolidated report, CAE custody, contingency,
   public e-Ticket verification, per-tenant enrollment) and the bar to become a
   *Proveedor Habilitado* ourselves (§1.6). Revisit only on the triggers in §4.3.
5. **Integration model for the first phases: bring-your-own-provider-account.**
   The tenant contracts the provider (so the UI 80 credit flows to the tenant
   through the provider's invoice) and gives us a per-company API token. A
   reseller/partner model is a later commercial negotiation (§4.2).
6. **Two dated business risks to know now:** the UI 80 credit is currently
   legislated only through **31 December 2026** (one month from today; no
   extension verified), and it only reaches taxpayers under defined
   thresholds, so it is not "free for everyone" (§1.7).

**Single next action:** open a conversation with Biller (questions in §8.1) and
create a sandbox account at `test.biller.uy` **before any design is frozen**,
specifically to answer three unknowns that decide the architecture:
idempotency/lookup by our own reference, rounding of IVA, and platform terms.
Then run Phase 31 (§6).

---

## 1. DGI baseline

Primary source throughout this section: **DGI's own "Preguntas Frecuentes —
Comprobante Fiscal Electrónico", version 28, dated 24/06/2026** `[D1]`
(89 pages, read in full text). FAQ numbers below (e.g. "FAQ 2.16") refer to it.
Unless stated otherwise, confidence is **High**.

### 1.1 Who must issue

All IVA contributors must be in the regime since 1 January 2025 (Resolution
2548/2023); narrow exclusions remain (Monotributo, Monotributo MIDES, PPL, and
the categories listed in `docs/competitive_analysis_uruguay.md` §1). Carried
over from the August research and corroborated by `[D8]`: **Medium**. DGI's FAQ
does not restate the calendar; I did not re-verify the exclusion list against
the Resolution text. **[ACCOUNTANT]** to confirm per target tenant segment.

### 1.2 Document types

DGI codes and scope, from FAQ 1.2–1.7 and the code table at FAQ 1.4:

| Code | Document | Relevance for an invoicing SaaS |
|---|---|---|
| 101 / 102 / 103 | e-Ticket / NC / ND | **Needed.** Final-consumer sales. |
| 111 / 112 / 113 | e-Factura / NC / ND | **Needed.** Sales to taxpayers. |
| 181 | e-Remito | Optional. Only when goods move. Defer. |
| 182 | e-Resguardo | Mandatory only for withholding agents ("Responsables", since 1/4/2016). Defer. |
| 121 / 122 / 123 / 124 | e-Factura exportación, its NC/ND, e-Remito exportación | Mandatory only for exporters. Defer. |
| 131-133 / 141-143 | Venta por cuenta ajena (e-Ticket / e-Factura) | Special regime (Res. 1643/2014). Out of scope. |
| 151-153 | e-Boleta de entrada | Buyer-side document for specific cases. Out of scope. |
| 201-282 | Contingency (paper) counterparts | Pre-printed fallback documents; see §1.3. |

**Minimum mandatory set** to enter the regime: **e-Factura and e-Ticket with
their credit and debit notes** (FAQ 1.7). That is exactly the set Phases 28–29
prepared for, and the realistic first scope: **101/102/103 and 111/112/113**.

Which of the two a sale takes: e-Factura is for operations *between
contributors*; e-Ticket is *only for final consumers* (FAQ 1.2). E-Tickets must
identify the customer when the net amount exceeds **5,000 UI** (UI value of
31/12 of the previous year; threshold since 1/11/2022, FAQ 4.1). The UI value
itself is not stated in the FAQ (UNVERIFIED here). **[ACCOUNTANT]**

### 1.3 What "emitting" requires

| Requirement | What DGI says | Source |
|---|---|---|
| Format | One XML format with mandatory/optional/conditional zones; **"Formato de los CFE" latest published: v25.2** (v23.3-v25.1 marked superseded). Publication date not shown on the page. | `[D1]` FAQ 4.14; `[D4]` (**Medium** on version, date UNVERIFIED) |
| Schema package | XSD FE v1.44.2; Formato Sobre v05; Formato Reporte CFE v13.2; Formato Mensajes de Respuesta v19; Formato CAE v05. | `[D4]` (**Medium**: status labels, no dates) |
| Format churn | Third-party reports that v25/25.1 take effect **3 March 2026** and add checks that a credit note links to a prior CFE with amount, currency and exchange rate. | `[E2]` (**Medium**, secondary) |
| Signature | "Firma electrónica avanzada" over every field except the *Adenda* zone; one signature serves the DGI copy (no adenda) and the receiver copy (with adenda). SHA-2 certificates recommended; SHA-1 not accepted since 2018. Exact XML-DSig profile **UNVERIFIED** (the "Formato de los CFE" document was not read). | `[D1]` FAQ 4.15, 12.1-12.3 |
| Certificate | Recognised electronic certificate from an accredited issuer (Abitab, Correo, Antel), 1 or 2 years validity; issued either to the legal representative or to the company. Revoked and re-requested on a name change or representative change (when issued to the person). | `[D1]` FAQ 1.9, 1.10, 1.13; `[D2]` |
| CAE (numbering authority) | Requested **per CFE type** by the taxpayer, **min 100 / max 1,000,000** numbers, valid **2 years**; unused numbers must be **reported as annulled** in the daily report and **cannot be reused**. Numbering is *series (A…) + 7-digit number*, unique per type for the whole company. The issuing system must manage the range. | `[D1]` FAQ 3.2, 3.3 |
| Submission | CFE are sent to DGI in an **envelope ("sobre")** of 1-250 documents, **all signed with the same certificate**, by SOAP web service or manual upload. **No online authorization is required** before sending the CFE to the receiver. | `[D1]` FAQ 5.2-5.4 |
| Acknowledgement | First acuse (envelope) is synchronous; **per-CFE acceptance/rejection is asynchronous**, fetched through a second web service call using a token. An acuse is *not* final acceptance; DGI may review numerically/fiscally later. | `[D1]` FAQ 5.6, 5.7 |
| Rejection handling | A rejected CFE's number **must be annulled** and a **new CFE with a new number** issued (exceptions: E02 "type and number already exists", E09 "RUC/type do not match the CAE"). If already sent to the receiver, the issuer must communicate the annulment **before 18:00 of the next business day** (except E02). Rejection E06/C06 ("amount exceeds usual amounts") can be *regularised* within 60 days instead of annulled. | `[D1]` FAQ 4.13, 5.6, 6.5, 6.6, 15.5 |
| Daily report | **One report per calendar day** (even with zero operations), generated by the issuer's software and sent **by 18:00 of the next business day**; consolidated by CFE type / date / branch; includes numbers used **and annulled**; amounts in **UYU at the BCU "tipo de cambio fiscal"** for foreign-currency documents. Statuses AR/BR/FR/DR/ER. Missing reports trigger DGI "omiso" e-mails. | `[D1]` FAQ 9.1-9.8, 15.3, 15.4 |
| Corrections | An issued, non-rejected CFE can **only** be corrected by a credit or debit note; a returned good always needs a credit note; the note must reference the original (**type, series, number, amount, and currency + exchange rate** if not UYU). If the original cannot be identified, a **global reference** with a reason may be used (not for more than 40 referenced CFE). | `[D1]` FAQ 4.8, 4.9, 4.13 |
| Line / content rules | Max **200 lines** (e-Factura family) / **700** (e-Ticket family). Item description mandatory; no generic or residual concept; unit price and quantity mandatory (may be hidden in the printed version for services). IVA must be itemised in the XML even for e-Tickets. Rounding may be shown as discount/surcharge, in the payment zone, or as a line with billing indicator 6 or 7. | `[D1]` FAQ 4.4-4.7, 4.11, 4.12 |
| Printed representation | Must meet the "Formato de los CFE"; must carry a **QR "digital seal"** (issuer RUC, type, series/number, amount, signing date, hash). Mandatory to deliver when the receiver is not electronic or goods move. **E-Tickets (and their notes) must also be published on the issuer's website** (by 18:00 next business day, kept ≥3 months) and be verifiable by type/series/number + total + first 6 chars of the security code. | `[D1]` FAQ 7.1-7.2, 8.1-8.3 |
| Contingency | **Two different situations:** (a) *cannot send to DGI*: not contingency, just a **delay; it must be sent as soon as fixed**; (b) *cannot use the system at all*: use **pre-printed contingency documents** and file a "Comunicación de contingencia" with DGI. | `[D1]` FAQ 10.1; `[D3]` |
| Retention | CFE issued **and received** must be stored electronically for **the same period as traditional documents**; may be delegated to a third party but **the taxpayer stays responsible**. The FAQ states a **5-year minimum** only for web-availability of thermal-printed documents; a third-party source says 5 years. The statutory period itself was not stated in the FAQ (**UNVERIFIED**). Acuses need not be kept. | `[D1]` FAQ 7.4, 7.6, 7.7; `[E2]` **[ACCOUNTANT]** |
| Receiving | On authorisation the taxpayer becomes an **electronic receiver of all CFE** automatically; the receiving side owes acuse of the envelope and, within **20 calendar days**, of each CFE. From **1/9/2024**, exchange through a habilitated provider **must use web services**. | `[D1]` FAQ 2.20, 6.3, 6.6, 6.2 |
| DGI query web service | SOAP with WS-Security (certificates + signatures). Methods include `EFACCONSULTARESTADOCFE`, `…ENVIOSCFE`, `…CFERECIBIDOS`, `…ENVIOSSOBRE`, `…RESPUESTAREPORTE`, `…RUCEMISORES`. Document version in my copy is 1.9 (13/05/2024) although its own changelog lists 1.10. | `[D5]` (**High** for the list, **Medium** for currency) |

> **Correction to the August document:** it described the format as
> "v22-ish" and the UI 80 value as "~UYU 470". The current format label is
> **v25.2** and the 2026 cap is **UYU 514** (§1.7). Contradictory secondary
> claim: one vendor article says DGI answers with a "Constancia de Recepción
> Conforme (CRC)" and another says "CAE". DGI's own FAQ uses **CAE =
> Constancia de Autorización de Emisión** for numbering and **acuse de recibo**
> for responses; I treat the "CRC" wording as **unverified/likely inaccurate**.

### 1.4 Who must hold the certificate and the CAE

- DGI authorises **the taxpayer** (RUT) as electronic issuer "regardless of who
  issues its invoicing or stores its documents"; third parties are **not
  regulated** and **the issuer is always responsible before DGI** (FAQ 15.1).
- The CAE is **requested by the taxpayer** in DGI's online services, "only"
  through the DGI site (`[D1]` FAQ 3.2; `[D2]`; `[B5]` CAEs article). It is
  issued to the taxpayer's principal fiscal address.
- The certificate is the **taxpayer's** (company or legal representative).
  Providers hold a *copy* to sign on its behalf (Biller: cert installed by
  Biller, password stored encrypted and separately, tenant users cannot
  download it `[B4]`; Uruware: either the tenant keeps the `.pfx` or lets
  Uruware load it `[U4]`).
- Net: **a provider may sign and number on a tenant's behalf, but
  the cert, the CAE and the legal responsibility remain the tenant's.**
  Nothing in DGI's text lets the provider (or us) be the issuer of record.
  Biller's own guide says the same: *"a company cannot issue on behalf of
  another"* `[B4]`.

### 1.5 Enrollment: traditional vs simplified

| | Traditional entry | **Simplified entry (via a Proveedor Habilitado)** |
|---|---|---|
| Who runs it | The taxpayer, alone | The taxpayer **selects a habilitated provider; the provider performs the procedure on the taxpayer's behalf** (FAQ 2.16) |
| DGI testing | Mandatory `Testing` environment + "Prueba de Testing" (FAQ 11.2) | Not required of the taxpayer |
| Steps | Postulación form in the *Homologación* environment, e-mail confirmation code, technical-compliance declaration, then DGI communication | Same form, but with the provider selected; DGI notifies the provider; **the provider must accept within 5 business days** (else the request is cancelled and must be restarted) and declare the taxpayer technically ready; DGI then includes the taxpayer, effective the **next day** (FAQ 2.19, 2.20, 14.7) |
| After entry | CAE can be requested only **after** authorisation (FAQ 3.5); **1 month** of transition in which paper and electronic may coexist; printed representation has the same legal validity for the first **30 days** (FAQ 2.20) | Same |
| Needed from the tenant | Valid electronic certificate, software, **three dedicated e-mail addresses** (DGI contact, contact with other issuers, technical contact — the technical one is mandatory when exchanging via a habilitated provider), up-to-date RUT data (FAQ 2.1, 2.13); DGI online-services user with the right roles (`Homologación Simplificada`) (`[D2]`, FAQ 13.1) | Same |
| Software declaration | The tenant must **declare the software providers it uses** and keep that current (Res. 168/2021, FAQ 2.11) | Same |

Four DGI environments exist: *Testing*, *Homologación*, *Producción*, and
*Proveedor Habilitado* (FAQ 11.1). **Implication for onboarding UX:** a tenant
cannot be "activated" instantly; the funnel has DGI-side waits (provider
acceptance ≤5 business days, DGI inclusion next day, then a CAE request) and
three tenant-owned artefacts (certificate, DGI user, CAE).

### 1.6 What it takes to *be* a Proveedor Habilitado (the "build" bar)

Minimum requirements (FAQ 14.1, 14.2, 14.4), all **High**:

- Be an electronic issuer yourself **and be declared as the software provider
  by at least five electronic issuers**.
- Pass DGI's simulation tests for **every CFE type in the regime** (and
  re-certify each new CFE type DGI adds, FAQ 14.11) and hold a valid *Certificado
  de Vigencia Anual*.
- Offer document exchange services (own or subcontracted), a **help desk**, an
  **import/export module**, **secure storage** of fiscal data, documents and
  digital certificates, an **information-security policy**, and a **committed
  service level**.
- The software must **refuse to emit** documents that do not meet DGI's
  emission/signature/submission standard.
- Report monthly to DGI under **Res. 167/2021** every software solution
  provided and **every client emitter using it** (FAQ 16.1-16.6) — and FAQ 16.1
  says this applies to **all who intervene in invoicing or retention processes,
  "whether or not they are habilitated providers"**.

Only habilitated providers may run the simplified entry **and** only they may
grant the UI 80 credit (FAQ 14.6). Because the "five declaring issuers"
condition is circular, we could not qualify first; it could become reachable
later *if* tenants list us as their software provider (this is an inference,
**Low**; **[DGI]**).

> **Open regulatory question that affects us even when integrating:** if
> Invoicing is "software that intervenes in invoicing" for a tenant, do *we*
> owe the Res. 167/2021 monthly report, and must tenants declare *us* (and the
> provider) in their DGI software declaration? DGI's provider list page also
> states inclusion conditions (issuer, declared by ≥1 issuer, valid annual
> certificate, activity code 46510/62010/62020/63110) `[D9]`. **UNVERIFIED —
> [DGI]/[ACCOUNTANT], highest-priority open question (§9).**

### 1.7 UI 80 benefit

Mechanics, `[D6]` (dated 02/01/2026) and Decreto 206/019 `[D7]`, **High**
unless noted:

- **Who:** taxpayers that start activity, **IVA mínimo** taxpayers, and those
  whose prior-year income did **not exceed 750,000 UI**. Monotributo and
  Monotributo MIDES are excluded. It is **not** available to larger
  businesses.
- **Amount:** the monthly amount *actually paid*, excluding IVA, **capped at
  80 UI**, converted at the 1 January rate: **UYU 514 for 2026** (`[D6]`;
  **Medium** on interpretation) vs UYU 493.58 for 2025 `[D8]`. Biller prices its
  small plan at "80 UI" (UYU 513) `[B1]`, consistent with this.
- **How it is applied:** general regime → offset against the taxpayer's own DGI
  taxes (excess carried or issued as certificates). **IVA mínimo → the provider
  alone applies it as a discount on the price; the taxpayer is not
  notified.** From 1/8/2024 the credit is communicated only through *resguardos*.
- **Provider duties:** must be a **Proveedor Habilitado**; collect from each
  user their RUC, name and the eligibility condition (at contract signing, at
  verification start, at end of the first fiscal year, and whenever conditions
  change); keep it available to DGI; **declare monthly per user** on form 2181
  (lines 416 and 426).
- **Validity:** services from 1/11/2019 **through 31/12/2026**, per Decreto
  296/025 (published 07/01/2026) as reported on `[D6]`; Uruware's 15/01/2026
  notice agrees `[U5]`. **Today is 2026-11-30: the benefit lapses in about a
  month unless extended. No extension was found. I could not extract the text of
  Decreto 296/025 itself (relying on DGI's summary) — Medium-High.**
- **What a SaaS must do so customers can use it:** the credit attaches to the
  *e-invoicing service fee billed by a habilitated provider*. If the tenant
  contracts the provider directly, the discount works unchanged and **our own
  subscription fee sits outside the credit**. Whether a *bundled* price (our
  invoicing + the provider's fee) could carry the credit, or only its
  e-invoicing portion, is **not answered by any page** — **[DGI]/[ACCOUNTANT]
  (binding consultation).** This is why §4.2 recommends keeping the provider
  contract with the tenant at first.

### 1.8 Items in this section that remain UNVERIFIED

Statutory retention years; exact XML-DSig profile and QR hash algorithm; the
publication date of format v25.2; the text of Decreto 296/025; the UI value used
for the 5,000 UI threshold; whether Res. 167/2021 reaches an integrating SaaS;
DGI processing time for the simplified entry beyond "next day".

---

## 2. Providers

### 2.1 Candidates and how they were selected

Selection criteria: real, operating in Uruguay, verifiably habilitated, and
either a "pure API" platform or a full suite. **Registry status was checked
live on 2026-11-30 against DGI's own *Registro de Proveedor Habilitado***
(nómina servlet, queried by RUC) `[D10]` and cross-checked against DGI's
broader *software providers* list (information date 01/11/2026) `[D9]`:

| Vendor (legal entity, RUC) | In *Registro de Proveedor Habilitado* | In DGI software list |
|---|---|---|
| **Biller** — Chokora SRL, 217832560011 | **Yes** (verified) | Yes |
| **Uruware** — Uruware Software SAS, 215521750017 | **Yes** (verified) | Yes (listed under Zabaleta Asociados SRL, same RUC) |
| **ZenSei / Zen Soluciones** — Ibañez Gonnet Juan Gabriel, 220662670016 | **Yes** (verified) | Yes |
| **Edicom Uruguay** — Falivia S.A., 217719410018 | **Yes** (verified) | Yes |
| Logikom — Millennials S.R.L., 217873940013 | Yes (verified) | Yes |
| Memory S.A., 212192950017 | Yes (verified) | Yes |
| **Yo Facturo** | Not queried (it has no Uruguayan RUC I could look up); absent from the broader list below, which a registered provider also appears in | **Not found** (searched the full extracted list) |
| Sovos | Not queried; same reasoning | **Not found** (searched the full extracted list) |

The registry column was verified by querying DGI's live grid **by RUC for the
six vendors marked "verified"**; I did not enumerate the whole registry.
Absence from the broader software list is strong evidence, not proof, of
absence from the registry.

Being listed "does not imply a quality certification" (DGI's own wording on the
registry page). A search for further Uruguayan vendors with **public API
documentation** found none beyond Biller; Logikom and Memory were verified as
habilitated but their API/doc exposure was **not researched** (UNVERIFIED —
candidates to screen if Biller and Uruware both fail).

Evaluated in depth: **Biller** (pure API), **Uruware** (incumbent
provider/integration backbone), **ZenSei** (full-suite ERP-style), **Edicom**
(international enterprise), **Yo Facturo** (conflicting evidence), plus
**build our own** as the baseline.

### 2.2 Comparison matrix

Confidence in brackets where it is not High. "NF" = **not found** on any page
read; it is *not* evidence the feature is absent.

| Criterion | **Biller** | **Uruware** | **ZenSei** | **Edicom** | **Yo Facturo** | **Build our own** |
|---|---|---|---|---|---|---|
| Archetype | API-first provider + web panel | Established provider (UCFE / "mifactura.uy"), distributor plans, ERP integrations | Full suite / mini-ERP; **competitor** | International enterprise e-invoicing network | Argentine invoicing product with a Uruguay docs section | Us |
| **Public API docs?** | **Yes**: OpenAPI 3.0 + interactive Scalar reference, plus an integrator FAQ `[B3][B4]` | **NF** (no developer portal linked) `[U1-U4]` | "Integración API — consultar" only; no docs `[Z1]` | **NF** `[E1]` | Yes (REST, OpenAPI), but see "CFE status" | DGI specs only: `[D4][D5]` |
| Auth model | Bearer token **per company**, created manually in the panel `[B3]` | WS password + commerce code + terminal code *(via Odoo docs)* [Medium-Low] `[U6]` | NF | NF | `X-API-Key`, tokens up to 10/account | Our own signing (tenant cert) + WS-Security to DGI `[D5]` |
| Sandbox / homologación | **Yes**: `test.biller.uy`, self-service, "free in testing"; DGI test RUC generator mentioned `[B2][B4]` | "Testing" env exists; Odoo describes test + demo modes; **access process NF** [Medium] | NF | NF | Documents DGI Testing/Homologación flow | DGI Testing → Homologación per taxpayer; **mandatory** for traditional entry `[D1]` FAQ 11 |
| Documents | e-Ticket, e-Factura, **NC/ND**, receipts/payments; spec has fields for remitos/resguardos/exports [Medium] `[B3]` | eTicket, eFactura, eResguardo, eRecibos; Odoo lists NC/ND + export invoices [Medium] `[U2][U6]` | e-Factura, e-Ticket, **NC/ND, e-Resguardo** `[Z1]` | All incl. export, e-Remito, e-Boleta `[E2]` | 101-103, 111-113, 181, contingency; **excludes** exports, e-Resguardo `[Y1]` | Whatever we build and certify |
| **Credit/debit note support** | **Yes.** Partial NC via the normal emit endpoint with `referencias`, or `referencia_global`; total cancel via `/anular` `[B3][B4]` | Yes (plan lists "correcciones") [Medium] | Yes | Yes | Yes | Yes; must follow FAQ 4.8 |
| Received CFE | `GET /v2/comprobantes/recibidos/obtener`; unlimited reception on plans `[B3][B1]` | "Comprobantes recibidos ilimitados"; commercial acceptance UI `[U2][U4]` | "Centralizá comprobantes recibidos" | Required by rules; product NF | Envelope exchange only; no receive endpoint | Must build; mandatory (FAQ 2.20, 6.3) |
| **Webhooks / status callbacks** | **None** ("no hay webhooks"); **poll** `GET /v2/comprobantes/obtener`; states include "Esperando aceptación" / "Aceptado DGI" `[B4]` | NF | NF | NF | Webhooks on top plan; **CFE callbacks NF** | We own it; DGI is async poll (token → 2nd WS) `[D1]` 5.7 |
| PDF / representación impresa | Biller generates (`/v2/comprobantes/pdf`, templates `generico`, `ticket-generico`); **integrator may render its own** if DGI-compliant; **QR + security-code recipe documented** `[B4]` | Included; custom layout "con costo" on some plans `[U2]` | NF | Describes required format/QR; capability NF | API returns data; printing in panel (needs verification URL + QR) [Medium] | Must build to "Formato de los CFE" |
| Idempotency | **None documented**; `numero_interno` is a reference field "should be unique" `[B3]` | NF | NF | NF | NF | Ours to design |
| Multi-tenant model | **One token + one account per company**; users may access many companies; *"each company must be registered individually with DGI"*; "for products that bill on behalf of third parties we have our own conditions" `[B4][B2]` | "Multi-empresa" user profile on a basic plan; **distributor plans** exist, details NF `[U2][U3]` | Top plan "multiempresa"; accountant panel; **no reseller/white-label NF** | NF | **Referral commissions** (10-20%), not tenant provisioning `[Y1]` | Native (it's our product) |
| **Company provisioning via API** | **No** (public spec has none; token created manually in panel) `[B3]` | NF | NF | NF | NF | n/a |
| **Who does the tenant's DGI enrollment** | Biller states it handles "postulación y homologación simplificada" for its customers [Medium-High; vendor claim, but it **is** habilitated] `[B1]` | Uruware starts the postulación using the company's DGI eFactura credentials; "DGI enables the next day" [Medium] `[U4]` | "Gestionamos sin costo el alta completa ante DGI: certificado, postulación y CAE" `[Z1]` [Medium] | Treated as the taxpayer's duty `[E1]` | Tenant/accountant does it; "YoFacturo no los reemplaza" `[Y1]` | The tenant (traditional) or a habilitated provider (simplified) |
| Certificate custody | Biller installs/stores; tenant buys via Abitab; users cannot download `[B5][B4]` | Tenant's own `.pfx` or Uruware loads it; Uruware says it **must not hold** a tenant-managed `.pfx` `[U4]` | Tenant's ("tu firma digital") | Taxpayer's | Tenant uploads PKCS#12 to a vault | Tenant's, held by us (we'd need a vault) |
| CAE custody | **Tenant requests at DGI, uploads XML to Biller**; Biller assigns series/number in production `[B5][B4]` | Same: tenant requests, imports the XML in the UCFE UI `[U4]` | Tenant requests, uploads XML [Medium] | Taxpayer's | Tenant uploads CAE XML per environment | Tenant requests; we manage ranges |
| **Daily report to DGI** | **Automatic** (Biller sends them) `[B5]` | **Automatic**, needs a valid loaded certificate [Medium] `[U4]` | NF | NF | NF | **Ours** (FAQ 9) |
| Pricing model (list, UYU unless noted, **excl. IVA**) | Per **company per month**, tiered by volume: Literal E **0**; Chico (80 UI) **513** (≤10 docs/mo); Mediano **734** (11-100); Grande **1,310** (API page: *1,000 docs/mo included*, +1,000 for **99**); homepage strike-through ambiguity [Medium-Low]. Certificate separately (Abitab): **890-4,543 +IVA** per 1-2 yrs by entity type `[B1][B2][B5]` | Per **company per month**: Unipersonal **481** (120 docs/yr); Pymes **919** (240/yr); Sin Límite **1,317**; Plus **2,262** (POS); Literal E **420** (5,000/yr); IPC-indexed each January; 20% annual discount. **Distributor prices NF** `[U2]` | **190 / 290 / 490 per month, IVA included** (50 / 500 / unlimited docs); "$0 after the UI 80 credit" [currency unlabelled] `[Z1]` | **NF** | AR$ per month (Argentine plans); **no Uruguay price** `[Y1]` | Not a vendor price; large engineering + compliance cost (§4.3) |
| UI 80 | Yes (priced to 80 UI) `[B1]` | Yes (Unipersonal → $0 when applies) `[U2][U5]` | Yes | NF | NF | Cannot grant until habilitated (FAQ 14.6) |
| SLA / support | **No SLA found**; "personalised support" from the Chico plan; site uptime counters are placeholders `[B1][B2]` | Business-hours phone; **24/7 on Literal E Plus**; hosted in Uruguay; uptime SLA NF `[U2][U1]` | WhatsApp support in Uruguayan hours; SLA NF | "99.9% availability guarantee" (marketing) [Medium] | Ticket/chat; contractual SLA only on Enterprise | Ours; DGI requires a committed service level to be habilitated |
| Data export / lock-in | `GET …/xml/{tipo}/{serie}/{numero}` for emitted **and received**; list export claimed; **retention terms NF** `[B3][B1]` | Export of lists and PDFs; **retention NF** `[U4]` | "Tus datos son tuyos" (self-claim) | "Electronic storage for 5 years" | Data export from a mid plan | Full control |
| Recency evidence | 2026 footers; guide PDF created 2026-07-23; spec has v2 **and** v3 endpoints, **no changelog** | © 2026; news item 15/01/2026; Odoo docs 18.0/20.0 | © 2026 only | Blog "updated 14.1.2026" | Pricing "updated 9 Nov 2026" | n/a |

### 2.3 Per-provider notes

**Biller.** The only vendor whose technical surface is verifiable end to end.
Concrete, **High**-confidence findings from the public OpenAPI spec `[B3]`
(version 1.0.0; servers `test.biller.uy` and `biller.uy`) and the integrator
guide `[B4]`:

- Endpoints: `POST /v3/comprobantes/emitir`, `/v2/comprobantes/anular`,
  `/v2/comprobantes/obtener`, `/v3/comprobantes/detalle`, `/v2/comprobantes/pdf`,
  `/v2/comprobantes/xml/{tipo}/{serie}/{numero}`, recibos, pagos, clientes,
  productos, received-CFE lookup, e-mail "notificaciones" (these are PDF e-mails
  to recipients — **not** webhooks), and DGI lookups under `/v2/dgi/empresas/*`
  (e.g. company data by RUT, useful to prefill a receiver).
- Emission is **synchronous up to "sent to DGI"** (validate → sign → store →
  send → return an id); **the final DGI accept/reject arrives later** and must
  be polled via `estado`. Their own words: the response confirms Biller sent it,
  not that DGI accepted it.
- Rate limits: **1 call/second per token** for emission and DGI queries,
  30/second for everything else — design a **per-tenant serial queue**.
- IVA per line via `indicador_facturacion`: 1 exempt, **2 minimum rate (10%),
  3 basic rate (22%)**, 4 other rate, 5 free delivery, 6/7 non-billable, …;
  `montos_brutos` says whether prices already include IVA; **if false Biller
  computes the IVA and adds it** — a direct risk to our "total never changes"
  invariant (§3.2).
- Currency: `moneda` UYU/USD/ARS/BRL/EUR with optional `tasa_cambio`
  (defaults to the closing rate before `fecha_emision`).
- Notes: `referencias` (by Biller id and two other forms) or `referencia_global`
  + `razon_referencia`, mutually exclusive.
- Offline: "emission requires connectivity to Biller; **contingency documents are
  not available through the API**"; the integrator must queue and retry and
  **"avoid emitting the same operation twice"** — i.e. **duplicate protection is
  the integrator's job**.
- The integrator FAQ PDF contains unfinished text ("respuesta pendiente de
  unificación"), so it is a *working* document; treat its statements as
  **Medium-High**.
- Pricing page conflict: the homepage says the top tier is for ">100 documents
  per month"; the API page says the same plan includes "1,000 per month".

**Uruware.** Longest-established; ships the UI many Uruguayan SMBs know, and
acts as the integration backbone for ERPs (Odoo documents an environment-per-
mode setup with separate test and production accounts and states **CAEs are
needed only in production** `[U6]`, **Medium** — read via summary). The two
unknowns that matter are **technical access** (no public API) and the
**distributor/platform commercial plan** (no numbers). Their site shows
conflicting company-age and certification dates, so treat marketing figures
with care.

**ZenSei.** Strong DGI-onboarding service model (free "alta" including
certificate, postulation and CAE) and aggressive pricing, but it is a **full
ERP-style competitor** whose API is "consult us". Using it as our fiscal
backend would hand a competitor our tenants' invoice data and revenue. Not a
fit as infrastructure. Its public-documentation set (six DGI guides) is useful
as a *benchmark* for our own onboarding UX.

**Edicom.** Enterprise e-invoicing network; useful as a sign of what format
changes are coming (v25/25.1) but no public API, prices or reseller terms.
Over-scoped for an SMB SaaS at this stage.

**Yo Facturo.** Evidence conflicts: its blog (updated 16 Nov 2026) says
Uruguayan CFE issuance "arrives soon", while a `/dev/uruguay-dgi/` page
documents a full flow. It is **absent from DGI's provider lists**. Treat as a
watch-list item, not an option. Its documented model — tenant uploads its own
certificate and CAE to a vault — is nevertheless a useful reference design.

**Build our own.** See §1.3 and §1.6 for the verified surface and §4.3 for the
verdict.

---

## 3. Fit with our system

### 3.1 Mapping: our model → CFE

Facts about our model are from `app/models.py` and Phases 28–29.

| Our concept (today) | CFE concept | Fit / gap |
|---|---|---|
| `Invoice` — created final; **no draft state**; `payment_status` is a separate 3-state flag | e-Factura 111 or e-Ticket 101 | **Rule needed**: customer with a valid RUC → 111; consumer → 101, identified above 5,000 UI. **[ACCOUNTANT]** |
| `invoice_number` — org-sequential integer (`INV-000123`) | CFE **type + series + number** assigned from the tenant's CAE range by the provider | **Two numbering systems.** Keep `invoice_number` as the internal reference (send it as `numero_interno`); store the fiscal identifier separately; the legal document is identified by the fiscal number. PDFs/e-mails must show it. **[ACCOUNTANT]** whether the internal number may appear at all. |
| `InvoiceLineItem.tax_rate` (22 / 10 / 0 / arbitrary, Phase 28) | `indicador_facturacion` 3 / 2 / 1 / **4 "otra tasa"** (+ explicit rate) | 22/10/0 map cleanly. **Arbitrary custom rates (Phase 28's "Other…") have no clean CFE analogue**; recommend restricting tenants with fiscal mode to the three statutory choices until an accountant says otherwise. |
| Totals: group lines by rate, quantize once per group, **ROUND_HALF_EVEN**, `Invoice.total` immutable | Provider recomputes IVA; DGI tolerates rounding shown as discount/surcharge or a 6/7 line (FAQ 4.7) | **Highest technical risk.** If the provider's total differs by a cent, either the legal document or our "immutable total" is wrong. Needs golden fixtures and a hard reconcile-or-block rule (§3.2). Whether Biller can accept *explicit* amounts: **UNVERIFIED** (§8.1). |
| `currency_code` USD/UYU/EUR; **no exchange-rate field** | `moneda` + `tipo de cambio`; the daily report converts to UYU at the BCU fiscal rate; a note must reference the original's amount, currency and rate | **Gap.** Snapshot the rate used on the fiscal document; EUR acceptance by DGI **UNVERIFIED**. **[ACCOUNTANT]** |
| Customer snapshot on the invoice: name, email, phone, address (single string). **No tax-id snapshot** | Receiver: document type (RUC / CI / passport…), number, legal name, **country, address, city** (department optional) — Biller's minimum for e-Factura `[B4]`; DGI validates RUC/CI check digits (FAQ 4.1) | **Gap in our snapshot model.** The fiscal document must carry its **own immutable receiver snapshot** captured at issue (do not mutate the invoice's historical snapshot). Phase 28's RUT validator covers RUC only, and only in RUT-labelled orgs. |
| Issuer: `Organization.tax_id / business_name / address` | Issuer RUC, legal name, fiscal address, **branch code** (FAQ 4.23), activity | **Gap**: a *tenant fiscal profile* (and the provider-side company config it mirrors). |
| Credit / debit notes (Phase 29): `CN-`/`DN-` numbering, required `source_invoice_id`, partial **amount-based** credit lines (quantity 1 × amount), `void` of an issued note releases the ceiling | NC 112/102, ND 113/103 with **mandatory reference** to the original CFE (type, series, number, amount, currency, rate) | Aligned in spirit. Gaps: (a) the original must **already be a CFE** — for legacy invoices use a **global reference + reason** (FAQ 4.8); (b) NC vs ND type depends on whether the original was 111 or 101; (c) our amount-based lines must still present description, quantity and price (FAQ 4.5) — **[ACCOUNTANT]**; (d) **`void` has no CFE equivalent** — an accepted CFE cannot be withdrawn, only corrected by another document (FAQ 4.13). See §3.2. |
| `Invoice.total` immutable, drafts/voids inert | CFE immutable once sent and not rejected; corrections only by notes | **Aligned.** This is a strength. |
| PDFs (ReportLab), e-mail attachments (`EmailSender`) | Legal printed representation with QR; e-Ticket also published on a public page | Use the provider's PDF first; own rendering later (QR recipe is documented `[B4]`). **E-Tickets need a public verification page** — a new public surface we do not have. |
| Quotes | Not fiscal | **No change.** Conversion to an invoice just creates an invoice. |
| Payments (flag) | Receipts are *outside* the CFE regime; "cobranza" via e-Factura is optional (FAQ 4.10) | **No change.** |

### 3.2 What must change, and what must NOT

**Must change (domain):**

1. **Add a separate fiscal record**, never fiscal columns on `Invoice`: a
   `fiscal_documents`-style table keyed to a source (invoice or adjustment note)
   holding CFE type, series/number, provider reference, our own idempotency key,
   fiscal status, receiver snapshot, FX snapshot, raw (redacted) provider
   response, XML/PDF references and an append-only attempt log.
2. **A fiscal status machine** (proposed in §3.3) orthogonal to payment status.
3. **A per-tenant fiscal profile and encrypted credentials.** **The app has no
   reversible-secret encryption today**: API keys are hashed and webhook secrets
   are stored recoverable but in plain form (`app/models.py`, `WebhookEndpoint.secret`).
   A provider token is a credential that moves money-adjacent legal documents;
   it needs envelope encryption (and ideally a KMS) *before* the first real
   tenant.
4. **Receiver capture at issue**: tax-id snapshot, document type, structured
   address.
5. **Reconcile-or-block rule:** after the provider answers, compare *its* total
   (and each tax group) with `Invoice.total`; any difference **halts**
   delivery and raises an operational alert — never silently adjusts.
6. **Redefine `void` for fiscal notes.** For a tenant in fiscal mode, "void an
   issued note" cannot delete or hide a legal document; it must become "issue a
   compensating document" (a debit note referencing the credit note) or be
   disabled. This reopens a Phase 29 decision *only for fiscal-mode tenants*.
7. **Numbering display** and PDFs/e-mails must foreground the fiscal identifier.

**Must NOT change:** `Invoice.total` immutability; draft/void notes inert and
issued-only economics; source-invoice-month attribution for analytics; notes
outside the plan quota; permission reuse (`invoice.*`); **`emit_event` as the
sole event entry point** (no parallel notification path — see the project's
frozen pipeline rule in `docs/architecture.md`); Phase 28's per-group rounding
for *non-fiscal* tenants (the rule must be **verified** against, not replaced
by, the provider for fiscal tenants).

### 3.3 Proposed status lifecycle

Our documents have no fiscal state today (invoices are final on creation; notes
go draft → issued → void). Proposed, on the **fiscal record only**:

```
not_required            (tenant not in fiscal mode — current behaviour, unchanged)

queued ──► submitting ──► awaiting_dgi ──► accepted            (terminal, legal)
              │               │
              │               └──► rejected(code)              (terminal for this attempt;
              │                                                 a NEW attempt = NEW fiscal record)
              ├──► failed_transient ──► (retry) ──► submitting
              └──► unknown_outcome ──► (reconcile by lookup) ──► awaiting_dgi | queued
```

Rules: (a) our `issued` still means "economically effective" (unchanged);
**delivery to the customer waits for `accepted`-or-`awaiting_dgi` with a signed
CFE**, because DGI does not require waiting for acceptance before sending to
the receiver (FAQ 5.4); (b) a `rejected` attempt consumes its fiscal number —
the retry is a **new** fiscal record with a new number (FAQ 5.6); (c)
`unknown_outcome` is the dangerous state (§3.5) and must be resolvable *only* by
provider lookup, never by blind retry.

### 3.4 Fit with jobs, webhooks, audit and notifications

- **Job queue** (`app/jobs/registry.py`, DB-backed, lease-based): add job types
  for *submit* and *poll* alongside `webhook.deliver` / `notification.email`.
  Submit must be **idempotent per fiscal-record id**; domain retry timing uses
  `JobResult.retry_after` (already supported), independent of the lease-based
  `max_attempts`. Concurrency per tenant must be **1** (Biller allows 1
  emission/second/token).
- **No webhooks from the provider** (Biller) → a **poll job with backoff**
  replaces them; the poll must alarm on documents stuck "awaiting DGI".
- **Events:** add a closed family to `WebhookEventType` (analogous to
  `adjustment_note.*`), e.g. fiscal-document `submitted / accepted / rejected /
  needs_attention`, emitted **only** through `emit_event`; payloads exclude
  receiver PII, as notes already exclude free-text reasons. That single call gives
  tenants **audit entries, in-app notifications, e-mails and signed outbound
  webhooks** for free — notably, *our* webhooks would give tenants a status
  callback that Biller itself does not offer.
- **Notifications:** `rejected` and certificate/CAE warnings are
  action-required; copy follows the existing per-language notification
  pipeline.
- **Audit:** the tenant `AuditEntry` timeline already renders event types
  generically (Phase 29's filter fix applies the same pattern).
- **Plan gating:** fiscal mode should be a plan capability like
  `can_use_background_jobs`, not an implicit default.

### 3.5 Failure modes

| # | Failure | Consequence | Mitigation (design level) |
|---|---|---|---|
| F1 | **Provider/network timeout *after* the provider accepted** the request | Legal document may exist; we don't know. A blind retry **issues a duplicate fiscal document** (no documented idempotency). | Persist the intent *before* calling; send our fiscal-record id as `numero_interno`; per-tenant concurrency 1; on timeout go to `unknown_outcome` and **look up** before any retry. **Whether Biller can look up by `numero_interno` is UNVERIFIED — blocking question B2.** |
| F2 | Provider down for a longer period | Cannot obtain a number or a signature. **Biller has no contingency via API; DGI contingency means pre-printed paper documents** (FAQ 10.1). | Keep invoices `queued`; do not deliver as "legal"; tenant-visible banner; **never** fabricate a number; tenant must be told the policy in advance. |
| F3 | **DGI rejects** (E-codes, e.g. E06 amount unusual, E02 duplicate, E09 CAE mismatch) | The number is burned; receiver may already have the document. | Surface the DGI reason; new attempt = new record/number; support the **E06 regularisation window (60 days)**; keep the "communicate the annulment before 18:00 next business day" duty visible. **Who sends that communication — provider or us — is UNVERIFIED (B12).** |
| F4 | **Duplicate submission** (our retry, user double-click, job re-run) | Two fiscal documents for one sale. | Unique constraint on (source, attempt); idempotent submit job; lookup-before-retry; UI disables re-issue while `awaiting_dgi`. |
| F5 | **Tenant certificate expires / is revoked / name changes** | Signing fails and, with some providers, **daily reports stop → DGI "omiso" notices**. | Track expiry from provider data if exposed (B7); 60/30/7-day notifications; block issuance with a clear error; onboarding checklist. |
| F6 | **CAE range exhausted or expired** (2-year validity) | Emission refused. | Alert on remaining count / expiry (provider data or our own counters); onboarding asks for a sensible range; unused expired numbers must be annulled and reported (provider duty — confirm B7). |
| F7 | **Our total ≠ provider total** (rounding, `montos_brutos`, custom rates) | Wrong legal document or broken immutability. | Golden fixtures (incl. the 83.325 HALF_EVEN case); reconcile-or-block; restrict rates; ask Biller B3. |
| F8 | Provider **API/format version change** (v2/v3, CFE format v25.x) | Silent breakage of mapping. | Versioned adapter, contract tests against the OpenAPI document, monitored changelog (none exists today). |
| F9 | Provider rate limit (429; 1/s/token) | Burst issuance fails. | Per-tenant serial queue with backoff. |
| F10 | Our worker is down | Issuance and polling stall; DGI deadlines (send before delivering; daily report is provider-side) | Existing lease/crash recovery; stuck-job alarms on the platform dashboard. |
| F11 | Invoice references a **legacy (non-CFE) document** | Cannot reference by CFE number. | Global reference + reason (FAQ 4.8). |
| F12 | Provider exit / outage of the business | Tenant must keep legal records; cert and CAE are the tenant's. | Mirror XML+PDF into our storage; document the "change provider" path (Biller has an article for the inbound direction); never be the sole holder of the tenant's cert. |
| F13 | UI 80 lapses 31/12/2026 | Tenant effective price rises. | Commercial/communication risk; see §7. |
| F14 | Wrong entity treated as "software provider" under Res. 167/2021 | Regulatory exposure for us and tenants. | Resolve before pilot (§9 Q1). |

---

## 4. Recommendation

### 4.1 Top two options

| Rank | Provider | Why | What would change my mind |
|---|---|---|---|
| **1** | **Biller** | Public OpenAPI + self-service sandbox let us prove the integration **without any contract**; per-company tokens match our tenant model; partial notes with explicit references; XML/PDF/received-CFE endpoints; automatic daily reports; verified habilitated; UI 80-priced plans. | Biller cannot (a) provide lookup/idempotency by our reference, (b) accept or reproduce our rounding, or (c) agree platform terms. Those are the three decisive questions (§8.1). |
| **2** | **Uruware** | Incumbent, verified habilitated, ERP-integration track record (Odoo), distributor plans, 24/7 support tier, hosting in Uruguay. | Unknown: API access and docs, protocol, sandbox, distributor pricing. Needs an NDA-level conversation (§8.2) before it can be ranked above Biller. |

Hold in reserve (not researched in depth): Logikom, Memory — both verified
habilitated.

### 4.2 Integration model

| Model | How it works | Pros | Cons |
|---|---|---|---|
| **A. Bring-your-own provider account** (recommended for Phases 31-37) | The **tenant** signs up with the provider (its own company, plan, certificate, DGI enrollment) and pastes a per-company API token into Invoicing. | No reseller contract needed to start; **UI 80 reaches the tenant via the provider's invoice**; provider handles the tenant's DGI enrollment and certificate; clean legal separation (the tenant is the issuer, we are its software). | Onboarding friction sits with the tenant; two vendors to deal with; we cannot promise onboarding time. |
| B. Platform / reseller | We provision companies and pay or resell the provider. | Smooth onboarding; one invoice. | **No public API to provision companies (Biller)**; commercial terms unknown; UI 80 would require the credit to flow through our bill (**[DGI]**); we become more clearly "software that intervenes" (Res. 167/2021). |

### 4.3 Build-vs-integrate verdict

**Integrate.** A native module would require us to build and operate: XML v25.2
generation and validation against the XSD; XML-DSig with each tenant's
certificate (plus a certificate vault); CAE ingestion and range management with
annulment reporting; envelope assembly (≤250) and the two-stage SOAP/WS-Security
exchange; asynchronous acuse handling; the signed daily report with UYU
conversion; contingency policy; receiving CFE with 20-day acuses; public e-Ticket
verification; QR/representation rules; retention and export; per-tenant DGI
enrollment support — and, to offer UI 80 or simplified entry ourselves, to become
a *Proveedor Habilitado* (five declaring issuers, help desk, SLA, security
policy, monthly Res. 167 reporting). The UI 80 credit also means the compliance
layer cannot be priced as a premium. I give **no time estimate** — I have none
that is evidence-based.

**Revisit only if** one of these becomes true: (1) provider fees plus
dependence consume a material share of per-tenant revenue; (2) the provider's
reliability record (measured, not marketed) causes tenant-visible incidents;
(3) we have enough tenants to meet the "declared by five issuers" bar and a
strategic reason to grant UI 80 ourselves; (4) two providers prove unable to
meet a hard requirement.

---

## 5. Proposed integration architecture

Mirrors `EmailSender` (`app/email/base.py`) and `BillingProvider`
(`NullBillingProvider` fails closed). No code is written in this phase; this is
the contract to design against.

```mermaid
flowchart LR
    Svc["Invoice / note services<br/>(unchanged domain)"] -->|build request| Map["Pure mapper<br/>Invoice|Note + receiver + issuer<br/>→ CfeIssueRequest"]
    Map --> FD[("fiscal_documents<br/>+ attempt log")]
    FD -->|enqueue| JQ["BackgroundJob<br/>fiscal.submit / fiscal.poll"]
    JQ --> W["Worker"]
    W --> FP{{"FiscalProvider<br/>(per-tenant config)"}}
    FP -.-> Null["NullFiscalProvider<br/>fails closed"]
    FP -.-> Bill["BillerProvider"]
    FP -.-> Uru["UruwareProvider (later)"]
    Bill -->|HTTPS + tenant token| BAPI["Biller API → DGI"]
    W --> Rec["Reconcile totals vs Invoice.total"]
    Rec -->|ok / mismatch| Emit["emit_event(...)<br/>audit · notification · webhook · email"]
    Vault["Encrypted credential vault<br/>(new)"] --> FP
```

**Provider interface (behavioural contract, not code):**

| Operation | Purpose | Notes |
|---|---|---|
| `verify_credentials()` | Confirm token / company / environment | Used by the tenant settings screen. |
| `issue(request) → IssueResult` | Create a CFE | Must carry our **idempotency key** as the provider reference; returns provider id, fiscal type/series/number if available, provider status. |
| `get_state(ref) → DocumentState` | Poll acceptance | Provider-agnostic states: awaiting / accepted / rejected(code, reason). |
| `find_by_reference(our_key)` | **Recover from unknown outcome** | If a provider cannot do this, flag `supports_reference_lookup = false` and apply the strictest retry policy. |
| `get_pdf(ref)` / `get_xml(ref)` | Representation + legal XML | We **mirror both** into our own storage. |
| `lookup_taxpayer(rut)` | Prefill/validate receiver | Optional (Biller exposes `/v2/dgi/empresas/*`). |
| `company_health()` | Certificate expiry, CAE remaining, daily-report status | **Optional capability**; unknown for every provider today. |
| `capabilities` | `webhooks`, `reference_lookup`, `contingency`, `explicit_amounts`, `provisioning_api` | Drives retry/UX policy per provider. |

**Error taxonomy:** transient (retry), rejected-by-DGI (carry code), auth/config
(tenant must act), unknown-outcome (reconcile only), contract violation (our
mapper bug; alert). **Money rule:** the adapter never "fixes" amounts.

**Key design decisions:** the *request* is a provider-neutral internal model
built by a **pure function** (so mapping is exhaustively unit-testable with
golden fixtures and needs no network); every external call happens in the
**worker**, never in a request handler (same rule as webhooks and e-mail);
fiscal state transitions are emitted only through `emit_event`; provider
selection is per tenant; credentials are never logged and are stored encrypted.

---

## 6. Phased implementation plan

Each phase is independently commit-able, ends in a verifiable proof, and does
**not** touch production fiscal behaviour until Phase 37. Phase numbers
continue from this research (Phase 30).

| Phase | Scope | Explicitly out | Proof of done |
|---|---|---|---|
| **31 — Sandbox e-Factura, one internal tenant** *(smallest provable slice)* | (a) Pure mapper + **golden fixtures**: mixed 22/10/0, USD with rate, per-group rounding incl. a HALF_EVEN edge, rate→`indicador_facturacion`. (b) `fiscal_documents` + attempt log (additive migration). (c) `FiscalProvider` + `NullFiscalProvider` + a **sandbox-only Biller adapter** (`test.biller.uy`), credentials from environment for **one** org. (d) `fiscal.submit` / `fiscal.poll` jobs and the status machine. (e) Platform-admin–only trigger behind a flag. | Tenant UI; production endpoint; notes; e-Ticket; encryption vault. | Sandbox transcript: a mixed-IVA invoice reaches **accepted** in DGI test; **total matches `Invoice.total` to the cent**; replaying the job issues **exactly one** document; tests green; flag off by default. |
| 32 — Tenant fiscal settings + secrets vault | Envelope-encrypted per-tenant token; fiscal profile (RUT, branch code, doc types); credential check; read-only certificate/CAE status where the provider exposes it; onboarding checklist (3 DGI e-mails, DGI user, cert, CAE). | Auto-issuance. | Tenant can connect/disconnect a sandbox token; secrets never appear in logs/API/audit. |
| 33 — e-Ticket + receiver rules | Receiver snapshot (tax id, doc type, structured address); 111/101 selection rule; RUC **and CI** check-digit validation; public e-Ticket verification page. | Notes. | Both types issue in sandbox; verification page satisfies FAQ 7.2 inputs. |
| 34 — Credit/debit notes as CFE | 112/113/102/103 with `referencias`; global-reference fallback for legacy invoices; redefine `void` for fiscal notes; ceiling logic unchanged. | Export docs. | Partial and full NC/ND accepted in sandbox; legacy path works; Phase 29 tests still green for non-fiscal tenants. |
| 35 — Representation & delivery | Provider PDF + **mirrored XML/PDF**; fiscal number shown everywhere; one e-mail path (avoid the provider also e-mailing the customer — Biller does so when customer e-mails are present `[B4]`). | Own QR rendering (optional follow-up). | Customer receives exactly one e-mail with the legal PDF; XML retrievable from our storage. |
| 36 — Operations | Reconciliation job; poll backoff; stuck-document alarms; cert-expiry and CAE-low notifications; platform-admin fiscal view; **runbooks** for F1-F14. | New features. | Fault-injection tests for F1, F3, F4, F7; alarms visible. |
| 37 — Pilot | **One real tenant**, accountant sign-off on §9, production provider account, parallel-run checklist. | General availability. | Real accepted CFEs; reconciliation clean for an agreed period; accountant approval recorded. |
| 38 — Commercial & GA | Platform/reseller terms (if any); pricing with and without UI 80 (post-2026 status); docs and marketing claims updated per `competitive_analysis_uruguay.md` §13. | — | Terms signed; claims reviewed. |
| Later | Second adapter (Uruware), received CFE (buyer side), e-Remito / e-Resguardo, export documents, recurring invoices, contingency tooling. | | |

**Prerequisites before Phase 37:** answers to §9 Q1-Q6 and §8.1 B2/B3/B1.

---

## 7. Risk register

| ID | Risk | Likelihood | Impact | Mitigation / owner |
|---|---|---|---|---|
| R1 | Duplicate legal documents from unknown-outcome retries (F1) | Medium | **High** | Idempotent design; provider lookup; blocking question B2 — engineering |
| R2 | Provider's IVA rounding ≠ ours → wrong total or broken immutability (F7) | Medium | **High** | Golden fixtures; reconcile-or-block; question B3 — engineering |
| R3 | Regulatory status of an integrating SaaS (Res. 167/2021; tenant software declaration) | Medium | **High** | **Resolve first**: DGI/accountant (§9 Q1) |
| R4 | UI 80 expires 31/12/2026 with no extension | **High** (as legislated today) | Medium | Verify in January; price scenarios; tenants' effective cost rises |
| R5 | UI 80 reaches only small taxpayers; SaaS bundle eligibility unclear | High | Medium | Keep provider contract with tenant (model A); binding consultation |
| R6 | Provider lock-in / provider failure | Medium | High | Adapter interface; mirror XML/PDF; second provider path; contract exit terms (B9) |
| R7 | No provider webhooks → polling latency, stuck documents | **High** (Biller) | Low-Medium | Poll job with backoff + alarms; our own outbound webhooks |
| R8 | No contingency via API; provider outage blocks selling | Medium | High | Queue and communicate; tenant-facing policy; SLA question B10 |
| R9 | Tenant certificate/CAE lapse halts issuance and reports | **High** over time | Medium-High | Expiry/CAE monitoring; notifications; checklist |
| R10 | Onboarding friction (provider acceptance ≤5 business days, DGI user, 3 e-mails, cert purchase) hurts activation | **High** | Medium | Guided checklist modelled on ZenSei's docs; set expectations |
| R11 | Credential compromise (no vault today) | Low-Medium | **High** | Envelope encryption + rotation before real tenants (Phase 32) |
| R12 | Format/schema churn (v25.x) breaks mapping | Medium | Medium | Versioned adapter; contract tests; changelog monitoring |
| R13 | Our own legal/marketing overreach | Medium | High | Claims stay per `competitive_analysis_uruguay.md` §13 until Phase 37 |
| R14 | Vendor viability or terms change (prices "may change at any time", IPC-indexed) | Medium | Medium | Contract; second provider |
| R15 | Data protection / hosting (tenant fiscal data at a third party) | Low-Medium | Medium | DPA; Uruguay hosting preference (Uruware states Uruguay) — question B17 |
| R16 | Bundled-fee tax treatment unclear | Medium | Medium | **[ACCOUNTANT]** |

---

## 8. Questions for providers (exact wording to send)

### 8.1 Biller (priority order)

1. **B1 Platform terms.** "We operate a multi-tenant invoicing SaaS. Each of our
   customers would be a separate company on your platform. Your site says
   products that bill for third parties have 'condiciones propias': what are
   they (pricing, reseller/white-label, volume bands, contract term)? Is there a
   way to **create companies and tokens programmatically** or must each company
   register in your panel?"
2. **B2 Idempotency (blocking).** "Is `numero_interno` enforced unique **in
   production** per company? What happens on a second `emitir` with the same
   value? Can we **look up a comprobante by `numero_interno`** after a timeout?
   Do you recommend a different duplicate-protection mechanism?"
3. **B3 Rounding (blocking).** "How exactly is IVA computed when `montos_brutos`
   is false: per line or per rate group, and with which rounding mode? Can we
   send **explicit tax amounts** or must we accept your computation? Please
   confirm behaviour for 22%, 10% and exempt lines on one document."
4. **B4 Currency.** "Confirm USD and EUR behaviour: source of `tasa_cambio`
   when omitted, how the daily report converts, and how notes referencing a
   foreign-currency original are validated."
5. **B5 Status channel.** "Is a push mechanism (webhook/callback) planned for DGI
   acceptance/rejection? What is the recommended poll interval and the
   statistical time to final state?"
6. **B6 Contingency and outages.** "What is your uptime history, SLA, status
   page and incident communication? What should an integrator do when you are
   unreachable, given contingency documents are unavailable through the API?"
7. **B7 Certificate and CAE visibility.** "Can the API return certificate expiry,
   CAE remaining range/expiry and daily-report status per company? Do you alert
   the company before they lapse?"
8. **B8 Onboarding.** "For a company that arrives via a platform: who submits the
   *ingreso simplificado*, what do you need from the tenant, and what is the
   typical elapsed time? Can the company be pre-created so our onboarding
   screen can track its state?"
9. **B9 Exit and retention.** "What are XML/PDF retention terms, export on
   termination, and the process for a company to leave you (or come to you)?"
10. **B10 DGI rejections.** "How are DGI E-codes exposed (field, text)? Who sends
    the receiver-notification of annulment due before 18:00 next business day
    when DGI rejects an already-sent CFE?"
11. **B11 Sandbox parity.** "Does `test.biller.uy` hit DGI's test environment and
    return the same states and error codes as production? Is there a test-RUC
    generator and a way to force a rejection?"
12. **B12 Received CFE.** "Do you send the receiving-side acuse (envelope and
    per-CFE within 20 days) automatically for received documents?"
13. **B13 E-Ticket publication.** "For e-Tickets, who hosts the public
    verification page required of the issuer? Can we point to yours?"
14. **B14 Regulatory.** "How do you treat Res. 167/2021 reporting when an
    integrator platform sits between you and the company?"
15. **B15 Versioning.** "What is your API deprecation and changelog policy for
    v2/v3, and how do you roll out CFE format updates (v25.x)?"
16. **B16 Limits.** "Can the 1 call/second/token limit be raised for tenants with
    bursts?" **B17 Data.** "Hosting location, sub-processors, DPA."
17. **B18 UI 80.** "How do you apply the credit when a tenant contracts via a
    platform that bills a bundled price?" **B19 Rates.** "How are non-standard
    rates ('otra tasa'), discounts and rounding lines (indicadores 6/7)
    handled?"

### 8.2 Uruware

1. Is there **API/technical documentation** under NDA? Protocol, authentication
   (commerce/terminal codes), sandbox access, example payloads.
2. **Distributor / "casa de software" plan:** price, volume, contract; can we
   provision client companies programmatically; who does each client's DGI
   enrollment in that channel.
3. Duplicate protection and lookup by our reference; DGI status callbacks.
4. Certificate and CAE visibility and alerts; daily-report behaviour.
5. IVA computation/rounding, multi-currency, notes with references.
6. SLA, support, hosting, retention, export; Res. 167/2021 stance; UI 80 for
   platform-billed tenants.

### 8.3 Common to any provider (sales checklist)

Written SLA and credits; support hours and escalation; sub-processors and
hosting; liability and indemnity for a rejected/duplicated document; price
change notice; term and exit; how a certificate/CAE is handled on exit;
whether they appear as the tenant's declared software provider in DGI.

---

## 9. Open questions that need an accountant (or DGI)

Priority first. All **[ACCOUNTANT]** unless marked **[DGI]**.

1. **[DGI]+[ACCOUNTANT] Regulatory position of Invoicing:** does a SaaS that
   creates the invoice data and calls a habilitated provider count as software
   "intervening in invoicing" for **Res. 167/2021** reporting? Must tenants
   declare Invoicing (as well as the provider) under Res. 168/2021? Which
   activity code applies to us?
2. Is the **tenant** the issuer of record in every case (including when we
   submit on its behalf), and what contract language protects each party?
3. **e-Factura vs e-Ticket rule**; handling of customers without RUC/CI;
   foreign customers; the 5,000 UI identification threshold and its UI value.
4. **Which number may appear on the legal printed representation**
   (fiscal vs internal `INV-…`)?
5. **IVA rounding:** is per-rate-group HALF_EVEN acceptable, and how should a
   cent difference be shown (FAQ 4.7: discount/surcharge, payment zone, or a 6/7
   line)? Are **arbitrary custom rates** ever acceptable?
6. **Foreign currency:** exchange-rate source on the document, treatment of EUR,
   daily-report conversion, and notes against a foreign-currency original.
7. **Credit notes by amount:** is "1 × amount" with the source description
   acceptable under FAQ 4.5? What is the correct way to *reverse* an issued
   credit note (compensating debit note)?
8. **Legacy invoices** issued before a tenant's CFE start date: how to correct
   them (global reference?) and how to treat the 1-month transition (FAQ 2.20).
9. **Retention period** for issued and received CFE, and what a provider-held
   archive must guarantee.
10. **UI 80:** eligibility screening of tenants (750,000 UI, IVA mínimo, new
    activity), what to do after 31/12/2026, and whether a **bundled** price
    qualifies or only the e-invoicing portion — consider a binding
    consultation to DGI.
11. **Segments:** Monotributo / IVA mínimo / "Literal E" tenants — different CAE
    types and rules (FAQ 3.2); which segments do we serve first?
12. **Received CFE** (buyer side): who performs commercial acceptance and the
    20-day acuse; consequences if nobody does.
13. **Contingency policy:** what tenants must do when the provider is down, and
    whether queued delivery is acceptable.
14. **E-Ticket public verification page** obligations (hosting, retention of 3
    months, availability).
15. **Tenant onboarding artefacts:** representation by an accountant, the three
    DGI e-mail addresses, certificate in the company's vs the representative's
    name, and who signs the provider contract.
16. **Data location** and privacy obligations for storing XML/receiver data.

---

## 10. Evidence log

All fetched **2026-11-30** unless noted. "R" = read in full text; "S" = read via
a model-extracted summary (lower trust); "B" = rendered in a browser pane.

### DGI (primary)
- **[D1]** DGI FAQ "Comprobante Fiscal Electrónico", **v28, 24/06/2026** (89 pp,
  R — PDF text-extracted locally). <https://www.efactura.dgi.gub.uy/files/descargar-todas-las-preguntas-frecuentes?es>
- **[D2]** Guía para el ingreso al régimen. R. <https://www.gub.uy/direccion-general-impositiva/guia-ingreso-facturacion-electronica>
- **[D3]** Cómo se documenta en el régimen (30/01/2025). R. <https://www.gub.uy/direccion-general-impositiva/comunicacion/publicaciones/se-documenta-regimen-facturacion-electronica>
- **[D4]** Documentos de interés (format versions v25.2 etc., no dates). R. <https://www.efactura.dgi.gub.uy/principal/ampliacion_de_contenido/documentos-de-interes?es>
- **[D5]** Servicios Web Externos DGI, v1.9, 13/05/2024 (R — extracted). <https://www.efactura.dgi.gub.uy/files/web-services-externos-consultas-pdf?es>
- **[D6]** Crédito UI 80 (02/01/2026). R. <https://www.gub.uy/direccion-general-impositiva/comunicacion/publicaciones/credito-contratacion-servicios-soluciones-facturacion-electronica-ui-80>
- **[D7]** Decreto 206/019 <https://impo.com.uy/bases/decretos/206-2019>; Decreto 349/024 <https://www.impo.com.uy/bases/decretos-originales/349-2024>; Decreto 296/025 <https://www.impo.com.uy/bases/decretos/296-2025> (**text not extracted**; relied on `[D6]`).
- **[D8]** RSM, extension of the tax credit (7 Jan 2025), secondary. <https://www.rsm.global/uruguay/en/news/extension-tax-credit-certain-taxpayers>
- **[D9]** DGI "Listado de Proveedores de Software" (information date 01/11/2026), PDF text-extracted. <https://www.efactura.dgi.gub.uy/media/Descargas/_ProveedoresInfo_B.PDF> (page: <https://www.efactura.dgi.gub.uy/principal/ampliacion_de_contenido/listado-de-proveedores-de-software-de-comprobantes-fiscales-electronicos?es>)
- **[D10]** Registro de Proveedor Habilitado — page <https://www.efactura.dgi.gub.uy/principal/ampliacion_de_contenido/-24922?es> and the **live nómina** (queried by RUC, B) <https://www.efactura.dgi.gub.uy/eFacRegiProvFE/servlet/efacnominaprovhabilitado>
- **[D11]** DGI benefits publication (27/12/2024) (S). <https://www.gub.uy/direccion-general-impositiva/comunicacion/publicaciones/beneficios-fiscales-contratar-servicio-proveedor-habilitado-facturacion>

### Biller
- **[B1]** <https://biller.uy/> (R). **[B2]** <https://l.biller.uy/api/> (R).
- **[B3]** Public API reference and **OpenAPI 3.0 spec** (B, full YAML read): <https://biller-labs.github.io/api-docs/> and `/openapi.yaml`.
- **[B4]** Integrator FAQ "Respuestas técnicas sobre la API" (PDF created 2026-07-23, 22 pp, R — extracted; contains draft markers). <https://l.biller.uy/assets/guia-tecnica-integradores.pdf>
- **[B5]** Help center (R): <https://ayuda.biller.uy/es/knowledge/certificado-de-firma-digital>, `/caes`, `/proceso-de-alta-en-electr%C3%B3nica-1`, `/reportes-diarios`, `/facturaci%C3%B3n-por-api-rest`.

### Uruware
- **[U1]** <https://www.uruware.com/> · **[U2]** <https://www.uruware.com/mifacturauy/precios> · **[U3]** <https://www.uruware.com/mifacturauy/solucion/casas-de-software> · **[U4]** <https://www.uruware.com/mifacturauy/portal/preguntas-frecuentes> (~80% R, rest S) · **[U5]** <https://www.uruware.com/noticia/20260115-renovacion-beneficio-fiscal> · **[U6]** Odoo localisation <https://www.odoo.com/documentation/latest/applications/finance/fiscal_localizations/uruguay.html> (**S**, Uruware sections not verbatim).

### Others
- **[Z1]** ZenSei: <https://zensei.uy/>, `/documentacion`, `/integraciones` (R; `zensoluciones.uy` redirects here).
- **[E1]** <https://edicomgroup.com/es/factura-electronica/uruguay> · **[E2]** <https://edicomgroup.com/es/blog/como-es-la-factura-electronica-en-uruguay> (updated 14.1.2026).
- **[Y1]** Yo Facturo: <https://yo-facturo.com/blog/proveedores-de-facturacion-electronica-en-uruguay/>, `/blog/como-ser-emisor-electronico-en-uruguay/`, `/dev/uruguay-dgi/`, `/pricing/` (updated 9 Nov 2026), `/resellers/`.
- **[S1]** Sovos, format 23.1 (4 Aug 2022), secondary. <https://sovos.com/es/cambios-regulatorios/iva/uruguay-dgi-libera-format-cfe-version-23-1/>
- Repository: `docs/competitive_analysis_uruguay.md`, `docs/taxes_and_rut.md`, `docs/credit_debit_notes.md`, `docs/architecture.md`, `app/models.py`, `app/email/base.py`, `app/jobs/registry.py`.

### What remains UNVERIFIED (consolidated)

Statutory retention years · XML-DSig profile and QR hash algorithm · publication
date of format v25.2 · text of Decreto 296/025 and any extension past 2026 ·
UI value for the 5,000 UI threshold · whether Res. 167/2021 reaches an
integrating SaaS · Biller: idempotency/lookup, rounding, USD/EUR details, SLA,
retention, platform terms, certificate/CAE API, whether it also covers
e-Remito/e-Resguardo/export · Uruware: API, protocol, sandbox access,
distributor price, callbacks, retention · ZenSei and Edicom API/multi-tenant
terms · Logikom and Memory API exposure · DGI's treatment of EUR · whether DGI
accepts "otra tasa" for tenants outside the three statutory rates · Yo Facturo's
true Uruguay status.
