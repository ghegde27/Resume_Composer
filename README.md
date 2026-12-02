# Resume Composer

The frontend serves the workspace, editor, and Premium plan. It forwards browser requests to a private Flask backend, which handles validation, PDF import, and PostgreSQL persistence. The backend renders the selected resume template for both preview and PDF export.

See the [database schema](database.md) for the PostgreSQL and standalone SQLite tables. The [implementation guide](design_doc/README.md) describes each project file.

## Accounts

Sign up with an email address and a password of 12 to 128 characters. After signing in, you can access your drafts, resume versions, and formatting presets from another browser. The backend hashes passwords, stores expiring sessions in PostgreSQL, and revokes the current session on sign-out. Keep the same Flask secret across replicas and restarts.

When you sign up from a browser with an existing PostgreSQL workspace, the account keeps that workspace if its original session cookie is still valid. The standalone SQLite app uses its existing local workflow.

### Authentication API

Keep the session cookie returned by the API. First call `GET /api/auth/session` to retrieve the current user and a CSRF token. For each POST, send JSON with `Content-Type: application/json` and the token in `X-CSRF-Token`. Successful authentication and sign-out responses return a fresh CSRF token.

| Method and path | JSON body | Success |
| --- | --- | --- |
| `GET /api/auth/session` | | `200` with `user` and `csrf_token`. `user` is null before sign-in. |
| `POST /api/auth/signup` | `{"email":"name@example.com","password":"your-password"}` | `201` with the signed-in user and a CSRF token |
| `POST /api/auth/login` | `{"email":"name@example.com","password":"your-password"}` | `200` with the signed-in user and a CSRF token |
| `POST /api/auth/logout` | `{}` | `200` with a null user and a CSRF token |

A bad sign-in returns `401`. Invalid sign-up details return `400`, and registration conflicts return `409`.

## Run with Docker Compose

From the repository root, generate local credentials once and keep the resulting `.env` for subsequent runs.

```sh
if [ ! -f .env ]; then
  ( umask 077
    printf 'RESUME_POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 24)"
    printf 'RESUME_FLASK_SECRET=%s\n' "$(openssl rand -hex 32)"
  ) > .env
fi
docker compose up --build -d --wait
```

Open **http://127.0.0.1:8000**. PostgreSQL data lives in the Compose named volume. `docker compose down` stops the stack and retains the data. Use browser tools or `docker compose logs frontend backend` to troubleshoot requests.

## Deploy to Kubernetes

With Docker Desktop running and Kubernetes enabled, run this from the repository root.

```sh
./deploy/deploy.sh
```

The script builds and loads both images, creates the namespace and secret on the first run, and waits for PostgreSQL and both application deployments. Repeat runs retain the credentials and PostgreSQL volume. The script prints the port-forward command for opening the frontend at **http://localhost:8000**.

For another cluster, set its kubeconfig context and image registry. The script pushes both images using your Docker registry credentials. The cluster needs permission to pull those images and a default StorageClass for PostgreSQL.

```sh
KUBE_CONTEXT=my-cluster REGISTRY=registry.example.com/my-team IMAGE_PLATFORM=linux/amd64 ./deploy/deploy.sh
```

Set `IMAGE_PLATFORM` when the deployment nodes use a different architecture from your build host. For public access, route your HTTPS ingress or gateway to the frontend service on port 8000. The backend and database use internal services.

## Configure Premium

Premium uses Razorpay Subscriptions and Razorpay-hosted checkout. Create a recurring Plan in Razorpay test mode. The plan sets the amount, currency, and billing interval. Set the total number of billing cycles through `RAZORPAY_TOTAL_COUNT`.

Set these values in a private environment file for the backend:

```dotenv
RAZORPAY_KEY_ID=rzp_test_...
RAZORPAY_KEY_SECRET=your-razorpay-api-key-secret
RAZORPAY_WEBHOOK_SECRET=your-razorpay-webhook-signing-secret
RAZORPAY_PREMIUM_PLAN_ID=plan_...
RAZORPAY_TOTAL_COUNT=12
RESUME_AI_PROVIDER=openai
RESUME_AI_MODEL=your-model-id
RESUME_AI_API_KEY=your-provider-api-key
```

Add the values to `.env` for Docker Compose. For Kubernetes, use a separate file such as `premium.env` and run:

```sh
RESUME_PREMIUM_ENV_FILE=./premium.env ./deploy/deploy.sh
```

In Razorpay, register `https://your-app.example.com/billing/razorpay/webhook`. Enable the `subscription.authenticated`, `subscription.activated`, `subscription.charged`, `subscription.completed`, `subscription.updated`, `subscription.pending`, `subscription.halted`, `subscription.cancelled`, `subscription.paused`, and `subscription.resumed` events. For local testing, forward the public HTTPS webhook endpoint to the frontend. [Razorpay subscription webhooks](https://razorpay.com/docs/webhooks/subscriptions/)

Customers return to the Premium page after checkout to check payment status. The app verifies payment with Razorpay before granting AI access. Customers can cancel from the Premium page. A paid, active subscription can be scheduled to end at the close of its current cycle. [Razorpay cancellation API](https://razorpay.com/docs/api/payments/subscriptions/cancel-subscription/)

Existing subscriptions from a previous payment provider require a separate migration.

The selected summary or achievements text is sent to the configured AI provider when a Premium user requests a suggestion. Without billing and AI configuration, checkout is unavailable and the free editor still works.

## Editor catalog

PostgreSQL stores the editor catalog in `editor_catalog.settings` at `id = 1`. The row contains the template names and aliases, the default layout, section and contact labels, formatting choices, and default styles. The backend reads the row on each editor request and uses it to validate edits, render resumes, and supply options to the frontend.

```sql
SELECT settings FROM editor_catalog WHERE id = 1;
```

Update the row with valid JSON to change the options. Changes apply on the next editor request. Keep the default template and styles in their corresponding option lists, and reference template IDs in `resume_templates`. Startup seeds a missing row from `flask_impl/editor_catalog_seed.json` and preserves edits to an existing row. The standalone Flask app stores the same catalog in its SQLite draft database.

## Resume template storage

The `resume_templates` table stores each resume layout and its inheritance relationship.

| Column | Contents |
| --- | --- |
| `template_id` | Stable ID saved on resumes and referenced by the editor catalog |
| `template` | Jinja template source |
| `base_template_id` | Optional ID of a parent template in the same table |

```sql
SELECT template_id, base_template_id FROM resume_templates ORDER BY template_id;
```

Startup seeds `base.html` and the four built-in layouts from the repository. Existing rows retain their stored content. Preview and PDF export read the template and its ancestors from the database. For child layouts, set `base_template_id` and write the Jinja blocks in `template`. The renderer adds the inheritance directive automatically. To expose a new layout in the editor, add its ID and display name to the catalog. Treat template editing as an administrator capability because stored templates can include HTML and CSS.

## Run integration checks

Install the backend requirements and point the tests at a disposable PostgreSQL database. The checks exercise the frontend over an HTTP connection to the backend. Set `TEST_RESUME_PDF=1` to include PDF export using local Chrome or Chromium.

```sh
python -m pip install -r flask_impl/requirements.txt
TEST_DATABASE_URL=postgresql://resume:password@127.0.0.1:5432/resume_test \
  python -m unittest discover -s tests -v
```

The [standalone Flask launch](flask_impl/README.md) remains available for existing local SQLite data. The split deployment starts with its own PostgreSQL database.
