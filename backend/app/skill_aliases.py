"""Small alias list for skill normalisation (SRS §7.1: JS == JavaScript)."""

from __future__ import annotations

# canonical name -> aliases (all lower-case keys)
_ALIASES: dict[str, list[str]] = {
    "JavaScript": ["js", "javascript", "ecmascript"],
    "TypeScript": ["ts", "typescript"],
    "Python": ["python", "py"],
    "React": ["react", "reactjs", "react.js"],
    "Node.js": ["node", "nodejs", "node.js"],
    "SQL": ["sql", "mysql", "postgresql", "postgres"],
    "HTML": ["html", "html5"],
    "CSS": ["css", "css3"],
}

_LOOKUP: dict[str, str] = {
    alias: canonical for canonical, aliases in _ALIASES.items() for alias in aliases
}
# Canonical names map to themselves too.
_LOOKUP.update({name.lower(): name for name in _ALIASES})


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
