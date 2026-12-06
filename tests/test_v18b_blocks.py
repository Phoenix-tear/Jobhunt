"""v18b phase 1: the template-aware block renderer. Synthetic fixtures only; compile tests need Tectonic and skip otherwise."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest

from jobhunt.tailoring.assemble import assemble_document, parse_skill_spans, replace_skill_items
from jobhunt.tailoring.blocks import (
    BlockValues, DateStyle, analyze_layout, escape_text, learn_block_templates, learn_date_style, learn_slot_style, parse_date,
    render_block, unescape_text, values_from_entry,
)
from tests import synthetic_persona as persona

FIXTURES = Path(__file__).resolve().parent / "fixtures"
RESUMES = FIXTURES / "resumes"
PROJECT_ROOT = Path(__file__).resolve().parent.parent

TAILORABLE = ["custom_macros", "jakes_resume", "plain_itemize", "awesome_cv"]
REFUSED = [("fixture_moderncv.tex", "moderncv"), ("fixture_unsupported_odd.tex", "unsupported")]


def source_of(template: str) -> str:
    return (RESUMES / f"fixture_{template}.tex").read_text(encoding="utf-8")


def engine_or_skip():  # noqa: ANN201
    from jobhunt.tailoring.latex import SubprocessCompiler

    try:
        return SubprocessCompiler(PROJECT_ROOT)
    except FileNotFoundError:
        pytest.skip("no LaTeX engine found (Tectonic): compile checks skipped")


def values_for(item: dict, bullets: list[str] | None = None) -> BlockValues:
    return BlockValues(title=item["title"], stack=list(item["stack"]), start=item["start"], end=item["end"],
                       role=item["role"], bullets=bullets if bullets is not None else [escape_text(f[0]) for f in item["facts"][:3]])


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("~", " ")).strip()


# --- escaping -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("text", [
    "Cut p99 latency by 35% & saved $2M", "Wrote C# and F# tools_v2 #1", "Used <b> tags | pipes", "Plain sentence.",
    "50,000 ops/sec at 2 ms", "Rust ~ Go", "100% of {braces}",
])
def test_escape_round_trip(text: str) -> None:
    assert unescape_text(escape_text(text)) == text


def test_escape_never_leaves_a_bare_special_character() -> None:
    escaped = escape_text("a & b % c $ d # e _ f")
    for bare in re.finditer(r"(?<!\\)[&%$#_]", escaped):
        pytest.fail(f"bare special character in {escaped!r} at {bare.start()}")


# --- slots and dates ----------------------------------------------------------------------------------------------


def test_slot_style_peels_wrappers_and_links() -> None:
    style, text = learn_slot_style(r"\textbf{\href{https://example.test/x}{Neo Cache}}")
    assert text == "Neo Cache" and style.href_inner and not style.href
    assert style.render("Neo Cache", "https://example.test/y") == r"\textbf{\href{https://example.test/y}{Neo Cache}}"
    outer, text = learn_slot_style(r"\href{https://example.test/x}{\textbf{Neo Cache}}")
    assert text == "Neo Cache" and outer.href
    assert outer.render("Neo Cache", "https://example.test/y") == r"\href{https://example.test/y}{\textbf{Neo Cache}}"
    assert outer.render("Neo Cache") == r"\textbf{Neo Cache}"        # no link known: the plain wrapper only


@pytest.mark.parametrize("text,expected", [("Jan 2025", (2025, 1)), ("2024-09", (2024, 9)), ("Present", "present")])
def test_parse_date(text: str, expected: object) -> None:
    got = parse_date(text)
    assert got == expected or (isinstance(expected, str) and isinstance(got, str) and got.lower() == expected)


def test_date_style_follows_the_exemplar() -> None:
    style = learn_date_style("Jan 2025 - May 2025")
    assert isinstance(style, DateStyle)
    assert style.format("2024-09", "2025-02") == "Sep 2024 - Feb 2025"
    assert style.format("2024-09", "present").lower().endswith("present")
    spaced = learn_date_style(r"Jan 2025 -- May 2025")
    assert "--" in spaced.format("2024-09", "2025-02")


# --- learning the templates --------------------------------------------------------------------------------------


@pytest.mark.parametrize("template", TAILORABLE)
def test_supported_templates_learn_a_project_and_an_experience_block(template: str) -> None:
    support = learn_block_templates(source_of(template))
    assert support.can_tailor, support.reasons
    assert support.project is not None and support.experience is not None
    assert support.reasons == []
    assert support.as_dict()["dynamic_ready"] is True


@pytest.mark.parametrize("name,label", REFUSED)
def test_unsupported_templates_say_why(name: str, label: str) -> None:
    support = learn_block_templates((RESUMES / name).read_text(encoding="utf-8"))
    assert not support.can_tailor
    assert support.reasons and any(label in r.lower() or "not supported" in r.lower() or "block" in r.lower() for r in support.reasons)


def test_a_base_without_a_project_exemplar_is_refused_with_the_reason() -> None:
    source = source_of("custom_macros")
    start, end = source.index("\\projectitem{StreamPulse}"), source.index("\\section{Skills}")
    support = learn_block_templates(source[:start] + source[end:])
    assert not support.can_tailor
    assert any("project" in r for r in support.reasons)


def test_nested_braces_inside_a_bullet_still_round_trip() -> None:
    support = learn_block_templates((RESUMES / "fixture_malformed_nested.tex").read_text(encoding="utf-8"))
    assert support.can_tailor, support.reasons


def test_an_unbalanced_block_is_refused_not_guessed() -> None:
    source = source_of("custom_macros")
    broken = source.replace("\\end{itemize}}\n\\section{Projects}", "\\end{itemize}\n\\section{Projects}", 1)
    assert broken != source
    support = learn_block_templates(broken)
    assert not support.can_tailor and support.reasons


@pytest.mark.parametrize("template", TAILORABLE)
def test_every_real_block_re_renders_identically(template: str) -> None:
    support = learn_block_templates(source_of(template))
    layout = support.layout
    for kind, tpl in (("project", support.project), ("experience", support.experience)):
        for entry in layout.shapes[kind].entries:
            assert squash(render_block(tpl, values_from_entry(entry, passthrough=True))) == squash(entry.raw)


# --- rendering new blocks ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("template", TAILORABLE)
def test_all_ten_projects_render_in_the_template_style(template: str) -> None:
    support = learn_block_templates(source_of(template))
    layout = support.layout
    blocks = [render_block(support.project, values_for(item)) for item in persona.PROJECTS]
    assert len(blocks) == 10
    exemplar = layout.shapes["project"].entries[0]
    exemplar_macro = exemplar.macro if ('\\' + exemplar.macro) in exemplar.raw else ""
    for item, block in zip(persona.PROJECTS, blocks, strict=True):
        assert item["title"] in block
        assert not re.search(r"\{\{|\x00|<<|%\(|\bNone\b|\bTODO\b", block), block
        if exemplar_macro:
            assert '\\' + exemplar_macro in block
        for fact in item["facts"][:3]:
            assert squash(escape_text(fact[0])) in squash(block)


@pytest.mark.parametrize("template", TAILORABLE)
def test_assembled_document_re_reads_with_exactly_the_approved_bullets(template: str) -> None:
    support = learn_block_templates(source_of(template))
    layout = support.layout
    chosen = persona.PROJECTS[:3]
    blocks = [render_block(support.project, values_for(item)) for item in chosen]
    tex = assemble_document(layout, project_blocks=blocks)
    again = analyze_layout(tex)
    entries = again.shapes["project"].entries
    assert len(entries) == 3
    approved = {squash(escape_text(f[0])) for item in chosen for f in item["facts"][:3]}
    got = {squash(b) for e in entries for b in e.bullets}
    assert got == approved
    # everything outside the project section is the base, byte for byte
    assert again.head == layout.head and again.tail == layout.tail
    for section in layout.sections:
        if section.key != "projects":
            assert squash(again.section(section.key).body) == squash(section.body)


def test_an_empty_project_list_drops_the_projects_section() -> None:
    layout = learn_block_templates(source_of("custom_macros")).layout
    tex = assemble_document(layout, project_blocks=[])
    assert "\\section{Projects}" not in tex and "\\section{Skills}" in tex


def test_section_order_preset_swaps_projects_and_experience() -> None:
    layout = learn_block_templates(source_of("custom_macros")).layout
    tex = assemble_document(layout, section_order=["projects", "experience"])
    assert tex.index("\\section{Projects}") < tex.index("\\section{Professional Experience}")


def test_summary_and_skill_lines_are_rewritten_in_place_only() -> None:
    layout = learn_block_templates(source_of("custom_macros")).layout
    spans = parse_skill_spans(layout.section("skills").body)
    assert [s.group for s in spans] == ["Languages", "Infrastructure"]
    body = replace_skill_items(layout.section("skills").body, {"Languages": ["Rust", "Go"]})
    assert "Rust, Go" in body and "Infrastructure:" in body and "Docker" in body
    tex = assemble_document(layout, summary="A new approved summary.")
    assert "A new approved summary." in tex and "Computer science student" not in tex


# --- the persona resumes shipped with the repository ------------------------------------------------------------------


@pytest.mark.parametrize("name", ["resume_data.tex", "resume_systems.tex"])
def test_persona_demo_resumes_are_dynamic_ready(name: str) -> None:
    support = learn_block_templates((FIXTURES / "persona_demo" / name).read_text(encoding="utf-8"))
    assert support.can_tailor, support.reasons


# --- compile: one page ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("template", TAILORABLE)
@pytest.mark.parametrize("index", [0, 4, 9])
def test_rendered_project_compiles_to_one_page(template: str, index: int, tmp_path: Path) -> None:
    compiler = engine_or_skip()
    support = learn_block_templates(source_of(template))
    item = persona.PROJECTS[index]
    tex = assemble_document(support.layout, project_blocks=[render_block(support.project, values_for(item))])
    if template == "awesome_cv":
        shutil.copy(RESUMES / "stubs" / "awesome-cv.cls", tmp_path / "awesome-cv.cls")
    path = tmp_path / "resume.tex"
    path.write_text(tex, encoding="utf-8")
    result = compiler.compile(path, tmp_path)
    assert result.success, result.log[-400:]
    assert result.pages == 1
