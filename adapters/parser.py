import re
from io import BytesIO
from typing import List, Optional
from pypdf import PdfReader
from domain.models import ResumePayload, ContactInfo, SkillCategory, ExperienceItem, EducationItem
from core.exceptions import FileSizeLimitExceededError, UnsupportedFileTypeError, PDFParsingError

MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024  # Strict 5 MB Boundary

class PDFResumeParser:
    def validate_file(self, file_bytes: bytes, filename: str):
        if len(file_bytes) > MAX_FILE_SIZE_BYTES:
            size_mb = len(file_bytes) / (1024 * 1024)
            raise FileSizeLimitExceededError(
                f"File '{filename}' exceeds the maximum allowed limit of 5.0 MB (Size: {size_mb:.2f} MB)."
            )
        if not filename.lower().endswith(".pdf"):
            raise UnsupportedFileTypeError(f"Unsupported format for '{filename}'. Only .pdf resumes are permitted.")

    def parse(self, file_bytes: bytes, filename: str) -> ResumePayload:
        self.validate_file(file_bytes, filename)
        try:
            reader = PdfReader(BytesIO(file_bytes))
            raw_text = "\n".join([page.extract_text() or "" for page in reader.pages])
        except Exception as e:
            raise PDFParsingError(f"Failed to read '{filename}': {str(e)}") from e

        lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
        lower_text = raw_text.lower()

        email = (re.search(r'[\w\.-]+@[\w\.-]+\.\w+', raw_text) or re.search(r'', '')).group(0)
        phone = (re.search(r'(?:\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}', raw_text) or re.search(r'', '')).group(0)
        linkedin = (re.search(r'(?:https?://)?(?:www\.)?linkedin\.com/in/[\w\-]+', raw_text, re.I) or re.search(r'', '')).group(0)
        github = (re.search(r'(?:https?://)?(?:www\.)?github\.com/[\w\-]+', raw_text, re.I) or re.search(r'', '')).group(0)

        name = lines[0] if lines else ""
        title = lines[1] if len(lines) > 1 and not re.search(r'[@\+0-9]', lines[1]) else ""
        location = ""
        for line in lines[:8]:
            if any(k in line.lower() for k in ["india", "usa", "bengaluru", "bangalore", "san francisco", "york"]):
                location = line.split("|")[0].strip()
                break

        def extract_section(starts, stops):
            s_idx = -1
            for k in starts:
                idx = lower_text.find(k.lower())
                if idx != -1:
                    s_idx = idx + len(k)
                    break
            if s_idx == -1:
                return ""
            e_idx = len(raw_text)
            for k in stops:
                idx = lower_text.find(k.lower(), s_idx)
                if idx != -1 and idx < e_idx:
                    e_idx = idx
            return raw_text[s_idx:e_idx].strip()

        summary = re.sub(r'^[:\-\s]+', '', extract_section(
            ["professional summary", "summary", "profile", "about me"],
            ["technical skills", "skills", "experience", "work history"]
        )).strip()

        skills_raw = extract_section(
            ["technical skills", "skills", "core competencies"],
            ["experience", "work history", "employment", "education"]
        )
        tech_skills: List[SkillCategory] = []
        if skills_raw:
            for l in skills_raw.splitlines():
                if ":" in l:
                    cat, val = l.split(":", 1)
                    badges = [b.strip() for b in val.split(",") if b.strip()]
                    if cat.strip() and badges:
                        tech_skills.append(SkillCategory(category=cat.strip(), badges=badges))

        exp_raw = extract_section(
            ["professional experience", "experience", "work history"],
            ["education", "certifications", "projects"]
        )
        experiences: List[ExperienceItem] = []
        if exp_raw:
            current_exp: Optional[ExperienceItem] = None
            for l in [x.strip() for x in exp_raw.splitlines() if x.strip()]:
                has_year = bool(re.search(r'\b(19|20)\d{2}\b', l))
                if has_year and any(sep in l for sep in ["—", "-", "|"]):
                    if current_exp:
                        experiences.append(current_exp)
                    parts = [p.strip() for p in re.split(r'[—|\-]', l) if p.strip()]
                    current_exp = ExperienceItem(
                        company=parts[0] if parts else "Organization",
                        role=parts[1] if len(parts) > 1 else "",
                        period=parts[-1] if len(parts) > 2 else "",
                        bullets=[]
                    )
                elif current_exp:
                    cleaned_bullet = re.sub(r'^[\u2022\u25b8\*\-\d\.]+\s*', '', l)
                    if cleaned_bullet:
                        current_exp.bullets.append(cleaned_bullet)
            if current_exp:
                experiences.append(current_exp)

        education: List[EducationItem] = []
        education_heading = re.search(r"^\s*education[ \t]*:?[ \t]*$", raw_text, re.I | re.M)
        if education_heading:
            education_text = raw_text[education_heading.end():]
            education_text = re.split(
                r"^[ \t]*(?:certifications?|credentials|licenses|languages|interests|skills|projects|"
                r"awards|(?:professional )?experience|employment|work history)[ \t]*:?[ \t]*$",
                education_text, maxsplit=1, flags=re.I | re.M,
            )[0]
            for line in education_text.splitlines():
                entry = line.strip().lstrip("•▸*- ").strip()
                if entry:
                    parts = re.split(r"\s*[—|,]\s*|\s+-\s+", entry, maxsplit=1)
                    education.append(EducationItem(
                        title=parts[0], subtitle=parts[1] if len(parts) > 1 else ""
                    ))

        return ResumePayload(
            header=ContactInfo(
                name=name, title=title, location=location, phone=phone,
                email=email, linkedin=linkedin, github=github
            ),
            summary=summary,
            technical_skills=tech_skills,
            experience=experiences,
            education=education
        )
