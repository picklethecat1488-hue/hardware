"""CLI helpers for offline Ultra Librarian and vendored footprint library management."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
from typing import Dict, List, Optional, Sequence

from model.footprint_library import FootprintSourceKind
from provider.footprints.importer import (
    KICAD_DEFAULT_VERSION,
    MANIFEST_PATH,
    VENDOR_KICAD_STDLIB_DIR,
    VENDOR_ULTRA_LIBRARIAN_DIR,
    compute_sha256,
    export_declarative_footprint_python,
    load_footprint_manifest,
    parse_kicad_mod,
    parse_kicad_sym,
    register_manifest_entry,
    remove_manifest_entry,
    vendor_kicad_footprint,
    vendor_ultra_librarian_package,
)


def _resolve_vendored_path(
    source_kind: FootprintSourceKind,
    source_file: Optional[str],
    *,
    vendor_kicad_dir: Path,
    vendor_ultra_dir: Path,
) -> Optional[Path]:
    """Return absolute path for a vendored library footprint file, or None for manual fallbacks."""
    if not source_file:
        return None
    match source_kind:
        case FootprintSourceKind.ULTRA_LIBRARIAN:
            return vendor_ultra_dir / source_file
        case FootprintSourceKind.KICAD_STDLIB:
            return vendor_kicad_dir / source_file
        case FootprintSourceKind.MANUAL_FALLBACK:
            return None


def setup_footprints_parser() -> argparse.ArgumentParser:
    """Create argument parser for `tools/scope.py footprints` subcommands."""
    parser = argparse.ArgumentParser(
        prog="scope.py footprints",
        description="Import, list, verify, and remove offline vendored Ultra Librarian and KiCad footprints.",
    )
    parser.add_argument(
        "--vendor-ultra-dir",
        type=Path,
        default=VENDOR_ULTRA_LIBRARIAN_DIR,
        help="Override Ultra Librarian vendor directory.",
    )
    parser.add_argument(
        "--vendor-kicad-dir",
        type=Path,
        default=VENDOR_KICAD_STDLIB_DIR,
        help="Override KiCad stdlib vendor directory.",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=MANIFEST_PATH,
        help="Override path to provider/footprints/manifest.yaml.",
    )
    sub = parser.add_subparsers(dest="action", required=True)

    p_import = sub.add_parser(
        "import",
        help="Import a KiCad stdlib footprint (--kicad) or local Ultra Librarian .kicad_mod (--mod).",
    )
    p_import.add_argument("package", help="Registry package name (e.g. TP_KEYSTONE_5000 or QFN-16-TI-XYZ).")
    src_group = p_import.add_mutually_exclusive_group(required=True)
    src_group.add_argument("--mod", type=Path, default=None, help="Path to local Ultra Librarian .kicad_mod file.")
    src_group.add_argument(
        "--kicad",
        default=None,
        help="KiCad stdlib relative path (e.g. TestPoint.pretty/TestPoint_Keystone_5000-5004_Miniature.kicad_mod).",
    )
    p_import.add_argument(
        "--kicad-root",
        type=Path,
        default=None,
        help="Override local KiCad footprints root directory (defaults to system KiCad installation).",
    )
    p_import.add_argument(
        "--kicad-version",
        default=KICAD_DEFAULT_VERSION,
        help=f"KiCad library version recorded in provenance (default: {KICAD_DEFAULT_VERSION}).",
    )
    p_import.add_argument("--sym", type=Path, default=None, help="Optional path to Ultra Librarian .kicad_sym file.")
    p_import.add_argument("--mpn", default=None, help="Manufacturer part number for provenance metadata.")
    p_import.add_argument("--datasheet-url", default=None, help="Optional datasheet URL.")
    p_import.add_argument("--datasheet-ref", default=None, help="Optional datasheet reference label.")
    p_import.add_argument("--notes", default=None, help="Optional verification or sourcing notes.")
    p_import.add_argument("--mirror-x", action="store_true", help="Record mirror_x transform in manifest.yaml.")
    p_import.add_argument("--mirror-y", action="store_true", help="Record mirror_y transform in manifest.yaml.")
    p_import.add_argument("--emit-python", action="store_true", help="Print generated declarative Python factory.")

    p_list = sub.add_parser("list", help="List vendored footprints registered in manifest.yaml.")
    p_list.add_argument(
        "--source",
        choices=["all", "ultra_librarian", "kicad_stdlib", "manual_fallback"],
        default="ultra_librarian",
        help="Filter entries by provenance source_kind (default: ultra_librarian).",
    )
    p_list.add_argument("--json", action="store_true", help="Emit JSON output.")

    p_verify = sub.add_parser("verify", help="Verify offline availability, SHA-256, and parsing of vendored assets.")
    p_verify.add_argument("--package", default=None, help="Verify a single package name.")
    p_verify.add_argument("--json", action="store_true", help="Emit JSON output.")

    p_remove = sub.add_parser("remove", help="Remove a vendored Ultra Librarian package and manifest entry.")
    p_remove.add_argument("package", help="Ultra Librarian package name to remove.")

    return parser


def _handle_import_kicad(args: argparse.Namespace) -> int:
    """Validate and vendor a KiCad stdlib .kicad_mod file for offline use."""
    if args.sym is not None:
        print("ERROR: --sym is only supported when importing an Ultra Librarian footprint with --mod.")
        return 1
    rel_path = Path(args.kicad)
    if rel_path.is_absolute() or ".." in rel_path.parts or len(rel_path.parts) < 2:
        print(f"ERROR: --kicad must be a relative '<Library>.pretty/<Footprint>.kicad_mod' path, got '{args.kicad}'.")
        return 1
    try:
        prov = vendor_kicad_footprint(
            rel_path.as_posix(),
            source_root=args.kicad_root,
            vendor_root=args.vendor_kicad_dir,
            source_version=args.kicad_version,
        )
        dest = args.vendor_kicad_dir / prov.source_file
        parsed_mod = parse_kicad_mod(
            dest,
            source_kind=FootprintSourceKind.KICAD_STDLIB,
            source_library=prov.source_library,
            mirror_x=args.mirror_x,
            mirror_y=args.mirror_y,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}")
        return 1

    prov.mpn = args.mpn
    prov.datasheet_url = args.datasheet_url
    prov.datasheet_ref = args.datasheet_ref
    prov.notes = args.notes
    register_manifest_entry(
        args.package,
        prov,
        mirror_x=args.mirror_x,
        mirror_y=args.mirror_y,
        manifest_path=args.manifest,
    )
    print(
        f"Imported '{args.package}' [kicad_stdlib] ({len(parsed_mod.pads)} pads, "
        f"sha256={prov.sha256[:12] if prov.sha256 else 'none'}) -> {dest}"
    )
    if args.emit_python:
        print(export_declarative_footprint_python(parsed_mod, package_name=args.package))
    return 0


def _handle_import(args: argparse.Namespace) -> int:
    """Validate and vendor a KiCad stdlib or Ultra Librarian .kicad_mod for offline use."""
    if args.kicad is not None:
        return _handle_import_kicad(args)
    try:
        parsed_mod = parse_kicad_mod(
            args.mod,
            source_kind=FootprintSourceKind.ULTRA_LIBRARIAN,
            source_library="ultra_librarian",
            mirror_x=args.mirror_x,
            mirror_y=args.mirror_y,
        )
        sym_count = 0
        if args.sym is not None:
            parsed_syms = parse_kicad_sym(
                args.sym,
                source_kind=FootprintSourceKind.ULTRA_LIBRARIAN,
                source_library="ultra_librarian",
            )
            sym_count = len(parsed_syms)

        prov = vendor_ultra_librarian_package(
            args.package,
            args.mod,
            kicad_sym_path=args.sym,
            vendor_root=args.vendor_ultra_dir,
            mpn=args.mpn,
            datasheet_url=args.datasheet_url,
            datasheet_ref=args.datasheet_ref,
            manifest_path=None,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}")
        return 1

    prov.notes = args.notes
    register_manifest_entry(
        args.package,
        prov,
        mirror_x=args.mirror_x,
        mirror_y=args.mirror_y,
        manifest_path=args.manifest,
    )
    print(
        f"Imported '{args.package}' ({len(parsed_mod.pads)} pads, {sym_count} symbols, "
        f"sha256={prov.sha256[:12] if prov.sha256 else 'none'}) -> {args.vendor_ultra_dir / prov.source_file}"
    )
    if args.emit_python:
        print(export_declarative_footprint_python(parsed_mod, package_name=args.package))
    return 0


def _handle_list(args: argparse.Namespace) -> int:
    """List manifest entries filtered by source_kind with offline file availability status."""
    entries = load_footprint_manifest(manifest_path=args.manifest)
    rows: List[Dict[str, object]] = []
    for pkg_name, entry in sorted(entries.items()):
        prov = entry.provenance
        kind = prov.source_kind if prov else FootprintSourceKind.MANUAL_FALLBACK
        if args.source != "all" and kind.value != args.source:
            continue
        dest = _resolve_vendored_path(
            kind,
            prov.source_file if prov else None,
            vendor_kicad_dir=args.vendor_kicad_dir,
            vendor_ultra_dir=args.vendor_ultra_dir,
        )
        offline_status = "n/a" if dest is None else ("ok" if dest.is_file() else "missing")
        rows.append(
            {
                "package": pkg_name,
                "source_kind": kind.value,
                "status": prov.verification_status.value if prov else "unverified",
                "offline": offline_status,
                "mirror_x": entry.mirror_x,
                "mirror_y": entry.mirror_y,
                "sha256": (prov.sha256[:12] if prov and prov.sha256 else ""),
                "source_file": (prov.source_file if prov else None),
            }
        )

    if args.json:
        print(json.dumps(rows, indent=2))
        return 0
    if not rows:
        print(f"No footprints found for source='{args.source}'.")
        return 0
    for row in rows:
        flags = []
        if row["mirror_x"]:
            flags.append("mirror_x")
        if row["mirror_y"]:
            flags.append("mirror_y")
        flag_str = f" [{','.join(flags)}]" if flags else ""
        print(
            f"{row['package']:<24} {row['source_kind']:<16} {row['status']:<20} "
            f"offline={row['offline']:<7} sha={row['sha256']}{flag_str}"
        )
    return 0


def _handle_verify(args: argparse.Namespace) -> int:
    """Verify vendored footprint files exist offline, match SHA-256, and parse cleanly."""
    entries = load_footprint_manifest(manifest_path=args.manifest)
    if args.package is not None:
        if args.package not in entries:
            print(f"ERROR: Package '{args.package}' not found in {args.manifest}")
            return 1
        targets = [(args.package, entries[args.package])]
    else:
        targets = sorted(entries.items())

    checked = 0
    failures: List[Dict[str, str]] = []
    for pkg_name, entry in targets:
        prov = entry.provenance
        if prov is None or prov.source_kind == FootprintSourceKind.MANUAL_FALLBACK:
            continue
        checked += 1
        dest = _resolve_vendored_path(
            prov.source_kind,
            prov.source_file,
            vendor_kicad_dir=args.vendor_kicad_dir,
            vendor_ultra_dir=args.vendor_ultra_dir,
        )
        if dest is None or not dest.is_file():
            failures.append({"package": pkg_name, "error": f"missing vendored file: {dest}"})
            continue
        actual_sha = compute_sha256(dest.read_bytes())
        if prov.sha256 and actual_sha != prov.sha256:
            failures.append(
                {
                    "package": pkg_name,
                    "error": f"sha256 mismatch: expected {prov.sha256[:12]}, got {actual_sha[:12]}",
                }
            )
            continue
        try:
            parse_kicad_mod(
                dest,
                source_kind=prov.source_kind,
                source_library=prov.source_library,
                mirror_x=entry.mirror_x,
                mirror_y=entry.mirror_y,
            )
        except ValueError as exc:
            failures.append({"package": pkg_name, "error": f"parse error: {exc}"})

    if args.json:
        print(json.dumps({"checked": checked, "failures": failures}, indent=2))
    elif failures:
        for fail in failures:
            print(f"FAIL {fail['package']}: {fail['error']}")
    else:
        print(f"Verified {checked} vendored footprint(s) offline with zero errors.")
    return 1 if failures else 0


def _handle_remove(args: argparse.Namespace) -> int:
    """Remove an Ultra Librarian vendored directory and its manifest.yaml entry."""
    entries = load_footprint_manifest(manifest_path=args.manifest)
    if args.package not in entries:
        print(f"ERROR: Package '{args.package}' not found in {args.manifest}")
        return 1
    prov = entries[args.package].provenance
    if prov is not None and prov.source_kind != FootprintSourceKind.ULTRA_LIBRARIAN:
        print(
            f"ERROR: Refusing to remove '{args.package}' with source_kind='{prov.source_kind.value}'; "
            "only ultra_librarian packages may be removed via this subcommand."
        )
        return 1
    pkg_dir = args.vendor_ultra_dir / args.package
    if pkg_dir.is_dir():
        shutil.rmtree(pkg_dir)
    remove_manifest_entry(args.package, manifest_path=args.manifest)
    print(f"Removed Ultra Librarian footprint '{args.package}'.")
    return 0


def run_footprints_cli(argv: Sequence[str]) -> int:
    """Dispatch `tools/scope.py footprints <action>` CLI arguments."""
    parser = setup_footprints_parser()
    args = parser.parse_args(list(argv))
    match args.action:
        case "import":
            return _handle_import(args)
        case "list":
            return _handle_list(args)
        case "verify":
            return _handle_verify(args)
        case "remove":
            return _handle_remove(args)
    return 1
