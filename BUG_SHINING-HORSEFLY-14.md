# 🟢 `[BUG-SHINING-HORSEFLY-14]` Library-first symbol/footprint import API (KiCad & Ultra Librarian), datasheet cross-checking, and symbol/footprint DRC validation

- **UUID**: `2e757271-a358-4d9e-b3e7-c5a989387597`
- **ID**: `BUG-SHINING-HORSEFLY-14`
- **Status**: `RESOLVED`
- **Severity**: `HIGH`
- **Category**: `PCB`
- **Component**: `provider/footprints`
- **Resolved**: `2026-12-25 07:14:26 UTC`

#### Description

Hand-authored footprints and symbol pin definitions across provider/footprints/ (ic.py, smd.py, thru_hole.py, manifest.yaml) and project wiring have repeatedly caused severe mismatches (mirrored CW vs KiCad Y-down CCW numbering, wrong pad/drill dimensions, obsolete/wrong package pinouts, missing exposed pads, stale BOM/CPL mismatches, and manual audit rework across Rev 2-4 / PCBWay EQ issues).

Scope & Requirements:
1. Library-First Import Source Precedence:
   - Prefer authoritative, machine-readable symbol and footprint imports in order:
     (a) Official KiCad standard libraries (.kicad_sym / .kicad_mod, local KiCad 10 installation or pinned library snapshot).
     (b) Ultra Librarian exports (KiCad .kicad_sym / .kicad_mod packages) for vendor-specific / newer parts not in KiCad stdlib.
     (c) Hand-authored declarative build123d footprints only as an explicit fallback when neither library provides the part, tagged with provenance metadata and verification status.
2. Datasheet & Schematic Cross-Checking:
   - Require provenance metadata on symbols/footprints (source library/file, version/hash, MPN, official datasheet reference, package code, pin-1 orientation, Y-down CCW convention).
   - Cross-check imported pin count, pin names/numbers, electrical types, NC/RSVD pins, exposed pad dimensions, pitch, pad sizes, drill sizes, and body dimensions against official manufacturer datasheets and project reference schematics.
3. Import & Resolution API:
   - Design and implement a clean typed API (Pydantic models + provider module) to parse, normalize (into canonical KiCad Y-down coordinate/rotation conventions), cache/vendor, register into provider/footprints/manifest.yaml, and emit provenance-tracked declarative footprints/symbols from .kicad_mod / .kicad_sym (KiCad stdlib and Ultra Librarian) without manual coordinate transcription.
4. DRC Validation of Symbols & Footprints:
   - Extend provider/pcb/drc.py (PCBDesignRulesChecker) with dedicated symbol and footprint validation checks:
     - Pin-set / pin-name / pin-number parity between schematic symbol, Component wiring, footprint pads, and imported library source (flagging missing, extra, swapped, or NC/RSVD-connected pins).
     - Package geometry checks (pad pitch, pad/drill aspect, annular ring, EP dimensions, body courtyard, pin-1 location, F.Cu vs B.Cu mirroring consistency).
     - Provenance/freshness check flagging unverified or hand-authored footprints lacking datasheet sign-off or diverging from pinned library definitions.
     - Integration into build / CI verification gates so mismatched parts fail before Gerber/BOM/CPL export.
5. Codebase Refactor:
   - Refactor provider/footprints/ (ic.py, smd.py, thru_hole.py, provider.py, manifest.yaml) and callers (provider/pcb/footprint.py, exporter.py, cad_assembler.py, schematic_diagram.py, and project definitions such as projects/carrier_board/) to consume the new library-first API with zero backward-compatibility shims or duplicated pin/pad definitions.
   - Add functional unit and regression tests (including KiCad .kicad_mod/.kicad_sym parsing, Ultra Librarian fixtures, Y-down/B.Cu orientation parity, and DRC mismatch detection) covering the new API and validators.

Context:
- Surfaced during Carrier Board Rev 4 schematic/footprint audit and PCBWay SMT EQ remediation (e.g. mirrored CW footprints, wrong pad/drill dims, FT232RNQ/SSOP-28 mismatch, U1/U6/U11/J2/J3/SW1/D1 land-pattern fixes).

#### Attached Commits

- `a664a7b4`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:99d2e89c --> Inspect KiCad-imported QFN-20 footprint in scope | `python tools/scope.py footprints/QFN-20`
- [ ] <!-- task:bc511ace --> Rebuild carrier_board with library-first DRC gate | `python tools/build.py carrier_board`

#### Resolution Notes

Implemented library-first KiCad/Ultra Librarian import API (model/footprint_library.py, provider/footprints/importer.py), vendored 20 exact KiCad 10.0.6 .kicad_mod snapshots offline with SHA-256 verification, tagged all 24 fallback footprints with explicit datasheet provenance in ic.py/smd.py/thru_hole.py and manifest.yaml (23 signed off, SPK-CDS-13138-SMT marked FALLBACK_PROVISIONAL), added provider/pcb/footprint_drc.py integrated into PCBDesignRulesChecker.check_all (and tools/build.py CI gate), fixed real J2.NC3 -> J2.CAP_CT8 finding surfaced by NC_RSVD_PIN_CONNECTED, and added Ultra Librarian fixtures + tests/test_footprint_library.py. Full ./tools/verify.py passed 7/7 (85 SHUB calls) and KiCad 10 DRC remained 0/0 on carrier_board.
