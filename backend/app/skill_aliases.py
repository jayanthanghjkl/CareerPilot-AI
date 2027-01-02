"""Skill alias list + known-skill vocabulary (SRS §7.1: JS == JavaScript).

``normalize_skill`` canonicalises a single skill name. ``find_known_skills``
is the *recognised skill* detector used by the heuristic job extractor, the
matcher (candidate skills mentioned inside project/experience facts), and
evidence validation step 3 (§7.2) — one vocabulary everywhere.
"""

from __future__ import annotations

import re

# canonical name -> aliases (all lower-case keys)
_ALIASES: dict[str, list[str]] = {
    "JavaScript": ["js", "javascript", "ecmascript"],
    "TypeScript": ["ts", "typescript"],
    "Python": ["python", "py"],
    "Java": ["java"],
    "C": ["c"],
    "C++": ["c++", "cpp"],
    "C#": ["c#", "csharp"],
    "Go": ["go", "golang"],
    "Rust": ["rust"],
    "React": ["react", "reactjs", "react.js"],
    "Node.js": ["node", "nodejs", "node.js"],
    "Django": ["django"],
    "Flask": ["flask"],
    "FastAPI": ["fastapi"],
    "REST APIs": ["rest apis", "rest api", "restful apis", "restful api", "apis", "api"],
    "SQL": ["sql", "mysql", "postgresql", "postgres"],
    "PostgreSQL": ["postgresql", "postgres"],
    "MySQL": ["mysql"],
    "MongoDB": ["mongodb", "mongo"],
    "HTML": ["html", "html5"],
    "CSS": ["css", "css3"],
    "Git": ["git", "github"],
    "Docker": ["docker"],
    "Kubernetes": ["kubernetes", "k8s"],
    "AWS": ["aws", "amazon web services"],
    "Azure": ["azure", "microsoft azure"],
    "Google Cloud": ["gcp", "google cloud", "google cloud platform"],
    "Machine Learning": ["machine learning", "ml"],
    "Data Analysis": ["data analysis", "data analytics"],
    "Excel": ["excel", "ms excel", "microsoft excel"],
    "Power BI": ["power bi", "powerbi"],
    "Tableau": ["tableau"],
    "Testing": ["testing", "unit testing", "pytest"],
}

_LOOKUP: dict[str, str] = {
    alias: canonical for canonical, aliases in _ALIASES.items() for alias in aliases
}
# Canonical names map to themselves too.
_LOOKUP.update({name.lower(): name for name in _ALIASES})

KNOWN_SKILLS: tuple[str, ...] = tuple(_ALIASES.keys())

# Longest aliases first so e.g. "react.js" wins over "react", "c++" over "c".
_ALIAS_PATTERNS: list[tuple[str, re.Pattern[str]]] = sorted(
    (
        (alias, re.compile(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", re.IGNORECASE))
        for alias in _LOOKUP
    ),
    key=lambda item: -len(item[0]),
)


def normalize_skill(skill: str) -> str:
    cleaned = " ".join(skill.strip().split())
    return _LOOKUP.get(cleaned.lower(), cleaned)


def normalize_skills(skills: list[str]) -> list[str]:
    """Normalise, drop blanks, de-dupe preserving first-seen order."""
    seen: set[str] = set()
    out: list[str] = []
    for skill in skills:
        canonical = normalize_skill(skill)
        key = canonical.lower()
        if canonical and key not in seen:
            seen.add(key)
            out.append(canonical)
    return out


def find_known_skills(text: str) -> list[str]:
    """Canonical known skills mentioned in text, in first-mention order."""
    found: dict[str, int] = {}
    for alias, pattern in _ALIAS_PATTERNS:
        canonical = _LOOKUP[alias]
        match = pattern.search(text)
        if match and (canonical not in found or match.start() < found[canonical]):
            found[canonical] = match.start()
    return [skill for skill, _ in sorted(found.items(), key=lambda item: item[1])]
