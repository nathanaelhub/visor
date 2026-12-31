# Visor: Daily key check and the registrar review queue (design, v0.1)

Status: **approved 2026-12-28**; amended in the US-10.2 PR (queue reads are open, `confirmed_as`). Builds on the Ask Visor relay (spec 05), login and roles (spec 08) and
Claude-proposed equivalencies (spec 07).

## Why

- **The key failed without anyone knowing.** The shared Ask Visor key expired around 5 December 2026. Ask Visor and transcript
  reading were broken on the live site for about three weeks before anyone noticed, and visitors saw raw errors.
- **The proposals can't be reviewed in practice.** About 4,200 equivalencies proposed by Claude are waiting for a registrar.
  The only way to decide them is to look courses up one at a time on the Transfer page, and
  `GET /api/equivalencies?status=proposed` returns every row with no paging.

## Decisions (Nathanael, 2026-12-28)

| Question | Decision |
|---|---|
| How do we hear that the key failed? | **In the app only.** Admins see a banner; everyone else sees a calm "unavailable" notice. No email service. |
| May a registrar decide many proposals at once? | **Reject in bulk, confirm one at a time.** Every match that will count toward a degree is looked at by a person (CLAUDE.md rule 2). |
| How many rows can one bulk reject take? (proposed) | **50**, one page of the queue. |

## User stories

### US-10.1 Everyone: Ask Visor's key is checked every day

1. **Given** the daily Vercel Cron, **then** `/api/cron/check-key` checks the shared key by looking up a
   model. This spends no tokens, and the result is recorded: when, ok or not, and Anthropic's error type and message.
   The key itself is never stored or logged.
   [`test_check_key_records_ok_and_failure`, `test_check_never_stores_the_key`]
2. **Given** the check route, **then** only Vercel Cron (`CRON_SECRET`) or the write token can call it.
   [`test_check_key_needs_the_cron_secret`]
3. **Given** a failing key, **then** `GET /api/chat/config` reports `key_ok: false` and `failing_since`. Ask Visor and
   the transcript reader then show **"Ask Visor is unavailable right now. Everything else works."** instead of an error, and
   don't charge the visitor's allowance. [`test_config_reports_key_failure`, frontend test]
4. **Given** a real chat or transcript request that Anthropic refuses as an invalid key, **then** a failing check is
   recorded at once, so nobody waits for the next daily run. [`test_chat_invalid_key_marks_failing`]
5. **Given** a signed-in admin while the key is failing, **then** a banner reads **"The Ask Visor key has failed since
   {date}: {reason}. Replace VISOR_ANTHROPIC_API_KEY in Vercel."** [frontend test]
6. **Given** the next successful check, **then** the notice and the banner clear. [`test_check_key_records_ok_and_failure`]

### US-10.2 Registrar: work through the proposals

1. **Given** a signed-in registrar or admin, **then** a **Review** tab lists proposed equivalencies 50 to a page. Each row
   shows the external course (school, code, title, description), the suggested Lipscomb course or kind
   (direct / elective / none), the confidence, and Claude's reason. Placeholder rows ("a professor is looking") and decided
   rows are not listed. [`test_queue_skips_placeholders_and_decided_rows`]
2. **Given** the filters, **then** the queue narrows by school, source (Claude or registrar), kind, minimum
   confidence and text, and sorts by confidence or by course code, with a total count.
   [`test_queue_filters_sorts_and_pages`]
3. **Given** a row, **then** **Confirm** and **Reject** decide that one row through the existing
   `PUT /api/equivalencies/<id>`, with `decided_by` set to the signed-in registrar.
4. **Given** selected rows, **then** **Reject selected** rejects up to 50 at once, with an optional note. Each row records
   the registrar and the time; either every selected row changes or none do; a row that is no longer
   `proposed` makes the whole request fail with a 409 that names it.
   [`test_bulk_reject_records_the_registrar`, `test_bulk_reject_is_all_or_nothing`, `test_bulk_reject_caps_at_50`]
5. **Given** any request, **then** there is no way to confirm more than one row at a time.
   [`test_there_is_no_bulk_confirm`]
6. **Given** a student, an advisor or a signed-out visitor, **then** bulk reject (and the existing single-row decide)
   answers `401`/`403`. Reading the queue stays open, like `GET /api/equivalencies`, which already serves the same rows:
   that is what lets the signed-out demo show the page read-only, with its buttons turned off.
   [`test_queue_is_registrar_only`]
7. **Given** a proposal for a course that already has a confirmed answer, **then** the row says so (`confirmed_as`) and
   offers only Reject: a duplicate of the answer on file is labelled as a duplicate.
   [`test_queue_says_when_a_course_already_has_a_confirmed_answer`, frontend test]

## Design

### Storage

| Table | Columns |
|---|---|
| `key_check` | `id`, `checked_at`, `ok`, `error_code` (e.g. `invalid_key`, `rate_limited`), `message`, `source` (`cron` or `request`) |

`failing_since` is computed rather than stored: it is the time of the first failure after the latest success. Rows older than 30 days are
deleted by the check itself. The table is created at startup by `db.create_all()`, like every other table.

### API

| Route | What | Who |
|---|---|---|
| `GET/POST /api/cron/check-key` | Check the shared key and record the result | Vercel Cron (`CRON_SECRET`) or the write token |
| `GET /api/chat/config` | Adds `key_ok` (true, false, or null when never checked) and `failing_since` | anyone |
| `GET /api/equivalencies/queue` | `?school_id&source&kind&min_confidence&q&sort=confidence\|code&page` → `{rows, total, page, pages, per_page, waiting, decided}`; each row adds the external course's `description` and `confirmed_as` | anyone (read-only, like `GET /api/equivalencies`) |
| `POST /api/equivalencies/bulk-reject` | `{ids: [≤50], note}` → the updated rows | registrar, admin |

A second entry in `vercel.json` runs the check daily, a few minutes after the chat purge.

### What stays the same

- Nothing auto-confirms. Claude's rows stay `proposed / ai_proposed` until a person decides them.
- Confirming one row is unchanged (`PUT /api/equivalencies/<id>`).
- The key lives only in Vercel's environment variables.
