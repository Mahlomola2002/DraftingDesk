"""Template ingestion: parse -> chunk by section -> sanitise.

Turns an uploaded template document into section-level chunks ready for the vector store.
  * `chunk_by_sections` splits on markdown-style headings and tags each chunk with a
    canonical section name (introduction, needs, about, process, rationale, risk_profile...).
    Unrecognised headings become `other`.
  * `sanitise` masks emails, phone numbers, currency amounts and (optionally) known client
    names so details from past clients cannot leak into new proposals. Template chunks are
    meant to guide *structure and tone only*.
"""

import re
from dataclasses import dataclass

# canonical section -> keywords that identify the heading
SECTION_KEYWORDS = {
    "introduction": ["introduction", "intro", "cover letter"],
    "needs": ["needs", "objectives", "client needs", "your needs"],
    "about": ["about us", "about meridian", "about"],
    "process": ["process", "our approach", "investment process"],
    "rationale": ["rationale", "recommendation", "strategy", "why this"],
    "risk_profile": ["risk profile", "risk"],
}

_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.*)$|^([A-Z][A-Za-z &/]{2,60}):?\s*$")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"\+?\d[\d\s()-]{8,}\d")
_AMOUNT = re.compile(r"(?:R|\$|£|€|ZAR|USD|GBP|EUR)\s?\d[\d,\s]*(?:\.\d+)?\s?(?:m|mn|k|bn|million)?",
                     re.IGNORECASE)


@dataclass
class Chunk:
    section: str
    text: str


def classify_heading(heading: str) -> str:
    lowered = heading.lower()
    for section, keywords in SECTION_KEYWORDS.items():
        if any(k in lowered for k in keywords):
            return section
    return "other"


def chunk_by_sections(text: str) -> list[Chunk]:
    chunks: list[Chunk] = []
    current_section, buffer = "other", []

    def flush() -> None:
        body = "\n".join(buffer).strip()
        if body:
            chunks.append(Chunk(section=current_section, text=body))

    for line in text.splitlines():
        match = _HEADING.match(line)
        heading = (match.group(1) or match.group(2) or "") if match else ""
        # Markdown headings always split; plain-text lines only if they name a known section.
        is_markdown = bool(match and match.group(1) is not None)
        if match and (is_markdown or classify_heading(heading) != "other"):
            flush()
            buffer = []
            current_section = classify_heading(heading)
        else:
            buffer.append(line)
    flush()
    return chunks


def sanitise(text: str, client_names: list[str] | None = None) -> str:
    text = _EMAIL.sub("[EMAIL]", text)
    text = _PHONE.sub("[PHONE]", text)
    text = _AMOUNT.sub("[AMOUNT]", text)
    for name in client_names or []:
        if name.strip():
            text = re.sub(re.escape(name.strip()), "[CLIENT]", text, flags=re.IGNORECASE)
    return text
