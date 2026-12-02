from pydantic import AliasChoices, BaseModel, Field
from typing import List, Literal, Optional

class ContactInfo(BaseModel):
    name: str = ""
    title: str = ""
    location: str = ""
    phone: str = ""
    email: str = ""
    linkedin: str = ""
    github: str = ""
    photo_base64: Optional[str] = None

class SkillCategory(BaseModel):
    category: str
    badges: List[str] = Field(default_factory=list)

class ExperienceItem(BaseModel):
    company: str
    role: str
    location: str = ""
    period: str = ""
    bullets: List[str] = Field(default_factory=list)

class EducationItem(BaseModel):
    title: str
    subtitle: str = ""

class ResumePayload(BaseModel):
    header: ContactInfo = Field(default_factory=ContactInfo)
    summary: str = ""
    technical_skills: List[SkillCategory] = Field(default_factory=list)
    leadership_skills: List[SkillCategory] = Field(default_factory=list)
    experience: List[ExperienceItem] = Field(default_factory=list)
    education: List[EducationItem] = Field(
        default_factory=list, validation_alias=AliasChoices("education", "credentials")
    )


class StyleConfig(BaseModel):
    font_family: str = "Inter"
    base_font_size: str = "8.8pt"
    text_color: str = "#1E293B"
    heading_color: str = "#0F172A"
    accent_color: str = "#2563EB"
    line_height: float = 1.45
    font_weight_headings: str = "700"
    bullet_style: Literal["template", "disc", "circle", "square", "none"] = "template"


class FormattingTemplate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    styles: StyleConfig


class UIConfig(BaseModel):
    template: str = "template_executive_portfolio.html"
    show_photo: bool = True
    show_linkedin: bool = True
    show_github: bool = True
    show_summary: bool = True
    show_technical_skills: bool = True
    show_leadership_skills: bool = True
    show_experience: bool = True
    show_education: bool = Field(
        default=True, validation_alias=AliasChoices("show_education", "show_education_certs")
    )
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
    template: Optional[str] = None
