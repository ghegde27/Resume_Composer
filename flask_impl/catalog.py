import re
from pathlib import Path
from typing import get_args

from flask import abort, current_app, g
from pydantic import BaseModel, ValidationError, model_validator

from domain.models import ContactInfo, StyleConfig, UIConfig

CSS_COLOR = re.compile(r"#[a-fA-F0-9]{6}")


class LineHeight(BaseModel):
    min: float
    max: float
    step: float


class EditorCatalog(BaseModel):
    templates: dict[str, str]
    template_aliases: dict[str, str]
    sections: dict[str, str]
    contact_fields: dict[str, str]
    contact_options: dict[str, str]
    fonts: list[str]
    font_sizes: list[str]
    bullet_styles: dict[str, str]
    heading_weights: dict[str, str]
    colors: dict[str, str]
    default_template: str
    line_height: LineHeight
    defaults: UIConfig

    @model_validator(mode="after")
    def validate_options(self):
        fields = set(UIConfig.model_fields) - {"template", "styles"}
        if (not (fields | {"styles"}) <= self.defaults.model_fields_set
                or self.defaults.styles.model_fields_set != set(StyleConfig.model_fields)):
            raise ValueError("Catalog defaults must supply all editor settings.")
        if (set(self.sections) | set(self.contact_options) != fields
                or set(self.sections) & set(self.contact_options)
                or set(self.contact_fields) != set(ContactInfo.model_fields) - {"photo_base64"}
                or set(self.colors) != {"text_color", "heading_color", "accent_color"}):
            raise ValueError("Catalog fields must match the editor model.")
        if self.default_template not in self.templates or any(
            not re.fullmatch(r"template_[a-z0-9_]+\.html", key)
            for key in self.templates
        ):
            raise ValueError("Catalog templates must use valid resume template IDs.")
        if (any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 -]{0,79}", font) for font in self.fonts)
                or any(not re.fullmatch(r"[0-9]{1,2}(?:\.[0-9]+)?pt", size) for size in self.font_sizes)
                or any(not re.fullmatch(r"[1-9]00", weight) for weight in self.heading_weights)
                or set(self.bullet_styles) - set(get_args(StyleConfig.model_fields["bullet_style"].annotation))):
            raise ValueError("Catalog options contain unsupported CSS values.")
        line = self.line_height
        if not 0 < line.step <= line.max - line.min <= 3 or not 0 < line.min < line.max <= 4:
            raise ValueError("Catalog line spacing bounds are invalid.")
        styles = self.defaults.styles
        if (styles.font_family not in self.fonts or styles.base_font_size not in self.font_sizes
                or styles.font_weight_headings not in self.heading_weights or styles.bullet_style not in self.bullet_styles
                or not line.min <= styles.line_height <= line.max
                or any(not CSS_COLOR.fullmatch(getattr(styles, key)) for key in self.colors)):
            raise ValueError("Default styling must use available catalog options.")
        return self

    def resolve_template(self, value):
        if isinstance(value, str):
            key = value.strip().casefold()
            for filename, label in self.templates.items():
                if key in (filename, label.casefold()):
                    return filename
            for alias, filename in self.template_aliases.items():
                if key == alias.casefold() and filename in self.templates:
                    return filename
        return self.default_template

    def new_config(self):
        return self.defaults.model_copy(deep=True, update={"template": self.default_template})

    def normalize_styles(self, styles):
        fallback = self.defaults.styles
        options = {
            "font_family": self.fonts, "base_font_size": self.font_sizes,
            "font_weight_headings": self.heading_weights, "bullet_style": self.bullet_styles,
        }
        updates = {}
        for key, allowed in options.items():
            if getattr(styles, key) not in allowed:
                updates[key] = getattr(fallback, key)
        if not self.line_height.min <= styles.line_height <= self.line_height.max:
            updates["line_height"] = fallback.line_height
        for key in self.colors:
            if not CSS_COLOR.fullmatch(getattr(styles, key)):
                updates[key] = getattr(fallback, key)
        return styles.model_copy(update=updates)


def init_catalog(connection, placeholder):
    connection.execute("""
        CREATE TABLE IF NOT EXISTS editor_catalog (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            settings TEXT NOT NULL
        )
    """)
    seed = Path(__file__).with_name("editor_catalog_seed.json").read_text(encoding="utf-8")
    connection.execute(
        f"INSERT INTO editor_catalog (id, settings) VALUES (1, {placeholder}) ON CONFLICT (id) DO NOTHING",
        (seed,),
    )


def get_catalog():
    if "editor_catalog" not in g:
        from flask_impl.drafts import draft_connection

        with draft_connection() as connection:
            row = connection.execute("SELECT settings FROM editor_catalog WHERE id = 1").fetchone()
            template_ids = {item[0] for item in connection.execute("SELECT template_id FROM resume_templates")}
        if row is None:
            abort(503, "Editor configuration is unavailable.")
        try:
            catalog = EditorCatalog.model_validate_json(row[0])
        except ValidationError:
            current_app.logger.error("The editor catalog contains invalid settings.")
            abort(503, "Editor configuration is unavailable.")
        if not catalog.templates.keys() <= template_ids:
            current_app.logger.error("The editor catalog references missing resume templates.")
            abort(503, "Editor configuration is unavailable.")
        g.editor_catalog = catalog
    return g.editor_catalog
