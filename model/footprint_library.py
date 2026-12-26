"""Typed Pydantic models for library-first footprint/symbol import, provenance, and validation."""

from enum import StrEnum
from typing import Dict, List, Optional, Tuple

from pydantic import BaseModel, Field

from model.wiring import PinSide


class FootprintSourceKind(StrEnum):
    """Authoritative source precedence tiers for symbols and footprints."""

    KICAD_STDLIB = "kicad_stdlib"
    ULTRA_LIBRARIAN = "ultra_librarian"
    MANUAL_FALLBACK = "manual_fallback"


class VerificationStatus(StrEnum):
    """Datasheet and geometry sign-off status for a symbol or footprint."""

    VERIFIED = "verified"
    FALLBACK_SIGNED_OFF = "fallback_signed_off"
    FALLBACK_PROVISIONAL = "fallback_provisional"
    UNVERIFIED = "unverified"


class SymbolPinType(StrEnum):
    """Standard KiCad electrical pin type classifications."""

    INPUT = "input"
    OUTPUT = "output"
    BIDIRECTIONAL = "bidirectional"
    TRI_STATE = "tri_state"
    PASSIVE = "passive"
    FREE = "free"
    UNSPECIFIED = "unspecified"
    POWER_IN = "power_in"
    POWER_OUT = "power_out"
    OPEN_COLLECTOR = "open_collector"
    OPEN_EMITTER = "open_emitter"
    NO_CONNECT = "no_connect"


class LibraryProvenanceModel(BaseModel):
    """Provenance and datasheet cross-check metadata attached to a footprint or symbol."""

    source_kind: FootprintSourceKind
    source_library: str
    source_file: Optional[str] = None
    source_version: Optional[str] = None
    sha256: Optional[str] = None
    mpn: Optional[str] = None
    package_code: Optional[str] = None
    datasheet_url: Optional[str] = None
    datasheet_ref: Optional[str] = None
    pin1_orientation: str = "top_left_ccw_y_down"
    y_down_ccw: bool = True
    verification_status: VerificationStatus = VerificationStatus.UNVERIFIED
    notes: Optional[str] = None
    transforms: Dict[str, object] = Field(default_factory=dict)


class FootprintManifestEntryModel(BaseModel):
    """Schema for a single entry in provider/footprints/manifest.yaml."""

    part: Dict[str, object] = Field(default_factory=lambda: {"modes": ["default"]})
    view: Dict[str, object] = Field(default_factory=lambda: {"modes": ["default"]})
    color: Tuple[float, float, float, float] = (0.2, 0.2, 0.2, 1.0)
    mirror_x: bool = False
    mirror_y: bool = False
    provenance: Optional[LibraryProvenanceModel] = None


class ParsedPadModel(BaseModel):
    """Normalized copper pad extracted from a KiCad or Ultra Librarian .kicad_mod file."""

    number: str
    name: str
    position_mm: Tuple[float, float]
    size_mm: Tuple[float, float]
    pad_type: str
    pad_shape: str
    side: PinSide
    rotation_deg: float = 0.0
    drill_dia_mm: Optional[float] = None
    drill_size_mm: Optional[Tuple[float, float]] = None
    layers: List[str] = Field(default_factory=list)


class ParsedFootprintModel(BaseModel):
    """Normalized footprint parsed from a .kicad_mod library file."""

    name: str
    description: str = ""
    tags: str = ""
    version: Optional[str] = None
    generator: Optional[str] = None
    attr: List[str] = Field(default_factory=list)
    body_size_mm: Tuple[float, float] = (0.0, 0.0)
    courtyard_size_mm: Optional[Tuple[float, float]] = None
    pads: List[ParsedPadModel] = Field(default_factory=list)
    sha256: str = ""
    source_file: Optional[str] = None
    source_library: str = ""
    source_kind: FootprintSourceKind = FootprintSourceKind.KICAD_STDLIB


class SymbolPinModel(BaseModel):
    """Single schematic symbol pin parsed from a .kicad_sym library file."""

    number: str
    name: str
    electrical_type: SymbolPinType = SymbolPinType.UNSPECIFIED
    is_nc: bool = False
    position_mm: Tuple[float, float] = (0.0, 0.0)
    unit: int = 1


class SymbolDefinitionModel(BaseModel):
    """Complete schematic symbol definition parsed from a .kicad_sym library file."""

    name: str
    reference_prefix: str = "U"
    value: Optional[str] = None
    footprint_ref: Optional[str] = None
    datasheet_url: Optional[str] = None
    description: str = ""
    pins: List[SymbolPinModel] = Field(default_factory=list)
    provenance: LibraryProvenanceModel


class LibraryResolutionResult(BaseModel):
    """Result of resolving a package name using library-first source precedence."""

    package_name: str
    source_kind: FootprintSourceKind
    footprint_path: Optional[str] = None
    symbol_path: Optional[str] = None
    source_library: str
    vendored: bool = False
