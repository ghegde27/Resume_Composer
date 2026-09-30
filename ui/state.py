import streamlit as st
from domain.models import ResumePayload, UIConfig

def init_session_state(repository):
    if "resume_payload" not in st.session_state:
        st.session_state.resume_payload = ResumePayload()
        st.session_state.ui_config = UIConfig()
        st.session_state.loaded_snapshot_id = None
        st.session_state.profile_name = "Primary_Profile"
        st.session_state.version_tag = ""
        st.session_state.pdf_bytes = None

        default_snap = repository.get_default()
        if default_snap:
            load_snapshot_into_state(default_snap)

# In ui/state.py
from domain.models import ResumePayload, UIConfig, StyleConfig

def load_snapshot_into_state(snapshot_dict: dict):
    st.session_state.loaded_snapshot_id = snapshot_dict["snapshot_id"]
    st.session_state.profile_name = snapshot_dict["profile_name"]
    st.session_state.version_tag = snapshot_dict["version_tag"]
    st.session_state.resume_payload = ResumePayload.model_validate(snapshot_dict["payload"])

    cfg_data = snapshot_dict.get("config", {})
    # Backwards compatibility check
    if "styles" not in cfg_data or not isinstance(cfg_data["styles"], dict):
        cfg_data["styles"] = StyleConfig().model_dump()

    st.session_state.ui_config = UIConfig.model_validate(cfg_data)


def reset_session_state(repository=None, load_default=False):

    """

    Clear all resume/UI state and restore a clean application state.

    Args:

        repository: Optional repository used to load the default snapshot.

        load_default: If True, load the repository's default snapshot after reset.

    """

    # Core resume state

    st.session_state.resume_payload = ResumePayload()

    # UI state

    st.session_state.ui_config = UIConfig()

    # Snapshot/version state

    st.session_state.loaded_snapshot_id = None

    st.session_state.profile_name = "Primary_Profile"

    st.session_state.version_tag = ""

    # Generated artifacts

    st.session_state.pdf_bytes = None

    # Optional: clear other temporary/session values

    # Add your application-specific keys here.

    #

    # st.session_state.selected_company = None

    # st.session_state.selected_section = None

    # st.session_state.generated_resume = None