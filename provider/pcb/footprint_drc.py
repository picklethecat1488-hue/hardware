"""Symbol, footprint, provenance, and package geometry validation rules for PCB DRC."""

from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from model.footprint_library import (
    FootprintSourceKind,
    SymbolDefinitionModel,
    VerificationStatus,
)
from provider.footprints.importer import (
    NC_PIN_NAME_PATTERN,
    VENDOR_KICAD_STDLIB_DIR,
    VENDOR_ULTRA_LIBRARIAN_DIR,
    compute_sha256,
    parse_kicad_mod,
)
from provider.pcb.footprint import (
    FOOTPRINT_REGISTRY,
    BuildFootprint,
    PadType,
    is_footprint_bottom,
    transform_footprint_pin,
)

MIN_PAD_ANNULAR_RING_MM: float = 0.10
LIBRARY_POS_TOLERANCE_MM: float = 0.005
LIBRARY_SIZE_TOLERANCE_MM: float = 0.005
DUPLICATE_PAD_EPSILON_MM: float = 1e-3
EP_NAMES: frozenset[str] = frozenset({"EP", "EGP", "PAD", "EXP"})


def validate_footprints_and_symbols(
    *,
    footprints: Sequence[Any],
    nets: Sequence[Any],
    rule_names: Any,
    severity_cls: Any,
    violation_cls: Any,
    symbols: Optional[Dict[str, SymbolDefinitionModel]] = None,
    vendor_kicad_dir: Path = VENDOR_KICAD_STDLIB_DIR,
    vendor_ultra_dir: Path = VENDOR_ULTRA_LIBRARIAN_DIR,
    min_pad_annular_ring_mm: float = MIN_PAD_ANNULAR_RING_MM,
) -> List[Any]:
    """Validate footprint provenance, library freshness, geometry, and symbol/pin parity.

    Args:
        footprints: Board component footprint instances from Wiring.
        nets: Net models from Wiring.
        rule_names: DRCRuleName enum class.
        severity_cls: DRCSeverity enum class.
        violation_cls: DRCViolation dataclass.
        symbols: Optional mapping of component name or MPN to SymbolDefinitionModel.
        vendor_kicad_dir: Base directory for vendored KiCad stdlib .kicad_mod snapshots.
        vendor_ultra_dir: Base directory for vendored Ultra Librarian .kicad_mod exports.
        min_pad_annular_ring_mm: Minimum allowable annular ring for thru-hole pads.

    Returns:
        List of DRCViolation records.
    """
    violations: List[Any] = []
    seen_packages: Dict[str, BuildFootprint] = {}
    pin_to_net: Dict[Tuple[str, str], Tuple[str, int]] = {}
    for net in nets:
        net_size = len(net.pins)
        for comp_name, pin_name in net.pins:
            pin_to_net[(comp_name, pin_name)] = (net.name, net_size)

    for comp in footprints:
        pkg = getattr(comp, "package", None)
        if not pkg:
            continue
        comp_name = getattr(comp, "name", pkg)
        if pkg not in FOOTPRINT_REGISTRY:
            violations.append(
                violation_cls(
                    rule_name=rule_names.FOOTPRINT_PROVENANCE_MISSING,
                    severity=severity_cls.ERROR,
                    net_or_zone=f"{comp_name} ({pkg})",
                    description=f"Package '{pkg}' used by '{comp_name}' is not registered in FOOTPRINT_REGISTRY.",
                )
            )
            continue

        if pkg not in seen_packages:
            lib_fp = FOOTPRINT_REGISTRY[pkg]()
            seen_packages[pkg] = lib_fp
            violations.extend(
                _check_package_provenance_and_drift(
                    pkg=pkg,
                    lib_fp=lib_fp,
                    rule_names=rule_names,
                    severity_cls=severity_cls,
                    violation_cls=violation_cls,
                    vendor_kicad_dir=vendor_kicad_dir,
                    vendor_ultra_dir=vendor_ultra_dir,
                )
            )
            violations.extend(
                _check_package_geometry(
                    pkg=pkg,
                    lib_fp=lib_fp,
                    rule_names=rule_names,
                    severity_cls=severity_cls,
                    violation_cls=violation_cls,
                    min_pad_annular_ring_mm=min_pad_annular_ring_mm,
                )
            )

        lib_fp = seen_packages[pkg]
        violations.extend(
            _check_component_pin_parity(
                comp=comp,
                pkg=pkg,
                lib_fp=lib_fp,
                pin_to_net=pin_to_net,
                rule_names=rule_names,
                severity_cls=severity_cls,
                violation_cls=violation_cls,
            )
        )

        # Verify B.Cu mirroring transform consistency
        if is_footprint_bottom(comp):
            for pin in getattr(comp, "pins", []):
                px, py = pin.position[0], pin.position[1]
                mx, my = transform_footprint_pin(px, py, 0.0, is_bottom=True)
                if abs(mx + px) > DUPLICATE_PAD_EPSILON_MM or abs(my - py) > DUPLICATE_PAD_EPSILON_MM:
                    violations.append(
                        violation_cls(
                            rule_name=rule_names.FOOTPRINT_GEOMETRY_INVALID,
                            severity=severity_cls.ERROR,
                            net_or_zone=f"{comp_name}.{pin.name}",
                            description=f"B.Cu X-mirroring invariant failed for '{comp_name}.{pin.name}'.",
                        )
                    )

        if symbols:
            sym = symbols.get(comp_name) or (symbols.get(comp.mpn) if getattr(comp, "mpn", None) else None)
            if sym is not None:
                violations.extend(
                    _check_symbol_parity(
                        comp=comp,
                        lib_fp=lib_fp,
                        sym=sym,
                        pin_to_net=pin_to_net,
                        rule_names=rule_names,
                        severity_cls=severity_cls,
                        violation_cls=violation_cls,
                    )
                )

    return violations


def _check_package_provenance_and_drift(
    *,
    pkg: str,
    lib_fp: BuildFootprint,
    rule_names: Any,
    severity_cls: Any,
    violation_cls: Any,
    vendor_kicad_dir: Path,
    vendor_ultra_dir: Path,
) -> List[Any]:
    """Check provenance presence, verification sign-off, SHA-256 hash, and library pad parity."""
    violations: List[Any] = []
    prov = lib_fp.provenance
    if prov is None:
        violations.append(
            violation_cls(
                rule_name=rule_names.FOOTPRINT_PROVENANCE_MISSING,
                severity=severity_cls.ERROR,
                net_or_zone=pkg,
                description=f"Footprint '{pkg}' lacks required LibraryProvenanceModel metadata.",
            )
        )
        return violations

    if prov.verification_status == VerificationStatus.UNVERIFIED:
        violations.append(
            violation_cls(
                rule_name=rule_names.FOOTPRINT_UNVERIFIED_FALLBACK,
                severity=severity_cls.ERROR,
                net_or_zone=pkg,
                description=f"Footprint '{pkg}' has UNVERIFIED status and lacks datasheet sign-off.",
            )
        )
    elif prov.verification_status == VerificationStatus.FALLBACK_PROVISIONAL:
        violations.append(
            violation_cls(
                rule_name=rule_names.FOOTPRINT_UNVERIFIED_FALLBACK,
                severity=severity_cls.INFO,
                net_or_zone=pkg,
                description=f"Footprint '{pkg}' is a provisional manual fallback: {prov.notes or prov.datasheet_ref}.",
            )
        )

    if prov.source_kind in (FootprintSourceKind.KICAD_STDLIB, FootprintSourceKind.ULTRA_LIBRARIAN):
        if not prov.source_file:
            violations.append(
                violation_cls(
                    rule_name=rule_names.FOOTPRINT_LIBRARY_DRIFT,
                    severity=severity_cls.ERROR,
                    net_or_zone=pkg,
                    description=f"Library footprint '{pkg}' ({prov.source_kind.value}) missing source_file.",
                )
            )
            return violations
        base_dir = vendor_ultra_dir if prov.source_kind == FootprintSourceKind.ULTRA_LIBRARIAN else vendor_kicad_dir
        src_path = base_dir / prov.source_file
        if not src_path.is_file():
            violations.append(
                violation_cls(
                    rule_name=rule_names.FOOTPRINT_LIBRARY_DRIFT,
                    severity=severity_cls.ERROR,
                    net_or_zone=pkg,
                    description=f"Vendored library file missing for '{pkg}': {src_path}",
                )
            )
            return violations
        actual_sha = compute_sha256(src_path.read_bytes())
        if prov.sha256 and actual_sha != prov.sha256:
            violations.append(
                violation_cls(
                    rule_name=rule_names.FOOTPRINT_LIBRARY_DRIFT,
                    severity=severity_cls.ERROR,
                    net_or_zone=pkg,
                    description=(f"SHA-256 drift for '{pkg}': expected {prov.sha256[:12]}, got {actual_sha[:12]}."),
                )
            )
            return violations
        parsed = parse_kicad_mod(
            src_path,
            source_kind=prov.source_kind,
            source_library=prov.source_library,
            recenter=bool(prov.transforms.get("recenter", False)),
            rotate_deg=float(prov.transforms.get("rotate_deg", 0.0)),
            mirror_x=bool(prov.transforms.get("mirror_x", False)),
            mirror_y=bool(prov.transforms.get("mirror_y", False)),
        )
        if len(parsed.pads) != len(lib_fp.pins):
            violations.append(
                violation_cls(
                    rule_name=rule_names.FOOTPRINT_LIBRARY_DRIFT,
                    severity=severity_cls.ERROR,
                    net_or_zone=pkg,
                    description=f"Pad count drift for '{pkg}': library has {len(parsed.pads)}, registry has {len(lib_fp.pins)}.",
                )
            )
        else:
            for lib_pad, reg_pin in zip(parsed.pads, lib_fp.pins):
                dx = abs(lib_pad.position_mm[0] - reg_pin.position[0])
                dy = abs(lib_pad.position_mm[1] - reg_pin.position[1])
                dw = abs(lib_pad.size_mm[0] - reg_pin.pad_size_mm[0])
                dh = abs(lib_pad.size_mm[1] - reg_pin.pad_size_mm[1])
                if max(dx, dy) > LIBRARY_POS_TOLERANCE_MM or max(dw, dh) > LIBRARY_SIZE_TOLERANCE_MM:
                    violations.append(
                        violation_cls(
                            rule_name=rule_names.FOOTPRINT_LIBRARY_DRIFT,
                            severity=severity_cls.ERROR,
                            net_or_zone=f"{pkg}.{reg_pin.name}",
                            description=(
                                f"Pad geometry drift on '{pkg}.{reg_pin.name}' vs {prov.source_file} "
                                f"(dpos={max(dx, dy):.4f}mm, dsize={max(dw, dh):.4f}mm)."
                            ),
                        )
                    )
                    break
    return violations


def _check_package_geometry(
    *,
    pkg: str,
    lib_fp: BuildFootprint,
    rule_names: Any,
    severity_cls: Any,
    violation_cls: Any,
    min_pad_annular_ring_mm: float,
) -> List[Any]:
    """Validate pad dimensions, thru-hole annular rings, EP bounds, and duplicate locations."""
    violations: List[Any] = []
    bw, bl, _bh = lib_fp.dimensions
    coords_seen: Dict[Tuple[float, float], str] = {}
    for pin in lib_fp.pins:
        pw, ph = pin.pad_size_mm
        if pw <= 0.0 or ph <= 0.0:
            violations.append(
                violation_cls(
                    rule_name=rule_names.FOOTPRINT_GEOMETRY_INVALID,
                    severity=severity_cls.ERROR,
                    net_or_zone=f"{pkg}.{pin.name}",
                    description=f"Pad '{pkg}.{pin.name}' has non-positive size {pin.pad_size_mm}.",
                )
            )
            continue

        if pin.pad_type == PadType.THRU_HOLE.value:
            if pin.drill_size_mm is not None:
                dw, dh = pin.drill_size_mm
                ring = min((pw - dw) / 2.0, (ph - dh) / 2.0)
                if dw <= 0.0 or dh <= 0.0 or ring < min_pad_annular_ring_mm - 1e-4:
                    violations.append(
                        violation_cls(
                            rule_name=rule_names.FOOTPRINT_GEOMETRY_INVALID,
                            severity=severity_cls.ERROR,
                            net_or_zone=f"{pkg}.{pin.name}",
                            description=(
                                f"Slotted drill {pin.drill_size_mm} on '{pkg}.{pin.name}' violates "
                                f"min annular ring {min_pad_annular_ring_mm:.3f}mm (actual {ring:.3f}mm)."
                            ),
                            actual_value=ring,
                            expected_range=(min_pad_annular_ring_mm, 10.0),
                        )
                    )
            elif pin.drill_dia_mm is not None:
                ring = (min(pw, ph) - pin.drill_dia_mm) / 2.0
                if pin.drill_dia_mm <= 0.0 or ring < min_pad_annular_ring_mm - 1e-4:
                    violations.append(
                        violation_cls(
                            rule_name=rule_names.FOOTPRINT_GEOMETRY_INVALID,
                            severity=severity_cls.ERROR,
                            net_or_zone=f"{pkg}.{pin.name}",
                            description=(
                                f"Drill {pin.drill_dia_mm}mm on '{pkg}.{pin.name}' violates "
                                f"min annular ring {min_pad_annular_ring_mm:.3f}mm (actual {ring:.3f}mm)."
                            ),
                            actual_value=ring,
                            expected_range=(min_pad_annular_ring_mm, 10.0),
                        )
                    )

        if pin.name.upper() in EP_NAMES and (pw > bw + 0.01 or ph > bl + 0.01):
            violations.append(
                violation_cls(
                    rule_name=rule_names.FOOTPRINT_GEOMETRY_INVALID,
                    severity=severity_cls.ERROR,
                    net_or_zone=f"{pkg}.{pin.name}",
                    description=(f"Exposed pad '{pkg}.{pin.name}' size {pin.pad_size_mm} exceeds body ({bw}, {bl})."),
                )
            )

        key = (round(pin.position[0], 3), round(pin.position[1], 3))
        if key in coords_seen:
            violations.append(
                violation_cls(
                    rule_name=rule_names.FOOTPRINT_GEOMETRY_INVALID,
                    severity=severity_cls.ERROR,
                    net_or_zone=f"{pkg}.{pin.name}",
                    description=(
                        f"Duplicate pad coordinate {key} on '{pkg}' shared by '{coords_seen[key]}' and '{pin.name}'."
                    ),
                )
            )
        else:
            coords_seen[key] = pin.name
    return violations


def _check_component_pin_parity(
    *,
    comp: Any,
    pkg: str,
    lib_fp: BuildFootprint,
    pin_to_net: Dict[Tuple[str, str], Tuple[str, int]],
    rule_names: Any,
    severity_cls: Any,
    violation_cls: Any,
) -> List[Any]:
    """Verify component instance pins match library pads and flag connected NC/RSVD pins."""
    violations: List[Any] = []
    comp_name = getattr(comp, "name", pkg)
    valid_ids = {p.name for p in lib_fp.pins} | {p.number for p in lib_fp.pins if p.number is not None}
    comp_pins = getattr(comp, "pins", [])
    if len(comp_pins) > len(lib_fp.pins):
        violations.append(
            violation_cls(
                rule_name=rule_names.FOOTPRINT_PIN_PARITY_MISMATCH,
                severity=severity_cls.ERROR,
                net_or_zone=f"{comp_name} ({pkg})",
                description=f"Component '{comp_name}' has {len(comp_pins)} pins, exceeding '{pkg}' pad count ({len(lib_fp.pins)}).",
            )
        )
    for pin in comp_pins:
        if pin.name not in valid_ids and (pin.number is None or pin.number not in valid_ids):
            violations.append(
                violation_cls(
                    rule_name=rule_names.FOOTPRINT_PIN_PARITY_MISMATCH,
                    severity=severity_cls.ERROR,
                    net_or_zone=f"{comp_name}.{pin.name}",
                    description=f"Pin '{pin.name}' on '{comp_name}' does not exist in library footprint '{pkg}'.",
                )
            )
        # Flag NC/RSVD pins wired onto multi-pin active nets
        label_check = pin.pin_name or pin.name
        if NC_PIN_NAME_PATTERN.match(label_check) and (comp_name, pin.name) in pin_to_net:
            net_name, net_size = pin_to_net[(comp_name, pin.name)]
            if net_size > 1 and not NC_PIN_NAME_PATTERN.match(net_name):
                violations.append(
                    violation_cls(
                        rule_name=rule_names.NC_RSVD_PIN_CONNECTED,
                        severity=severity_cls.ERROR,
                        net_or_zone=f"{comp_name}.{pin.name}->{net_name}",
                        description=(
                            f"NC/RSVD pin '{comp_name}.{pin.name}' ({label_check}) is connected to active net '{net_name}'."
                        ),
                    )
                )
    return violations


def _check_symbol_parity(
    *,
    comp: Any,
    lib_fp: BuildFootprint,
    sym: SymbolDefinitionModel,
    pin_to_net: Dict[Tuple[str, str], Tuple[str, int]],
    rule_names: Any,
    severity_cls: Any,
    violation_cls: Any,
) -> List[Any]:
    """Verify schematic symbol pin numbers and NC designations match footprint pads and wiring."""
    violations: List[Any] = []
    comp_name = getattr(comp, "name", sym.name)
    fp_nums = {p.number for p in lib_fp.pins if p.number is not None} | {p.name for p in lib_fp.pins}
    sym_nums = {sp.number for sp in sym.pins if sp.number}
    missing_in_fp = sorted(sym_nums - fp_nums)
    if missing_in_fp:
        violations.append(
            violation_cls(
                rule_name=rule_names.SYMBOL_FOOTPRINT_PARITY_MISMATCH,
                severity=severity_cls.ERROR,
                net_or_zone=f"{comp_name} ({sym.name})",
                description=f"Symbol '{sym.name}' pins missing from footprint '{lib_fp.name}': {missing_in_fp}.",
            )
        )
    fp_by_num = {(p.number or p.name): p.name for p in lib_fp.pins}
    for sp in sym.pins:
        if not sp.is_nc:
            continue
        pin_name = fp_by_num.get(sp.number, sp.number)
        if (comp_name, pin_name) in pin_to_net:
            net_name, net_size = pin_to_net[(comp_name, pin_name)]
            if net_size > 1 and not NC_PIN_NAME_PATTERN.match(net_name):
                violations.append(
                    violation_cls(
                        rule_name=rule_names.NC_RSVD_PIN_CONNECTED,
                        severity=severity_cls.ERROR,
                        net_or_zone=f"{comp_name}.{pin_name}->{net_name}",
                        description=f"Symbol NC pin '{sym.name}' pin {sp.number} ({sp.name}) is wired to '{net_name}'.",
                    )
                )
    return violations
