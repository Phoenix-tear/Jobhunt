"""Tests for Brief v24 Part A: running build info and stale-process detection."""

from __future__ import annotations

from pathlib import Path

from jobhunt.build_info import check_live_server_build, get_build_info


def test_get_build_info_detects_matching_and_stale_commits(tmp_path: Path) -> None:
    fresh = get_build_info(
        tmp_path,
        running_commit="abc1234",
        version="0.1.0",
        started_at="2026-12-20T10:00:00Z",
        read_disk_commit=lambda _: "abc1234",
    )
    assert fresh.stale is False
    assert "abc1234" in fresh.message

    stale = get_build_info(
        tmp_path,
        running_commit="abc1234",
        version="0.1.0",
        started_at="2026-12-20T10:00:00Z",
        read_disk_commit=lambda _: "def5678",
    )
    assert stale.stale is True
    assert "The app is running old code: restart it" in stale.message
    assert "abc1234" in stale.message and "def5678" in stale.message


def test_get_build_info_handles_unavailable_git(tmp_path: Path) -> None:
    info = get_build_info(
        tmp_path,
        running_commit=None,
        version="0.1.0",
        started_at="2026-12-20T10:00:00Z",
        read_disk_commit=lambda _: None,
    )
    assert info.stale is False


def test_check_live_server_build_flags_stale_and_pre_v24_servers(tmp_path: Path) -> None:
    # Offline -> not stale
    stale, msg = check_live_server_build(
        tmp_path, fetch_health=lambda _: None, read_disk_commit=lambda _: "def5678"
    )
    assert stale is False and msg is None

    # Pre-v24 server without `build` field
    stale, msg = check_live_server_build(
        tmp_path,
        ports=(8000,),
        fetch_health=lambda _: {"warnings": []},
        read_disk_commit=lambda _: "def5678",
    )
    assert stale is True and msg is not None and "running old code" in msg

    # Matching commit
    stale, msg = check_live_server_build(
        tmp_path,
        ports=(8000,),
        fetch_health=lambda _: {"build": {"running_commit": "def5678"}},
        read_disk_commit=lambda _: "def5678",
    )
    assert stale is False and msg is None

    # Older commit
    stale, msg = check_live_server_build(
        tmp_path,
        ports=(8000,),
        fetch_health=lambda _: {"build": {"running_commit": "111aaaa"}},
        read_disk_commit=lambda _: "def5678",
    )
    assert stale is True and msg is not None and "111aaaa" in msg and "def5678" in msg
