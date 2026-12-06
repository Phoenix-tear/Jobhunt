"""Regression tests for v19 Part A and Part C defect fixes."""

from __future__ import annotations

import dataclasses
from pathlib import Path
from unittest.mock import patch

import pytest

from jobhunt import cli
from jobhunt.config import EmbeddingSettings, load_config
from jobhunt.db import apply_migrations, connect
from jobhunt.matching.embeddings import compute_similarity, pack
from jobhunt.profile.loader import build_legacy_profile, get_profile, set_active_profile
from jobhunt.settings.demo import setup_demo_workspace
from jobhunt.tailoring.engine import Tailor
from jobhunt.tailoring.latex import CompileResult


class _FakeOnePageCompiler:
    engine = "fake"

    def compile(self, tex_path: Path, out_dir: Path) -> CompileResult:
        out_dir.mkdir(parents=True, exist_ok=True)
        pdf = out_dir / "resume.pdf"
        pdf.write_bytes(b"%PDF-1.4\n%fake\n")
        return CompileResult(True, pdf, 1, "fake")


def _seed_db(tmp_path: Path):
    cfg = load_config()
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    db_path = data_dir / "jobhunt.sqlite3"
    conn = connect(db_path)
    apply_migrations(conn, Path("migrations"))
    cfg = dataclasses.replace(
        cfg,
        project_root=tmp_path,
        data_dir=data_dir,
        database_path=str(db_path),
        migrations_dir=str(Path("migrations").resolve()),
    )
    return conn, cfg


def test_compute_similarity_ignores_old_gemini_vectors_when_using_ollama(tmp_path: Path) -> None:
    conn, cfg = _seed_db(tmp_path)
    try:
        conn.execute(
            "INSERT INTO jobs (id, fingerprint, canonical_apply_url, title, company_name, status, first_seen_at, last_seen_at) "
            "VALUES (1, 'fp-1', 'https://example.com/1', 'ML Engineer', 'Acme', 'open', '2026-11-01T00:00:00Z', '2026-11-01T00:00:00Z')"
        )
        conn.execute(
            "INSERT INTO job_relevance (job_id, computed_at, rules_hash, input_hash, gate_status, gate_rule, gate_reason) "
            "VALUES (1, '2026-11-01T00:00:00Z', 'r1', 'ih1', 'target', 'test_rule', 'ok')"
        )
        # Historical 768d Gemini vectors from before switching to Ollama 1024d
        conn.execute(
            "INSERT INTO profile_embeddings (profile_name, model, dimensions, prompt_version, text_hash, vector, created_at) "
            "VALUES ('ai', 'gemini-embedding-001', 768, 'v1', 'h1', ?, '2026-10-01T00:00:00Z')",
            (pack([0.1] * 768),),
        )
        conn.execute(
            "INSERT INTO job_embeddings (job_id, model, dimensions, prompt_version, text_hash, vector, created_at) "
            "VALUES (1, 'gemini-embedding-001', 768, 'v1', 'j1', ?, '2026-10-01T00:00:00Z')",
            (pack([0.1] * 768),),
        )
        # Active 1024d Ollama vectors
        conn.execute(
            "INSERT INTO profile_embeddings (profile_name, model, dimensions, prompt_version, text_hash, vector, created_at) "
            "VALUES ('ai', 'ollama:mxbai-embed-large', 1024, 'v1', 'h2', ?, '2026-11-01T00:00:00Z')",
            (pack([1.0] + [0.0] * 1023),),
        )
        conn.execute(
            "INSERT INTO job_embeddings (job_id, model, dimensions, prompt_version, text_hash, vector, created_at) "
            "VALUES (1, 'ollama:mxbai-embed-large', 1024, 'v1', 'j2', ?, '2026-11-01T00:00:00Z')",
            (pack([1.0] + [0.0] * 1023),),
        )
        conn.commit()

        ollama_cfg = dataclasses.replace(
            cfg,
            embedding=EmbeddingSettings(
                provider="local",
                local_model="mxbai-embed-large",
                local_dimensions=1024,
            ),
        )
        stats = compute_similarity(conn, ollama_cfg)
        assert stats.jobs_scored == 1
        assert stats.profiles == ["ai"]
    finally:
        conn.close()


def test_command_embed_local_provider_uses_ollama_not_gemini(tmp_path: Path) -> None:
    conn, cfg = _seed_db(tmp_path)
    conn.execute(
        "INSERT INTO jobs (id, fingerprint, canonical_apply_url, title, company_name, status, first_seen_at, last_seen_at) "
        "VALUES (1, 'fp-1', 'https://example.com/1', 'ML Engineer', 'Acme', 'open', '2026-11-01T00:00:00Z', '2026-11-01T00:00:00Z')"
    )
    conn.execute(
        "INSERT INTO job_relevance (job_id, computed_at, rules_hash, input_hash, gate_status, gate_rule, gate_reason) "
        "VALUES (1, '2026-11-01T00:00:00Z', 'r1', 'ih1', 'target', 'test_rule', 'ok')"
    )
    conn.execute(
        "INSERT INTO profiles (name, source_file, source_hash, text_hash, stripped_text, built_at) "
        "VALUES ('ai', 'resume.tex', 'sh1', 'th1', 'ML engineer', '2026-11-01T00:00:00Z')"
    )
    conn.commit()
    conn.close()
    local_cfg = dataclasses.replace(
        cfg,
        embedding=EmbeddingSettings(
            provider="local",
            local_model="mxbai-embed-large",
            local_dimensions=1024,
        ),
    )
    args = cli.build_parser().parse_args(["embed", "--limit", "1"])

    class FakeOllama:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def available(self) -> bool:
            return True

        def unload(self, model: str) -> None:
            return None

    with patch("jobhunt.matching.ollama.OllamaClient", FakeOllama), \
         patch.object(cli, "_gemini_client", side_effect=AssertionError("must not construct Gemini client for local embeddings")), \
         patch("jobhunt.matching.embeddings.embed_profiles", return_value=0), \
         patch("jobhunt.matching.embeddings.embed_jobs") as mock_embed_jobs, \
         patch("jobhunt.matching.embeddings.compute_similarity") as mock_sim:
        mock_embed_jobs.return_value = type(
            "S", (), {"candidates": 0, "cached": 0, "embedded": 0, "failed": 0, "batches": 0, "estimated_usd": 0.0, "stopped_reason": None}
        )()
        mock_sim.return_value = type("Sim", (), {"jobs_scored": 0, "best_profile_counts": {}, "seconds": 0.01})()
        code = cli._command_embed(args, local_cfg)
        assert code == 0


def test_demo_workspace_isolates_profile_and_supports_dynamic_tailor(tmp_path: Path) -> None:
    # Copy persona_demo fixtures so setup_demo_workspace is self-contained inside tmp_path
    src_fixtures = Path("tests/fixtures/persona_demo")
    dst_fixtures = tmp_path / "tests" / "fixtures" / "persona_demo"
    dst_fixtures.mkdir(parents=True, exist_ok=True)
    for item in src_fixtures.iterdir():
        if item.is_file():
            (dst_fixtures / item.name).write_bytes(item.read_bytes())

    cfg = load_config()
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    base_cfg = dataclasses.replace(
        cfg,
        project_root=tmp_path,
        data_dir=data_dir,
        database_path=str(data_dir / "jobhunt.sqlite3"),
        migrations_dir=str(Path("migrations").resolve()),
    )

    previous_active = get_profile()
    try:
        # Simulate another profile already cached in global _ACTIVE_PROFILE
        set_active_profile(build_legacy_profile())
        demo_cfg = setup_demo_workspace(base_cfg)

        demo_profile = get_profile(demo_cfg)
        assert demo_profile.person.display_name == "Alex Chen"
        assert "waterloo" in demo_profile.person.institution.lower()
        assert (data_dir / "demo" / "profile" / "facts_tex.md").is_file()

        conn = connect(demo_cfg.database_file)
        try:
            job_row = conn.execute("SELECT id FROM jobs ORDER BY id LIMIT 1").fetchone()
            assert job_row is not None
            dry_out = tmp_path / "dry_out"
            result = Tailor(conn, demo_cfg, _FakeOnePageCompiler()).tailor(
                int(job_row["id"]),
                use_llm=False,
                dry_run_dir=dry_out,
                mode="dynamic",
            )
            assert result.status in ("ok", "fallback")
            assert result.validation.get("ok") is True
            assert "alex chen" in result.tex.lower()
            assert result.pdf_path is not None and Path(result.pdf_path).is_file()
        finally:
            conn.close()
    finally:
        set_active_profile(previous_active)
