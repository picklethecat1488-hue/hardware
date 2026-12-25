"""Standard component footprint library backed by library-first KiCad/Ultra Librarian imports."""

from typing import Any, Dict

from provider.pcb.footprint import FOOTPRINT_REGISTRY, BuildFootprint, Pad, PadShape, PadType, footprint
from . import ic, smd, thru_hole
from .importer import (
    VENDOR_DIR,
    VENDOR_KICAD_STDLIB_DIR,
    VENDOR_ULTRA_LIBRARIAN_DIR,
    build_footprint_from_kicad_mod,
    build_footprint_from_parsed,
    export_declarative_footprint_python,
    load_footprint_manifest,
    load_manifest_entry,
    parse_kicad_mod,
    parse_kicad_sym,
    register_manifest_entry,
    remove_manifest_entry,
    resolve_library_source,
    vendor_kicad_footprint,
    vendor_ultra_librarian_package,
)
from .provider import FootprintProvider


def get_shared_footprints() -> Dict[str, Dict[str, Any]]:
    """Return dictionary of all standard component footprints serialized with provenance metadata."""
    return {name: factory().to_dict() for name, factory in FOOTPRINT_REGISTRY.items()}


ALL_SHARED_FOOTPRINTS: Dict[str, Dict[str, Any]] = get_shared_footprints()

__all__ = [
    "ALL_SHARED_FOOTPRINTS",
    "BuildFootprint",
    "FOOTPRINT_REGISTRY",
    "FootprintProvider",
    "Pad",
    "PadShape",
    "PadType",
    "VENDOR_DIR",
    "VENDOR_KICAD_STDLIB_DIR",
    "VENDOR_ULTRA_LIBRARIAN_DIR",
    "build_footprint_from_kicad_mod",
    "build_footprint_from_parsed",
    "export_declarative_footprint_python",
    "footprint",
    "get_shared_footprints",
    "ic",
    "load_footprint_manifest",
    "load_manifest_entry",
    "parse_kicad_mod",
    "parse_kicad_sym",
    "register_manifest_entry",
    "remove_manifest_entry",
    "resolve_library_source",
    "smd",
    "thru_hole",
    "vendor_kicad_footprint",
    "vendor_ultra_librarian_package",
]
