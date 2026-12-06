"""Assemble a whole tailored document from a base layout (Brief v18b, phase 1).

The base source stays byte for byte except for what dynamic mode is allowed to change: the experience and project
blocks, the summary text, the item lists of the skills lines, and the order of the sections.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from jobhunt.tailoring.blocks import Layout
from jobhunt.tailoring.texdoc import read_group, split_top_level


@dataclass(frozen=True)
class SkillSpan:
    group: str                         # the group name as the template shows it (plain)
    items: tuple[str, ...]             # raw items in source order
    span: tuple[int, int]              # offsets of the items text inside the skills section body


_CVSKILL = re.compile(r"\\cvskill\{(?P<g>[^}]*)\}\s*\{")
_BOLD_GROUP = re.compile(r"\\textbf\{(?P<g>[^}:]+?):?\}\s*(?P<brace>\{)?:?[ \t]*")


def parse_skill_spans(body: str) -> list[SkillSpan]:
    """Skill lines of a skills section with the exact span of each items list, so only the list is rewritten.

    Understood shapes: `\\cvskill{Group}{a, b}`, Jake's `\\textbf{Group}{: a, b}`, and `\\textbf{Group:} a, b` on its
    own line (with or without a leading `\\item`)."""
    found: dict[tuple[int, int], SkillSpan] = {}
    for match in _CVSKILL.finditer(body):
        try:
            inner, end = read_group(body, match.end() - 1)
        except ValueError:
            continue
        span = (match.end(), end - 1)
        found[span] = SkillSpan(match.group("g").strip(), tuple(split_top_level(inner)), span)
    for match in _BOLD_GROUP.finditer(body):
        if match.group("brace"):
            try:
                inner, end = read_group(body, match.start("brace"))
            except ValueError:
                continue
            stripped = inner.lstrip(": \t\n")
            start = match.start("brace") + 1 + (len(inner) - len(stripped))
            span = (start, end - 1)
            items = tuple(split_top_level(stripped))
        else:
            tail = body[match.end():]
            stops = [i for i in (tail.find("\\\\"), tail.find("\n")) if i >= 0]
            items_text = tail[: min(stops) if stops else len(tail)].rstrip()
            if not items_text.strip() or items_text.lstrip().startswith("\\textbf"):
                continue
            span = (match.end(), match.end() + len(items_text))
            items = tuple(split_top_level(items_text))
        if items:
            found.setdefault(span, SkillSpan(match.group("g").strip(), items, span))
    return sorted(found.values(), key=lambda item: item.span[0])


def replace_skill_items(body: str, chosen: dict[str, list[str]]) -> str:
    """Rewrite the items list of each skills line named in `chosen` (group -> raw items); other text is untouched."""
    out = body
    for item in sorted(parse_skill_spans(body), key=lambda s: -s.span[0]):
        replacement = chosen.get(item.group)
        if replacement:
            out = out[: item.span[0]] + ", ".join(replacement) + out[item.span[1]:]
    return out


def assemble_document(layout: Layout, *, project_blocks: list[str] | None = None,
                      experience_blocks: list[str] | None = None, summary: str | None = None,
                      skills: dict[str, list[str]] | None = None, section_order: list[str] | None = None) -> str:
    """The base source with blocks, summary, skill lists and section order replaced. An empty project list drops the
    projects section; everything else (preamble, header, education, additional information) is the base verbatim."""
    bodies: dict[int, str] = {}
    drop: set[int] = set()
    for index, section in enumerate(layout.sections):
        body = section.body
        if section.key == "projects" and project_blocks is not None and "project" in layout.shapes:
            shape = layout.shapes["project"]
            if project_blocks:
                body = shape.prefix + shape.separator.join(project_blocks) + shape.suffix
            else:
                drop.add(index)
        elif section.key == "experience" and experience_blocks and "experience" in layout.shapes:
            shape = layout.shapes["experience"]
            body = shape.prefix + shape.separator.join(experience_blocks) + shape.suffix
        elif section.key == "summary" and summary is not None:
            lead = body[: len(body) - len(body.lstrip())]
            trail = body[len(body.rstrip()):]
            body = lead + summary + trail
        elif section.key == "skills" and skills:
            body = replace_skill_items(body, skills)
        bodies[index] = body
    order = list(range(len(layout.sections)))
    if section_order:
        known = [i for i in order if layout.sections[i].key in section_order]
        wanted = iter(sorted(known, key=lambda i: section_order.index(layout.sections[i].key)))
        order = [next(wanted) if i in known else i for i in order]
    parts = [layout.head]
    for index in order:
        if index not in drop:
            parts.append(layout.sections[index].heading + bodies[index])
    parts.append(layout.tail)
    return "".join(parts)


__all__ = ["SkillSpan", "assemble_document", "parse_skill_spans", "replace_skill_items"]
