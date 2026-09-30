import logging
from logging.handlers import RotatingFileHandler

import streamlit as st
from jinja2 import Environment, FileSystemLoader

from adapters.parser import PDFResumeParser
from adapters.pdf_engine import HeadlessBrowserPDFRenderer
from adapters.repository import SQLiteResumeRepository
from domain.models import StyleConfig
from ui.components import (
    render_directory_and_upload,
    render_contact_and_summary,
    render_skills_and_metrics,
    render_experience,
    render_education
)
from ui.state import init_session_state

# 0. Production Logging Configuration
LOG_FILE = "resume_studio.log"
logger = logging.getLogger("ResumeStudio")
logger.setLevel(logging.DEBUG)

if not logger.handlers:
    # Console Handler
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_formatter = logging.Formatter(
        "[%(asctime)s] [%(levelname)s] [%(filename)s:%(lineno)d] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )
    console_handler.setFormatter(console_formatter)
    logger.addHandler(console_handler)

    # Rotating File Handler (Max 5MB per file, keeps up to 3 backups)
    file_handler = RotatingFileHandler(LOG_FILE, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_formatter = logging.Formatter(
        "[%(asctime)s] [%(levelname)s] [%(filename)s:%(lineno)d] %(message)s"
    )
    file_handler.setFormatter(file_formatter)
    logger.addHandler(file_handler)

# 1. Instantiate Adapters
repo = SQLiteResumeRepository()
pdf_engine = HeadlessBrowserPDFRenderer()
resume_parser = PDFResumeParser()

# 2. Application Setup
st.set_page_config(page_title="Executive Resume Studio", layout="wide")
init_session_state(repo)

# Guarantee styles field exists in state
if not hasattr(st.session_state.ui_config, "styles") or st.session_state.ui_config.styles is None:
    logger.info("Initializing missing StyleConfig default inside session state.")
    st.session_state.ui_config.styles = StyleConfig()

# 3. Sidebar Controls & Templates
st.sidebar.header("🎨 Active Template")
template_map = {
    "Executive Portfolio (Headshot, Links, Badges)": "template_executive_portfolio.html",
    "Executive Navy (Rich Hero, Badges, Timeline)": "template_executive_navy.html",
    "Modern Split (Two-Column Sidebar Layout)": "template_modern_split.html",
    "Minimal Swiss (Clean Monochrome, ATS-Engineered)": "template_minimal_swiss.html"
}
selected_tpl_label = st.sidebar.selectbox("Visual Theme", list(template_map.keys()))
selected_tpl_file = template_map[selected_tpl_label]

st.sidebar.header(" ")

st.sidebar.markdown("---")
st.sidebar.header("⚙️ Section Visibility")
cfg = st.session_state.ui_config
cfg.show_photo = st.sidebar.checkbox("Include Profile Photo", value=cfg.show_photo)
cfg.show_linkedin = st.sidebar.checkbox("Include LinkedIn", value=cfg.show_linkedin)
cfg.show_github = st.sidebar.checkbox("Include GitHub", value=cfg.show_github)
cfg.show_metrics_strip = st.sidebar.checkbox("Show Metrics Strip", value=cfg.show_metrics_strip)
cfg.show_summary = st.sidebar.checkbox("Show Summary", value=cfg.show_summary)
cfg.show_technical_skills = st.sidebar.checkbox("Show Technical Skills", value=cfg.show_technical_skills)
cfg.show_leadership_skills = st.sidebar.checkbox("Show Leadership Skills", value=cfg.show_leadership_skills)
cfg.show_experience = st.sidebar.checkbox("Show Experience", value=cfg.show_experience)
cfg.show_education_certs = st.sidebar.checkbox("Show Education", value=cfg.show_education_certs)

# Sidebar Typography & Styling Controls
st.sidebar.markdown("---")
st.sidebar.header("🎨 Typography & Appearance")

with st.sidebar.expander("Font & Color Settings", expanded=False):
    font_options = ["Inter", "Plus Jakarta Sans", "Roboto", "Merriweather", "Lora", "Courier Prime"]
    current_font = cfg.styles.font_family if cfg.styles.font_family in font_options else font_options[0]
    cfg.styles.font_family = st.selectbox("Font Style", font_options, index=font_options.index(current_font))

    size_options = ["8.0pt", "8.5pt", "8.8pt", "9.2pt", "9.8pt", "10.5pt"]
    current_size = cfg.styles.base_font_size if cfg.styles.base_font_size in size_options else "8.8pt"
    cfg.styles.base_font_size = st.select_slider("Font Size", options=size_options, value=current_size)

    cfg.styles.line_height = st.slider(
        "Line Spacing",
        min_value=1.2,
        max_value=1.7,
        value=float(cfg.styles.line_height),
        step=0.05
    )

    c_text, c_head = st.columns(2)
    cfg.styles.text_color = c_text.color_picker("Body Text", value=cfg.styles.text_color)
    cfg.styles.heading_color = c_head.color_picker("Headings", value=cfg.styles.heading_color)
    cfg.styles.accent_color = st.color_picker("Accent Color", value=cfg.styles.accent_color)

# 4. Main Tabs Navigation
t_hub, t_contact, t_skills, t_exp, t_edu = st.tabs([
    "👤 User Directory & Upload",
    "📝 Contact & Profile",
    "🛠️ Skills & Metrics",
    "💼 Employment History",
    "🎓 Education & Credentials"
])

with t_hub:
    render_directory_and_upload(repo, resume_parser)
with t_contact:
    render_contact_and_summary(st.session_state.resume_payload)
with t_skills:
    render_skills_and_metrics(st.session_state.resume_payload)
with t_exp:
    render_experience(st.session_state.resume_payload)
with t_edu:
    render_education(st.session_state.resume_payload)

# 5. Database Save & In-Place Update Controls
st.markdown("---")
st.subheader("💾 Database Operations")

if st.session_state.loaded_snapshot_id:
    st.info(f"Active Session: **Snapshot #{st.session_state.loaded_snapshot_id}** (`{st.session_state.profile_name}` | `{st.session_state.version_tag}`)")

c_pname, c_vtag, c_def = st.columns([2, 2, 1])
st.session_state.profile_name = c_pname.text_input("Profile Key", value=st.session_state.profile_name)
st.session_state.version_tag = c_vtag.text_input("Version Tag", value=st.session_state.version_tag)
is_default_flag = c_def.checkbox("Mark as Default", value=False)

b_upd, b_save, _ = st.columns([1.5, 1.5, 3])

if st.session_state.loaded_snapshot_id:
    if b_upd.button("🔄 Update Loaded Resume", type="primary"):
        logger.info(
            f"Updating snapshot #{st.session_state.loaded_snapshot_id} "
            f"for profile '{st.session_state.profile_name}' (Default: {is_default_flag})"
        )
        logger.debug(f"Payload Data Dump: {st.session_state.resume_payload.model_dump_json()}")
        logger.debug(f"UI Config Dump: {st.session_state.ui_config.model_dump_json()}")
        try:
            repo.update(
                snapshot_id=st.session_state.loaded_snapshot_id,
                profile_name=st.session_state.profile_name,
                payload=st.session_state.resume_payload,
                config=st.session_state.ui_config,
                version_tag=st.session_state.version_tag,
                make_default=is_default_flag
            )
            logger.info(f"Snapshot #{st.session_state.loaded_snapshot_id} updated successfully.")
            st.success("Resume record updated in-place!")
            st.rerun()
        except Exception as e:
            logger.error(f"Failed to update snapshot #{st.session_state.loaded_snapshot_id}: {str(e)}", exc_info=True)
            st.error(f"Update failed: {str(e)}")

if b_save.button("➕ Save as New Version"):
    logger.info(
        f"Creating new version for profile '{st.session_state.profile_name}' "
        f"with tag '{st.session_state.version_tag}' (Default: {is_default_flag})"
    )
    logger.debug(f"Payload Data Dump: {st.session_state.resume_payload.model_dump_json()}")
    logger.debug(f"UI Config Dump: {st.session_state.ui_config.model_dump_json()}")
    try:
        new_id = repo.save(
            profile_name=st.session_state.profile_name,
            payload=st.session_state.resume_payload,
            config=st.session_state.ui_config,
            version_tag=st.session_state.version_tag,
            make_default=is_default_flag
        )
        st.session_state.loaded_snapshot_id = new_id
        logger.info(f"Saved new version successfully with snapshot ID #{new_id}.")
        st.success(f"Saved new version #{new_id} successfully!")
        st.rerun()
    except Exception as e:
        logger.error(f"Failed to create new snapshot: {str(e)}", exc_info=True)
        st.error(f"Save failed: {str(e)}")

# 6. Render & PDF Export Pipeline
env = Environment(loader=FileSystemLoader("templates"))

rendered_html = ""
try:
    tpl = env.get_template(selected_tpl_file)
    render_data = st.session_state.resume_payload.model_dump()
    render_config = st.session_state.ui_config.model_dump()

    logger.debug(
        f"Compiling template '{selected_tpl_file}' | "
        f"Candidate: '{render_data.get('header', {}).get('name', 'N/A')}' | "
        f"Font: '{render_config.get('styles', {}).get('font_family', 'N/A')}'"
    )

    rendered_html = tpl.render(data=render_data, config=render_config)
    logger.debug(f"Template '{selected_tpl_file}' rendered successfully ({len(rendered_html)} bytes).")
except Exception as ex:
    logger.error(f"Template Compilation Error in '{selected_tpl_file}': {str(ex)}", exc_info=True)
    st.error(f"Template Compilation Error in '{selected_tpl_file}': {ex}")

st.markdown("---")
st.subheader("🖨️ PDF Generation & Print Preview")
col_compile, col_dl = st.columns([1, 4])

with col_compile:
    if st.button("🚀 Compile Print PDF"):
        if not rendered_html:
            logger.warning("PDF compilation requested, but rendered_html is empty.")
            st.error("Cannot compile PDF: HTML template failed to render.")
        else:
            with st.spinner("Rendering layout with headless engine..."):
                try:
                    logger.info("Starting headless Chromium PDF compilation.")
                    st.session_state.pdf_bytes = pdf_engine.render(rendered_html)
                    logger.info(f"PDF generated successfully ({len(st.session_state.pdf_bytes)} bytes).")
                    st.success("PDF ready!")
                except Exception as e:
                    logger.error(f"PDF Render Failure: {str(e)}", exc_info=True)
                    st.error(f"Render Error: {str(e)}")

with col_dl:
    if st.session_state.get("pdf_bytes"):
        candidate_name = st.session_state.resume_payload.header.name.strip().replace(" ", "_")
        pdf_name = f"{candidate_name or 'Resume'}.pdf"
        st.download_button(
            label=f"⬇️ Download {pdf_name}",
            data=st.session_state.pdf_bytes,
            file_name=pdf_name,
            mime="application/pdf"
        )

import streamlit.components.v1 as components

with st.expander("👁️ Live Template Preview", expanded=True):
# Temporary debug line to confirm HTML size
    st.caption(f"Compiled HTML Size: {len(rendered_html)} bytes")
    if rendered_html:
        components.html(rendered_html, height=900, scrolling=True)
    else:
        st.warning("Preview unavailable due to compilation issues above.")