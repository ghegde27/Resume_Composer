"""Integration checks for the frontend HTTP boundary and PostgreSQL persistence."""

import hmac
import json
import os
import re
import unittest
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from time import time
from unittest.mock import patch
from uuid import uuid4

from pypdf import PdfReader
from werkzeug.serving import make_server

from flask_impl import create_app as create_backend
from frontend import URLS, create_app as create_frontend


@unittest.skipUnless(os.environ.get("TEST_DATABASE_URL"), "Set TEST_DATABASE_URL to a disposable PostgreSQL database.")
class SplitStackTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        backend = create_backend({
            "VIEW_API": True,
            "DATABASE_URL": os.environ["TEST_DATABASE_URL"],
            "SECRET_KEY": "split-stack-integration-test",
            "RAZORPAY_KEY_ID": "rzp_test_example",
            "RAZORPAY_KEY_SECRET": "test-key-secret",
            "RAZORPAY_WEBHOOK_SECRET": "razorpay-integration",
            "RAZORPAY_PREMIUM_PLAN_ID": "plan_Premium",
            "RAZORPAY_TOTAL_COUNT": "12",
            "RESUME_AI_PROVIDER": "openai",
            "RESUME_AI_MODEL": "configured-model",
            "RESUME_AI_API_KEY": "backend-key",

        })
        cls.backend = backend
        server = make_server("127.0.0.1", 0, backend, threaded=True)
        cls.addClassCleanup(server.server_close)
        executor = ThreadPoolExecutor(max_workers=1)
        executor.submit(server.serve_forever)
        cls.addClassCleanup(executor.shutdown)
        cls.addClassCleanup(server.shutdown)
        cls.frontend = create_frontend({"BACKEND_URL": f"http://127.0.0.1:{server.server_port}"})

    def sign_up(self, client=None, email=None):
        client = client or self.frontend.test_client()
        email = email or f"{uuid4().hex}@example.com"
        page = client.get("/signup")
        self.assertIn(b"Create an account", page.data)
        token = re.search(rb'name="csrf_token" value="([^"]+)"', page.data)[1].decode()
        response = client.post("/signup", data={
            "email": email, "password": "integration-password", "csrf_token": token,
        })
        self.assertEqual(response.status_code, 303)
        return client

    def test_frontend_route_contract(self):
        view = self.backend.test_client().get("/login")
        self.assertEqual(view.headers["X-Resume-View"], "1")
        self.assertEqual(view.json["view"], "account")
        self.assertIn("csrf_token", view.json)
        for endpoint, path in URLS.items():
            with self.subTest(endpoint=endpoint):
                self.assertIn(path, [rule.rule for rule in self.backend.url_map.iter_rules(endpoint)])

    def test_workspace_drafts_versions_and_template_rendering(self):
        client = self.sign_up()
        directory = client.get("/")
        self.assertEqual(directory.status_code, 200)
        self.assertIn(b"Resume workspace", directory.data)
        token = re.search(rb'name="csrf_token" value="([^"]+)"', directory.data)[1].decode()

        def submit(path, **fields):
            response = client.post(path, data={"csrf_token": token, **fields})
            self.assertEqual(response.status_code, 302, response.get_data(as_text=True))
            return response

        submit("/new", template="template_executive_navy.html", show_experience="on", show_summary="on")
        navy = client.get("/preview").data
        submit("/edit/contact", name="Integration Candidate", target_step="switch-template",
               preview_template="template_modern_split.html")
        modern = client.get("/preview").data
        self.assertNotIn(b'class="split-layout"', navy)
        self.assertIn(b'class="split-layout"', modern)
        self.assertIn(b"Integration Candidate", modern)

        submit("/edit/contact", name="Integration Candidate", target_step="save-draft")
        settings = client.get("/edit/settings")
        self.assertEqual(settings.status_code, 200)
        self.assertIn(b'name="show_experience" checked', settings.data)
        directory = client.get("/")
        self.assertIn(b"Continue editing Integration Candidate", directory.data)
        draft_id = re.search(rb'/drafts/([^/]+)/continue', directory.data)[1].decode()
        submit("/drafts/" + draft_id + "/continue")
        submit("/store", action="save", profile_name="Integration Profile", version_tag="Interview")
        directory = client.get("/")
        self.assertIn(b"Integration Profile", directory.data)
        snapshot_id = re.search(rb'/versions/(\d+)/load', directory.data)[1].decode()

        other_client = self.sign_up()
        other = other_client.get("/")
        other_token = re.search(rb'name="csrf_token" value="([^"]+)"', other.data)[1].decode()
        self.assertNotIn(b"Integration Profile", other.data)
        self.assertEqual(other_client.post(
            f"/versions/{snapshot_id}/load", data={"csrf_token": other_token},
        ).status_code, 404)
        self.assertEqual(client.post("/open-editor").status_code, 400)

        submit("/open-editor")
        submit(f"/versions/{snapshot_id}/load")
        self.assertIn(b'class="split-layout"', client.get("/preview").data)
        self.assertIn(b'value="Integration Candidate"', client.get("/edit/contact").data)
        if os.environ.get("TEST_RESUME_PDF") == "1":
            pdf = client.get("/resume.pdf")
            self.assertEqual(pdf.status_code, 200)
            self.assertTrue(pdf.data.startswith(b"%PDF"))
            self.assertIn("attachment", pdf.headers["Content-Disposition"])
            pages = PdfReader(BytesIO(pdf.data)).pages
            self.assertIn("Integration Candidate", "".join(page.extract_text() for page in pages))

        submit(f"/versions/{snapshot_id}/delete")
        self.assertIn(b"No saved resumes yet.", client.get("/").data)

    def test_editor_catalog_changes_apply_on_the_next_request(self):
        from flask_impl.postgres import connect

        dsn = os.environ["TEST_DATABASE_URL"]

        def store_catalog(settings):
            with connect(dsn) as connection:
                connection.execute("UPDATE editor_catalog SET settings = %s WHERE id = 1", (settings,))

        client = self.sign_up()
        with connect(dsn) as connection:
            original = connection.execute("SELECT settings FROM editor_catalog WHERE id = 1").fetchone()[0]
        self.addCleanup(store_catalog, original)
        catalog = json.loads(original)
        catalog["templates"]["template_modern_split.html"] = "Database split template"
        catalog["default_template"] = "template_modern_split.html"
        catalog["contact_fields"]["name"] = "Database contact label"
        catalog["fonts"].append("Source Sans 3")
        catalog["defaults"]["styles"]["font_family"] = "Source Sans 3"
        catalog["defaults"]["show_summary"] = False
        catalog["heading_weights"]["600"] = "Semibold"
        store_catalog(json.dumps(catalog))

        directory = client.get("/")
        self.assertIn(b'option value="template_modern_split.html" selected', directory.data)
        self.assertIn(b"Database split template", directory.data)
        self.assertIn(b'name="show_summary">', directory.data)
        self.assertIn(b"Database contact label", client.get("/edit/contact").data)
        preview = client.get("/preview")
        self.assertIn(b'class="split-layout"', preview.data)
        self.assertIn(b"--font-main: 'Source Sans 3'", preview.data)
        settings = client.get("/edit/settings")
        self.assertIn(b'<option selected>Source Sans 3</option>', settings.data)
        self.assertIn(b'<option value="600">Semibold</option>', settings.data)

        token = client.get("/api/auth/session").json["csrf_token"]
        response = client.post("/edit/settings", data={
            "csrf_token": token, "template": "template_modern_split.html", "font_family": "Source Sans 3",
            "base_font_size": "8.8pt", "line_height": "1.45", "font_weight_headings": "600",
            "text_color": "#123456", "heading_color": "#234567", "accent_color": "#345678",
        })
        self.assertEqual(response.status_code, 302)
        self.assertIn(b"--heading-weight: 600", client.get("/preview").data)

    def test_preview_reads_base_and_layout_from_postgres(self):
        from flask_impl.postgres import connect

        dsn = os.environ["TEST_DATABASE_URL"]
        with connect(dsn) as connection:
            original = connection.execute(
                "SELECT template_id, template, base_template_id FROM resume_templates "
                "WHERE template_id IN ('base.html', 'template_executive_portfolio.html')"
            ).fetchall()
        self.assertEqual(len(original), 2)

        def restore_templates():
            with connect(dsn) as connection:
                connection.cursor().executemany(
                    "UPDATE resume_templates SET template = %s, base_template_id = %s WHERE template_id = %s",
                    [(source, base, name) for name, source, base in original],
                )

        self.addCleanup(restore_templates)
        with connect(dsn) as connection:
            with connection.cursor() as cursor:
                cursor.execute("UPDATE resume_templates SET template = %s WHERE template_id = 'base.html'",
                               ('<main data-origin="postgres">{% block content %}{% endblock %}</main>',))
                cursor.execute("UPDATE resume_templates SET template = %s "
                               "WHERE template_id = 'template_executive_portfolio.html'",
                               ("{% block content %}Stored layout source{% endblock %}",))
        client = self.sign_up()
        preview = client.get("/preview")
        self.assertEqual(preview.status_code, 200)
        self.assertIn(b'<main data-origin="postgres">Stored layout source</main>', preview.data)

    def test_formatting_presets_reopen_by_case_insensitive_name(self):
        client = self.sign_up()
        settings = client.get("/edit/settings")
        token = re.search(rb'name="csrf_token" value="([^"]+)"', settings.data)[1].decode()
        style = {
            "csrf_token": token, "target_step": "save-formatting", "formatting_name": "Interview Style",
            "template": "template_executive_portfolio.html", "font_family": "Inter", "base_font_size": "8.8pt",
            "line_height": "1.45", "text_color": "#123456", "heading_color": "#234567", "accent_color": "#345678",
        }
        self.assertEqual(client.post("/edit/settings", data=style).status_code, 302)
        self.assertEqual(client.post(
            "/edit/settings", data={**style, "formatting_name": "interview style"},
        ).status_code, 200)
        self.assertEqual(client.post("/open-editor", data={"csrf_token": token}).status_code, 302)
        self.assertEqual(client.post("/edit/settings", data={
            "csrf_token": token, "target_step": "load-formatting", "formatting_template": "INTERVIEW STYLE",
        }).status_code, 302)
        self.assertIn(b"--color-text: #123456", client.get("/preview").data)

    def test_premium_checkout_webhooks_and_ai_access(self):
        client = self.sign_up()
        csrf = client.get("/api/auth/session").json["csrf_token"]
        self.assertEqual(client.get("/settings/ai").status_code, 404)
        plan = client.get("/premium")
        self.assertIn(b"Subscribe to Premium", plan.data)
        self.assertNotIn(b"backend-key", plan.data)
        self.assertNotIn(b"data-suggest>", client.get("/edit/contact").data)
        suggestion = {"csrf_token": csrf, "kind": "summary", "text": "Original summary"}
        self.assertEqual(client.post("/ai/suggestions", data=suggestion).status_code, 403)

        subscription_id = "sub_" + uuid4().hex
        subscription = {
            "id": subscription_id, "plan_id": "plan_Premium", "status": "created",
            "short_url": "https://rzp.io/rzp/example", "paid_count": 0, "total_count": 12,
        }
        webhook_client = self.frontend.test_client()

        def webhook(event_type, valid=True):
            body = json.dumps({
                "event": event_type, "payload": {"subscription": {"entity": {"id": subscription_id}}},
            })
            digest = hmac.digest(b"razorpay-integration", body.encode(), "sha256").hex()
            return webhook_client.post("/billing/razorpay/webhook", data=body, content_type="application/json",
                                       headers={"X-Razorpay-Signature": digest if valid else "invalid"})

        with patch("flask_impl.billing.razorpay_request", side_effect=lambda *_: subscription.copy()) as billing, patch(
            "flask_impl.ai.complete_json", return_value={"summary": "Rewritten summary"},
        ) as complete:
            for _ in range(2):
                result = client.post("/premium/checkout", data={"csrf_token": csrf})
                self.assertEqual(result.headers["Location"], subscription["short_url"])
            calls = [call for call in billing.call_args_list if call.args[0] == "subscriptions"]
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0].args[1]["plan_id"], "plan_Premium")
            self.assertEqual(calls[0].args[1]["total_count"], 12)
            self.assertIn(b"Complete checkout in Razorpay", client.get("/premium").data)
            self.assertEqual(client.post("/ai/suggestions", data=suggestion).status_code, 403)

            subscription.update(status="active", current_end=int(time()) + 3600)
            self.assertEqual(webhook("subscription.activated").status_code, 204)
            self.assertEqual(client.post("/ai/suggestions", data=suggestion).status_code, 403)
            subscription["paid_count"] = 1
            self.assertEqual(webhook("subscription.charged", valid=False).status_code, 400)
            self.assertEqual(client.post("/ai/suggestions", data=suggestion).status_code, 403)
            self.assertEqual(webhook("subscription.charged").status_code, 204)
            self.assertIn(b"data-suggest>", client.get("/edit/contact").data)
            self.assertEqual(client.post("/ai/suggestions", data=suggestion).json,
                             {"suggestion": "Rewritten summary"})
            self.assertEqual(complete.call_args.args[0].api_key.get_secret_value(), "backend-key")
            other = self.sign_up()
            other_csrf = other.get("/api/auth/session").json["csrf_token"]
            self.assertEqual(other.post("/ai/suggestions", data={**suggestion, "csrf_token": other_csrf}).status_code, 403)

            self.assertEqual(client.post("/premium/cancel", data={"csrf_token": csrf}).status_code, 303)
            billing.assert_called_with(f"subscriptions/{subscription_id}/cancel", {"cancel_at_cycle_end": True})
            self.assertEqual(client.post("/ai/suggestions", data=suggestion).status_code, 200)
            subscription["status"] = "cancelled"
            self.assertEqual(webhook("subscription.cancelled").status_code, 204)
            self.assertEqual(webhook("subscription.charged").status_code, 204)
            self.assertEqual(client.post("/ai/suggestions", data=suggestion).status_code, 403)

    def test_auth_api_workspace_follows_account_and_logout_revokes_session(self):
        client = self.frontend.test_client()
        self.assertEqual(client.get("/preview").headers["Location"], "/login")
        self.assertEqual(client.get("/resume.pdf").status_code, 303)
        self.assertEqual(client.post("/store", json={}).status_code, 401)
        self.assertEqual(client.post("/api/auth/signup", json={}).status_code, 400)
        email = f"{uuid4().hex}@example.com"
        self.sign_up(client, email.upper())
        signed_in = client.get("/api/auth/session").json
        self.assertEqual(signed_in["user"]["email"], email)
        client.post("/edit/contact", data={
            "csrf_token": signed_in["csrf_token"], "name": "Account-specific candidate",
            "target_step": "contact",
        })
        old_cookie = client.get_cookie("resume_flask_session").value
        logout = client.post("/api/auth/logout", json={}, headers={"X-CSRF-Token": signed_in["csrf_token"]})
        self.assertIsNone(logout.json["user"])
        replay = self.frontend.test_client()
        replay.set_cookie("resume_flask_session", old_cookie)
        self.assertEqual(replay.get("/").status_code, 303)
        second_browser = self.frontend.test_client()
        csrf = second_browser.get("/api/auth/session").json["csrf_token"]
        headers = {"X-CSRF-Token": csrf}
        self.assertEqual(second_browser.post("/api/auth/login", json={
            "email": email, "password": "wrong-password",
        }, headers=headers).status_code, 401)
        response = second_browser.post("/api/auth/login", json={
            "email": email, "password": "integration-password",
        }, headers=headers)
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(response.json["csrf_token"], csrf)
        self.assertIn(b"Account-specific candidate", second_browser.get("/preview").data)

    def test_signup_claims_existing_browser_workspace(self):
        from flask_impl.drafts import Draft
        from flask_impl.postgres import connect

        client = self.frontend.test_client()
        csrf = client.get("/api/auth/session").json["csrf_token"]
        cookie = client.get_cookie("resume_flask_session").value
        serializer = self.backend.session_interface.get_signing_serializer(self.backend)
        browser_id = serializer.loads(cookie)["browser_id"]
        draft = Draft()
        draft.payload.header.name = "Existing browser workspace"
        with connect(os.environ["TEST_DATABASE_URL"]) as connection:
            connection.execute("INSERT INTO drafts (browser_id, content) VALUES (%s, %s)",
                               (browser_id, draft.model_dump_json()))

        email = f"{uuid4().hex}@example.com"
        response = client.post("/api/auth/signup", json={"email": email, "password": "integration-password"},
                               headers={"X-CSRF-Token": csrf})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json["user"], {"email": email})
        self.assertIn(b"Existing browser workspace", client.get("/preview").data)

        other = self.frontend.test_client()
        other.set_cookie("resume_flask_session", cookie)
        self.assertEqual(other.get("/preview").status_code, 303)
        response = other.post("/api/auth/signup", json={"email": email, "password": "integration-password"},
                              headers={"X-CSRF-Token": csrf})
        self.assertEqual(response.status_code, 409)
