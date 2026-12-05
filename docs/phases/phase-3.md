# Phase 3: Onboarding imports (sheet + photo of a paper register)

Status: awaiting owner review · Started 2026-12-05 · Built 2026-12-05

## Goal
The Secretary can bring the existing congregation into the system in two ways: by uploading a spreadsheet, or by photographing paper registers. Both paths end on the same review screen (v2 mockups). **Nothing is written to `members` until a person confirms the import.** A batch can be undone within 24 hours.

## Flow
1. **Upload.**
   - Sheet (CSV/XLSX) or photos (one or more, camera on mobile).
   - Options for the batch: status for new people (member or visitor) and an optional department to add everyone to.
2. **Read.**
   - Sheet: parsed straight away, and columns are mapped automatically. The mapping can be changed, which rebuilds the rows.
   - Photos: each page is read by its own request (`POST /imports/{id}/pages/{n}/read`), so no request runs long and the screen can show progress per page. The background job runner arrives in Phase 4. Until then, the browser drives the pages one by one.
3. **Review.**
   - Rows are editable. Flags show in amber (needs review) and red (error or duplicate).
   - Chips: All, Needs review, Duplicates.
   - A summary line, and "Skip duplicates".
   - Page thumbnails sit beside the rows.
4. **Save.**
   - "Import N members" creates the members in one transaction (source `sheet`/`image`, consent `pending` per ADR-021, linked to the batch).
   - It is blocked while a row is still unresolved. Unresolved means a red error, or a guess nobody has confirmed (PRD 5.5 AC3).
   - Each duplicate is skipped, imported anyway, or merged (merge fills only the existing member's empty fields).

## API
1. **Migration `0004_imports`:**
   - New tables: `import_batches`, `import_pages`, `import_rows`.
   - New column `members.import_batch_id` (FK).
   - Statuses: batch `reading → review → completed | undone | failed`; page `pending → done | failed`.
2. **Providers** (ADR-016):
   - `StorageProvider`: mock (files under `apps/api/var/`) or Supabase (private bucket, short-lived signed URLs).
   - `ExtractionProvider`: mock or Anthropic. The model name comes from `ANTHROPIC_MODEL`.
   - Both are chosen by environment variable. Tests always use the mocks.
3. **Sheet parser** (`app/imports/sheet.py`):
   - CSV (UTF-8/BOM/Windows-1252) and XLSX (first sheet).
   - Header detection and auto-mapping from synonyms (`Tel`, `Phone No.`, `Simu` → phone; `Jina` → name; first + last name columns joined; and so on).
   - Section-heading rows (`MEN`, `WANAWAKE`, `CHILDREN`, `WATOTO`, …) set gender and age group for the rows below them, like on paper.
   - Limits: 5 MB and 2,000 rows.
4. **Normalisation** (shared by both paths):
   - Names: spaces collapsed, title case unless the name already has mixed case.
   - Phones: E.164. A number that can't be read is flagged red, and the raw text is kept for editing.
   - Gender values `M/F/Male/Female/Man/Woman/Mwanaume/Mwanamke/Bwana/Bi` and similar are recognised. **Anything else is flagged, never guessed silently.**
   - Age group: `Adult/Child/Mtoto/Watoto`, or a birth year.
5. **Duplicates:** the same normalised name or the same phone, checked against existing members **and** earlier rows in the same batch. The duplicate defaults to "skip".
6. **Photo extraction:**
   - The page is downscaled (long edge 1600 px, JPEG) and a thumbnail (320 px) is made. Both are stored privately with the original.
   - The model must reply in a **strict JSON schema** (per row: name, phone, location, gender, age_group, section_heading, per-field confidence, notes), which the server validates with Pydantic.
   - Output that fails validation marks the page `failed` with a reason, and none of that page's rows are saved (AC2).
   - Gender or age group missing → the model suggests a value with a confidence score, and the row is flagged "guessed — please confirm".
   - Ditto marks are expanded. Unreadable values come back as `null`.
7. **Cost controls:** pages per batch (10) and pages per Nairobi day for the whole church (50), from `church_settings.import_limits`. Token use is recorded per page.
8. **Endpoints**, all needing `members.import` at church scope:
   - `POST /imports/sheet` (multipart)
   - `POST /imports/photo` (multipart, several files)
   - `PUT /imports/{id}/mapping`
   - `POST /imports/{id}/pages/{n}/read`
   - `GET /imports/{id}`: batch, pages with signed thumbnail URLs, rows, summary.
   - `PATCH /imports/{id}/rows/{row}`: edit fields, confirm guesses, choose a duplicate decision.
   - `POST /imports/{id}/skip-duplicates`
   - `POST /imports/{id}/commit`
   - `POST /imports/{id}/undo`
   - `GET /imports`: history.
   - `GET /imports/{id}/pages/{n}/image`: the page image, served through the API in mock mode.
9. **Undo** (ADR-033): within 24 hours of saving, undo removes exactly the members the batch created that nobody has touched since: not edited, no login, not a leader, not in a household. Anyone who has been touched is kept, and the undo reports them. Merged fields are put back to their earlier values. Undo is audited.
10. **Privacy:**
    - Anonymising a member (ADR-032) also clears that person's raw and parsed import row.
    - Originals live only in private storage.
    - Deleting photos after 90 days is the retention job's work (Phase 11, ADR-024).
11. **Evaluation:**
    - 12 synthetic register images (fake names; printed in a handwriting-like font, plus noise and rotation) with expected JSON in `apps/api/tests/fixtures/registers/`, made by a committed generator script.
    - `flask eval-extraction [--provider mock|anthropic]` prints accuracy per field and overall.
    - Real consented photos go in the git-ignored `fixtures/registers/private/` (ADR-017).

## Web
12. **Import pages:**
    - `/members/import`: choose sheet or photo, with the history list.
    - `/members/import/sheet` and `/members/import/photo`: the upload steps. The photo page offers a camera capture input on phones and shows "Reading page 2 of 3…".
    - `/members/import/[id]`: the shared review screen following the mobile and desktop mockups (step bar, summary tiles, chips, editable cards on mobile and a table on desktop, page thumbnails, sticky "Import N members" bar), plus the column-mapping panel for sheets.
    - Undo from history.
13. **Members page:** the "+" menu now opens *Scan paper register* and *Import Excel / CSV*.

## Tests
14. **pytest:**
    - Sheet parsing table: headers, synonyms, sections, gender values, phones, bad rows, CSV encodings, XLSX.
    - Duplicate detection.
    - Nothing in `members` before commit.
    - Commit blocked by unresolved rows.
    - Merge.
    - Undo: exact set, untouched rule, 24-hour limit with frozen time, audit.
    - Extraction: schema failure marks the page failed with no rows saved; guesses flagged and never auto-accepted; page and day limits.
    - Permission matrix over the import routes.
    - Anonymisation clears import rows.
    - The eval command runs with the mock.
15. **Vitest:** review summary and flag helpers, and the "can import" rule.
16. **Playwright:**
    - Sample sheet → review (fix a flagged row, skip the duplicate) → import → the members exist → undo.
    - Sample photo with the mock → review → import.

## Decisions to record
- **ADR-033: undo deletes, it doesn't soft-delete.** Members created by mistake inside the 24-hour window are removed for real. Nothing else refers to them yet, and keeping a wrong person's data goes against data minimisation. Only untouched members qualify.
- **ADR-034: the browser drives page reading.** One request per page until the Phase 4 job runner exists.

## Risks
- Real handwriting accuracy is unknown until the owner provides consented photos. The eval script exists to measure it.
- iPhone HEIC photos aren't supported in Phase 3. The upload asks for JPEG/PNG, and phone browsers usually convert when uploading from the camera input.
- The Supabase storage provider is written against its REST API but can't be tried until the project exists (Q-02/Q-12 timing). Tests use a fake HTTP transport.

## Exit criteria
- A sample sheet and a sample photo (mock provider) produce correct, reviewed members (pytest + Playwright).
- The eval script runs and prints accuracy.
- Nothing is saved without review. Undo works within 24 hours.

## Outcome
All exit criteria are met:
- **Sample sheet and photo:** pytest covers both paths end to end. Playwright runs on desktop and Pixel 7:
  - the sheet flow: fix a flagged row, skip the duplicate, import, the members exist, undo removes them;
  - the photo flow with the mock: page read, guesses confirmed, import, undo.
- **Eval script:** `flask eval-extraction --provider mock` prints accuracy per field: 197 people, 95.0% overall. The mock answers include deliberate reading mistakes, so the scoring itself is exercised.
- **Nothing saved without review:** members are untouched until commit, and commit returns 409 while any row needs review or any page is pending. Undo works within 24 hours and is refused after (frozen-time test).
- **Checks:** `make check` is green; migrations run up, down and up again on an empty database; `alembic check` reports no drift.
- **Test counts:** 237 pytest, 52 Vitest, 40 Playwright (4 desktop-only settings tests skipped on mobile, as before).

### Deviations from the plan
- **Page images** are served through short-lived signed URLs from the storage provider: Supabase signed URLs, or `/api/v1/files/{key}?expires=&sig=` for mock storage. The planned `/imports/{id}/pages/{n}/image` route was dropped. The review screen refreshes the view every 8 minutes, because the URLs last 10.
- **New endpoint and status:** `POST /imports/{id}/cancel` and batch status `cancelled`, so an unwanted import can be discarded before saving.
- **Thumbnail size:** 480 px instead of 320, so the text on a page is legible in the review panel.
- **Reading progress** ("Reading page 2 of 3…") shows on the review screen, not on the upload page.
- **Page thumbnails** sit beside the table only on very wide screens (≥ 1536 px). Narrower screens show a strip of thumbnails above the rows, so the editable table fits without scrolling sideways.
- **Row crops** (`crop_key` in the earlier data model) were not built. The model doesn't return reliable row positions; the whole page is shown instead.

### Not verified live
- **The Anthropic provider** is tested only with a fake client (request shape, schema failures, refusals, cut-off answers, API errors, token counts). It has not been run against the real API, because there is no key in this environment.
- **The Supabase storage provider** is tested with a fake HTTP transport only.
- **Accuracy on real handwriting is unknown.** The 12 synthetic pages use printed fonts with noise. They are not real handwriting. Two or three consented real photos (ADR-017) are needed to measure it with `--provider anthropic`.

