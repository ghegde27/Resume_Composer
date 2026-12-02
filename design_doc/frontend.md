# Frontend and templates

## `frontend/__init__.py`

The Flask frontend serves static resources and forwards application GET and POST requests to the configured backend HTTP origin. Its build-only route map lets Jinja generate backend-owned application paths. The gateway forwards cookies, content type, CSRF and payment signature headers, and request bodies. It preserves backend redirects, file-download headers, and cookie updates.

When the backend marks a response with `X-Resume-View`, the gateway checks the view name against an allowlist and renders the JSON context into HTML. Raw previews, PDF downloads, and API responses pass through. The frontend also handles upload size errors, upstream connection failures, and its own health route. [Source](../frontend/__init__.py)

## `frontend/static/editor.js`

Delegated click handlers add and remove repeated form rows using native HTML templates and return focus to the relevant control. A submit handler uses each form's `data-confirm` message for actions that require confirmation. A date input handler keeps the end date's minimum in sync with its start date.

The AI widget sends the chosen field and CSRF token to the suggestions endpoint. It displays pending or error state and lets the user accept, edit, or discard a suggestion. The original value is checked again before accepting to protect edits made while the request was in progress. Accepting only updates the form. The next editor submission saves the value. [Source](../frontend/static/editor.js)

## `frontend/static/studio.css`

The stylesheet defines the application's palette, type, form controls, buttons, navigation, workspace tables, notices, and editor layout. The preview panel stays alongside the editor on wider screens and moves into the page flow on smaller screens. Breakpoints also change navigation wrapping and form column counts. Focus and skip-link styles support keyboard navigation. [Source](../frontend/static/studio.css)

## `frontend/templates/shell.html`

The common page shell loads the stylesheet and editor script, sets the document title, and provides a skip link. It selects account or workspace navigation based on authentication state and includes a CSRF-protected sign-out form. It renders notices from the backend view context or from local Flask flashes in standalone mode. [Source](../frontend/templates/shell.html)

## `frontend/templates/account.html`

A shared account view renders either sign-up or sign-in. It switches the form action, headings, password autocomplete, and sign-up length hints according to mode. Validation errors appear inline, and the email can be redisplayed after an error. [Source](../frontend/templates/account.html)

## `frontend/templates/directory.html`

The workspace landing page renders start-new and PDF-import forms, lists saved drafts, and displays saved resume versions. It uses the current editor catalog for layout and section choices. Its forms carry CSRF tokens and call backend actions to continue, load, update, or delete items. [Source](../frontend/templates/directory.html)

## `frontend/templates/editor.html`

The editor renders a step-specific form and supplies step navigation, save actions, layout controls, and a sandboxed preview frame. The settings step gets typography and formatting choices from the catalog and lists saved formatting presets. The preview and download controls submit the active form so the backend can apply the latest values before switching or exporting. [Source](../frontend/templates/editor.html)

## `frontend/templates/fields.html`

Jinja macros create CSRF inputs, labeled fields, textarea controls, checkboxes, layout selectors, and repeated field groups. Skill, experience, and education rows emit names that match the backend's multi-value form parser. The suggestion macro only displays AI controls when the backend marks them available. [Source](../frontend/templates/fields.html)

## `frontend/templates/error.html`

Extends the shared shell to display a server-supplied error message and a route back to the workspace. It is used for handled backend errors and gateway-level failures. [Source](../frontend/templates/error.html)

## `frontend/templates/premium.html`

Shows plan and payment status. Backend flags control whether users can open hosted checkout, refresh status, or request cancellation. Each mutation uses a CSRF-protected POST. Checkout opens in a separate tab so users can return to the plan page to check the result. [Source](../frontend/templates/premium.html)

## `shared/experience.py`

`experience_dates()` converts a stored employment period into a start date, end date, and legacy text fallback. It recognizes date ranges, current employment, and end-date-only periods. If either date is invalid or the format cannot be split, the original string is retained for later form submission. Both Jinja environments use this helper. [Source](../shared/experience.py)

## `flask_impl/templates/resume_document.html`

The internal document wrapper extends the layout selected by the backend. Its style block adds editor-controlled typography, configurable bullet markers, and screen-only preview padding. Its header block conditionally renders contact details, photo, and validated links, with a variant for the executive layouts. The wrapper is used by both preview and Chromium export. [Source](../flask_impl/templates/resume_document.html)

## `templates/base.html`

The root resume template defines the document structure, print dimensions, CSS variables, font loading, and Jinja blocks for title, page margins, styles, header, and body. The default body renders enabled resume sections. Startup imports this file into the database as the parent of the built-in layouts. [Source](../templates/base.html)

## `templates/template_executive_navy.html`

Extends the base content with navy header styling, accented section headings, skills badges, compact experience entries, and a two-column credential grid. Its repository source seeds the layout row if the database does not already contain the template ID. [Source](../templates/template_executive_navy.html)

## `templates/template_executive_portfolio.html`

Defines an executive layout with a gradient header, accented headings, wrapping skill badges, experience rows, and a credential grid. Its ID is the default in the editor catalog seed. [Source](../templates/template_executive_portfolio.html)

## `templates/template_minimal_swiss.html`

Overrides the page margins and applies restrained typography, horizontal rules, compact lists, and stacked credentials. It retains the inherited body and is intended for a simpler single-column presentation. [Source](../templates/template_minimal_swiss.html)

## `templates/template_modern_split.html`

Overrides the base body with a two-column layout. Skills and education render in the sidebar, while the summary and experience use the main column. It defines its own grid, spacing, and list styles and inherits the shared document structure. [Source](../templates/template_modern_split.html)
