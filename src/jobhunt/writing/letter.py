"""Pure helpers for the shape of a cover letter: greeting, body, sign-off, evidence notes and company information.

The model writes the whole letter (greeting, body, "Sincerely," and a name placeholder); the app checks the structure, fixes the
greeting and sign-off deterministically, and puts the real name in only when the letter is exported.
"""

from __future__ import annotations

import re

from jobhunt.writing.copycheck import SIGNATURE_PLACEHOLDER

SIGN_OFF = "Sincerely,"
_GREETING = re.compile(r"^\s*(?:dear|hi|hello|greetings|to whom)\b[^\n]*", re.IGNORECASE)
_COMPANY_CUES = re.compile(
    r"(?i)\b(?:our (?:mission|vision|platform|customers|clients|product|products|team|company|values)|we are (?:a|an|the)\b|"
    r"we(?:'re| are) (?:building|on a mission|leading|helping)|about (?:us|the company)|who we are|"
    r"(?:is|are) (?:a|an|the) (?:leading|global|fast-growing|growing)|founded in|headquartered)")


def greeting_line(company: str, contact_name: str | None) -> str:
    """"Dear Priya Nair," when the posting names a person, else "Dear <Company> Hiring Team,"."""
    if contact_name:
        return f"Dear {contact_name},"
    return f"Dear {company.strip()} Hiring Team," if company.strip() else "Dear Hiring Team,"


def split_letter(text: str) -> tuple[str, str, str]:
    """(greeting, body, sign-off) of a letter. A missing greeting or sign-off comes back as an empty string."""
    lines = text.strip().splitlines()
    greeting = ""
    if lines and _GREETING.match(lines[0]):
        greeting = lines.pop(0).strip()
    sign_off = ""
    for index in range(len(lines) - 1, -1, -1):
        stripped = lines[index].strip().lower().rstrip(",")
        if stripped in {"sincerely", "regards", "best regards", "kind regards", "warm regards", "best wishes", "yours sincerely", "yours faithfully",
                    "yours truly", "respectfully", "cordially", "with thanks", "thanks", "thank you"} \
                and index >= len(lines) - 4:
            sign_off = "\n".join(lines[index:]).strip()
            lines = lines[:index]
            break
    return greeting, "\n".join(lines).strip(), sign_off


def format_graduation_value(raw: Any) -> str:
    """Normalise an education graduation field without doubling 'Expected' ('Expected 2027', '2027', 'May 2027')."""
    text = " ".join(str(raw or "").split()).strip()
    if not text:
        return ""
    if re.match(r"^(?:expected|exp\.?)\b", text, re.IGNORECASE):
        rest = re.sub(r"^(?:expected|exp\.?)\s*:?\s*", "", text, flags=re.IGNORECASE).strip()
        return f"Expected {rest}" if rest else "Expected"
    return f"Expected {text}"


def format_graduation_phrase(raw: Any) -> str:
    """Grammatical graduation clause for cover letters without 'in Expected ...'."""
    text = " ".join(str(raw or "").split()).strip()
    if not text:
        return ""
    cleaned = re.sub(r"^(?:expected|exp\.?)\s*:?\s*", "", text, flags=re.IGNORECASE).strip()
    return f"expected to graduate in {cleaned}" if cleaned else ""


def normalise_letter(text: str, greeting: str, *, signature: str = SIGNATURE_PLACEHOLDER) -> str:
    """The letter with the app's greeting, its body untouched (modulo duplicated 'in Expected'), and exact sign-off."""
    _, body, _ = split_letter(text)
    body = re.sub(
        r"\b(graduat(?:ing|e|ed)|graduation)\s+(?:in|on|by)\s+expected\s+(?=(?:[A-Za-z]+\s+)?\d{4}\b)",
        r"\1 in ",
        body,
        flags=re.IGNORECASE,
    )
    return f"{greeting}\n\n{body}\n\n{SIGN_OFF}\n{signature}"


def body_word_count(text: str) -> int:
    return len(split_letter(text)[1].split())


_SIGNATURE_PLACEHOLDER_RE = re.compile(
    r"\[(?:your|candidate|full|my|applicant|sender)?\s*name\]",
    re.IGNORECASE,
)


def with_name(text: str, name: str) -> str:
    """The exported letter: the placeholder replaced by the real name (the model never sees the name)."""
    return sign_letter(text, name)


def sign_letter(text: str, name: str) -> str:
    """Replace any signature placeholder (`[Your Name]`, `[Name]`, `[Candidate Name]`, etc.) with `name`.

    Idempotent: a letter already signed with `name` is returned unchanged.
    """
    clean_name = (name or "").strip()
    if not clean_name:
        return text
    signed = text.replace(SIGNATURE_PLACEHOLDER, clean_name)
    signed = _SIGNATURE_PLACEHOLDER_RE.sub(clean_name, signed)
    return signed


def evidence_note(label: str, fact_text: str) -> str:
    """A fact as a short evidence note, not a ready-made sentence: the text is cut at commas, colons, semicolons and brackets
    into fragments (what, how, result) so the writer has to compose its own sentences."""
    fragments = [piece.strip(" .") for piece in re.split(r"[,;:()]", fact_text) if piece.strip(" .")]
    return f"[{label}] " + " | ".join(fragments)


def company_sentences(description: str, company: str, limit: int = 4) -> list[str]:
    """Sentences of the posting that say something about the company (its name, its mission, "we are ...", "our platform")."""
    name = company.strip().lower()
    out: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", description):
        sentence = " ".join(sentence.split())
        if len(sentence) < 25 or len(sentence) > 320:
            continue
        low = sentence.lower()
        if (name and name in low and not re.search(r"(?i)equal opportunity|apply|resume|recruiter", low)) or _COMPANY_CUES.search(sentence):
            if sentence not in out:
                out.append(sentence)
        if len(out) >= limit:
            break
    return out


def posting_mentions_company(description: str, company: str) -> bool:
    return bool(company_sentences(description, company, limit=1))


__all__ = ["SIGN_OFF", "body_word_count", "company_sentences", "evidence_note", "format_graduation_phrase",
           "format_graduation_value", "greeting_line", "normalise_letter", "posting_mentions_company", "sign_letter",
           "split_letter", "with_name"]
