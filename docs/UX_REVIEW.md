# UX and accessibility review

December 2026. Covers the web interface in `frontend/` and the API it relies on.

## How the review was done

- Walked every page and dialog with sample data (`scripts/generate_data.py`) at desktop (1440 px) and phone (390 px) widths.
- Ran [axe-core](https://github.com/dequelabs/axe-core) against WCAG 2.2 A/AA and best-practice rules on every page and dialog, in both themes.
- Drove the main flows with the keyboard only (add, edit, change status, log an interview, delete) in Playwright, checking where focus lands after each step.

## What we found

### Blockers

| # | Finding | Who it hurts | WCAG |
|---|---------|--------------|------|
| 1 | Navigation, tone options and the upload area were clickable `<div>`s: unreachable by keyboard, not announced as controls. | Keyboard and screen reader users could not leave the dashboard. | 2.1.1, 4.1.2 |
| 2 | Modals had no dialog role, did not trap or restore focus, and closed on a backdrop click, throwing away a half-filled form. | Everyone; worst for keyboard users. | 2.4.3, 4.1.2 |
| 3 | On phones the sidebar squeezed the content into a 1135 px wide page with horizontal scrolling. | Mobile users. | 1.4.10 |
| 4 | Cover letter: clicking a resume's name toggled the checkbox twice, so it never stayed ticked. | Everyone using that page. | — (bug) |
| 5 | Muted text (`#71717a` on `#1a1a24`) failed contrast in 72 places across the pages. | Low-vision users, anyone in sunlight. | 1.4.3 |

### Serious

- Most form fields had no programmatic label (placeholder only, or a `<label>` not tied to the field). The saved-job pickers had no name at all.
- Errors and confirmations were toasts outside any live region, so screen readers never heard them. Validation only said "Company and Position are required" in a toast that vanished after 4 s.
- AI features failed only after you filled the form and pressed the button when no API key was set; nothing said up front that they were off.
- No routing: reload, back button and bookmarks always returned to the dashboard, and the tab title never changed.
- The jobs table had 9 columns and three solid buttons per row (including a red Delete on every line), with no search or filter. The "Has JD" column used ✅/❌ emoji, read out as "cross mark" and looking like an error.
- Deleting used the browser's `confirm()` with no hint that interviews and contacts go too.
- Resumes could be uploaded but never deleted.

### Moderate

- Dashboard "Applied: 2" (current status) sat next to a funnel saying "Applied: 17" (ever reached): the same word for two numbers.
- No empty states to guide a first-time user; a brand-new install showed tables of dashes.
- Interview and contact rows only appeared after a full reload of the details modal; focus was lost after each add or delete.
- Fonts loaded from Google on every visit, for an app that is otherwise fully local.
- `frontend/app.js` and `frontend/styles.css` were dead code from v1, calling endpoints that no longer exist.
- No reduced-motion, forced-colors or print handling; dark theme only.

## What changed

### Interface

- **Structure:** semantic landmarks, one `h1` per page, a skip link, real links for navigation with `aria-current`, and hash routing (`#/jobs`) so reload, back and bookmarks work. Focus moves to the page heading on navigation and the tab title updates.
- **Dialogs:** native `<dialog>` with `showModal()`, so focus is trapped and the background is inert. Focus returns to the control that opened it, or to the same action on the re-rendered row. Forms never close on a backdrop click, and Esc on an edited form asks before discarding.
- **Forms:** every field has a visible, associated label and marks required or optional fields. Errors appear inline under the field with `aria-invalid` and `aria-describedby`, and focus moves to the first one. New checks catch a salary range that runs backwards and invalid URLs and emails.
- **Feedback:** confirmations go to a polite live region and errors to an assertive one. Errors stay until dismissed, and the timer pauses on hover or focus. Buttons show a spinner and "Saving…" or "Checking match…" while working.
- **AI availability:** `/api/meta` reports `ai_enabled`. When it is false, the sidebar shows "AI features off", the AI pages show how to turn them on, and AI buttons are disabled before anyone fills a form.
- **Jobs:** search across company, position and location. A status filter offers All, Open, Closed and each stage, with counts, and the result count is announced. Columns are condensed, salaries are compact ($120K – $150K), and edit and delete are quiet icon buttons that name the job they act on. Status changes keep focus on the select. Below 640 px the table becomes labelled cards.
- **Job details:** status can be changed in place. Shortcuts go to Resume match and Cover letter with the job preselected. The status history is newest first, and notes and the job description are shown.
- **Dashboard:** onboarding for an empty install. The tiles have unambiguous labels (In progress, Upcoming interviews, Offers) with a hint line each. Upcoming interviews and recent jobs open the job, and the funnel is drawn as bars with the numbers in text.
- **Resumes:** the dropzone is a `<label>` for the file input, so it is keyboard-operable. Each resume can be viewed, deleted, or sent to either AI tool, and the list shows its last match score.
- **AI tools:** numbered fieldsets, and the tone choice is real radio buttons. The ATS score is given in words ("Partial match") and to screen readers, not only as a coloured ring. The cover letter is editable and can be copied or downloaded as .txt. A match score is saved to a resume only if its text was analysed unchanged.
- **Palette:** Pantone's "A Place in Space" palette from the Color of the Year 2027 (Aqua Splash). Pantone publishes print codes, not screen values, so the hex values in `styles.css` are screen approximations, kept in one token block for easy replacement. Aqua Splash is too light to carry white text, so light-theme actions use Galaxy Blue and dark-theme actions use Aqua Splash with dark text. Statuses map to palette colours (Applied → Galaxy Blue, Screening → Aqua Splash, Interviewing → Striking Purple, Declined → Moonlite Mauve, Rejected → Virtual Pink, Withdrawn and Ghosted → Moonscape). Offers stay green, because green signals success.
- **Visual system:** design tokens with light and dark themes, following the OS setting, with a toggle that is remembered. All text meets AA in both themes, including status badges and the primary button. System fonts mean no third-party requests. Styles also cover reduced motion, forced colors and print.
- **Code:** markup, styles and script live in `index.html`, `styles.css` and `app.js`, served from `/static`. The script has no inline handlers; it uses `data-action` delegation.

- **Settings and first start** (ported from the desktop-app work into this design):
  - **Settings page:** shows whether AI is on, where the key comes from (saved here, ending in its last 4 characters, or set up outside JobTrack) and the model.
  - **Key form:** a masked key field with a show/hide toggle. Anthropic checks the key before it is saved, and a rejected key gets its message under the field, with what you typed kept.
  - **Removing the key:** asks first.
  - **Your data:** shows the data folder with a copy button. "Open data folder" appears only in the desktop app, detected by asking its POST-only address with GET: 405 there, 404 elsewhere.
  - **Welcome checklist:** stays until a job is added and applied to, or until it is hidden. Each step says "(done)" or "(to do)" to screen readers.
  - **AI-off notices:** point to Settings instead of `.env`. In the Add job dialog, the URL import becomes a link to Settings, and it asks before discarding a started job.

### API

- `GET /api/meta` adds `ai_enabled`.
- `DELETE /api/resumes/{id}` removes the record and its file, but only files stored in the upload directory.
- Static assets are served from `/static`.

## Verification

- axe-core reports 0 violations on every page and every dialog, in light and dark themes (before: 76 contrast failures, 2 critical unnamed selects, 5 landmark issues).
- The keyboard-only scenarios above pass, including focus restoration after a list re-renders under an open dialog.
- At 390 px the document is 390 px wide (before: 1135 px).
- `pytest` passes, including 3 new tests for asset serving, `ai_enabled` and resume deletion; `ruff` is clean.

## Recommended next steps

1. **Undo instead of confirm** for deletes. This needs soft-delete in the API and would remove a dialog from the most common destructive flow.
2. **Follow-up reminders:** a "next step / follow up on" date per job, surfaced on the dashboard. This is the most-requested feature in job trackers.
3. **Sorting** the jobs table by column, with `aria-sort`.
4. **Kanban view** of the pipeline, with a keyboard-accessible alternative to drag and drop.
5. **Screen reader pass** with NVDA and VoiceOver. Automated checks and keyboard tests cover a lot, but not everything.
6. **Front-end tests:** the Playwright flows used for this review could go into CI.
7. ~~`setup_jobtrack.py` still generates the v1 frontend; retire it or update it.~~ Done: the script was removed.
