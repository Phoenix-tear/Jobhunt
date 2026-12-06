"""Template-aware block renderer (Brief v18b, phase 1).

The classic engine only reorders and selects blocks that already exist in the base `.tex`. To show a project that is
NOT in the base, this module learns how the template writes a project (and an experience) block from one real exemplar
of the base file and renders new blocks of the same shape:

* `analyze_layout` cuts the source into head, sections and entry blocks, keeping every block's raw text and the exact
  offsets of its slots (title, tech line, dates, ...) and of its bullets.
* `learn_block_templates` turns an exemplar block into a `BlockTemplate`: literals (macros, spacing, itemize options),
  slots with the way the template styles each one (`\\textbf{...}`, `\\emph{...}`, date format, tech-line separator,
  `\\href` around a title), and the bullet run (opening, separator between bullets, closing).
* `render_block` fills the slots of a template. Slot text is escaped; bullets are passed in as ready LaTeX and the
  engine only ever supplies the exact text of approved fact variants.
* `round_trip_problems` re-renders every real block of the base from its own plain values and compares it with the
  source. A template that fails stays out of dynamic mode (`DynamicSupport.can_tailor` is False and says why).

Nothing here writes resume content: it places text it is given.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from jobhunt.tailoring.texdoc import _COMMENT_LINE, _ITEMIZE_BEGIN, _SECTION, _SECTION_KEYS, _extract_bullets, read_group

NEEDS_TEXT_ESCAPES = {
    "\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}",
    "~": r"\textasciitilde{}", "^": r"\textasciicircum{}", "<": r"\textless{}", ">": r"\textgreater{}",
    "|": r"\textbar{}",
}


def escape_text(text: str) -> str:
    """Escape plain text for the document body (a superset of `texdoc.escape_latex`: also < > |)."""
    return "".join(NEEDS_TEXT_ESCAPES.get(char, char) for char in text)


_UNESCAPES = {r"\&": "&", r"\%": "%", r"\$": "$", r"\#": "#", r"\_": "_", r"\{": "{", r"\}": "}",
              r"\textasciitilde{}": "~", r"\textasciicircum{}": "^", r"\textless{}": "<", r"\textgreater{}": ">",
              r"\textbar{}": "|", r"\textbackslash{}": "\\", r"\,": " ", "\\ ": " "}
_UNESCAPE = re.compile("|".join(re.escape(key) for key in sorted(_UNESCAPES, key=len, reverse=True)) + "|~")


def unescape_text(raw: str) -> str:
    """Plain text of an escaped run (one pass, so an unescaped character is never unescaped again)."""
    return _UNESCAPE.sub(lambda m: " " if m.group(0) == "~" else _UNESCAPES[m.group(0)], raw)


# --- slot styles ---------------------------------------------------------------------------------------------------

_WRAPPER = re.compile(r"\\(?:textbf|textit|emph|small|footnotesize|scriptsize|large|Large|underline|textsc|textrm|textsf|"
                      r"texttt|normalsize|textcolor\{[^}]*\})\{")
_SIMPLE_INNER = re.compile(r"(?:[^\\{}]|\\[&%$#_{},  ]|\\textasciitilde\{\}|\\textless\{\}|\\textgreater\{\}|\\textbar\{\})*")
_HREF = re.compile(r"^\\href\{(?P<url>[^}]*)\}\{")
_ANY_HREF = re.compile(r"\\href\{(?P<url>[^}]*)\}\{")


@dataclass(frozen=True)
class SlotStyle:
    """How a template writes one slot: wrappers around the (escaped) text, plus an optional `\\href` around it all."""

    prefix: str = ""
    suffix: str = ""
    constant: str | None = None          # the exemplar slot was empty or not plain text: always this raw text
    href: bool = False                   # the exemplar wrapped the slot in \href{url}{...}
    href_inner: bool = False             # the link sits inside the wrappers: \textbf{\href{url}{text}}
    approximate: bool = False            # the exemplar slot had markup we cannot reproduce from plain text

    def render(self, text: str, url: str = "") -> str:
        if self.constant is not None:
            return self.constant
        core = escape_text(text)
        if self.href_inner and url:
            core = f"\\href{{{url}}}{{{core}}}"
        inner = f"{self.prefix}{core}{self.suffix}"
        if self.href and url:
            return f"\\href{{{url}}}{{{inner}}}"
        return inner

    def render_raw(self, raw_inner: str) -> str:
        return f"{self.prefix}{raw_inner}{self.suffix}"


def learn_slot_style(raw: str) -> tuple[SlotStyle, str]:
    """(style, plain text) of one exemplar slot. Peels `\\textbf{`-like wrappers (and one `\\href{url}{...}`)."""
    stripped = raw.strip()
    lead = raw[: len(raw) - len(raw.lstrip())]
    trail = raw[len(raw.rstrip()):]
    if not stripped:
        return SlotStyle(constant=raw), ""
    prefix, suffix, rest = lead, trail, stripped
    href = False
    link = _HREF.match(rest)
    if link:
        try:
            inner, end = read_group(rest, link.end() - 1)
        except ValueError:
            return SlotStyle(constant=raw, approximate=True), unescape_text(raw)
        if end == len(rest):
            href, rest = True, inner
    while True:
        match = _WRAPPER.match(rest)
        if not match:
            break
        try:
            inner, end = read_group(rest, match.end() - 1)
        except ValueError:
            break
        if end != len(rest):
            break
        prefix += rest[: match.end()]
        suffix = "}" + suffix
        rest = inner
    href_inner = False
    if not href:
        inside = _HREF.match(rest)
        if inside:
            try:
                inner, end = read_group(rest, inside.end() - 1)
            except ValueError:
                inner, end = "", -1
            if end == len(rest):
                href_inner, rest = True, inner
    if _SIMPLE_INNER.fullmatch(rest):
        return SlotStyle(prefix=prefix, suffix=suffix, href=href, href_inner=href_inner), unescape_text(rest)
    return SlotStyle(prefix=prefix, suffix=suffix, href=href, href_inner=href_inner, approximate=True), unescape_text(rest)


# --- dates ---------------------------------------------------------------------------------------------------------

MONTHS_ABBR = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
MONTHS_FULL = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
               "November", "December")
_PRESENT_WORDS = {"present", "current", "now", "ongoing", "today", "till date", "to date"}
_RANGE_SEP = re.compile(r"(?P<sep>\s*(?:---|--|–|—)\s*|\s+-\s+|\s+to\s+)")


def parse_date(text: str) -> tuple[int, int | None] | str | None:
    """(year, month or None), "present", or None when the text is not a date."""
    value = text.strip().replace("~", " ")
    if not value:
        return None
    if value.lower() in _PRESENT_WORDS:
        return "present"
    match = re.fullmatch(r"(\d{4})(?:[-/.](\d{1,2})(?:[-/.]\d{1,2})?)?", value)
    if match:
        month = int(match.group(2)) if match.group(2) else None
        return (int(match.group(1)), month if month and 1 <= month <= 12 else None)
    match = re.fullmatch(r"(\d{1,2})[/.-](\d{4})", value)
    if match and 1 <= int(match.group(1)) <= 12:
        return (int(match.group(2)), int(match.group(1)))
    match = re.fullmatch(r"([A-Za-z]{3,9})\.?,?\s+(\d{4})", value)
    if match:
        name = match.group(1).lower()
        for index, full in enumerate(MONTHS_FULL):
            if name == full.lower() or name == full[:3].lower() or (name == "sept" and index == 8):
                return (int(match.group(2)), index + 1)
    return None


@dataclass(frozen=True)
class DateStyle:
    month: str = "abbr"          # abbr | full | numeric | none
    sep: str = " -- "
    present: str = "Present"
    single: bool = False         # the exemplar showed one date only
    learned: bool = False

    def one(self, parsed: tuple[int, int | None]) -> str:
        year, month = parsed
        if month is None or self.month == "none":
            return str(year)
        if self.month == "full":
            return f"{MONTHS_FULL[month - 1]} {year}"
        if self.month == "numeric":
            return f"{month:02d}/{year}"
        return f"{MONTHS_ABBR[month - 1]} {year}"

    def format(self, start: str, end: str = "") -> str:
        """Render a start/end pair the way the template writes dates; unparseable text is passed through escaped."""
        first = parse_date(start)
        if not isinstance(first, tuple):
            literal = " ".join(part for part in (start.strip(), end.strip()) if part)
            return escape_text(literal)
        second = parse_date(end) if end.strip() else "present"
        if self.single:
            return self.one(first)
        if isinstance(second, tuple):
            return f"{self.one(first)}{self.sep}{self.one(second)}"
        if second == "present":
            return f"{self.one(first)}{self.sep}{self.present}"
        return f"{self.one(first)}{self.sep}{escape_text(end.strip())}"


def learn_date_style(text: str) -> DateStyle:
    """Learn month format, range separator and the word for an open end from an exemplar date text."""
    value = text.strip().replace("~", " ")
    match = _RANGE_SEP.search(value)
    if not match:
        parsed = parse_date(value)
        if isinstance(parsed, tuple):
            return DateStyle(month=_month_style(value), single=True, learned=True)
        return DateStyle()
    left, right = value[: match.start()], value[match.end():]
    if not isinstance(parse_date(left), tuple):
        return DateStyle()
    present = right if isinstance(parse_date(right), str) else "Present"
    return DateStyle(month=_month_style(left), sep=match.group("sep").replace("  ", " "), present=present, learned=True)


def _month_style(text: str) -> str:
    if re.fullmatch(r"\d{4}", text.strip()):
        return "none"
    if re.fullmatch(r"\d{1,2}[/.-]\d{4}|\d{4}[-/.]\d{1,2}.*", text.strip()):
        return "numeric"
    word = re.match(r"([A-Za-z]+)", text.strip())
    if word and len(word.group(1)) > 4:
        return "full"
    return "abbr"


# --- block parts ---------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Part:
    kind: str                        # lit | slot
    text: str = ""                   # literal text, or the slot name
    only_if: str = ""                # literal emitted only when this slot has a non-empty value


@dataclass(frozen=True)
class BlockTemplate:
    template_id: str
    kind: str                        # project | experience
    macro: str                       # macro name of the exemplar block (for messages)
    parts: tuple[Part, ...]          # everything before the bullets
    bullet_open: str                 # text between the last head part and the first bullet
    bullet_sep: str                  # text between two bullets
    bullet_close: str                # text after the last bullet up to the end of the block
    styles: dict[str, SlotStyle] = field(default_factory=dict)
    date_style: DateStyle = field(default_factory=DateStyle)
    tech_sep: str = ", "
    exemplar: str = ""
    notes: tuple[str, ...] = ()

    @property
    def slot_names(self) -> tuple[str, ...]:
        return tuple(part.text for part in self.parts if part.kind == "slot")


@dataclass
class BlockValues:
    """What goes into a block. Plain strings are escaped and styled; `raw` slots are inserted exactly as given."""

    title: str = ""
    stack: list[str] = field(default_factory=list)
    start: str = ""
    end: str = ""
    dates_text: str = ""             # a ready date text (used instead of start/end when set)
    org: str = ""
    location: str = ""
    role: str = ""
    link: str = ""
    bullets: list[str] = field(default_factory=list)       # ready LaTeX, never plain text
    raw: dict[str, str] = field(default_factory=dict)      # slot name -> exact raw LaTeX


def render_block(template: BlockTemplate, values: BlockValues) -> str:
    out: list[str] = []
    slot_text: dict[str, str] = {}
    for part in template.parts:
        if part.kind == "slot":
            slot_text[part.text] = _slot(template, part.text, values)
    for part in template.parts:
        if part.kind == "lit":
            if part.only_if and not _plain_slot_value(part.only_if, values):
                continue
            out.append(part.text)
        else:
            out.append(slot_text[part.text])
    if values.bullets:
        out.append(template.bullet_open)
        out.append(template.bullet_sep.join(_bullet_chunk(b) for b in values.bullets))
        out.append(template.bullet_close)
    else:
        out.append(template.bullet_close if template.bullet_close else "")
    return "".join(out)


def _bullet_chunk(bullet: str) -> str:
    return bullet


def _plain_slot_value(name: str, values: BlockValues) -> str:
    if name in values.raw:
        return values.raw[name]
    return {"title": values.title, "stack": ", ".join(values.stack), "dates": values.dates_text or values.start,
            "org": values.org, "location": values.location, "role": values.role}.get(name, "")


def _slot(template: BlockTemplate, name: str, values: BlockValues) -> str:
    style = template.styles.get(name, SlotStyle())
    if name in values.raw:
        return values.raw[name]
    if style.constant is not None:
        return style.constant
    if name == "dates":
        if values.dates_text:
            return style.prefix + escape_text(values.dates_text) + style.suffix
        return style.prefix + template.date_style.format(values.start, values.end) + style.suffix \
            if values.start.strip() else style.prefix + style.suffix
    if name == "stack":
        return style.render(template.tech_sep.join(values.stack))
    if name == "title":
        return style.render(values.title, values.link)
    if name == "org":
        return style.render(values.org)
    if name == "location":
        return style.render(values.location)
    if name == "role":
        return style.render(values.role)
    return style.render("")


# --- layout: head, sections, entry blocks ----------------------------------------------------------------------------


@dataclass(frozen=True)
class RawEntry:
    kind: str                                    # project | experience
    raw: str
    slots: dict[str, str]                        # slot name -> exact raw text
    slot_spans: dict[str, tuple[int, int]]       # offsets inside `raw`
    bullets: tuple[str, ...]
    bullet_spans: tuple[tuple[int, int], ...]
    macro: str
    composite: tuple[tuple[str, str], ...] = ()  # literals inside a composite slot, e.g. (("stack", " $|$ "),)


@dataclass(frozen=True)
class SectionSpan:
    key: str
    heading: str                                 # the raw `\section{...}` text
    body: str


@dataclass
class EntryShape:
    """How the entry blocks of one section sit inside the section body."""

    prefix: str = ""
    suffix: str = ""
    separator: str = "\n"
    entries: list[RawEntry] = field(default_factory=list)


@dataclass
class Layout:
    template_id: str
    head: str
    sections: list[SectionSpan]
    tail: str
    shapes: dict[str, EntryShape] = field(default_factory=dict)         # project | experience
    problems: list[str] = field(default_factory=list)

    def section(self, key: str) -> SectionSpan | None:
        return next((s for s in self.sections if s.key == key), None)


def _locate(raw: str, pieces: list[str], start: int = 0) -> list[tuple[int, int]] | None:
    spans: list[tuple[int, int]] = []
    cursor = start
    for piece in pieces:
        index = raw.find(piece, cursor)
        if index < 0:
            return None
        spans.append((index, index + len(piece)))
        cursor = index + len(piece)
    return spans


def _skip_ws(text: str, index: int) -> int:
    while index < len(text) and text[index] in " \n\t\r":
        index += 1
    return index


def _groups(text: str, index: int, count: int) -> tuple[list[tuple[int, int]], int] | None:
    spans: list[tuple[int, int]] = []
    cursor = index
    try:
        for _ in range(count):
            cursor = _skip_ws(text, cursor)
            inner, end = read_group(text, cursor)
            spans.append((cursor + 1, end - 1))
            cursor = end
    except ValueError:
        return None
    return spans, cursor


def _make_entry(kind: str, macro: str, text: str, start: int, end: int, slot_spans: dict[str, tuple[int, int]],
                body_span: tuple[int, int], composite: tuple[tuple[str, str], ...] = ()) -> RawEntry | None:
    raw = text[start:end]
    body = text[body_span[0]:body_span[1]]
    bullets = _extract_bullets(body)
    located = _locate(body, bullets)
    if located is None:
        return None
    spans = tuple((body_span[0] + a - start, body_span[0] + b - start) for a, b in located)
    rel = {name: (a - start, b - start) for name, (a, b) in slot_spans.items()}
    return RawEntry(kind, raw, {name: raw[a:b] for name, (a, b) in rel.items()}, rel, tuple(bullets), spans, macro,
                    composite)


def _split_heading(text: str, offset: int) -> tuple[dict[str, tuple[int, int]], tuple[tuple[str, str], ...]]:
    """Jake's project heading `\\textbf{Name} $|$ \\emph{Stack}` -> title span, stack span, and the literal between."""
    match = re.search(r"\s*(?:\$\|\$|\|)\s*", text)
    if not match:
        return {"title": (offset, offset + len(text))}, ()
    return ({"title": (offset, offset + match.start()), "stack": (offset + match.end(), offset + len(text))},
            (("stack", text[match.start():match.end()]),))


def _entries_custom(kind: str, text: str) -> list[RawEntry] | None:
    macro = "projectitem" if kind == "project" else "experienceitem"
    names = ("title", "stack", "dates") if kind == "project" else ("title", "dates", "org")
    entries: list[RawEntry] = []
    index = 0
    marker = f"\\{macro}"
    while True:
        start = text.find(marker, index)
        if start < 0:
            break
        got = _groups(text, start + len(marker), 4)
        if got is None:
            return None
        spans, end = got
        slots = {names[i]: spans[i] for i in range(3)}
        entry = _make_entry(kind, macro, text, start, end, slots, spans[3])
        if entry is None:
            return None
        entries.append(entry)
        index = end
    return entries


def _entries_jakes(kind: str, text: str) -> list[RawEntry] | None:
    macro = "resumeProjectHeading" if kind == "project" else "resumeSubheading"
    marker = f"\\{macro}"
    starts = [m.start() for m in re.finditer(re.escape(marker) + r"(?![A-Za-z])", text)]
    list_end = text.rfind("\\resumeSubHeadingListEnd")
    stop_all = list_end if list_end >= 0 else len(text)
    entries: list[RawEntry] = []
    for position, start in enumerate(starts):
        stop = starts[position + 1] if position + 1 < len(starts) else stop_all
        if kind == "experience":
            got = _groups(text, start + len(marker), 4)
            if got is None:
                return None
            spans, after = got
            slots = {"title": spans[0], "dates": spans[1], "org": spans[2], "location": spans[3]}
            composite: tuple[tuple[str, str], ...] = ()
        else:
            got = _groups(text, start + len(marker), 2)
            if got is None:
                return None
            spans, after = got
            heading_slots, composite = _split_heading(text[spans[0][0]:spans[0][1]], spans[0][0])
            slots = {**heading_slots, "dates": spans[1]}
        end = len(text[:stop].rstrip())
        entry = _make_entry(kind, macro, text, start, end, slots, (after, end), composite)
        if entry is None:
            return None
        entries.append(entry)
    return entries


_HEADLINE = re.compile(r"^(?P<title>.+?)(?:(?P<sep>\s*(?:---|--|–|—|\|)\s*)(?P<mid>.+?))?(?P<fill>\s*\\hfill\s*)(?P<dates>.+)$")


def _entries_plain(kind: str, text: str) -> list[RawEntry] | None:
    entries: list[RawEntry] = []
    pos = 0
    for match in _ITEMIZE_BEGIN.finditer(text):
        end_itemize = text.find("\\end{itemize}", match.end())
        if end_itemize < 0:
            return None
        end = end_itemize + len("\\end{itemize}")
        header_region = text[pos:match.start()]
        header_start = pos + (len(header_region) - len(header_region.lstrip()))
        header_raw = text[header_start:match.start()]
        lines = [line for line in header_raw.splitlines() if line.strip()]
        if len(lines) != 1:
            return None
        line = lines[0]
        line_start = text.find(line, header_start)
        parsed = _HEADLINE.match(line.strip())
        if not parsed:
            return None
        base = line_start + (len(line) - len(line.lstrip()))
        slots: dict[str, tuple[int, int]] = {"title": (base + parsed.start("title"), base + parsed.end("title")),
                                             "dates": (base + parsed.start("dates"), base + parsed.end("dates"))}
        composite: list[tuple[str, str]] = []
        mid_name = "stack" if kind == "project" else "org"
        if parsed.group("mid"):
            slots[mid_name] = (base + parsed.start("mid"), base + parsed.end("mid"))
            composite.append((mid_name, parsed.group("sep")))
        composite.append(("dates", parsed.group("fill")))
        entry = _make_entry(kind, "plain_entry", text, header_start, end, slots, (match.end(), end_itemize),
                            tuple(composite))
        if entry is None:
            return None
        entries.append(entry)
        pos = end
    return entries


def _entries_awesome(kind: str, text: str) -> list[RawEntry] | None:
    entries: list[RawEntry] = []
    index = 0
    while True:
        start = text.find("\\cventry", index)
        if start < 0:
            break
        got = _groups(text, start + len("\\cventry"), 5)
        if got is None:
            return None
        spans, end = got
        if kind == "project":
            slots = {"role": spans[0], "title": spans[1], "stack": spans[2], "dates": spans[3]}
        else:
            slots = {"title": spans[0], "org": spans[1], "location": spans[2], "dates": spans[3]}
        entry = _make_entry(kind, "cventry", text, start, end, slots, spans[4])
        if entry is None:
            return None
        entries.append(entry)
        index = end
    return entries


_SEGMENTERS = {"custom_macros": _entries_custom, "jakes_resume": _entries_jakes, "plain_itemize": _entries_plain,
               "awesome_cv": _entries_awesome}


def analyze_layout(source: str) -> Layout:
    """Cut a resume source into head, sections and entry blocks (project and experience)."""
    from jobhunt.resumes.templates import detect_template

    template_id = detect_template(source)
    end_doc = source.find("\\end{document}")
    end_doc = end_doc if end_doc >= 0 else len(source)
    matches = list(_SECTION.finditer(source[:end_doc]))
    layout = Layout(template_id, source[: matches[0].start()] if matches else source[:end_doc], [], source[end_doc:])
    for position, match in enumerate(matches):
        stop = matches[position + 1].start() if position + 1 < len(matches) else end_doc
        key = _SECTION_KEYS.get(match.group(1).strip().lower(), f"raw:{match.group(1).strip()}")
        body = source[match.end():stop]
        if key in {"experience", "projects"}:
            body = _COMMENT_LINE.sub("", body)
        layout.sections.append(SectionSpan(key, source[match.start():match.end()], body))
    segmenter = _SEGMENTERS.get(template_id)
    if segmenter is None:
        layout.problems.append(f"the template '{template_id}' has no block renderer (facts and letters only)")
        return layout
    for kind, key in (("experience", "experience"), ("project", "projects")):
        section = layout.section(key)
        if section is None:
            continue
        entries = segmenter(kind, section.body)
        if entries is None:
            layout.problems.append(f"could not cut the {key} section into blocks (unbalanced braces or an unusual header)")
            continue
        if not entries:
            continue
        shape = EntryShape(entries=entries)
        starts = _entry_offsets(section.body, entries)
        if starts is None:
            layout.problems.append(f"could not align the {key} blocks with the source")
            continue
        shape.prefix = section.body[: starts[0][0]]
        shape.suffix = section.body[starts[-1][1]:]
        if len(starts) > 1:
            gaps = [section.body[starts[i][1]:starts[i + 1][0]] for i in range(len(starts) - 1)]
            shape.separator = max(set(gaps), key=gaps.count)
        else:
            shape.separator = "\n"
        layout.shapes[kind] = shape
    return layout


def _entry_offsets(body: str, entries: list[RawEntry]) -> list[tuple[int, int]] | None:
    spans: list[tuple[int, int]] = []
    cursor = 0
    for entry in entries:
        index = body.find(entry.raw, cursor)
        if index < 0:
            return None
        spans.append((index, index + len(entry.raw)))
        cursor = index + len(entry.raw)
    return spans


# --- learning ----------------------------------------------------------------------------------------------------------


def learn_block_template(template_id: str, entry: RawEntry, exemplar_pool: list[RawEntry] | None = None) -> BlockTemplate:
    """A `BlockTemplate` from one exemplar block. `exemplar_pool` is searched for a block with two or more bullets so
    the separator between bullets is read from real text, not guessed."""
    pool = exemplar_pool or [entry]
    chosen = next((e for e in pool if len(e.bullets) >= 2), entry)
    notes: list[str] = []
    ordered = sorted(chosen.slot_spans.items(), key=lambda item: item[1][0])
    parts: list[Part] = []
    styles: dict[str, SlotStyle] = {}
    cursor = 0
    composite = dict((slot, literal) for slot, literal in chosen.composite)
    plain_values: dict[str, str] = {}
    for name, (start, end) in ordered:
        literal = chosen.raw[cursor:start]
        only_if = ""
        if name in composite and composite[name].strip() and composite[name] == literal and name in {"stack", "org"}:
            only_if = name
        if literal or only_if:
            parts.append(Part("lit", literal, only_if))
        style, plain_text = learn_slot_style(chosen.raw[start:end])
        styles[name] = style
        plain_values[name] = plain_text
        if style.approximate:
            notes.append(f"slot '{name}' has markup that is only approximated for new blocks")
        parts.append(Part("slot", name))
        cursor = end
    if chosen.bullet_spans:
        first_start = chosen.bullet_spans[0][0]
        parts.append(Part("lit", chosen.raw[cursor:first_start]))
        # the separator between bullets, then the closing text
        if len(chosen.bullet_spans) >= 2:
            sep = chosen.raw[chosen.bullet_spans[0][1]:chosen.bullet_spans[1][0]]
        else:
            tail = chosen.raw[chosen.bullet_spans[0][1]:]
            opening = chosen.raw[cursor:first_start]
            closer = tail.split("\n", 1)[0] if "\n" in tail else ""
            last_line = opening.rsplit("\n", 1)[-1]
            sep = f"{closer}\n{last_line}"
            notes.append("only one bullet in the exemplar: the bullet separator is inferred")
        close = chosen.raw[chosen.bullet_spans[-1][1]:]
        opening_text = parts.pop().text
        template = BlockTemplate(template_id, chosen.kind, chosen.macro, tuple(parts), opening_text, sep, close, styles,
                                 learn_date_style(plain_values.get("dates", "")), _tech_sep(plain_values.get("stack", "")),
                                 chosen.raw, tuple(notes))
    else:
        template = BlockTemplate(template_id, chosen.kind, chosen.macro, tuple(parts), "", "", chosen.raw[cursor:], styles,
                                 learn_date_style(plain_values.get("dates", "")), _tech_sep(plain_values.get("stack", "")),
                                 chosen.raw, tuple(notes) + ("the exemplar has no bullets",))
    return template


def _tech_sep(stack_plain: str) -> str:
    for candidate in (" · ", " | ", " / ", "; ", ", "):
        if candidate in stack_plain:
            return candidate
    return ", "


def values_from_entry(entry: RawEntry, *, passthrough: bool) -> BlockValues:
    """Values of a real block. `passthrough=True` keeps every slot exactly (same template); False converts the slots to
    plain text so another template can style them."""
    values = BlockValues(bullets=list(entry.bullets))
    texts: dict[str, str] = {}
    styles: dict[str, SlotStyle] = {}
    for name, raw in entry.slots.items():
        style, text = learn_slot_style(raw)
        texts[name], styles[name] = text, style
    if passthrough:
        values.raw = dict(entry.slots)
    values.title = texts.get("title", "")
    values.org = texts.get("org", "")
    values.location = texts.get("location", "")
    values.role = texts.get("role", "")
    stack_sep = _tech_sep(texts.get("stack", ""))
    values.stack = [item.strip() for item in texts.get("stack", "").split(stack_sep) if item.strip()] \
        if texts.get("stack") else []
    values.dates_text = texts.get("dates", "")
    href = _ANY_HREF.search(entry.slots.get("title", ""))
    values.link = href.group("url") if href else ""
    return values


@dataclass
class DynamicSupport:
    """Whether dynamic mode can use this base, and the learned templates."""

    template_id: str
    can_tailor: bool
    reasons: list[str] = field(default_factory=list)
    project: BlockTemplate | None = None
    experience: BlockTemplate | None = None
    layout: Layout | None = field(default=None, repr=False)

    def as_dict(self) -> dict[str, Any]:
        return {"template_id": self.template_id, "dynamic_ready": self.can_tailor, "reasons": list(self.reasons),
                "project_block": bool(self.project), "experience_block": bool(self.experience),
                "notes": [n for t in (self.project, self.experience) if t for n in t.notes]}


def round_trip_problems(layout: Layout, project: BlockTemplate | None, experience: BlockTemplate | None) -> list[str]:
    """Re-render every real block from its own values; any difference is a reason to keep dynamic mode off."""
    problems: list[str] = []
    for kind, template in (("project", project), ("experience", experience)):
        shape = layout.shapes.get(kind)
        if shape is None or template is None:
            continue
        for entry in shape.entries:
            same = render_block(template, values_from_entry(entry, passthrough=True))
            if _squash(same) != _squash(entry.raw):
                problems.append(f"{kind} block '{entry.slots.get('title', '')[:30]}' does not re-render identically")
                continue
            styled = render_block(template, values_from_entry(entry, passthrough=False))
            if _squash(styled) != _squash(entry.raw):
                problems.append(
                    f"{kind} block '{entry.slots.get('title', '')[:30]}' cannot be rebuilt from plain values "
                    f"(markup the renderer would not reproduce)")
    return problems


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("~", " ")).strip()


def learn_block_templates(source: str) -> DynamicSupport:
    """Analyse a base `.tex` for dynamic mode: segment, learn a project and an experience template, round-trip them."""
    layout = analyze_layout(source)
    support = DynamicSupport(layout.template_id, False, list(layout.problems), layout=layout)
    if layout.template_id not in _SEGMENTERS:
        support.reasons.insert(0, f"template '{layout.template_id}' is not supported for dynamic tailoring; "
                                  "classic tailoring or facts and letters only")
        return support
    project_shape, experience_shape = layout.shapes.get("project"), layout.shapes.get("experience")
    if project_shape is None:
        support.reasons.append("no real project block in the base to learn from (add one project to the .tex)")
    else:
        support.project = learn_block_template(layout.template_id, project_shape.entries[0], project_shape.entries)
    if experience_shape is None:
        support.reasons.append("no real experience block in the base to learn from")
    else:
        support.experience = learn_block_template(layout.template_id, experience_shape.entries[0], experience_shape.entries)
    if support.project is None or layout.problems:
        support.can_tailor = False
        return support
    failures = round_trip_problems(layout, support.project, support.experience)
    if failures:
        support.reasons.extend(failures[:4])
        support.can_tailor = False
        return support
    support.can_tailor = True
    return support


__all__ = ["BlockTemplate", "BlockValues", "DateStyle", "DynamicSupport", "Layout", "Part", "RawEntry", "SectionSpan",
           "SlotStyle", "analyze_layout", "escape_text", "learn_block_template", "learn_block_templates",
           "learn_date_style", "learn_slot_style", "parse_date", "render_block", "round_trip_problems", "unescape_text",
           "values_from_entry"]
