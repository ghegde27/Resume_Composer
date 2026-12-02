# Backend and persistence

## `flask_impl/__init__.py`

The application factory is the composition root for Flask. It loads configuration, chooses PostgreSQL or standalone SQLite, registers the applicable blueprints, and configures Jinja view helpers. The PostgreSQL app uses the account attached to the request. The standalone app identifies its workspace by a browser cookie.

The request hook prepares the session, loads the authenticated account, enforces access rules, and checks CSRF for mutations. PostgreSQL workspace-changing form requests take a write lock. Health probes and signed payment notifications use dedicated paths. An after-request hook marks dynamic responses as non-cacheable.

| Route group | Implementation |
| --- | --- |
| Workspace and editor | Directory lists snapshots and checkpoints. Opening a blank resume creates a new catalog-backed draft. The guided flow applies selected sections and a layout. The editor validates and saves one step, then redirects based on the submitted action. |
| PDF import | Reads a bounded upload, parses it into a typed resume, saves it as a snapshot, and opens the contact step. Validation errors return to the directory with feedback. |
| Save and version actions | Creates a snapshot or updates a loaded one. Version actions load, select a default, or delete a workspace-scoped snapshot. |
| Preview and export | Both call `resume_html()` with the active draft. Preview returns HTML. Export passes the HTML to Chromium and sends an attachment. |
| Health and errors | Liveness responds without a database query, readiness checks PostgreSQL when configured, and HTTP errors are rendered through the workspace view contract. |

[Source](../flask_impl/__init__.py)

## `flask_impl/api.py`

`create_backend()` is the Gunicorn factory for the split service. Startup requires `DATABASE_URL`; it enables the structured view API before delegating to the main app factory. [Source](../flask_impl/api.py)

## `flask_impl/drafts.py`

`Draft` groups the resume payload, editor configuration, active snapshot reference, guided progress, and optional checkpoint ID. Restoration merges stored settings with the current catalog defaults, resolves legacy template labels and education fields, and replaces unavailable style choices with valid defaults. Loading a snapshot constructs a draft from the stored payload and configuration.

The connection adapter lets the same draft SQL run in SQLite and PostgreSQL. The PostgreSQL version reuses the request transaction and binds SQL parameters using psycopg. The SQLite version creates and closes a local connection for the operation and commits writes through its connection context.

| Operation | Implementation |
| --- | --- |
| `get_draft()` and `save_draft()` | Load or upsert the single active draft by workspace key. The request caches the loaded draft on Flask's `g`. |
| Formatting presets | List or look up names scoped to the workspace. A preset saves serialized styles and the active draft in one transaction. A duplicate name raises a validation error. |
| `save_for_later()` | Assigns or reuses a checkpoint ID, derives a label from the resume, and upserts the checkpoint and active draft together. |
| `finish_draft()` | Removes the checkpoint for the completed draft when one exists and saves the active draft with guided mode cleared. |
| Saved draft lookups | Lists checkpoint metadata in reverse save order and restores a checkpoint by workspace plus draft ID. |
| SQLite startup | Creates local draft and formatting tables, initializes the catalog and layouts, and seeds the local session secret. |

[Source](../flask_impl/drafts.py)

## `flask_impl/postgres.py`

`connect()` configures connection, statement, and lock timeouts and sets the session timezone to UTC. Startup obtains a transaction-scoped advisory lock before creating the schema and seed rows. `database()` lazily opens one connection per request. Successful POSTs commit, and a flagged rejected login commits its lockout update. Other responses roll back. Teardown closes the connection.

`lock_browser()` serializes workspace writes with an advisory lock derived from the workspace ID. The repository always scopes snapshot queries to that ID. `list_all()` selects summary metadata, while `get_by_id()` restores full JSON content and configuration. `save()` upserts profile metadata before inserting a snapshot. The first snapshot is the default, and explicit default changes clear the previous flag first. `update()` refreshes JSON and save time in place. `delete()` removes the selected snapshot. [Source](../flask_impl/postgres.py)

## `flask_impl/schema.sql`

The PostgreSQL DDL defines drafts, saved drafts, formatting presets, profiles, snapshots, users, auth sessions, and subscriptions. The profile and snapshot relationship uses a composite workspace-scoped foreign key. Unique indexes constrain formatting names and limit default snapshots to one per workspace. The authentication and billing tables reference user IDs. The two remaining tables are initialized by the catalog and rendering modules. [Source](../flask_impl/schema.sql) · [Full schema](../database.md)

## `flask_impl/identity.py`

`workspace_id()` centralizes the storage key. It returns the authenticated account's workspace ID in PostgreSQL mode and the browser session ID in SQLite mode. `account_email()` exposes the authenticated email for views. [Source](../flask_impl/identity.py)

## `flask_impl/auth.py`

The blueprint handles HTML sign-up, login, and logout, plus their JSON equivalents and a session-status endpoint. Sign-up validates and normalizes credentials, stores a password hash, and can claim the browser's existing workspace. Login checks the password hash, records consecutive failures under a row lock, and applies a temporary lockout when the threshold is reached.

A successful sign-in creates an expiring database session and rotates the browser session and CSRF token. The database stores a hash of the session token. `load_user()` resolves the token to the account, and sign-out deletes the token hash before clearing the browser session. [Source](../flask_impl/auth.py)

## `flask_impl/editor.py`

The module determines which editor steps are visible and validates template choices against the catalog. `update_editor()` handles each form shape. Contact updates normalize text and optionally replace or remove the photo. Skills split categories into badge lists. Experience reads repeated rows and combines validated dates with any retained legacy period. Education builds typed entries. Settings validate section flags, formatting choices, spacing, and colors before writing them to the draft.

Photo handling limits file size and pixel count, accepts PNG and JPEG input, and stores a resized JPEG data URL. Preview helpers validate stored photo URLs and restrict external contact links to HTTP(S). [Source](../flask_impl/editor.py)

## `flask_impl/catalog.py`

The Pydantic models define the editor catalog and line-height controls. The validator checks that keys match the supported editor fields, template IDs follow the expected format, CSS-facing values are constrained, and defaults are valid options. `get_catalog()` reads the singleton database row, compares its template IDs with stored layouts, and caches the validated result for the request. Missing or invalid configuration produces a service-unavailable response. The initializer inserts the seed only when the row is absent. [Source](../flask_impl/catalog.py)

## `flask_impl/editor_catalog_seed.json`

The bootstrap document provides ordered template and label mappings, historical template aliases, section and contact choices, typography and bullet options, spacing bounds, and default formatting. It is read during initialization to seed a missing catalog row. The template initializer also uses its template list to identify built-in layout files. Later editor requests use the database catalog. [Source](../flask_impl/editor_catalog_seed.json)

## `flask_impl/resume_templates.py`

The initializer creates a table for Jinja source and optional parent IDs. It seeds built-in layouts from the repository and strips the file-level inheritance directive from child rows, storing the parent in a separate column. Conflicts preserve existing content.

At render time a recursive query retrieves the chosen layout and its ancestors. The module validates the parent chain, rebuilds inheritance from the stored relationship, and passes plain rendering data to an autoescaping, sandboxed Jinja environment. The internal document wrapper adds shared resume presentation. Rendering failures produce a service-unavailable response. Template source remains administrator-managed. [Source](../flask_impl/resume_templates.py)

## `flask_impl/views.py`

`view_value()` recursively serializes Pydantic objects and collections. `render_view()` attaches authentication context and, for the directory and editor, the database catalog. The standalone app renders the requested page locally. In split mode it sends a JSON view envelope with a template name, context, notices, CSRF token, and originating endpoint. The frontend recognizes the envelope through the `X-Resume-View` header. [Source](../flask_impl/views.py)

## `flask_impl/billing.py`

The Premium routes create Razorpay subscriptions, reuse open checkout links, refresh subscription state, and submit cancellation requests for the account's stored subscription. Backend configuration supplies the plan and billing cycle count. Hosted checkout URLs are checked before redirecting. Cancellation can be scheduled at the end of a paid cycle.

The webhook verifies the HMAC signature over the raw body, looks up the provider subscription ID, locks its database record, and fetches current state from Razorpay. Paid-cycle tracking bounds access by the confirmed billing period and status. Refreshing current state also prevents an older notification from directly overwriting a newer state. Provider failures return an error and are eligible for webhook retry. [Source](../flask_impl/billing.py)

## `flask_impl/ai.py`

The suggestions endpoint checks the account's Premium entitlement and the backend's AI configuration. It validates the input kind and length, then asks the configured provider for structured JSON. Summary responses must be strings. Achievement responses must preserve the number of input bullets and return one line per suggestion. The endpoint returns suggestions to the browser and does not save them to the draft. [Source](../flask_impl/ai.py)

## `adapters/__init__.py`

An empty initializer identifies the package that contains PDF, AI, and SQLite integration code. It has no import-time setup. [Source](../adapters/__init__.py)

## `adapters/llm.py`

`ModelConfig` carries the provider, model, and API key as a Pydantic secret field. `complete_json()` sends chat-completion requests to the configured Groq or OpenAI endpoint. It bounds response reads, applies timeouts, refuses redirects, and parses both the provider envelope and its JSON message. HTTP, network, and decoding failures are translated into `LLMError`. The no-redirect handler is also reused by Razorpay. [Source](../adapters/llm.py)

## `adapters/parser.py`

`PDFResumeParser` validates file extension and the 5 MB limit, then extracts text with pypdf. Regular expressions and section headings locate contact details, summaries, categorized skills, experience entries, and education lines. It returns a `ResumePayload`. Extraction errors are translated into domain errors. The implementation is text-based, so import accuracy depends on the PDF's text layer and layout. [Source](../adapters/parser.py)

## `adapters/pdf_engine.py`

`HeadlessBrowserPDFRenderer` searches for supported Chromium installations and creates temporary input, output, and browser profile paths. It launches the browser in headless print mode, bounds the subprocess runtime, and returns the produced PDF bytes. The temporary directory context cleans up the generated files. Missing browser binaries and print failures surface to the export route. [Source](../adapters/pdf_engine.py)

## `adapters/repository.py`

`SQLiteResumeRepository` initializes the standalone profiles and snapshot tables and adds the legacy default column when it is absent. It reads saved metadata or full snapshots, serializes payloads and settings as JSON text, and handles profile upserts, version updates, default selection, and deletion. It provides the standalone equivalent of the PostgreSQL snapshot repository using SQLite connections. [Source](../adapters/repository.py)

## `core/__init__.py`

An empty package initializer for the domain exceptions. Importing the package does not configure the application. [Source](../core/__init__.py)

## `core/exceptions.py`

Defines the common `ResumeStudioException` base class and concrete errors for upload limits, unsupported file types, PDF extraction failures, and missing Chromium binaries. Routes use the shared base class to handle expected adapter failures. [Source](../core/exceptions.py)

## `domain/__init__.py`

An empty initializer for the typed data-model package. [Source](../domain/__init__.py)

## `domain/models.py`

Pydantic models define resume content, editor settings, and saved-version metadata. `ContactInfo`, `SkillCategory`, `ExperienceItem`, and `EducationItem` form the structured payload. `ResumePayload` owns the content sections and accepts the legacy education key. `StyleConfig` stores typography and colors, `UIConfig` adds the template and section flags, and `FormattingTemplate` names reusable styles. `ResumeSnapshotMetadata` is the compact directory representation used by both repositories. [Source](../domain/models.py)
