from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any

class ContactInfo(BaseModel):
    name: str = ""
    title: str = ""
    location: str = ""
    phone: str = ""
    email: str = ""
    linkedin: str = ""
    github: str = ""
    photo_base64: Optional[str] = None

class MetricHighlight(BaseModel):
    value: str
    label: str

class SkillCategory(BaseModel):
    category: str
    badges: List[str] = Field(default_factory=list)

class ExperienceItem(BaseModel):
    company: str
    role: str
    location: str = ""
    period: str = ""
    bullets: List[str] = Field(default_factory=list)

class CredentialItem(BaseModel):
    title: str
    subtitle: str = ""

class ResumePayload(BaseModel):
    header: ContactInfo = Field(default_factory=ContactInfo)
    metrics_strip: List[MetricHighlight] = Field(default_factory=list)
    summary: str = ""
    technical_skills: List[SkillCategory] = Field(default_factory=list)
    leadership_skills: List[SkillCategory] = Field(default_factory=list)
    experience: List[ExperienceItem] = Field(default_factory=list)
    credentials: List[CredentialItem] = Field(default_factory=list)
from pydantic import BaseModel, Field
from typing import List, Optional

class StyleConfig(BaseModel):
    font_family: str = "Inter"
    base_font_size: str = "8.8pt"
    text_color: str = "#1E293B"
    heading_color: str = "#0F172A"
    accent_color: str = "#2563EB"
    line_height: float = 1.45
    font_weight_headings: str = "700"

class UIConfig(BaseModel):
    show_photo: bool = True
    show_linkedin: bool = True
    show_github: bool = True
    show_metrics_strip: bool = True
    show_summary: bool = True
    show_technical_skills: bool = True
    show_leadership_skills: bool = True
    show_experience: bool = True
    show_education_certs: bool = True
    styles: StyleConfig = Field(default_factory=StyleConfig)



class ResumeSnapshotMetadata(BaseModel):
    snapshot_id: int
    profile_id: int
    profile_name: str
    full_name: str
    target_title: str
    version_tag: str
    is_default: bool
    saved_at: str
