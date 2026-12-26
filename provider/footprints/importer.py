"""Library-first importer for KiCad (.kicad_mod / .kicad_sym) and Ultra Librarian assets."""

from hashlib import sha256
import math
import os
from pathlib import Path
import re
import shutil
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from build123d import Box, Cylinder, Locations
import yaml

from model.footprint_library import (
    FootprintManifestEntryModel,
    FootprintSourceKind,
    LibraryProvenanceModel,
    LibraryResolutionResult,
    ParsedFootprintModel,
    ParsedPadModel,
    SymbolDefinitionModel,
    SymbolPinModel,
    SymbolPinType,
    VerificationStatus,
)
from model.wiring import PinSide
from provider.pcb.footprint import BuildFootprint, Pad, PadShape, PadType

FOOTPRINTS_ROOT_DIR: Path = Path(__file__).resolve().parent
VENDOR_DIR: Path = FOOTPRINTS_ROOT_DIR / "vendor"
VENDOR_KICAD_STDLIB_DIR: Path = VENDOR_DIR / "kicad_stdlib"
VENDOR_ULTRA_LIBRARIAN_DIR: Path = VENDOR_DIR / "ultra_librarian"
MANIFEST_PATH: Path = FOOTPRINTS_ROOT_DIR / "manifest.yaml"

DEFAULT_KICAD_FOOTPRINT_DIRS: Tuple[Path, ...] = (
    Path("/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints"),
    Path("/usr/share/kicad/footprints"),
)
DEFAULT_KICAD_SYMBOL_DIRS: Tuple[Path, ...] = (
    Path("/Applications/KiCad/KiCad.app/Contents/SharedSupport/symbols"),
    Path("/usr/share/kicad/symbols"),
)
KICAD_DEFAULT_VERSION: str = "10.0.6"
NC_PIN_NAME_PATTERN: re.Pattern[str] = re.compile(r"^(?:NC|DNC|RSVD)(?:$|[_\-\s\d]+)", re.IGNORECASE)
URL_PATTERN: re.Pattern[str] = re.compile(r"https?://[^\s,);\"']+")
COPPER_LAYER_TOKENS: frozenset[str] = frozenset({"F.Cu", "B.Cu", "*.Cu"})
COORD_ROUND_DIGITS: int = 4
ROTATION_SNAP_EPSILON: float = 1e-4
QUADRANT_ROTATION_RIGHT_ANGLE: float = 90.0

SexpAtom = Union[str, float, int]
SexpNode = Union[SexpAtom, List["SexpNode"]]


def compute_sha256(content: Union[str, bytes]) -> str:
    """Compute hex SHA-256 digest of text or byte content."""
    data = content.encode("utf-8") if isinstance(content, str) else content
    return sha256(data).hexdigest()


def _tokenize_sexp(text: str) -> List[str]:
    """Tokenize KiCad S-expression text into parentheses, quoted strings, and atoms."""
    tokens: List[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch.isspace():
            i += 1
            continue
        if ch in "()":
            tokens.append(ch)
            i += 1
            continue
        if ch == '"':
            i += 1
            buf: List[str] = []
            while i < n:
                cur = text[i]
                if cur == "\\" and i + 1 < n:
                    nxt = text[i + 1]
                    if nxt == "n":
                        buf.append("\n")
                    elif nxt == "t":
                        buf.append("\t")
                    else:
                        buf.append(nxt)
                    i += 2
                    continue
                if cur == '"':
                    i += 1
                    break
                buf.append(cur)
                i += 1
            tokens.append(f'"{"".join(buf)}"')
            continue
        start = i
        while i < n and not text[i].isspace() and text[i] not in "()":
            i += 1
        tokens.append(text[start:i])
    return tokens


def _parse_atom(token: str) -> SexpAtom:
    """Convert a raw S-expression token to str, int, or float."""
    if token.startswith('"') and token.endswith('"') and len(token) >= 2:
        return token[1:-1]
    if re.fullmatch(r"[+-]?\d+", token):
        return int(token)
    if re.fullmatch(r"[+-]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?", token):
        return float(token)
    return token


def parse_sexp(text: str) -> List[SexpNode]:
    """Parse KiCad S-expression document into nested Python lists and atoms."""
    tokens = _tokenize_sexp(text)
    stack: List[List[SexpNode]] = [[]]
    for tok in tokens:
        if tok == "(":
            new_list: List[SexpNode] = []
            stack[-1].append(new_list)
            stack.append(new_list)
        elif tok == ")":
            if len(stack) == 1:
                raise ValueError("Unexpected closing parenthesis in S-expression.")
            stack.pop()
        else:
            stack[-1].append(_parse_atom(tok))
    if len(stack) != 1:
        raise ValueError("Unclosed opening parenthesis in S-expression.")
    return stack[0]


def _find_child(node: Sequence[SexpNode], key: str) -> Optional[List[SexpNode]]:
    """Return the first child list starting with the given keyword."""
    for item in node:
        if isinstance(item, list) and item and item[0] == key:
            return item
    return None


def _find_children(node: Sequence[SexpNode], key: str) -> List[List[SexpNode]]:
    """Return all child lists starting with the given keyword."""
    return [item for item in node if isinstance(item, list) and item and item[0] == key]


def _extract_properties(node: Sequence[SexpNode]) -> Dict[str, str]:
    """Extract KiCad (property "Name" "Value" ...) pairs into a dict."""
    props: Dict[str, str] = {}
    for prop in _find_children(node, "property"):
        if len(prop) >= 3:
            props[str(prop[1])] = str(prop[2])
    return props


def _extract_layer_bbox(root: Sequence[SexpNode], target_layer: str) -> Optional[Tuple[float, float, float, float]]:
    """Compute (xmin, ymin, xmax, ymax) across fp_rect/fp_line/fp_poly/fp_circle on target_layer."""
    xs: List[float] = []
    ys: List[float] = []
    for tag in ("fp_rect", "fp_line", "fp_poly", "fp_circle"):
        for item in _find_children(root, tag):
            layer_node = _find_child(item, "layer")
            if not layer_node or len(layer_node) < 2 or str(layer_node[1]) != target_layer:
                continue
            match tag:
                case "fp_rect" | "fp_line":
                    start = _find_child(item, "start")
                    end = _find_child(item, "end")
                    if start and len(start) >= 3 and end and len(end) >= 3:
                        xs.extend([float(start[1]), float(end[1])])
                        ys.extend([float(start[2]), float(end[2])])
                case "fp_poly":
                    pts_node = _find_child(item, "pts")
                    if pts_node:
                        for xy in _find_children(pts_node, "xy"):
                            if len(xy) >= 3:
                                xs.append(float(xy[1]))
                                ys.append(float(xy[2]))
                case "fp_circle":
                    center = _find_child(item, "center")
                    end = _find_child(item, "end")
                    if center and len(center) >= 3 and end and len(end) >= 3:
                        cx, cy = float(center[1]), float(center[2])
                        r = math.hypot(float(end[1]) - cx, float(end[2]) - cy)
                        xs.extend([cx - r, cx + r])
                        ys.extend([cy - r, cy + r])
    if not xs or not ys:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def _rotate_xy_ydown(x: float, y: float, rot_deg: float) -> Tuple[float, float]:
    """Rotate (x, y) by rot_deg using KiCad Y-down CCW angle convention."""
    if abs(rot_deg) <= ROTATION_SNAP_EPSILON:
        return (x, y)
    rad = math.radians(rot_deg)
    cos_r = math.cos(rad)
    sin_r = math.sin(rad)
    return (x * cos_r + y * sin_r, -x * sin_r + y * cos_r)


def _normalize_pad_type(raw_type: str) -> Optional[str]:
    """Map KiCad pad type token to canonical PadType string (skipping np_thru_hole)."""
    match raw_type:
        case "smd" | "connect":
            return PadType.SMD.value
        case "thru_hole":
            return PadType.THRU_HOLE.value
        case _:
            return None


def _normalize_pad_shape(raw_shape: str) -> str:
    """Map KiCad pad shape token to canonical PadShape string."""
    match raw_shape:
        case "circle":
            return PadShape.CIRCLE.value
        case "oval":
            return PadShape.OVAL.value
        case "rect":
            return PadShape.RECT.value
        case "roundrect" | "chamfered_rect" | "trapezoid" | "custom":
            return PadShape.ROUNDRECT.value
        case _:
            return PadShape.ROUNDRECT.value


def _classify_pad_side(x: float, y: float, body_w: float, body_h: float) -> PinSide:
    """Classify a pad's physical edge side relative to the footprint body center."""
    nx = x / (body_w / 2.0) if body_w > 0.0 else x
    ny = y / (body_h / 2.0) if body_h > 0.0 else y
    if abs(nx) >= abs(ny):
        return PinSide.LEFT if x <= 0.0 else PinSide.RIGHT
    return PinSide.TOP if y < 0.0 else PinSide.BOTTOM


def _read_text_source(source: Union[str, Path]) -> Tuple[str, Optional[str]]:
    """Read raw text from a file Path or treat string input directly as S-expression content."""
    if isinstance(source, Path):
        return source.read_text(encoding="utf-8"), str(source)
    candidate = Path(source)
    if "\n" not in source and len(source) < 512 and candidate.is_file():
        return candidate.read_text(encoding="utf-8"), str(candidate)
    return source, None


def _extract_first_url(text: str) -> Optional[str]:
    """Return the first HTTP/HTTPS URL embedded in a KiCad description field."""
    m = URL_PATTERN.search(text)
    return m.group(0) if m else None


def parse_kicad_mod(
    source: Union[str, Path],
    *,
    source_kind: FootprintSourceKind = FootprintSourceKind.KICAD_STDLIB,
    source_library: str = "",
    recenter: bool = False,
    rotate_deg: float = 0.0,
    mirror_x: bool = False,
    mirror_y: bool = False,
    include_np_thru_hole: bool = False,
    pin_name_map: Optional[Dict[str, str]] = None,
    duplicate_pad_name_map: Optional[Dict[str, Sequence[str]]] = None,
    pin_side_overrides: Optional[Dict[str, PinSide]] = None,
) -> ParsedFootprintModel:
    """Parse a KiCad 6-10 or Ultra Librarian .kicad_mod file into ParsedFootprintModel.

    Skips paste/mask-only stencil helper pads that do not touch a copper layer.

    Args:
        source: File path or raw .kicad_mod text.
        source_kind: Precedence source tier (kicad_stdlib or ultra_librarian).
        source_library: Library name (e.g. 'Resistor_SMD.pretty').
        recenter: Translate all pads so their bounding-box center sits at (0, 0).
        rotate_deg: Optional rotation in degrees (KiCad Y-down CCW) applied to pads and body.
        mirror_x: Mirror X coordinates after optional rotation (e.g. bottom-contact FPC mating tab).
        mirror_y: Mirror Y coordinates after optional rotation (e.g. aligning FPC entry edge).
        include_np_thru_hole: Include non-plated mounting holes as thru-hole pads.
        pin_name_map: Optional mapping from physical pad number to logical pin name.
        duplicate_pad_name_map: Optional ordered names for repeated pad numbers (e.g. {'MP': ['MP1', 'MP2']}).
        pin_side_overrides: Optional mapping from pad number/name to explicit PinSide.

    Returns:
        Normalized ParsedFootprintModel with SHA-256 digest and body/courtyard dimensions.
    """
    text, src_path = _read_text_source(source)
    digest = compute_sha256(text)
    nodes = parse_sexp(text)
    root = _find_child(nodes, "footprint") or _find_child(nodes, "module")
    if root is None or len(root) < 2:
        raise ValueError("Invalid .kicad_mod content: missing top-level (footprint ...) form.")

    fp_name = str(root[1])
    version_node = _find_child(root, "version")
    generator_node = _find_child(root, "generator")
    descr_node = _find_child(root, "descr")
    tags_node = _find_child(root, "tags")
    attr_node = _find_child(root, "attr")
    props = _extract_properties(root)

    descr = str(descr_node[1]) if descr_node and len(descr_node) >= 2 else props.get("Description", "")
    tags = str(tags_node[1]) if tags_node and len(tags_node) >= 2 else ""
    version = str(version_node[1]) if version_node and len(version_node) >= 2 else None
    generator = str(generator_node[1]) if generator_node and len(generator_node) >= 2 else None
    attrs = [str(a) for a in attr_node[1:]] if attr_node else []

    fab_bbox = _extract_layer_bbox(root, "F.Fab")
    crt_bbox = _extract_layer_bbox(root, "F.CrtYd")

    raw_pads: List[
        Tuple[
            str, float, float, float, float, str, str, float, Optional[float], Optional[Tuple[float, float]], List[str]
        ]
    ] = []
    for pad_node in _find_children(root, "pad"):
        if len(pad_node) < 4:
            continue
        pad_num = str(pad_node[1])
        raw_type = str(pad_node[2])
        raw_shape = str(pad_node[3])
        if raw_type == "np_thru_hole" and include_np_thru_hole:
            norm_type = PadType.THRU_HOLE.value
        else:
            norm_type = _normalize_pad_type(raw_type)
        if norm_type is None:
            continue
        norm_shape = _normalize_pad_shape(raw_shape)

        at_node = _find_child(pad_node, "at")
        size_node = _find_child(pad_node, "size")
        if not at_node or len(at_node) < 3 or not size_node or len(size_node) < 3:
            continue
        px = float(at_node[1])
        py = float(at_node[2])
        pad_rot = float(at_node[3]) if len(at_node) >= 4 else 0.0
        sw = float(size_node[1])
        sh = float(size_node[2])

        # Apply net rotation (pad local + footprint transform) and swap w/h on odd 90-degree turns
        total_rot = (pad_rot + rotate_deg) % 360.0
        rem_90 = abs(total_rot % 180.0 - QUADRANT_ROTATION_RIGHT_ANGLE)
        if rem_90 < 1.0:
            eff_w, eff_h = sh, sw
        else:
            eff_w, eff_h = sw, sh

        tx, ty = _rotate_xy_ydown(px, py, rotate_deg)
        if mirror_x:
            tx = -tx
        if mirror_y:
            ty = -ty

        drill_dia: Optional[float] = None
        drill_slot: Optional[Tuple[float, float]] = None
        drill_node = _find_child(pad_node, "drill")
        if drill_node and len(drill_node) >= 2:
            if drill_node[1] == "oval" and len(drill_node) >= 4:
                dw, dh = float(drill_node[2]), float(drill_node[3])
                if rem_90 < 1.0:
                    dw, dh = dh, dw
                drill_slot = (round(dw, COORD_ROUND_DIGITS), round(dh, COORD_ROUND_DIGITS))
                drill_dia = round(min(dw, dh), COORD_ROUND_DIGITS)
            elif isinstance(drill_node[1], (int, float)):
                drill_dia = round(float(drill_node[1]), COORD_ROUND_DIGITS)

        layers_node = _find_child(pad_node, "layers")
        layers = [str(ly) for ly in layers_node[1:]] if layers_node else []
        if layers and not any(ly in COPPER_LAYER_TOKENS for ly in layers):
            continue
        raw_pads.append(
            (pad_num, tx, ty, eff_w, eff_h, norm_type, norm_shape, total_rot, drill_dia, drill_slot, layers)
        )

    cx_shift = 0.0
    cy_shift = 0.0
    if recenter and raw_pads:
        xs = [p[1] for p in raw_pads]
        ys = [p[2] for p in raw_pads]
        cx_shift = (min(xs) + max(xs)) / 2.0
        cy_shift = (min(ys) + max(ys)) / 2.0

    if fab_bbox is not None:
        raw_bw = fab_bbox[2] - fab_bbox[0]
        raw_bh = fab_bbox[3] - fab_bbox[1]
        if abs((rotate_deg % 180.0) - QUADRANT_ROTATION_RIGHT_ANGLE) < 1.0:
            body_w, body_h = raw_bh, raw_bw
        else:
            body_w, body_h = raw_bw, raw_bh
    elif raw_pads:
        body_w = max(p[1] + p[3] / 2.0 for p in raw_pads) - min(p[1] - p[3] / 2.0 for p in raw_pads)
        body_h = max(p[2] + p[4] / 2.0 for p in raw_pads) - min(p[2] - p[4] / 2.0 for p in raw_pads)
    else:
        body_w, body_h = (0.0, 0.0)

    courtyard_size: Optional[Tuple[float, float]] = None
    if crt_bbox is not None:
        cw = crt_bbox[2] - crt_bbox[0]
        ch = crt_bbox[3] - crt_bbox[1]
        if abs((rotate_deg % 180.0) - QUADRANT_ROTATION_RIGHT_ANGLE) < 1.0:
            cw, ch = ch, cw
        courtyard_size = (round(cw, COORD_ROUND_DIGITS), round(ch, COORD_ROUND_DIGITS))

    parsed_pads: List[ParsedPadModel] = []
    dup_seen: Dict[str, int] = {}
    for pad_num, tx, ty, eff_w, eff_h, norm_type, norm_shape, total_rot, drill_dia, drill_slot, layers in raw_pads:
        rx = round(tx - cx_shift, COORD_ROUND_DIGITS)
        ry = round(ty - cy_shift, COORD_ROUND_DIGITS)
        if duplicate_pad_name_map and pad_num in duplicate_pad_name_map:
            occ_idx = dup_seen.get(pad_num, 0)
            dup_seen[pad_num] = occ_idx + 1
            names = duplicate_pad_name_map[pad_num]
            logical_name = names[occ_idx] if occ_idx < len(names) else f"{pad_num}_{occ_idx + 1}"
        else:
            logical_name = pin_name_map.get(pad_num, pad_num) if pin_name_map else pad_num
        side = (
            pin_side_overrides.get(logical_name) or pin_side_overrides.get(pad_num) if pin_side_overrides else None
        ) or _classify_pad_side(rx, ry, body_w, body_h)
        parsed_pads.append(
            ParsedPadModel(
                number=pad_num,
                name=logical_name,
                position_mm=(rx, ry),
                size_mm=(round(eff_w, COORD_ROUND_DIGITS), round(eff_h, COORD_ROUND_DIGITS)),
                pad_type=norm_type,
                pad_shape=norm_shape,
                side=side,
                rotation_deg=round(total_rot, COORD_ROUND_DIGITS),
                drill_dia_mm=drill_dia,
                drill_size_mm=drill_slot,
                layers=layers,
            )
        )

    return ParsedFootprintModel(
        name=fp_name,
        description=descr,
        tags=tags,
        version=version,
        generator=generator,
        attr=attrs,
        body_size_mm=(round(body_w, COORD_ROUND_DIGITS), round(body_h, COORD_ROUND_DIGITS)),
        courtyard_size_mm=courtyard_size,
        pads=parsed_pads,
        sha256=digest,
        source_file=src_path,
        source_library=source_library,
        source_kind=source_kind,
    )


def _is_nc_symbol_pin(name: str, elec_type: SymbolPinType) -> bool:
    """Return True if a schematic symbol pin represents NC / RSVD / DNC."""
    return elec_type == SymbolPinType.NO_CONNECT or bool(NC_PIN_NAME_PATTERN.match(name.strip()))


def _parse_symbol_pin_type(raw_type: str) -> SymbolPinType:
    """Convert raw KiCad pin electrical type string into SymbolPinType."""
    for member in SymbolPinType:
        if member.value == raw_type:
            return member
    return SymbolPinType.UNSPECIFIED


def parse_kicad_sym(
    source: Union[str, Path],
    *,
    symbol_name: Optional[str] = None,
    source_kind: FootprintSourceKind = FootprintSourceKind.KICAD_STDLIB,
    source_library: str = "",
    source_version: Optional[str] = KICAD_DEFAULT_VERSION,
) -> Dict[str, SymbolDefinitionModel]:
    """Parse a KiCad 6-10 or Ultra Librarian .kicad_sym library file.

    Args:
        source: File path or raw .kicad_sym text.
        symbol_name: Optional single symbol name filter.
        source_kind: Precedence source tier (kicad_stdlib or ultra_librarian).
        source_library: Library identifier (e.g. 'Device' or 'ultra_librarian').
        source_version: Source library version string.

    Returns:
        Dictionary mapping symbol name to SymbolDefinitionModel.
    """
    text, src_path = _read_text_source(source)
    digest = compute_sha256(text)
    nodes = parse_sexp(text)
    lib_root = _find_child(nodes, "kicad_symbol_lib")
    if lib_root is None:
        raise ValueError("Invalid .kicad_sym content: missing top-level (kicad_symbol_lib ...) form.")

    raw_symbols: Dict[str, List[SexpNode]] = {}
    for sym_node in _find_children(lib_root, "symbol"):
        if len(sym_node) >= 2:
            raw_symbols[str(sym_node[1])] = sym_node

    def _collect_pins(sym_node: Sequence[SexpNode]) -> List[SymbolPinModel]:
        pins: List[SymbolPinModel] = []
        for sub in _find_children(sym_node, "symbol"):
            sub_name = str(sub[1]) if len(sub) >= 2 else ""
            unit_match = re.search(r"_(\d+)_\d+$", sub_name)
            unit_idx = int(unit_match.group(1)) if unit_match else 1
            for pin_node in _find_children(sub, "pin"):
                if len(pin_node) < 3:
                    continue
                elec_type = _parse_symbol_pin_type(str(pin_node[1]))
                at_node = _find_child(pin_node, "at")
                name_node = _find_child(pin_node, "name")
                num_node = _find_child(pin_node, "number")
                p_name = str(name_node[1]) if name_node and len(name_node) >= 2 else ""
                p_num = str(num_node[1]) if num_node and len(num_node) >= 2 else ""
                px = float(at_node[1]) if at_node and len(at_node) >= 3 else 0.0
                py = float(at_node[2]) if at_node and len(at_node) >= 3 else 0.0
                pins.append(
                    SymbolPinModel(
                        number=p_num,
                        name=p_name,
                        electrical_type=elec_type,
                        is_nc=_is_nc_symbol_pin(p_name, elec_type),
                        position_mm=(round(px, COORD_ROUND_DIGITS), round(py, COORD_ROUND_DIGITS)),
                        unit=unit_idx,
                    )
                )
        return pins

    results: Dict[str, SymbolDefinitionModel] = {}
    target_names = [symbol_name] if symbol_name else list(raw_symbols.keys())
    for name in target_names:
        if name not in raw_symbols:
            continue
        sym_node = raw_symbols[name]
        props = _extract_properties(sym_node)
        extends_node = _find_child(sym_node, "extends")
        pins = _collect_pins(sym_node)
        if not pins and extends_node and len(extends_node) >= 2:
            parent_name = str(extends_node[1])
            if parent_name in raw_symbols:
                parent_props = _extract_properties(raw_symbols[parent_name])
                for k, v in parent_props.items():
                    props.setdefault(k, v)
                pins = _collect_pins(raw_symbols[parent_name])

        ds_raw = props.get("Datasheet", "")
        ds_url = ds_raw if ds_raw.startswith(("http://", "https://")) else None
        fp_ref = props.get("Footprint") or None
        provenance = LibraryProvenanceModel(
            source_kind=source_kind,
            source_library=source_library or Path(src_path).stem if src_path else "unknown",
            source_file=src_path,
            source_version=source_version,
            sha256=digest,
            mpn=props.get("MPN") or props.get("Manufacturer_Part_Number") or None,
            datasheet_url=ds_url,
            verification_status=VerificationStatus.VERIFIED,
        )
        results[name] = SymbolDefinitionModel(
            name=name,
            reference_prefix=props.get("Reference", "U"),
            value=props.get("Value") or None,
            footprint_ref=fp_ref,
            datasheet_url=ds_url,
            description=props.get("Description", ""),
            pins=pins,
            provenance=provenance,
        )
    return results


def _iter_kicad_footprint_dirs(extra_dirs: Optional[Sequence[Path]] = None) -> List[Path]:
    """Return ordered list of candidate KiCad footprint root directories."""
    dirs: List[Path] = []
    env_dir = os.environ.get("KICAD_FOOTPRINTS_DIR")
    if env_dir:
        dirs.append(Path(env_dir))
    if extra_dirs:
        dirs.extend(extra_dirs)
    dirs.extend(DEFAULT_KICAD_FOOTPRINT_DIRS)
    return [d for d in dirs if d.is_dir()]


def _iter_kicad_symbol_dirs(extra_dirs: Optional[Sequence[Path]] = None) -> List[Path]:
    """Return ordered list of candidate KiCad symbol root directories."""
    dirs: List[Path] = []
    env_dir = os.environ.get("KICAD_SYMBOLS_DIR")
    if env_dir:
        dirs.append(Path(env_dir))
    if extra_dirs:
        dirs.extend(extra_dirs)
    dirs.extend(DEFAULT_KICAD_SYMBOL_DIRS)
    return [d for d in dirs if d.is_dir()]


def resolve_library_source(
    package_name: str,
    *,
    kicad_rel_path: Optional[str] = None,
    symbol_lib_file: Optional[str] = None,
    vendor_dir: Path = VENDOR_DIR,
    kicad_footprint_dirs: Optional[Sequence[Path]] = None,
    kicad_symbol_dirs: Optional[Sequence[Path]] = None,
) -> LibraryResolutionResult:
    """Resolve a footprint/symbol source using strict library-first precedence.

    Precedence:
      1. Vendored KiCad stdlib snapshot or local KiCad 10 installation.
      2. Vendored Ultra Librarian export package.
      3. Explicit MANUAL_FALLBACK.
    """
    kicad_vendor = vendor_dir / "kicad_stdlib"
    ultra_vendor = vendor_dir / "ultra_librarian"

    if kicad_rel_path:
        vendored_fp = kicad_vendor / kicad_rel_path
        if vendored_fp.is_file():
            sym_path = _find_symbol_path(symbol_lib_file, kicad_vendor, kicad_symbol_dirs)
            return LibraryResolutionResult(
                package_name=package_name,
                source_kind=FootprintSourceKind.KICAD_STDLIB,
                footprint_path=str(vendored_fp),
                symbol_path=sym_path,
                source_library=Path(kicad_rel_path).parent.name,
                vendored=True,
            )
        for root in _iter_kicad_footprint_dirs(kicad_footprint_dirs):
            candidate = root / kicad_rel_path
            if candidate.is_file():
                sym_path = _find_symbol_path(symbol_lib_file, kicad_vendor, kicad_symbol_dirs)
                return LibraryResolutionResult(
                    package_name=package_name,
                    source_kind=FootprintSourceKind.KICAD_STDLIB,
                    footprint_path=str(candidate),
                    symbol_path=sym_path,
                    source_library=Path(kicad_rel_path).parent.name,
                    vendored=False,
                )

    # Check Ultra Librarian vendored directory (flat or nested folder matching package_name)
    ultra_candidates = (
        ultra_vendor / package_name / f"{package_name}.kicad_mod",
        ultra_vendor / f"{package_name}.kicad_mod",
    )
    for uc in ultra_candidates:
        if uc.is_file():
            sym_cand = uc.with_suffix(".kicad_sym")
            return LibraryResolutionResult(
                package_name=package_name,
                source_kind=FootprintSourceKind.ULTRA_LIBRARIAN,
                footprint_path=str(uc),
                symbol_path=str(sym_cand) if sym_cand.is_file() else None,
                source_library="ultra_librarian",
                vendored=True,
            )

    return LibraryResolutionResult(
        package_name=package_name,
        source_kind=FootprintSourceKind.MANUAL_FALLBACK,
        footprint_path=None,
        symbol_path=None,
        source_library="hand_authored",
        vendored=False,
    )


def _find_symbol_path(
    symbol_lib_file: Optional[str],
    vendor_kicad_dir: Path,
    extra_symbol_dirs: Optional[Sequence[Path]],
) -> Optional[str]:
    """Locate a .kicad_sym file in vendor snapshot or local KiCad install."""
    if not symbol_lib_file:
        return None
    vendored_sym = vendor_kicad_dir / symbol_lib_file
    if vendored_sym.is_file():
        return str(vendored_sym)
    for root in _iter_kicad_symbol_dirs(extra_symbol_dirs):
        cand = root / symbol_lib_file
        if cand.is_file():
            return str(cand)
    return None


def build_footprint_from_parsed(
    parsed: ParsedFootprintModel,
    *,
    name: str,
    dimensions: Optional[Tuple[float, float, float]] = None,
    height_mm: float = 1.0,
    shape: Optional[str] = None,
    radius_mm: Optional[float] = None,
    provenance: Optional[LibraryProvenanceModel] = None,
    pin_label_map: Optional[Dict[str, str]] = None,
) -> BuildFootprint:
    """Construct a BuildFootprint with 3D body and pads from a ParsedFootprintModel."""
    if dimensions is not None:
        bw, bl, bh = dimensions
    else:
        bw = parsed.body_size_mm[0] if parsed.body_size_mm[0] > 0.0 else 1.0
        bl = parsed.body_size_mm[1] if parsed.body_size_mm[1] > 0.0 else 1.0
        bh = height_mm

    resolved_prov = provenance or LibraryProvenanceModel(
        source_kind=parsed.source_kind,
        source_library=parsed.source_library or "unknown",
        source_file=parsed.source_file,
        source_version=KICAD_DEFAULT_VERSION,
        sha256=parsed.sha256,
        datasheet_url=_extract_first_url(parsed.description),
        verification_status=VerificationStatus.VERIFIED,
    )

    with BuildFootprint(
        name,
        dimensions=(bw, bl, bh),
        shape=shape,
        radius_mm=radius_mm,
        provenance=resolved_prov,
    ) as fp:
        for pad in parsed.pads:
            lbl = pin_label_map.get(pad.number) or pin_label_map.get(pad.name) if pin_label_map else None
            with Locations([pad.position_mm]):
                Pad(
                    name=pad.name,
                    number=pad.number,
                    label=lbl,
                    size=pad.size_mm,
                    shape=pad.pad_shape,
                    pad_type=pad.pad_type,
                    side=pad.side,
                    drill_dia_mm=pad.drill_dia_mm,
                    drill_size_mm=pad.drill_size_mm,
                )
        if shape == "circle" and radius_mm is not None:
            Cylinder(radius=radius_mm, height=bh)
        else:
            Box(bw, bl, bh)
    return fp


def build_footprint_from_kicad_mod(
    rel_or_abs_path: Union[str, Path],
    *,
    name: str,
    dimensions: Optional[Tuple[float, float, float]] = None,
    height_mm: float = 1.0,
    shape: Optional[str] = None,
    radius_mm: Optional[float] = None,
    source_kind: FootprintSourceKind = FootprintSourceKind.KICAD_STDLIB,
    source_version: str = KICAD_DEFAULT_VERSION,
    package_code: Optional[str] = None,
    datasheet_ref: Optional[str] = None,
    datasheet_url: Optional[str] = None,
    recenter: bool = False,
    rotate_deg: float = 0.0,
    mirror_x: bool = False,
    mirror_y: bool = False,
    include_np_thru_hole: bool = False,
    pin_name_map: Optional[Dict[str, str]] = None,
    duplicate_pad_name_map: Optional[Dict[str, Sequence[str]]] = None,
    pin_label_map: Optional[Dict[str, str]] = None,
    pin_side_overrides: Optional[Dict[str, PinSide]] = None,
    notes: Optional[str] = None,
) -> BuildFootprint:
    """Load a vendored or local KiCad/Ultra Librarian .kicad_mod directly into BuildFootprint."""
    raw_path = Path(rel_or_abs_path)
    if raw_path.is_absolute():
        abs_path = raw_path
        rel_display = raw_path.name
        source_lib = raw_path.parent.name
    else:
        base_dir = (
            VENDOR_ULTRA_LIBRARIAN_DIR
            if source_kind == FootprintSourceKind.ULTRA_LIBRARIAN
            else VENDOR_KICAD_STDLIB_DIR
        )
        abs_path = base_dir / raw_path
        rel_display = raw_path.as_posix()
        source_lib = raw_path.parent.name or source_kind.value

    if not abs_path.is_file():
        raise FileNotFoundError(f"Library footprint file not found: {abs_path}")

    parsed = parse_kicad_mod(
        abs_path,
        source_kind=source_kind,
        source_library=source_lib,
        recenter=recenter,
        rotate_deg=rotate_deg,
        mirror_x=mirror_x,
        mirror_y=mirror_y,
        include_np_thru_hole=include_np_thru_hole,
        pin_name_map=pin_name_map,
        duplicate_pad_name_map=duplicate_pad_name_map,
        pin_side_overrides=pin_side_overrides,
    )
    transforms: Dict[str, object] = {}
    if recenter:
        transforms["recenter"] = True
    if abs(rotate_deg) > ROTATION_SNAP_EPSILON:
        transforms["rotate_deg"] = rotate_deg
    if mirror_x:
        transforms["mirror_x"] = True
    if mirror_y:
        transforms["mirror_y"] = True

    provenance = LibraryProvenanceModel(
        source_kind=source_kind,
        source_library=source_lib,
        source_file=rel_display,
        source_version=source_version,
        sha256=parsed.sha256,
        package_code=package_code or parsed.name,
        datasheet_url=datasheet_url or _extract_first_url(parsed.description),
        datasheet_ref=datasheet_ref,
        pin1_orientation="top_left_ccw_y_down",
        y_down_ccw=True,
        verification_status=VerificationStatus.VERIFIED,
        notes=notes,
        transforms=transforms,
    )
    return build_footprint_from_parsed(
        parsed,
        name=name,
        dimensions=dimensions,
        height_mm=height_mm,
        shape=shape,
        radius_mm=radius_mm,
        provenance=provenance,
        pin_label_map=pin_label_map,
    )


def vendor_kicad_footprint(
    kicad_rel_path: str,
    *,
    source_root: Optional[Path] = None,
    vendor_root: Path = VENDOR_KICAD_STDLIB_DIR,
    source_version: str = KICAD_DEFAULT_VERSION,
) -> LibraryProvenanceModel:
    """Copy a KiCad stdlib .kicad_mod into the repository vendor snapshot and return provenance."""
    search_roots = [source_root] if source_root else _iter_kicad_footprint_dirs()
    src_file: Optional[Path] = None
    for root in search_roots:
        if root is None:
            continue
        cand = root / kicad_rel_path
        if cand.is_file():
            src_file = cand
            break
    if src_file is None:
        raise FileNotFoundError(f"KiCad stdlib footprint '{kicad_rel_path}' not found in {search_roots}")

    dest = vendor_root / kicad_rel_path
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_file, dest)
    digest = compute_sha256(dest.read_bytes())
    return LibraryProvenanceModel(
        source_kind=FootprintSourceKind.KICAD_STDLIB,
        source_library=Path(kicad_rel_path).parent.name,
        source_file=kicad_rel_path,
        source_version=source_version,
        sha256=digest,
        package_code=Path(kicad_rel_path).stem,
        verification_status=VerificationStatus.VERIFIED,
    )


def vendor_ultra_librarian_package(
    package_name: str,
    kicad_mod_path: Path,
    *,
    kicad_sym_path: Optional[Path] = None,
    vendor_root: Path = VENDOR_ULTRA_LIBRARIAN_DIR,
    mpn: Optional[str] = None,
    datasheet_url: Optional[str] = None,
    datasheet_ref: Optional[str] = None,
    manifest_path: Optional[Path] = None,
) -> LibraryProvenanceModel:
    """Vendor an Ultra Librarian KiCad export (.kicad_mod and optional .kicad_sym)."""
    if not kicad_mod_path.is_file():
        raise FileNotFoundError(f"Ultra Librarian footprint not found: {kicad_mod_path}")

    pkg_dir = vendor_root / package_name
    pkg_dir.mkdir(parents=True, exist_ok=True)
    dest_mod = pkg_dir / f"{package_name}.kicad_mod"
    shutil.copy2(kicad_mod_path, dest_mod)
    if kicad_sym_path is not None:
        if not kicad_sym_path.is_file():
            raise FileNotFoundError(f"Ultra Librarian symbol not found: {kicad_sym_path}")
        shutil.copy2(kicad_sym_path, pkg_dir / f"{package_name}.kicad_sym")

    digest = compute_sha256(dest_mod.read_bytes())
    provenance = LibraryProvenanceModel(
        source_kind=FootprintSourceKind.ULTRA_LIBRARIAN,
        source_library="ultra_librarian",
        source_file=f"{package_name}/{package_name}.kicad_mod",
        source_version="ultra_librarian_export",
        sha256=digest,
        mpn=mpn,
        package_code=package_name,
        datasheet_url=datasheet_url,
        datasheet_ref=datasheet_ref,
        verification_status=VerificationStatus.VERIFIED,
    )
    if manifest_path is not None:
        register_manifest_entry(package_name, provenance, manifest_path=manifest_path)
    return provenance


def load_footprint_manifest(manifest_path: Path = MANIFEST_PATH) -> Dict[str, FootprintManifestEntryModel]:
    """Load and validate provider/footprints/manifest.yaml into typed Pydantic models."""
    if not manifest_path.is_file():
        return {}
    raw = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return {}
    entries: Dict[str, FootprintManifestEntryModel] = {}
    for pkg_name, payload in raw.items():
        if not isinstance(payload, dict):
            continue
        prov_raw = payload.get("provenance")
        prov = (
            LibraryProvenanceModel(
                source_kind=FootprintSourceKind(prov_raw["source_kind"]),
                source_library=prov_raw["source_library"],
                source_file=prov_raw.get("source_file"),
                source_version=prov_raw.get("source_version"),
                sha256=prov_raw.get("sha256"),
                mpn=prov_raw.get("mpn"),
                package_code=prov_raw.get("package_code"),
                datasheet_url=prov_raw.get("datasheet_url"),
                datasheet_ref=prov_raw.get("datasheet_ref"),
                verification_status=VerificationStatus(prov_raw.get("verification_status", "unverified")),
                notes=prov_raw.get("notes"),
                transforms=prov_raw.get("transforms") or {},
            )
            if isinstance(prov_raw, dict)
            else None
        )
        raw_color = payload.get("color") or [0.2, 0.2, 0.2, 1.0]
        color = (float(raw_color[0]), float(raw_color[1]), float(raw_color[2]), float(raw_color[3]))
        entries[str(pkg_name)] = FootprintManifestEntryModel(
            part=payload.get("part") or {"modes": ["default"]},
            view=payload.get("view") or {"modes": ["default"]},
            color=color,
            mirror_x=bool(payload.get("mirror_x", False)),
            mirror_y=bool(payload.get("mirror_y", False)),
            provenance=prov,
        )
    return entries


def load_manifest_entry(
    package_name: str,
    *,
    manifest_path: Path = MANIFEST_PATH,
) -> FootprintManifestEntryModel:
    """Return a single validated manifest entry by package name."""
    entries = load_footprint_manifest(manifest_path=manifest_path)
    if package_name not in entries:
        raise KeyError(f"Package '{package_name}' not found in {manifest_path}")
    return entries[package_name]


def register_manifest_entry(
    package_name: str,
    provenance: LibraryProvenanceModel,
    *,
    mirror_x: bool = False,
    mirror_y: bool = False,
    manifest_path: Path = MANIFEST_PATH,
) -> None:
    """Add or update a footprint entry and its provenance block in manifest.yaml."""
    data: Dict[str, Any] = {}
    if manifest_path.is_file():
        loaded = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            data = loaded
    entry = data.get(package_name) or {
        "part": {"modes": ["default"]},
        "view": {"modes": ["default"]},
        "color": [0.2, 0.2, 0.2, 1.0],
    }
    if mirror_x:
        entry["mirror_x"] = True
    else:
        entry.pop("mirror_x", None)
    if mirror_y:
        entry["mirror_y"] = True
    else:
        entry.pop("mirror_y", None)
    entry["provenance"] = {
        "source_kind": provenance.source_kind.value,
        "source_library": provenance.source_library,
        "source_file": provenance.source_file,
        "verification_status": provenance.verification_status.value,
    }
    if provenance.sha256:
        entry["provenance"]["sha256"] = provenance.sha256
    if provenance.datasheet_ref:
        entry["provenance"]["datasheet_ref"] = provenance.datasheet_ref
    if provenance.mpn:
        entry["provenance"]["mpn"] = provenance.mpn
    if provenance.datasheet_url:
        entry["provenance"]["datasheet_url"] = provenance.datasheet_url
    if provenance.notes:
        entry["provenance"]["notes"] = provenance.notes
    data[package_name] = entry
    manifest_path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def remove_manifest_entry(
    package_name: str,
    *,
    manifest_path: Path = MANIFEST_PATH,
) -> bool:
    """Remove a footprint entry from manifest.yaml; return True if removed."""
    if not manifest_path.is_file():
        return False
    loaded = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict) or package_name not in loaded:
        return False
    del loaded[package_name]
    manifest_path.write_text(yaml.safe_dump(loaded, sort_keys=False), encoding="utf-8")
    return True


def export_declarative_footprint_python(
    parsed: ParsedFootprintModel,
    *,
    package_name: str,
    height_mm: float = 1.0,
) -> str:
    """Render a declarative build123d Python footprint factory from a parsed .kicad_mod."""
    fn_slug = re.sub(r"[^a-zA-Z0-9]+", "_", package_name).strip("_").lower()
    bw = parsed.body_size_mm[0] if parsed.body_size_mm[0] > 0.0 else 1.0
    bl = parsed.body_size_mm[1] if parsed.body_size_mm[1] > 0.0 else 1.0
    lines = [
        f'@footprint("{package_name}", dimensions=({bw}, {bl}, {height_mm}))',
        f"def fp_{fn_slug}() -> BuildFootprint:",
        f'    """Imported from {parsed.source_library}/{parsed.name} (sha256={parsed.sha256[:12]})."""',
        f'    with BuildFootprint("{package_name}", dimensions=({bw}, {bl}, {height_mm})) as fp:',
    ]
    for pad in parsed.pads:
        drill_arg = ""
        if pad.drill_size_mm is not None:
            drill_arg = f", drill_dia_mm={pad.drill_dia_mm}, drill_size_mm={pad.drill_size_mm}"
        elif pad.drill_dia_mm is not None:
            drill_arg = f", drill_dia_mm={pad.drill_dia_mm}"
        lines.append(f"        with Locations([{pad.position_mm}]):")
        lines.append(
            f'            Pad(name="{pad.name}", number="{pad.number}", size={pad.size_mm}, '
            f"shape=PadShape.{pad.pad_shape.upper()}, pad_type=PadType.{pad.pad_type.upper()}, "
            f"side=PinSide.{pad.side.name}{drill_arg})"
        )
    lines.append(f"        Box({bw}, {bl}, {height_mm})")
    lines.append("    return fp")
    return "\n".join(lines) + "\n"
