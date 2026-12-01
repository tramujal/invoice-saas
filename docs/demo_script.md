# 60-second demo: shot list

A script for recording the README GIF/video. The story: **a mixed-IVA invoice →
its PDF → a credit note → the adjusted total → the notification.** It shows the
parts that are hardest to fake: per-line tax and credit-note arithmetic that
doesn't rewrite the original invoice.

> Say on screen or in the caption that these are application documents, **not**
> DGI-issued CFEs. Don't narrate it as "legally valid invoicing".

## Before recording

1. Fresh data, so numbers match this script:
   ```powershell
   python -m app.seed_demo            # on a fresh database
   ```
   (Docker: `docker compose exec backend python -m app.seed_demo`.) The seed marks
   its own notifications as read, so the bell starts at zero.
2. Sign in as `demo@example.com` (owner). Browser at ~1280×720, zoom 100%,
   bookmarks bar hidden, no other tabs visible.
3. Pick one UI language (English or Spanish) and keep it for the whole take. The
   seeded data is in Spanish; the UI labels below are the English ones.
4. Rehearse once end to end; the credit-note form is the step most worth
   rehearsing. Record a second take if anything stutters.

The next invoice number is `INV-000015` on a fresh seed (the seed creates fourteen).
If you'd rather not create an invoice live, use the seeded mixed-IVA invoice
`INV-000008` instead (see [Fallback](#fallback-use-the-seeded-invoice)).

## Shot list (≈ 60 s)

| Time | Screen | Do | What the viewer should see |
| --- | --- | --- | --- |
| 0–5 s | Dashboard | Start on the dashboard, then click **Invoices**. | Seeded UYU data: receivables, a mix of paid/overdue. |
| 5–20 s | **New invoice** | Pick customer *Hotel Rambla Sur S.A.*. Add three lines: *Consultoría fiscal* 1 × 15,000 at **22%**; *Almuerzo ejecutivo* 1 × 8,000 at **10%**; *Material impreso* 1 × 2,500 **exempt (0%)**. Click **Create invoice**. | A grouped tax summary: base/tax per rate. **Subtotal 25,500 · tax 4,100 · total 29,600.** |
| 20–27 s | Invoice detail | Click **Download PDF**; open it briefly. | The PDF shows the same per-rate breakdown. |
| 27–42 s | Invoice detail | Click **Create credit note**. Credit **5,000** against *Consultoría fiscal* (the 22% line; tax is inherited from the source line). Tick **Issue immediately** → **Create note**. | Credit note issued: **5,000 + 1,100 tax = 6,100**. |
| 42–52 s | Invoice detail | Return to the invoice. | **Original total 29,600** is unchanged; **Adjusted total 23,500**, and the **Balance due** follows it. Original vs adjusted is the point of the shot — hold on it. |
| 52–60 s | Top bar | Click the notification bell. | The unread *credit note issued* notification. End on it. |

Numbers: 15,000 × 22% = 3,300; 8,000 × 10% = 800; exempt = 0 → tax 4,100. Credit
5,000 × 22% = 1,100 → 6,100. 29,600 − 6,100 = **23,500**.

## Variant: a 45-second receivables clip

Same seed, a different story: **who owes us, and how late.** Analytics → *Receivables aging* (1–3 s of the
page, so the spread reads: UYU total **120,926**; 1–30 days **20,180**; 31–60 **21,120**; 61–90 **7,320**;
90+ **18,790**; no due date **9,150**; credits **2,440** for Estudio Contable Arapey). Click *Ferretería Del
Plata*: its statement closes at **48,680**. Click *Download PDF*, open it. End on the aging row. These figures
are relative to the seed day only in their dates, not in their amounts.

## Notes for the take

- **In-app notifications don't need the worker**; they are written in the same
  transaction as the action. E-mail and webhook delivery do need it, so don't
  promise e-mail in the clip unless you ran the worker. If the bell doesn't
  refresh on its own, reload the page once and trim the pause when editing.
- The credit-note UI may differ slightly from this table (the form offers an
  amount-to-credit option and a "credit full remaining balance" shortcut). Use
  whichever path gives 5,000 against the 22% line, and update this table if the
  flow changed.
- Keep it under 60 s for a GIF; export a longer MP4 if you want narration.
- Don't show the address bar if you deployed with a private URL, and never show
  `.env` files or the Neon console.

## Fallback: use the seeded invoice

`INV-000008` (Hotel Rambla Sur S.A.) is seeded with the same three lines
(subtotal 25,500, tax 4,100, total 29,600), plus an issued credit note
(5,000 + 1,100 = **6,100**) and an issued debit note (800 + 176 = **976**). Its
adjusted total is 29,600 − 6,100 + 976 = **24,476**. Open it to show original vs
adjusted without creating anything, then create one more credit note live for the
notification shot (the adjusted total will move accordingly).

It is also **partly paid**: one bank transfer of **10,000**, so the invoice page
shows *Paid 10,000* and *Balance due **14,476*** (24,476 − 10,000), with a
*Partially paid* badge. The original total stays 29,600. If you'd like a payment
beat in the clip, click **Record payment**, use **Pay remaining balance**, and
the badge turns to *Paid*; **Void payment** (with a reason) restores the balance.

`INV-000005` is the opposite case: paid in full (15,860), then a credit note of
2,440 was issued, so it reads **Overpaid by 2,440**.

`INV-000006` also carries a **draft** credit note (1,650) — a draft is
economically inert until issued, which is a good thing to point out.

## After recording

Save the GIF as `docs/media/demo.gif`, then in the README uncomment the GIF line
and remove its placeholder comment. The full pre-publication list is in
[`github-polish.md`](github-polish.md#pre-publication-checklist).
