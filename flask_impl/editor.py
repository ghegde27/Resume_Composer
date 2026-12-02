import base64
import re
from datetime import date
from io import BytesIO
from urllib.parse import urlsplit

from PIL import Image, UnidentifiedImageError

from domain.models import EducationItem, ExperienceItem, SkillCategory, StyleConfig
from flask_impl.catalog import CSS_COLOR, get_catalog


def editor_steps(config):
    sections = get_catalog().sections
    steps = {"contact": "Contact & profile"}
    if config.show_technical_skills or config.show_leadership_skills:
        steps["skills"] = "Skills"
    if config.show_experience:
        steps["experience"] = sections["show_experience"]
    if config.show_education:
        steps["education"] = sections["show_education"]
    return steps


def template_choice(form, field="template"):
    template = form.get(field)
    if template not in get_catalog().templates:
        raise ValueError("Choose a resume template.")
    return template


def read_photo(upload):
    contents = upload.stream.read(5 * 1024 * 1024 + 1)
    if len(contents) > 5 * 1024 * 1024:
        raise ValueError("Choose a profile photo under 5 MB.")
    try:
        with Image.open(BytesIO(contents), formats=("JPEG", "PNG")) as photo:
            if photo.width * photo.height > 25_000_000:
                raise ValueError("Choose a photo with fewer than 25 million pixels.")
            photo.thumbnail((450, 450))
            output = BytesIO()
            photo.convert("RGB").save(output, format="JPEG", quality=88)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise ValueError("Choose a valid JPEG or PNG profile photo.") from error
    return f"data:image/jpeg;base64,{base64.b64encode(output.getvalue()).decode('ascii')}"


def safe_photo(value):
    if value and re.fullmatch(r"data:image/(?:jpeg|png);base64,[A-Za-z0-9+/=]+", value):
        return value
    return None


def safe_link(value):
    if not value or any(char.isspace() for char in value):
        return None
    if "://" not in value:
        value = f"https://{value}"
    try:
        parts = urlsplit(value)
        if parts.scheme in ("http", "https") and parts.hostname:
            return value
    except ValueError:
        pass
    return None


def experience_period(start, end, previous_period):
    try:
        start_date = date.fromisoformat(start) if start else None
        end_date = date.fromisoformat(end) if end else None
    except ValueError as error:
        raise ValueError("Enter valid From and To dates for employment history.") from error

    if start_date and end_date and end_date < start_date:
        raise ValueError("The To date must be on or after the From date.")
    if start_date:
        return f"{start_date} – {end_date or 'Present'}"
    if end_date:
        return f"Until {end_date}"
    return previous_period


def rows(form, prefix, fields):
    columns = [form.getlist(f"{prefix}_{field}") for field in fields]
    for values in zip(*columns, strict=True):
        cleaned = [value.strip() for value in values]
        if any(cleaned):
            yield dict(zip(fields, cleaned, strict=True))


def update_editor(draft, step, form, files):
    payload = draft.payload
    config = draft.config
    catalog = get_catalog()

    if step == "contact":
        photo = payload.header.photo_base64
        upload = files.get("photo")
        if upload and upload.filename:
            photo = read_photo(upload)
        elif "remove_photo" in form:
            photo = None
        for field in catalog.contact_fields:
            setattr(payload.header, field, form.get(field, "").strip())
        payload.header.photo_base64 = photo
        if config.show_summary:
            payload.summary = form.get("summary", "").strip()

    elif step == "skills":
        for key in ("technical_skills", "leadership_skills"):
            if getattr(config, f"show_{key}"):
                setattr(payload, key, [
                    SkillCategory(category=row["category"], badges=[
                        badge.strip() for badge in row["badges"].split(",") if badge.strip()
                    ])
                    for row in rows(form, key, ("category", "badges"))
                ])

    elif step == "experience":
        experiences = []
        fields = ("company", "role", "location", "from", "to", "period", "bullets")
        for row in rows(form, "experience", fields):
            period = experience_period(row.pop("from"), row.pop("to"), row.pop("period"))
            bullets = [line.strip() for line in row.pop("bullets").splitlines() if line.strip()]
            experiences.append(ExperienceItem(**row, period=period, bullets=bullets))
        payload.experience = experiences

    elif step == "education":
        payload.education = [
            EducationItem(**row) for row in rows(form, "education", ("title", "subtitle"))
        ]

    elif step == "settings":
        template = template_choice(form)
        font = form.get("font_family")
        size = form.get("base_font_size")
        bullet_style = form.get("bullet_style", config.styles.bullet_style)
        heading_weight = form.get("font_weight_headings", config.styles.font_weight_headings)
        height = float(form.get("line_height", ""))
        colors = {key: form.get(key, "") for key in catalog.colors}
        if (font not in catalog.fonts or size not in catalog.font_sizes
                or not catalog.line_height.min <= height <= catalog.line_height.max):
            raise ValueError("Choose a font, size, and spacing from the available options.")
        if any(not CSS_COLOR.fullmatch(value) for value in colors.values()):
            raise ValueError("Choose valid text, heading, and accent colors.")
        if bullet_style not in catalog.bullet_styles or heading_weight not in catalog.heading_weights:
            raise ValueError("Choose an available bullet style and heading weight.")
        config.template = template
        config.styles = StyleConfig(
            font_family=font, base_font_size=size, line_height=height,
            font_weight_headings=heading_weight, bullet_style=bullet_style, **colors,
        )
        for key in (*catalog.sections, *catalog.contact_options):
            setattr(config, key, key in form)
