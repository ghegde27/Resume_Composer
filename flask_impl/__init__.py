import os
import secrets
from hmac import compare_digest
from io import BytesIO
from pathlib import Path

from flask import (
    Flask, abort, flash, redirect, render_template, request, send_file, session, url_for,
)
from jinja2 import ChoiceLoader, FileSystemLoader
from werkzeug.utils import secure_filename

from adapters.parser import MAX_FILE_SIZE_BYTES, PDFResumeParser
from adapters.pdf_engine import HeadlessBrowserPDFRenderer
from adapters.repository import SQLiteResumeRepository
from core.exceptions import ResumeStudioException
from domain.models import FormattingTemplate, StyleConfig, UIConfig
from flask_impl.ai import ai
from flask_impl.drafts import (
    Draft, finish_draft, get_draft, get_saved_draft, init_drafts, list_saved_drafts, save_draft, save_for_later,
    get_formatting_template, list_formatting_templates, save_formatting_template,
)
from flask_impl.editor import (
    BULLET_STYLES, COLORS, CONTACT_FIELDS, CONTACT_OPTIONS, FONTS, FONT_SIZES, HEADING_WEIGHTS, SECTIONS, TEMPLATES,
    editor_steps, experience_dates, safe_link, safe_photo, template_choice, template_label, update_editor,
)

ROOT = Path(__file__).resolve().parent.parent


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("RESUME_FLASK_SECRET"),
        DATABASE=os.environ.get("RESUME_DATABASE") or ROOT / "resumes.db",
        DRAFT_DATABASE=Path(app.instance_path) / "flask-drafts.sqlite3",
        MAX_CONTENT_LENGTH=6 * 1024 * 1024,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_NAME="resume_flask_session",
    )
    if test_config:
        app.config.update(test_config)

    Path(app.config["DRAFT_DATABASE"]).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    local_secret = init_drafts(app.config["DRAFT_DATABASE"])
    if not app.config["SECRET_KEY"]:
        app.config["SECRET_KEY"] = local_secret
    app.register_blueprint(ai)
    repository = SQLiteResumeRepository(app.config["DATABASE"])
    parser = PDFResumeParser()
    renderer = HeadlessBrowserPDFRenderer()
    app.jinja_env.loader = ChoiceLoader([
        app.jinja_env.loader,
        FileSystemLoader(ROOT / "templates"),
    ])
    app.jinja_env.globals.update(
        templates=TEMPLATES, sections=SECTIONS, contact_fields=CONTACT_FIELDS,
        contact_options=CONTACT_OPTIONS, fonts=FONTS, font_sizes=FONT_SIZES, colors=COLORS,
        bullet_styles=BULLET_STYLES,
        csrf_token=lambda: session["csrf_token"], experience_dates=experience_dates, template_label=template_label,
    )

    @app.before_request
    def prepare_session():
        if request.endpoint == "static":
            return
        if "browser_id" not in session:
            session["browser_id"] = secrets.token_urlsafe(32)
            session["csrf_token"] = secrets.token_urlsafe(32)
        if not session.permanent:
            session.permanent = True
        if request.method == "POST":
            submitted = request.form.get("csrf_token", "")
            if not compare_digest(submitted.encode("utf-8"), session["csrf_token"].encode("ascii")):
                abort(400, "This form has expired. Reload the page and try again.")

    @app.after_request
    def prevent_private_caching(response):
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/")
    def directory():
        draft = get_draft()
        snapshots = repository.list_all()
        active = next((row for row in snapshots if row.snapshot_id == draft.snapshot_id), None)
        has_draft_content = draft.payload != Draft().payload
        checkpoint = get_saved_draft(draft.saved_draft_id) if draft.saved_draft_id else None
        return render_template(
            "directory.html", draft=draft, snapshots=snapshots, active=active,
            has_draft_content=has_draft_content, saved_drafts=list_saved_drafts(),
            has_unsaved_draft=has_draft_content and draft != checkpoint,
        )

    @app.get("/editor")
    def active_editor():
        return redirect(url_for("edit", step=get_draft().editor_step))

    @app.post("/drafts/<draft_id>/continue")
    def continue_draft(draft_id):
        draft = get_saved_draft(draft_id)
        if draft is None:
            abort(404, "This draft is unavailable.")
        active = get_draft()
        if active.saved_draft_id == draft_id:
            draft = active
        else:
            save_draft(draft)
        return redirect(url_for("edit", step=draft.editor_step))

    @app.post("/open-editor")
    def open_editor():
        save_draft(Draft())
        return redirect(url_for("edit", step="contact"))

    @app.post("/new")
    def new_resume():
        try:
            config = UIConfig(
                template=template_choice(request.form),
                **{key: key in request.form for key in SECTIONS},
            )
        except ValueError as error:
            flash(str(error), "error")
            return redirect(url_for("directory"))
        save_draft(Draft(config=config, guided=True))
        return redirect(url_for("edit", step="contact"))

    @app.post("/import")
    def import_resume():
        upload = request.files.get("resume")
        if not upload or not upload.filename:
            flash("Choose a PDF resume.", "error")
            return redirect(url_for("directory"))
        filename = Path(upload.filename).name
        try:
            payload = parser.parse(upload.stream.read(MAX_FILE_SIZE_BYTES + 1), filename)
        except ResumeStudioException as error:
            flash(str(error), "error")
            return redirect(url_for("directory"))
        draft = Draft(
            payload=payload, config=get_draft().config, profile_name=Path(filename).stem,
            version_tag="Imported from PDF",
        )
        draft.snapshot_id = repository.save(
            draft.profile_name, draft.payload, draft.config, draft.version_tag, True
        )
        save_draft(draft)
        flash("PDF imported and saved locally.")
        return redirect(url_for("edit", step="contact"))

    @app.route("/edit/<step>", methods=["GET", "POST"])
    def edit(step):
        draft = get_draft()
        steps = editor_steps(draft.config)
        if step not in steps and step != "settings":
            return redirect(url_for("edit", step="contact"))
        if request.method == "POST":
            target = request.form.get("target_step", step)
            try:
                if step == "settings" and target == "load-formatting":
                    preset = get_formatting_template(request.form.get("formatting_template", ""))
                    if preset is None:
                        raise ValueError("Choose a saved formatting template.")
                    draft.config.styles = preset.styles
                    draft.editor_step = step
                    save_draft(draft)
                    flash(f"Formatting template “{preset.name}” loaded.")
                    return redirect(url_for("edit", step=step))
                selected_template = template_choice(request.form, "preview_template") if target == "switch-template" else None
                update_editor(draft, step, request.form, request.files)
                if step == "settings" and target == "save-formatting":
                    name = request.form.get("formatting_name", "").strip()
                    if not 1 <= len(name) <= 80:
                        raise ValueError("Enter a formatting template name of 1 to 80 characters.")
                    draft.editor_step = step
                    save_formatting_template(draft, FormattingTemplate(name=name, styles=draft.config.styles))
                    flash(f"Formatting template “{name}” saved.")
                    return redirect(url_for("edit", step=step))
            except ValueError as error:
                flash(str(error), "error")
            else:
                draft.editor_step = step
                if selected_template:
                    draft.config.template = selected_template
                    save_draft(draft)
                    flash(f"Template changed to {template_label(selected_template)}.")
                    return redirect(url_for("edit", step=step))
                if target == "save-draft":
                    save_for_later(draft)
                    flash("Draft saved. You can continue editing from Drafts in the directory.")
                    return redirect(url_for("edit", step=step))
                if target == "finish":
                    finish_draft(draft)
                    return redirect(url_for("directory", _anchor="save-resume"))
                if target == "directory":
                    save_draft(draft)
                    return redirect(url_for("directory", _anchor="save-resume"))
                if target == "download":
                    save_draft(draft)
                    return redirect(url_for("download"))
                if target not in editor_steps(draft.config) and target != "settings":
                    target = "contact"
                draft.editor_step = target
                save_draft(draft)
                if target == step:
                    flash("Draft updated.")
                return redirect(url_for("edit", step=target))

        step_keys = list(steps)
        index = step_keys.index(step) if step in steps else None
        return render_template(
            "editor.html", draft=draft, step=step, steps=steps, index=index,
            previous_step=step_keys[index - 1] if index is not None and index > 0 else None,
            next_step=step_keys[index + 1] if index is not None and index + 1 < len(steps) else None,
            photo=safe_photo(draft.payload.header.photo_base64),
            formatting_templates=list_formatting_templates() if step == "settings" else (),
        )

    @app.post("/store")
    def store():
        draft = get_draft()
        action = request.form.get("action")
        profile_name = request.form.get("profile_name", "").strip()
        version_tag = request.form.get("version_tag", "").strip()
        make_default = "make_default" in request.form
        if action == "update":
            active = repository.get_by_id(draft.snapshot_id) if draft.snapshot_id else None
            if not active:
                abort(404, "The loaded version is no longer available.")
            repository.update(
                draft.snapshot_id, active["profile_name"], draft.payload, draft.config, version_tag, make_default,
            )
        elif action == "save":
            if not profile_name:
                flash("Enter a profile name before saving.", "error")
                return redirect(url_for("directory", _anchor="save-resume"))
            draft.snapshot_id = repository.save(
                profile_name, draft.payload, draft.config, version_tag, make_default,
            )
        else:
            abort(400, "Choose a storage action.")

        snapshot = repository.get_by_id(draft.snapshot_id)
        saved_version = Draft.from_snapshot(snapshot)
        saved_version.saved_draft_id = draft.saved_draft_id
        saved_version.editor_step = draft.editor_step
        save_draft(saved_version)
        flash("Resume saved to Saved resumes.")
        return redirect(url_for("directory", _anchor="save-resume"))

    @app.post("/versions/<int:snapshot_id>/<action>")
    def version(snapshot_id, action):
        snapshot = repository.get_by_id(snapshot_id)
        if not snapshot:
            abort(404, "This saved version no longer exists.")
        if action == "load":
            save_draft(Draft.from_snapshot(snapshot))
            return redirect(url_for("edit", step="contact"))
        if action == "default":
            repository.set_default(snapshot_id)
            flash("Default resume updated.")
        elif action == "delete":
            draft = get_draft()
            repository.delete(snapshot_id)
            if draft.snapshot_id == snapshot_id:
                draft.snapshot_id = None
                save_draft(draft)
            flash("Saved version deleted.")
        else:
            abort(404)
        return redirect(url_for("directory", _anchor="saved"))

    def resume_html(draft):
        config = draft.config.model_copy(deep=True)
        defaults = StyleConfig()
        styles = config.styles
        if styles.font_family not in FONTS:
            styles.font_family = defaults.font_family
        if styles.base_font_size not in FONT_SIZES:
            styles.base_font_size = defaults.base_font_size
        if not 1.2 <= styles.line_height <= 1.7:
            styles.line_height = defaults.line_height
        if styles.font_weight_headings not in HEADING_WEIGHTS:
            styles.font_weight_headings = defaults.font_weight_headings
        for key in COLORS:
            color = getattr(styles, key)
            if len(color) != 7 or color[0] != "#" or any(c not in "0123456789abcdefABCDEF" for c in color[1:]):
                setattr(styles, key, getattr(defaults, key))
        header = draft.payload.header
        return render_template(
            "resume_document.html", data=draft.payload, config=config, resume_template=config.template,
            photo=safe_photo(header.photo_base64) if config.show_photo else None,
            linkedin=safe_link(header.linkedin) if config.show_linkedin else None,
            github=safe_link(header.github) if config.show_github else None,
        )

    @app.get("/preview")
    def preview():
        return resume_html(get_draft())

    @app.get("/resume.pdf")
    def download():
        draft = get_draft()
        try:
            pdf = renderer.render(resume_html(draft))
        except (ResumeStudioException, RuntimeError, OSError):
            app.logger.exception("PDF export failed")
            flash("PDF export failed. Check that Chrome or Chromium is available and try again.", "error")
            return redirect(url_for("edit", step="contact"))
        name = secure_filename(draft.payload.header.name) or "Resume"
        return send_file(BytesIO(pdf), mimetype="application/pdf", as_attachment=True, download_name=f"{name}.pdf")

    @app.errorhandler(413)
    def too_large(_error):
        return render_template("error.html", message="This upload is too large. Choose a file under 5 MB."), 413

    return app
