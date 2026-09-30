import streamlit as st
import base64
from domain.models import SkillCategory, ExperienceItem, CredentialItem, MetricHighlight
from core.exceptions import ResumeStudioException

def render_directory_and_upload(repository, parser):
    st.subheader("📤 Upload & Parse Resume (Strict 5MB Limit)")
    col_up, col_act = st.columns([3, 1])
    with col_up:
        uploaded_pdf = st.file_uploader(
            "Select PDF resume (Max 5.0 MB)", 
            type=["pdf"],
            help="Files over 5.0 MB are automatically rejected."
        )

    with col_act:
        st.write("")
        st.write("")
        if uploaded_pdf is not None and st.button("⚡ Parse & Persist", type="primary"):
            file_bytes = uploaded_pdf.read()
            try:
                parsed_payload = parser.parse(file_bytes, uploaded_pdf.name)
                profile_name = uploaded_pdf.name.rsplit(".", 1)[0]
                version_tag = "Imported from PDF"

                snap_id = repository.save(
                    profile_name=profile_name,
                    payload=parsed_payload,
                    config=st.session_state.ui_config,
                    version_tag=version_tag,
                    make_default=True
                )
                st.session_state.resume_payload = parsed_payload
                st.session_state.loaded_snapshot_id = snap_id
                st.session_state.profile_name = profile_name
                st.session_state.version_tag = version_tag
                st.success(f"Resume imported successfully under '{profile_name}'!")
                st.rerun()
            except ResumeStudioException as e:
                st.error(f"Validation Error: {str(e)}")
            except Exception as e:
                st.error(f"Processing Error: {str(e)}")

    st.markdown("---")
    st.subheader("📚 Saved Resumes Directory")
    snapshots = repository.list_all()
    if not snapshots:
        st.info("No saved resumes in repository yet.")
        return

    h1, h2, h3, h4, h5 = st.columns([2.5, 2.5, 2, 2.5, 3])
    h1.markdown("**Candidate / Profile**")
    h2.markdown("**Target Title**")
    h3.markdown("**Version Note**")
    h4.markdown("**Saved Timestamp**")
    h5.markdown("**Actions**")
    st.divider()

    for s in snapshots:
        c1, c2, c3, c4, c5 = st.columns([2.5, 2.5, 2, 2.5, 3])
        def_tag = " ⭐ **[DEFAULT]**" if s.is_default else ""
        active_tag = " 🟢 *(Active)*" if st.session_state.loaded_snapshot_id == s.snapshot_id else ""

        c1.markdown(f"**{s.profile_name}**{def_tag}{active_tag}<br><small style='color:gray;'>{s.full_name}</small>", unsafe_allow_html=True)
        c2.write(s.target_title or "N/A")
        c3.write(s.version_tag)
        c4.write(s.saved_at[:16])

        b_load, b_def, b_del = c5.columns([1, 1.2, 0.8])
        if b_load.button("📥 Load", key=f"ld_{s.snapshot_id}"):
            snap = repository.get_by_id(s.snapshot_id)
            if snap:
                from ui.state import load_snapshot_into_state
                load_snapshot_into_state(snap)
                st.rerun()

        if not s.is_default:
            if b_def.button("⭐ Default", key=f"df_{s.snapshot_id}"):
                repository.set_default(s.snapshot_id)
                st.rerun()
        else:
            b_def.write("Default")

        if b_del.button("🗑️", key=f"dl_{s.snapshot_id}"):
            repository.delete(s.snapshot_id)
            if st.session_state.loaded_snapshot_id == s.snapshot_id:
                st.session_state.loaded_snapshot_id = None
            st.rerun()

def render_contact_and_summary(payload):
    col_p, col_m = st.columns([1, 2])
    with col_p:
        photo = st.file_uploader("Upload Profile Headshot", type=["png", "jpg", "jpeg"])
        if photo:
            b64 = base64.b64encode(photo.read()).decode("utf-8")
            payload.header.photo_base64 = f"data:{photo.type};base64,{b64}"
        if payload.header.photo_base64:
            st.image(payload.header.photo_base64, width=100)

    with col_m:
        payload.header.name = st.text_input("Candidate Name", value=payload.header.name)
        payload.header.title = st.text_input("Target Professional Title", value=payload.header.title)
        payload.header.location = st.text_input("Location", value=payload.header.location)

    c1, c2 = st.columns(2)
    payload.header.phone = c1.text_input("Phone Number", value=payload.header.phone)
    payload.header.email = c2.text_input("Email Address", value=payload.header.email)

    c3, c4 = st.columns(2)
    payload.header.linkedin = c3.text_input("LinkedIn Profile URL", value=payload.header.linkedin)
    payload.header.github = c4.text_input("GitHub Profile URL", value=payload.header.github)
    payload.summary = st.text_area("Professional Summary", value=payload.summary, height=120)

def render_skills_and_metrics(payload):
    st.subheader("Key Quantitative Metrics (Optional)")
    m_cols = st.columns(4)
    while len(payload.metrics_strip) < 4:
        payload.metrics_strip.append(MetricHighlight(value="", label=""))
    for idx, col in enumerate(m_cols):
        with col:
            payload.metrics_strip[idx].value = st.text_input(f"Metric #{idx+1} Value", value=payload.metrics_strip[idx].value)
            payload.metrics_strip[idx].label = st.text_input(f"Metric #{idx+1} Label", value=payload.metrics_strip[idx].label)

    st.markdown("---")
    st.subheader("Technical Capabilities")
    b1, b2, _ = st.columns([1, 1, 4])
    if b1.button("➕ Add Tech Category"):
        payload.technical_skills.append(SkillCategory(category="", badges=[]))
        st.rerun()
    if b2.button("➖ Remove Tech Category") and len(payload.technical_skills) > 0:
        payload.technical_skills.pop()
        st.rerun()

    for idx, cat in enumerate(payload.technical_skills):
        cc1, cc2 = st.columns([1, 2])
        cat.category = cc1.text_input(f"Category #{idx+1}", value=cat.category, key=f"tcat_{idx}")
        badges_raw = cc2.text_input("Badges (comma-separated)", value=", ".join(cat.badges), key=f"tbdg_{idx}")
        cat.badges = [x.strip() for x in badges_raw.split(",") if x.strip()]

    st.markdown("---")
    st.subheader("Leadership & Strategy")
    lb1, lb2, _ = st.columns([1, 1, 4])
    if lb1.button("➕ Add Leadership Category"):
        payload.leadership_skills.append(SkillCategory(category="", badges=[]))
        st.rerun()
    if lb2.button("➖ Remove Leadership Category") and len(payload.leadership_skills) > 0:
        payload.leadership_skills.pop()
        st.rerun()

    for idx, lcat in enumerate(payload.leadership_skills):
        lc1, lc2 = st.columns([1, 2])
        lcat.category = lc1.text_input(f"Lead Category #{idx+1}", value=lcat.category, key=f"lcat_{idx}")
        lbadges_raw = lc2.text_input("Items (comma-separated)", value=", ".join(lcat.badges), key=f"lbdg_{idx}")
        lcat.badges = [x.strip() for x in lbadges_raw.split(",") if x.strip()]

def render_experience(payload):
    st.subheader("Employment History")
    eb1, eb2, _ = st.columns([1, 1, 4])
    if eb1.button("➕ Add Experience"):
        payload.experience.append(ExperienceItem(company="", role="", bullets=[]))
        st.rerun()
    if eb2.button("➖ Remove Experience") and len(payload.experience) > 0:
        payload.experience.pop()
        st.rerun()

    for idx, exp in enumerate(payload.experience):
        with st.expander(f"Position #{idx+1}: {exp.company or 'New Organization'}", expanded=(idx == 0)):
            c1, c2 = st.columns(2)
            exp.company = c1.text_input("Company Name", value=exp.company, key=f"ec_{idx}")
            exp.role = c2.text_input("Role Title", value=exp.role, key=f"er_{idx}")
            exp.location = c1.text_input("Location", value=exp.location, key=f"el_{idx}")
            exp.period = c2.text_input("Period Duration", value=exp.period, key=f"ep_{idx}")
            bullets_txt = st.text_area("Achievements (one per line)", value="\n".join(exp.bullets), key=f"eb_{idx}", height=100)
            exp.bullets = [b.strip() for b in bullets_txt.splitlines() if b.strip()]

def render_education(payload):
    st.subheader("Academic Credentials & Certifications")
    ed1, ed2, _ = st.columns([1, 1, 4])
    if ed1.button("➕ Add Credential"):
        payload.credentials.append(CredentialItem(title="", subtitle=""))
        st.rerun()
    if ed2.button("➖ Remove Credential") and len(payload.credentials) > 0:
        payload.credentials.pop()
        st.rerun()

    for idx, cred in enumerate(payload.credentials):
        c1, c2 = st.columns(2)
        cred.title = c1.text_input(f"Degree / Certification #{idx+1}", value=cred.title, key=f"cdt_{idx}")
        cred.subtitle = c2.text_input(f"Institution / Authority #{idx+1}", value=cred.subtitle, key=f"cds_{idx}")
