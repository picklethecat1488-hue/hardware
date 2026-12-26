"""Behavioral unit tests for `tools/scope.py footprints` offline Ultra Librarian CLI."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from provider.footprints.cli import run_footprints_cli

ULTRA_FIXTURE_DIR = Path(__file__).parent / "fixtures" / "ultra_librarian"
ULTRA_MOD_FIXTURE = ULTRA_FIXTURE_DIR / "UL_DEMO_QFN4_EP.kicad_mod"
ULTRA_SYM_FIXTURE = ULTRA_FIXTURE_DIR / "UL_DEMO_QFN4_EP.kicad_sym"


def test_scope_footprints_cli_offline_import_list_verify_remove(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify import, list, verify (including drift failure), and remove work fully offline."""
    vendor_ultra = tmp_path / "vendor" / "ultra_librarian"
    vendor_kicad = tmp_path / "vendor" / "kicad_stdlib"
    manifest = tmp_path / "manifest.yaml"
    common = [
        "--vendor-ultra-dir",
        str(vendor_ultra),
        "--vendor-kicad-dir",
        str(vendor_kicad),
        "--manifest",
        str(manifest),
    ]

    # 1. Import Ultra Librarian .kicad_mod + .kicad_sym with mirror_x flag and --emit-python
    rc = run_footprints_cli(
        [
            *common,
            "import",
            "UL_TEST_QFN4",
            "--mod",
            str(ULTRA_MOD_FIXTURE),
            "--sym",
            str(ULTRA_SYM_FIXTURE),
            "--mpn",
            "DEMO-QFN4-100",
            "--datasheet-ref",
            "Demo Datasheet Rev A",
            "--mirror-x",
            "--emit-python",
        ]
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "Imported 'UL_TEST_QFN4'" in out
    assert "5 pads, 2 symbols" in out
    assert '@footprint("UL_TEST_QFN4"' in out
    assert (vendor_ultra / "UL_TEST_QFN4" / "UL_TEST_QFN4.kicad_mod").is_file()
    assert (vendor_ultra / "UL_TEST_QFN4" / "UL_TEST_QFN4.kicad_sym").is_file()

    # 2. List confirms offline=ok and mirror_x persisted
    rc = run_footprints_cli([*common, "list", "--source", "ultra_librarian", "--json"])
    assert rc == 0
    rows = json.loads(capsys.readouterr().out)
    assert len(rows) == 1
    assert rows[0]["package"] == "UL_TEST_QFN4"
    assert rows[0]["offline"] == "ok"
    assert rows[0]["mirror_x"] is True
    assert rows[0]["source_kind"] == "ultra_librarian"

    # 3. Verify passes on intact vendored asset
    rc = run_footprints_cli([*common, "verify", "--json"])
    assert rc == 0
    result = json.loads(capsys.readouterr().out)
    assert result["checked"] == 1
    assert result["failures"] == []

    # 4. Tampering vendored file triggers SHA-256 verification failure
    vendored_mod = vendor_ultra / "UL_TEST_QFN4" / "UL_TEST_QFN4.kicad_mod"
    vendored_mod.write_text(vendored_mod.read_text(encoding="utf-8") + "\n; drift\n", encoding="utf-8")
    rc = run_footprints_cli([*common, "verify", "--json"])
    assert rc == 1
    drift = json.loads(capsys.readouterr().out)
    assert len(drift["failures"]) == 1
    assert "sha256 mismatch" in drift["failures"][0]["error"]

    # 5. Remove deletes both vendored files and manifest entry
    rc = run_footprints_cli([*common, "remove", "UL_TEST_QFN4"])
    assert rc == 0
    capsys.readouterr()
    assert not (vendor_ultra / "UL_TEST_QFN4").exists()
    rc = run_footprints_cli([*common, "list", "--source", "ultra_librarian", "--json"])
    assert rc == 0
    assert json.loads(capsys.readouterr().out) == []


def test_scope_footprints_cli_refuses_removing_kicad_stdlib(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify remove refuses to delete kicad_stdlib manifest entries."""
    manifest = tmp_path / "manifest.yaml"
    manifest.write_text(
        "SOT-23:\n"
        "  provenance:\n"
        "    source_kind: kicad_stdlib\n"
        "    source_library: Package_TO_SOT_SMD.pretty\n"
        "    source_file: Package_TO_SOT_SMD.pretty/SOT-23.kicad_mod\n"
        "    verification_status: verified\n",
        encoding="utf-8",
    )
    rc = run_footprints_cli(["--manifest", str(manifest), "remove", "SOT-23"])
    assert rc == 1
    assert "Refusing to remove" in capsys.readouterr().out


def test_scope_footprints_cli_import_kicad_stdlib(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify --kicad imports, verifies, and lists KiCad stdlib footprints offline and rejects bad args."""
    kicad_root = tmp_path / "kicad_fp"
    lib_dir = kicad_root / "TestPoint.pretty"
    lib_dir.mkdir(parents=True)
    src_mod = lib_dir / "Demo_TP.kicad_mod"
    src_mod.write_text(ULTRA_MOD_FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")

    vendor_ultra = tmp_path / "vendor" / "ultra_librarian"
    vendor_kicad = tmp_path / "vendor" / "kicad_stdlib"
    manifest = tmp_path / "manifest.yaml"
    common = [
        "--vendor-ultra-dir",
        str(vendor_ultra),
        "--vendor-kicad-dir",
        str(vendor_kicad),
        "--manifest",
        str(manifest),
    ]

    # 1. Import KiCad stdlib footprint from explicit --kicad-root with --mirror-y and --emit-python
    rc = run_footprints_cli(
        [
            *common,
            "import",
            "DEMO_TP",
            "--kicad",
            "TestPoint.pretty/Demo_TP.kicad_mod",
            "--kicad-root",
            str(kicad_root),
            "--kicad-version",
            "10.0.6",
            "--datasheet-ref",
            "Demo TP / KiCad TestPoint.pretty",
            "--mirror-y",
            "--emit-python",
        ]
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "Imported 'DEMO_TP' [kicad_stdlib]" in out
    assert "5 pads" in out
    assert '@footprint("DEMO_TP"' in out
    assert (vendor_kicad / "TestPoint.pretty" / "Demo_TP.kicad_mod").is_file()

    # 2. List confirms kicad_stdlib provenance, offline=ok, and mirror_y persisted
    rc = run_footprints_cli([*common, "list", "--source", "kicad_stdlib", "--json"])
    assert rc == 0
    rows = json.loads(capsys.readouterr().out)
    assert len(rows) == 1
    assert rows[0]["package"] == "DEMO_TP"
    assert rows[0]["source_kind"] == "kicad_stdlib"
    assert rows[0]["offline"] == "ok"
    assert rows[0]["mirror_y"] is True

    # 3. Verify passes offline for the imported package
    rc = run_footprints_cli([*common, "verify", "--package", "DEMO_TP", "--json"])
    assert rc == 0
    result = json.loads(capsys.readouterr().out)
    assert result["checked"] == 1
    assert result["failures"] == []

    # 4. Reject --sym with --kicad, path traversal, and missing files cleanly
    rc = run_footprints_cli(
        [
            *common,
            "import",
            "BAD_SYM",
            "--kicad",
            "TestPoint.pretty/Demo_TP.kicad_mod",
            "--kicad-root",
            str(kicad_root),
            "--sym",
            str(ULTRA_SYM_FIXTURE),
        ]
    )
    assert rc == 1
    assert "--sym is only supported" in capsys.readouterr().out

    rc = run_footprints_cli([*common, "import", "BAD_PATH", "--kicad", "../escape.kicad_mod"])
    assert rc == 1
    assert "must be a relative" in capsys.readouterr().out

    rc = run_footprints_cli(
        [
            *common,
            "import",
            "MISSING_TP",
            "--kicad",
            "TestPoint.pretty/Nope.kicad_mod",
            "--kicad-root",
            str(kicad_root),
        ]
    )
    assert rc == 1
    assert "ERROR:" in capsys.readouterr().out
