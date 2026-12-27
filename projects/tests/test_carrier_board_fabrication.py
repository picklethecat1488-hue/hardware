"""Tests for carrier_board rigid-flex PCB and protective enclosure CAD geometry."""

from pathlib import Path
import pytest
from build123d import Location
from projects.carrier_board.provider import CarrierBoardProvider
from model.wiring import Wiring
from provider import Mode
from provider.pcb.capacitive import CapacitiveSensingGenerator


def test_regression_bug_271_split_supplier_submissions_carrier_board() -> None:
    """Verify BUG-271: supplier submissions are split by subassembly and include project summary forms."""
    import zipfile

    board_dir = Path("build/board/carrier_board")

    # 1. Verify subassembly directories exist
    carrier_dir = board_dir / "carrier_board"
    flex_dir = board_dir / "flex_tail"
    assert carrier_dir.is_dir(), "build/board/carrier_board/carrier_board directory must exist"
    assert flex_dir.is_dir(), "build/board/carrier_board/flex_tail directory must exist"

    # 2. carrier_board/gerbers.zip must contain ONLY carrier_board files
    with zipfile.ZipFile(carrier_dir / "gerbers.zip", "r") as zf:
        names = zf.namelist()
        assert any("carrier_board" in n for n in names)
        assert not any("flex_tail" in n for n in names)
        assert "project_summary.txt" in names

    # 3. flex_tail/gerbers.zip must contain ONLY flex_tail files
    with zipfile.ZipFile(flex_dir / "gerbers.zip", "r") as zf:
        names = zf.namelist()
        assert any("flex_tail" in n for n in names)
        assert not any("carrier_board" in n for n in names)
        assert "project_summary.txt" in names

    # 4. Project summaries exist and specify correct layer counts and types
    c_summary = (carrier_dir / "project_summary.txt").read_text()
    assert "Rigid" in c_summary
    assert "6 Layers" in c_summary
    assert "ENIG" in c_summary

    f_summary = (flex_dir / "project_summary.txt").read_text()
    assert "Flex" in f_summary or "FPC" in f_summary
    assert "2 Layers" in f_summary


def test_regression_bug_266_remove_led_and_jumper_opposite_side_designators(tmp_path: Path) -> None:
    """Verify BUG-266: Component designators for LEDs, jumpers, and switches are removed from both B.SilkS and F.SilkS."""
    from projects.carrier_board.provider import CarrierBoardProvider
    from model.wiring import Wiring
    from provider.pcb.exporter import PCBExporter

    provider = CarrierBoardProvider()
    _ = provider.silkscreen
    pcb_cfg = provider.pcb_config

    bottom_texts = [t.text for t in pcb_cfg.silkscreen_texts if t.layer == "B.SilkS"]

    removed_designators = (
        [f"D{i}" for i in range(2, 8)] + [f"JP{i}" for i in range(1, 5)] + [f"R{i}" for i in range(7, 13)] + ["SW1"]
    )
    for des in removed_designators:
        assert des not in bottom_texts, f"Opposite-side component designator '{des}' found on B.SilkS"

    # Verify omitted designators are registered in PCBConfig
    assert set(removed_designators).issubset(set(pcb_cfg.omitted_silkscreen_designators))

    # Verify that during PCB export, none of these designators are auto-rendered on F.SilkS or any layer
    wiring = provider.wiring
    exp = PCBExporter(pcb_cfg, wiring=wiring)
    out_pcb = tmp_path / "carrier_board.kicad_pcb"
    exp.export_kicad_pcb(str(out_pcb))
    content = out_pcb.read_text(encoding="utf-8")
    for des in removed_designators:
        assert f'(gr_text "{des}"' not in content, (
            f"Component designator '{des}' unexpectedly rendered on silkscreen in KiCad PCB"
        )


def test_regression_bug_267_c18_c19_vertical_stack_and_u11_clearance() -> None:
    """Verify BUG-267: C18 and C19 are stacked vertically outside U11 silkscreen border with 0 DRC errors."""
    from projects.carrier_board.provider import CarrierBoardProvider
    from model.wiring import Wiring
    from provider.pcb.drc import PCBDesignRulesChecker

    provider = CarrierBoardProvider()
    wiring = provider.wiring
    comp_map = {c.name: c for c in wiring.footprints}
    nets_map = {n.name: n for n in wiring.nets}

    # 1. C18 and C19 exist and are stacked vertically at X >= 6.5
    assert "C18" in comp_map, "C18 tuning capacitor must exist"
    assert "C19" in comp_map, "C19 tuning capacitor must exist"
    c18 = comp_map["C18"]
    c19 = comp_map["C19"]

    # Vertically stacked: same X coordinate, different Y coordinates
    assert c18.position[0] == c19.position[0], (
        f"C18 and C19 must be vertically stacked with matching X, got C18.X={c18.position[0]}, C19.X={c19.position[0]}"
    )
    assert c18.position[1] != c19.position[1], "C18 and C19 must have distinct Y positions"

    # Well clear of U11 edge (X=5.0) and silkscreen brackets (X=5.25)
    assert c18.position[0] >= 6.5, (
        f"C18/C19 X position must be >= 6.5mm to be outside U11 silkscreen border, got {c18.position[0]}"
    )

    # 2. Verify net connections
    assert any(c == "C18" and p == "1" for c, p in nets_map["NFC1"].pins), "C18 pin 1 must connect to NFC1"
    assert any(c == "C18" and p == "2" for c, p in nets_map["GND"].pins), "C18 pin 2 must connect to GND"
    assert any(c == "C19" and p == "1" for c, p in nets_map["NFC2"].pins), "C19 pin 1 must connect to NFC2"
    assert any(c == "C19" and p == "2" for c, p in nets_map["GND"].pins), "C19 pin 2 must connect to GND"

    # 3. PCB DRC check passes with 0 violations
    drc = PCBDesignRulesChecker(provider.pcb_config)
    report = drc.check_all(wiring=wiring)
    assert report.passed, f"PCB DRC failed:\n{report.summary()}"
    assert report.error_count == 0, f"Expected 0 DRC errors, got: {report.summary()}"


def test_regression_bug_272_supplier_feedback_carrier_board() -> None:
    """Verify BUG-272: Supplier feedback items are addressed across carrier board CAM files and docs.

    1. Soldermask color: carrier_board manifest color is matte black [0.12, 0.12, 0.12, 1.0].
    2. Stackup soldermask: KiCad exported PCB includes F.Mask and B.Mask with Black soldermask.
    3. Impedance control: project_summary.txt, project_summary.md, and impedance_control_info.txt
       explicitly detail track width, spacing, target value, and reference layers (50Ω SE, 90Ω diff, 85Ω diff).
    4. Via plugging: Confirmation to fill all vias in BGA area and SMD pads with resin and cap (VIPPO / IPC-4761 Type VII).
    5. Package inclusion: impedance_control_info.txt is packaged inside carrier_board/gerbers.zip.
    """
    import zipfile
    import yaml

    # 1. Manifest color check (Matte Black)
    manifest_path = Path("projects/carrier_board/manifest.yaml")
    manifest_data = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    carrier_color = manifest_data.get("carrier_board", {}).get("color", [])
    assert carrier_color[:3] == [0.12, 0.12, 0.12], (
        f"carrier_board manifest color must be Matte Black [0.12, 0.12, 0.12, 1.0], got {carrier_color}"
    )

    # 2. Subassembly submission files
    board_dir = Path("build/board/carrier_board")
    carrier_dir = board_dir / "carrier_board"
    c_summary_txt = (carrier_dir / "project_summary.txt").read_text(encoding="utf-8")
    c_summary_md = (carrier_dir / "project_summary.md").read_text(encoding="utf-8")

    # Soldermask color in summary
    assert "Matte Black" in c_summary_txt, "project_summary.txt must specify Matte Black mask"
    assert "Matte Black" in c_summary_md, "project_summary.md must specify Matte Black mask"

    # Impedance control specifications in summary (dynamic from PCBConfig: USB_DIFF_90 + outer-layer SE microstrip)
    assert "CONTROLLED IMPEDANCE" in c_summary_txt, "project_summary.txt must have CONTROLLED IMPEDANCE section"
    assert "USB_DIFF_90" in c_summary_txt and "90.0 Ohm" in c_summary_txt and "0.140 mm" in c_summary_txt, (
        "USB_DIFF_90 90 Ohm differential pair must be reflected dynamically in project_summary.txt"
    )
    assert "50" in c_summary_txt and "0.120 mm" in c_summary_txt, "50 Ohm SE nominal track (0.120mm) must be specified"
    assert "Layer 1 (F.Cu)" in c_summary_txt and "Layer 6 (B.Cu)" in c_summary_txt, (
        "Symmetric L1 (F.Cu) and L6 (B.Cu) microstrip specs must be specified"
    )

    # Via plugging confirmation (resin fill and cap / VIPPO)
    assert "Resin" in c_summary_txt or "resin" in c_summary_txt, (
        "Via resin fill must be specified in project_summary.txt"
    )
    assert "cap" in c_summary_txt.lower() or "vippo" in c_summary_txt.lower(), (
        "Via capping / VIPPO must be confirmed in project_summary.txt"
    )

    # Dedicated impedance control info file
    imp_file = carrier_dir / "impedance_control_info.txt"
    assert imp_file.is_file(), "impedance_control_info.txt must exist in carrier_board submission directory"
    imp_text = imp_file.read_text(encoding="utf-8")
    assert "USB_DIFF_90" in imp_text and "90.0 Ohms" in imp_text and "0.140 mm" in imp_text
    assert "skew=" in imp_text and "[OK]" in imp_text
    assert "Layer 6 (B.Cu)" in imp_text and "Continuous GND Plane (0 routed traces)" in imp_text
    assert "Stackup Thickness:     1.60 mm" in imp_text

    # Packaging in gerbers.zip
    names = None
    import time

    for attempt in range(10):
        try:
            with zipfile.ZipFile(carrier_dir / "gerbers.zip", "r") as zf:
                names = zf.namelist()
                break
        except (zipfile.BadZipFile, OSError):
            if attempt == 9:
                raise
            time.sleep(0.5)

    assert names is not None
    assert "impedance_control_info.txt" in names, "carrier_board/gerbers.zip must contain impedance_control_info.txt"
    assert "project_summary.txt" in names, "carrier_board/gerbers.zip must contain project_summary.txt"


def test_regression_bug_275_supplier_feedback_flex_tail() -> None:
    """Verify BUG-275: Supplier feedback items are addressed for flex_tail.

    1. Panelization confirmation: 1*2 panel in 64*64mm with x-out accepted.
    2. SMT only / 0 drill holes / 0 vias clarified in project summary and order remarks (<= 600 chars).
    3. Multi-format drill files (.drl, -PTH.drl, -NPTH.drl, .txt, -drl_map.gbr) included in gerbers.zip.
    4. Dwgs.User fabrication & panelization notes added to flex_tail PCB.
    """
    import zipfile
    import yaml

    # 1. Manifest panel specification
    manifest_path = Path("projects/carrier_board/manifest.yaml")
    manifest_data = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    flex_manifest = manifest_data.get("flex_tail", {})
    assert "panel" in flex_manifest, "flex_tail manifest must declare panel specification"
    assert "1*2" in flex_manifest["panel"] and "64*64" in flex_manifest["panel"]
    assert "x-out" in flex_manifest["panel"]

    # 2. Config parametrization from measurements.yaml
    from projects.carrier_board.provider import CarrierBoardProvider

    provider = CarrierBoardProvider()
    cfg = provider.settings

    assert hasattr(cfg, "flex_tail_panel_array")
    assert cfg.flex_tail_panel_array == "1*2"
    assert cfg.flex_tail_panel_width == 64.0
    assert cfg.flex_tail_panel_length == 64.0
    assert cfg.flex_tail_panel_accept_xout is True

    # 3. Subassembly submission summary files
    board_dir = Path("build/board/carrier_board")
    flex_dir = board_dir / "flex_tail"
    f_summary_txt = (flex_dir / "project_summary.txt").read_text(encoding="utf-8")
    f_summary_md = (flex_dir / "project_summary.md").read_text(encoding="utf-8")

    # Panelization in summary
    assert "1*2 panel in 64*64mm" in f_summary_txt
    assert "x-out" in f_summary_txt
    assert "1*2 panel in 64*64mm" in f_summary_md
    assert "x-out" in f_summary_md

    # Zero drill holes / 0 vias clarity in summary
    assert "0 drill holes" in f_summary_txt or "SMT only" in f_summary_txt
    assert "0 vias" in f_summary_txt or "no through-holes" in f_summary_txt

    # Remarks <= 600 chars
    remarks_text = f_summary_txt.split("-" * 80)[-1].split("=" * 80)[0].strip()
    assert len(remarks_text) <= 600, f"Remarks must be <= 600 chars, got {len(remarks_text)}"
    assert "64*64mm" in remarks_text
    assert "x-out" in remarks_text

    # 4. Packaging in flex_tail/gerbers.zip
    names = None
    for attempt in range(10):
        try:
            with zipfile.ZipFile(flex_dir / "gerbers.zip", "r") as zf:
                names = zf.namelist()
                break
        except (zipfile.BadZipFile, OSError):
            if attempt == 9:
                raise
            time.sleep(0.5)

    assert names is not None
    assert "project_summary.txt" in names
    assert "project_summary.md" in names
    # Must contain drill deliverables
    has_drl = any(n.endswith(".drl") for n in names)
    has_txt = any(n.startswith("flex_tail") and n.endswith(".txt") for n in names)
    has_map = any("drl_map.gbr" in n for n in names)
    assert has_drl, f"flex_tail/gerbers.zip must contain .drl drill files, got: {names}"
    assert has_txt, f"flex_tail/gerbers.zip must contain .txt drill files, got: {names}"
    assert has_map, f"flex_tail/gerbers.zip must contain Gerber drill map (-drl_map.gbr), got: {names}"

    # 5. Dwgs.User fabrication & panelization notes on PCB
    pcb_content = (board_dir / "flex_tail.kicad_pcb").read_text(encoding="utf-8")
    assert "PANEL: 1*2 PANEL IN 64x64mm ACCEPTED WITH X-OUT BOARD ACCEPTED" in pcb_content
    assert "FAB: 2-LAYER POLYIMIDE FPC (0.20mm) | SMT ONLY: 0 DRILL HOLES / 0 VIAS" in pcb_content
    assert "Dwgs.User" in pcb_content


def test_regression_bug_276_j4_fpc_connector_mpn_and_supplier_pn() -> None:
    """Verify BUG-276: J2 is Hirose FH12-30S-0.5SH(55) receptacle on carrier board, and J4 is integral male mating tab marked DNP."""
    from model.wiring import Wiring

    from projects.carrier_board.provider import CarrierBoardProvider

    wiring = CarrierBoardProvider().wiring

    # 1. Verify wiring.yaml footprints for J2 (carrier_board) and J4 (flex_tail)
    j2 = next(c for c in wiring.footprints if c.name == "J2")
    j4 = next(c for c in wiring.footprints if c.name == "J4")

    assert j2.mpn == "FH12-30S-0.5SH(55)", f"J2 MPN must be FH12-30S-0.5SH(55), got {j2.mpn}"
    assert j2.supplier_pn == "HFJ130CT-ND", f"J2 supplier_pn must be HFJ130CT-ND, got {j2.supplier_pn}"
    assert not getattr(j2, "dnp", False), "J2 is populated connector receptacle on carrier board"

    # J4 is the integral FPC male mating tab that inserts into J2 (not a populated connector)
    assert getattr(j4, "dnp", False), "J4 must be marked DNP (integral male mating tab, not populated)"
    assert "Mating Tab" in j4.mpn or "Male plug" in j4.mpn
    assert j4.supplier_pn == "N/A"
    assert "Male Plug" in (j4.value or "")

    # Verify no placeholder or 100-pin connector PN remains
    for fp in (j2, j4):
        assert fp.supplier_pn != "H1234-ND", f"{fp.name} must not use dummy placeholder H1234-ND"
        assert "FH35C" not in fp.mpn, f"{fp.name} MPN must not reference FH35C"

    # 2. Downselection documentation verification
    for doc_path in [
        Path("docs/downselection_report.md"),
        Path("projects/carrier_board/docs/downselection_report.md"),
    ]:
        content = doc_path.read_text(encoding="utf-8")
        assert "FH12-30S-0.5SH(55)" in content, f"{doc_path} must document FH12-30S-0.5SH(55)"
        assert "HIROSE-FH35C-30S" not in content, f"{doc_path} must not reference obsolete HIROSE-FH35C-30S"

    # 3. Exported BOM CSV and zip archive verification
    import zipfile

    flex_bom = Path("build/bom/carrier_board/flex_tail_bom.csv")
    carrier_bom = Path("build/bom/carrier_board/carrier_board_bom.csv")
    assert flex_bom.exists(), "flex_tail_bom.csv must exist"
    assert carrier_bom.exists(), "carrier_board_bom.csv must exist"
    assert "Mating Tab" in flex_bom.read_text(encoding="utf-8") or "Male Plug" in flex_bom.read_text(encoding="utf-8")
    assert "FH12-30S-0.5SH(55)" in carrier_bom.read_text(encoding="utf-8")
    assert "HFJ130CT-ND" in carrier_bom.read_text(encoding="utf-8")

    with zipfile.ZipFile("build/board/carrier_board/flex_tail/bom_templates.zip") as zf:
        bom_text = zf.read("flex_tail_bom.csv").decode("utf-8")
        assert "Mating Tab" in bom_text or "Male Plug" in bom_text
        assert "H1234-ND" not in bom_text


def test_regression_bug_277_bom_excel_pcbway_export() -> None:
    """Verify BUG-277: Bill of Materials is exported as .xlsx matching PCBWay template schema and bundled in archives."""
    import zipfile
    import xml.etree.ElementTree as ET

    board_dir = Path("build/board/carrier_board")
    bom_dir = Path("build/bom/carrier_board")

    # 1. Verify .xlsx BOM files exist in build/bom and build/board subassemblies
    flex_bom_xlsx = bom_dir / "flex_tail_bom.xlsx"
    carrier_bom_xlsx = bom_dir / "carrier_board_bom.xlsx"
    assert flex_bom_xlsx.is_file(), "build/bom/carrier_board/flex_tail_bom.xlsx must exist"
    assert carrier_bom_xlsx.is_file(), "build/bom/carrier_board/carrier_board_bom.xlsx must exist"

    sub_flex_xlsx = board_dir / "flex_tail" / "flex_tail_bom.xlsx"
    sub_carrier_xlsx = board_dir / "carrier_board" / "carrier_board_bom.xlsx"
    assert sub_flex_xlsx.is_file(), "flex_tail/flex_tail_bom.xlsx must exist in subassembly folder"
    assert sub_carrier_xlsx.is_file(), "carrier_board/carrier_board_bom.xlsx must exist in subassembly folder"

    # 2. Verify bom_templates.zip packaging contains .csv AND .xlsx
    with zipfile.ZipFile(board_dir / "flex_tail" / "bom_templates.zip") as zf:
        names = zf.namelist()
        assert "flex_tail_bom.csv" in names, "flex_tail bom_templates.zip must contain flex_tail_bom.csv"
        assert "flex_tail_bom.xlsx" in names, "flex_tail bom_templates.zip must contain flex_tail_bom.xlsx"

    with zipfile.ZipFile(board_dir / "carrier_board" / "bom_templates.zip") as zf:
        names = zf.namelist()
        assert "carrier_board_bom.csv" in names, "carrier_board bom_templates.zip must contain carrier_board_bom.csv"
        assert "carrier_board_bom.xlsx" in names, "carrier_board bom_templates.zip must contain carrier_board_bom.xlsx"

    with zipfile.ZipFile(board_dir / "bom_templates.zip") as zf:
        names = zf.namelist()
        assert "carrier_board_bom.csv" in names
        assert "carrier_board_bom.xlsx" in names
        assert "flex_tail_bom.csv" in names
        assert "flex_tail_bom.xlsx" in names

    # 3. Verify flex_tail_bom.xlsx OpenXML structure and PCBWay template compliance
    ns = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(flex_bom_xlsx) as zf:
        sst = ET.fromstring(zf.read("xl/sharedStrings.xml"))
        strings = ["".join(t.text or "" for t in si.findall(".//s:t", ns)) for si in sst.findall(".//s:si", ns)]
        sheet = ET.fromstring(zf.read("xl/worksheets/sheet1.xml"))

        rows_map = {}
        for row in sheet.findall(".//s:row", ns):
            r_num = int(row.attrib.get("r"))
            col_map = {}
            for c in row.findall("s:c", ns):
                coord = c.attrib.get("r")
                col_letter = "".join(filter(str.isalpha, coord))
                t = c.attrib.get("t")
                v = c.find("s:v", ns)
                if v is not None and v.text:
                    col_map[col_letter] = strings[int(v.text)] if t == "s" else v.text
                else:
                    col_map[col_letter] = ""
            rows_map[r_num] = col_map

    # Check row 6 headers
    r6 = rows_map[6]
    assert r6["A"] == "Item #"
    assert r6["B"] == "*Designator"
    assert r6["C"] == "*Qty"
    assert r6["D"] == "Manufacturer"
    assert r6["E"] == "*Mfg Part #"
    assert r6["F"] == "Description / Value"
    assert r6["G"] == "*Package/Footprint"
    assert r6["H"] == "Type"
    assert r6["I"] == "Your Instructions / Notes"

    # Check row 7 (J4 component - DNP integral mating tab)
    r7 = rows_map[7]
    assert r7["A"] == "1"
    assert r7["B"] == "J4"
    assert r7["C"] == "1"
    assert r7["D"] == "N/A (Bare Flex PCB)"
    assert "Mating Tab" in r7["E"] or "Male plug" in r7["E"]
    assert r7["G"] == "FPC-30P-0.5MM-TAB"
    assert r7["H"] == "DNS"
    assert "no component to populate" in r7["I"] or "Male plug" in r7["I"]

    # 4. Verify carrier_board_bom.xlsx contains J2 and DNP component J15
    with zipfile.ZipFile(carrier_bom_xlsx) as zf:
        sst = ET.fromstring(zf.read("xl/sharedStrings.xml"))
        strings = ["".join(t.text or "" for t in si.findall(".//s:t", ns)) for si in sst.findall(".//s:si", ns)]
        sheet = ET.fromstring(zf.read("xl/worksheets/sheet1.xml"))

        cb_rows = []
        for row in sheet.findall(".//s:row", ns):
            r_num = int(row.attrib.get("r"))
            if r_num < 7:
                continue
            col_map = {}
            for c in row.findall("s:c", ns):
                coord = c.attrib.get("r")
                col_letter = "".join(filter(str.isalpha, coord))
                t = c.attrib.get("t")
                v = c.find("s:v", ns)
                if v is not None and v.text:
                    col_map[col_letter] = strings[int(v.text)] if t == "s" else v.text
                else:
                    col_map[col_letter] = ""
            cb_rows.append(col_map)

    j2_row = next(r for r in cb_rows if r.get("B") == "J2")
    assert j2_row["E"] == "FH12-30S-0.5SH(55)"
    assert j2_row["H"] == "SMD"
    assert "HFJ130CT-ND" in j2_row["I"]

    j15_row = next(r for r in cb_rows if r.get("B") == "J15")
    assert j15_row["H"] == "DNS"
    assert "Do Not Stuff (DNP)" in j15_row["I"]


def test_regression_bug_segmented_palolo_739_bom_supplier_questions() -> None:
    """Verify BUG-SEGMENTED-PALOLO-739 & BUG-FLYING-HORNET-856: Y1 uses real 3225 MPN ECS-240-8-33B2-CKM-TR3."""
    from projects.carrier_board.provider import CarrierBoardProvider

    wiring = CarrierBoardProvider().wiring
    y1 = next(c for c in wiring.footprints if c.name == "Y1")
    assert y1.mpn == "ECS-240-8-33B2-CKM-TR3", f"Y1 MPN must be 3225 crystal ECS-240-8-33B2-CKM-TR3, got {y1.mpn}"
    assert y1.supplier_pn == "50-ECS-240-8-33B2-CKM-TR3CT-ND"
    assert y1.package == "XTAL-3225-4P"

    # 2. Downselection documentation must reflect ECS-240-8-33B2-CKM-TR3 (not 5032 -30B or non-existent -32B)
    for doc in [
        Path("docs/downselection_report.md"),
        Path("projects/carrier_board/docs/downselection_report.md"),
        Path("docs/consignment_sourcing_and_shipping_guide.md"),
        Path("projects/carrier_board/docs/consignment_sourcing_and_shipping_guide.md"),
    ]:
        content = doc.read_text(encoding="utf-8")
        assert "ECS-240-8-33B2-CKM-TR3" in content, f"{doc} must document ECS-240-8-33B2-CKM-TR3"
        assert "ECS-240-8-30B-CKM" not in content, f"{doc} must not reference 5032 MPN ECS-240-8-30B-CKM"
        assert "ECS-240-8-32B-CKM" not in content, f"{doc} must not reference non-existent MPN ECS-240-8-32B-CKM"

    # 3. Consignment sourcing and shipping guide must exist
    consignment_guide = Path("projects/carrier_board/docs/consignment_sourcing_and_shipping_guide.md")
    assert consignment_guide.is_file(), "Consignment sourcing and shipping guide must exist"
    guide_text = consignment_guide.read_text(encoding="utf-8")
    assert "MCXN947VDF" in guide_text
    assert "IQS7222C101QNR" in guide_text
    assert "IQS7222A001QNR" in guide_text
    assert "T-E68W908185A" in guide_text

    # 4. Replied BOM questions spreadsheet must exist in attachments
    replied_xls = Path(
        "attachments/BUG-SEGMENTED-PALOLO-739/T-E68W908185A-2units-bom_templates(2026-10-11)_replied.xlsx"
    )
    assert replied_xls.is_file(), "Replied BOM questions spreadsheet must exist"


def test_regression_bug_glowing_oligochaete_544_rev_bom_export() -> None:
    """Verify BUG-GLOWING-OLIGOCHAETE-544: Revised BOM spreadsheets generated for PCBWay Order #T-E68W908185A.

    Verifies that revised quote templates (.xlsx/.xls) and clean EDA BOM files (.xlsx/.csv)
    properly reflect IQS7222C101QNR substitution, customer consignment deductions for U1 & U2,
    and 3225-4P package update for Y1.
    """
    import openpyxl

    rev_dir = Path("attachments/BUG-GLOWING-OLIGOCHAETE-544")
    assert rev_dir.is_dir(), "Revised BOM attachments directory must exist"

    rev_xlsx = rev_dir / "T-E68W908185A-2units-bom_templates(2026-10-12)_rev1.xlsx"
    rev_xls = rev_dir / "T-E68W908185A-2units-bom_templates(2026-10-12)_rev1.xls"
    eda_xlsx = rev_dir / "carrier_board_bom_rev1.xlsx"
    eda_csv = rev_dir / "carrier_board_bom_rev1.csv"

    assert rev_xlsx.is_file(), f"{rev_xlsx} must exist"
    assert rev_xls.is_file(), f"{rev_xls} must exist"
    assert eda_xlsx.is_file(), f"{eda_xlsx} must exist"
    assert eda_csv.is_file(), f"{eda_csv} must exist"

    # Verify revised quotation spreadsheet
    wb = openpyxl.load_workbook(rev_xlsx)
    ws = wb.active

    # Row 42: U1 MCU
    u1_mpn = ws.cell(42, 5).value
    u1_notes = ws.cell(42, 9).value or ""
    assert "MCXN947" in u1_mpn
    assert "Customer Consigned" in u1_notes or "Consigned" in u1_notes
    assert ws.cell(42, 10).value == 0.0  # Unit price deducted

    # Row 43: U2 Touch Controller
    u2_mpn = ws.cell(43, 5).value
    u2_notes = ws.cell(43, 9).value or ""
    assert u2_mpn == "IQS7222C101QNR"
    assert ws.cell(43, 7).value == "QFN-20"
    assert "Customer Consigned" in u2_notes or "Consigned" in u2_notes
    assert ws.cell(43, 10).value == 0.0  # Unit price deducted

    # Row 53: Y1 Crystal
    y1_mpn = ws.cell(53, 5).value
    assert y1_mpn == "ECS-240-8-32B-CKM"
    assert ws.cell(53, 7).value == "XTAL-3225-4P"

    # Verify clean EDA BOM
    eda_wb = openpyxl.load_workbook(eda_xlsx)
    eda_ws = eda_wb.active
    eda_rows = [
        [eda_ws.cell(r, c).value for c in range(1, eda_ws.max_column + 1)] for r in range(1, eda_ws.max_row + 1)
    ]
    eda_str = " | ".join(str(row) for row in eda_rows)
    assert "IQS7222C101QNR" in eda_str
    assert "ECS-240-8-32B-CKM" in eda_str


def test_regression_bug_writhing_vermis_367_black_coverlay_color() -> None:
    """Verify BUG-WRITHING-VERMIS-367: Flex tail coverlay color is Black across manifest, CAD, PCB, and supplier specs."""
    import yaml
    from provider.pcb.supplier import generate_pcb_project_summary

    # 1. Manifest must specify black coverlay for flex_tail
    manifest_path = Path("projects/carrier_board/manifest.yaml")
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    assert "flex_tail" in manifest
    flex_spec = manifest["flex_tail"]
    assert flex_spec.get("color") == [0.12, 0.12, 0.12, 1.0], (
        f"Flex tail color in manifest must be black [0.12, 0.12, 0.12, 1.0], got {flex_spec.get('color')}"
    )
    assert flex_spec.get("coverlay_color") == "black"
    assert "Black" in flex_spec.get("coverlay", "")

    # 2. PCB config flex zones must specify coverlay_color == "black"
    provider = CarrierBoardProvider()
    flex_zones = provider.pcb_config.flex_zones
    assert len(flex_zones) > 0
    assert flex_zones[0].coverlay_color == "black"

    # 3. Supplier project summary must specify Black coverlay
    provider = CarrierBoardProvider()
    board_dir = Path("build/board/carrier_board/flex_tail")
    bom_dir = Path("build/bom/carrier_board")
    board_dir.mkdir(parents=True, exist_ok=True)
    bom_dir.mkdir(parents=True, exist_ok=True)
    txt, md = generate_pcb_project_summary(
        board_dir=board_dir,
        bom_dir=bom_dir,
        name="flex_tail",
        provider=provider,
    )
    assert "Black Polyimide Coverlay" in txt or "Black coverlay" in txt
    assert "Black Polyimide Coverlay" in md or "Black coverlay" in md


def test_regression_bug_fertile_sandworm_588_consign_remaining_components() -> None:
    """Verify BUG-FERTILE-SANDWORM-588: Consign remaining out-of-stock parts (D1, J3, U5, Y1) and confirm Molex J16.

    Verifies that:
    1. Replied quotation templates (.xlsx and .xls) and clean EDA BOM (.xlsx and .csv) exist.
    2. In replied spreadsheet, D1, J3, U5, Y1 are marked Customer Consigned (price = 0, 客供 in notes & reply).
    3. J16 has manufacturer Molex and customer reply confirming Molex procurement.
    4. Component Cost is correctly evaluated at 350.316 in both xlsx and xls.
    5. Clean EDA BOM exports have Molex for J16 and Customer Consigned for D1, J3, U5, Y1.
    6. Consignment sourcing and shipping guide documents all 6 consigned components.
    7. KiCadExporter infers Molex manufacturer for 22-28-4023.
    """
    import openpyxl
    import xlrd
    from provider.pcb.exporter import PCBExporter
    from model.wiring import FootprintModel

    # 1. File existence
    att_dir = Path("attachments/BUG-FERTILE-SANDWORM-588")
    assert att_dir.is_dir(), "Attachments directory must exist"

    xlsx_path = att_dir / "T-E68W908185A-2units-bom_templates(2026-10-14)_replied.xlsx"
    xls_path = att_dir / "T-E68W908185A-2units-bom_templates(2026-10-14)_replied.xls"
    eda_xlsx = att_dir / "carrier_board_bom_rev2.xlsx"
    eda_csv = att_dir / "carrier_board_bom_rev2.csv"
    eda_xlsx_rev3 = att_dir / "carrier_board_bom_rev3.xlsx"
    eda_csv_rev3 = att_dir / "carrier_board_bom_rev3.csv"
    digikey_order = att_dir / "digikey_order_2026-10-14.xlsx"

    assert xlsx_path.is_file(), f"{xlsx_path} must exist"
    assert xls_path.is_file(), f"{xls_path} must exist"
    assert eda_xlsx.is_file(), f"{eda_xlsx} must exist"
    assert eda_csv.is_file(), f"{eda_csv} must exist"
    assert eda_xlsx_rev3.is_file(), f"{eda_xlsx_rev3} must exist"
    assert eda_csv_rev3.is_file(), f"{eda_csv_rev3} must exist"
    assert digikey_order.is_file(), f"{digikey_order} must exist"

    # 2. Check replied XLSX
    wb = openpyxl.load_workbook(xlsx_path, data_only=False)
    ws = wb.active

    # D1 (Row 12)
    assert ws.cell(12, 2).value == "D1"
    assert ws.cell(12, 5).value == "CLV1A-FKB-CK1VW1DE1BB7C3C3"
    assert ws.cell(12, 10).value == 0.0
    assert ws.cell(12, 11).value == 0.0
    assert "客供" in ws.cell(12, 14).value
    assert "客供" in ws.cell(12, 15).value

    # J3 (Row 21)
    assert ws.cell(21, 2).value == "J3"
    assert ws.cell(21, 5).value == "TYPE-C-16P-3MD"
    assert ws.cell(21, 10).value == 0.0
    assert ws.cell(21, 11).value == 0.0
    assert "客供" in ws.cell(21, 14).value

    # J15 (Row 30)
    assert ws.cell(30, 2).value == "J15"
    assert "DNP" in ws.cell(30, 14).value

    # J16 (Row 31)
    assert ws.cell(31, 2).value == "J16"
    assert ws.cell(31, 4).value == "Molex"
    assert "MOLEX" in ws.cell(31, 14).value

    # U1 (Row 42) & U2 (Row 43)
    assert ws.cell(42, 2).value == "U1"
    assert ws.cell(42, 5).value == "MCXN947VDFT"
    assert ws.cell(42, 10).value == 0.0
    assert "客供" in ws.cell(42, 14).value

    assert ws.cell(43, 2).value == "U2"
    assert ws.cell(43, 5).value == "IQS7222C101QNR"
    assert ws.cell(43, 10).value == 0.0
    assert "客供" in ws.cell(43, 14).value

    # U5 (Row 46) & Y1 (Row 53)
    assert ws.cell(46, 2).value == "U5"
    assert ws.cell(46, 5).value == "CPT-1207-5LTH-T"
    assert ws.cell(46, 10).value == 0.0
    assert "客供" in ws.cell(46, 14).value

    assert ws.cell(53, 2).value == "Y1"
    assert ws.cell(53, 5).value == "ECS-240-8-30B-CKM"
    assert ws.cell(53, 10).value == 0.0
    assert "客供" in ws.cell(53, 14).value

    # 3. Check legacy XLS with xlrd
    book = xlrd.open_workbook(xls_path)
    sheet = book.sheet_by_index(0)
    cost_row = sheet.row_values(53)
    assert cost_row[9] == "Component Cost"
    assert abs(cost_row[10] - 350.316) < 1e-3

    # 4. Check clean EDA BOM (both rev2 and rev3)
    for target_eda in (eda_xlsx, eda_xlsx_rev3):
        eda_wb = openpyxl.load_workbook(target_eda)
        eda_ws = eda_wb.active
        j16_found = False
        for r in range(6, eda_ws.max_row + 1):
            des = eda_ws.cell(r, 2).value
            if des == "J16":
                assert eda_ws.cell(r, 4).value == "Molex"
                assert "Molex" in eda_ws.cell(r, 9).value
                j16_found = True
            elif des in ("D1", "J3", "U1", "U2", "U5", "Y1"):
                assert "客供" in (eda_ws.cell(r, 9).value or "")
        assert j16_found, f"J16 must be present in clean EDA BOM {target_eda}"

    # 5. Check consignment sourcing guide
    guide_path = Path("docs/consignment_sourcing_and_shipping_guide.md")
    guide_text = guide_path.read_text(encoding="utf-8")
    for comp in (
        "MCXN947VDFT",
        "IQS7222C101QNR",
        "CLV1A-FKB-CK1VW1DE1BB7C3C3",
        "UJ20-C-H-G-SMT-P16-TR",
        "CDS-13138-SMT-TR",
        "ECS-240-8-33B2-CKM-TR3",
    ):
        assert comp in guide_text, f"Consignment guide must include {comp}"

    # 6. Check PCBExporter manufacturer inference
    mock_fp = FootprintModel(
        name="J16",
        package="pin_header_1x2",
        dimensions=(2.54, 5.08, 8.5),
        mpn="22-28-4023",
    )
    assert PCBExporter._infer_component_manufacturer(mock_fp) == "Molex"

    mock_cpt = FootprintModel(
        name="U5",
        package="piezo_speaker_12mm",
        dimensions=(12.0, 12.0, 6.5),
        mpn="CPT-1207-5LTH-T",
    )
    assert PCBExporter._infer_component_manufacturer(mock_cpt) == "CUI Devices"


def test_regression_bug_fast_katydid_792_supplier_assembly_documents() -> None:
    """Verify BUG-FAST-KATYDID-792: Supplier required assembly documents replace shipping guide.

    Verifies:
    1. Documents in docs/ and projects/carrier_board/docs/ contain:
       - Invoice / Commercial Invoice with Country of Origin, HS codes, Unit prices
       - Packing list with Carton No, Description, Weight, Dimension/Volume
       - Airway billing / AWB copy & tracking instructions
       - Photos of parts & component bag labeling
    2. Parts originating from Taiwan area are explicitly marked 'Taiwan, China'
       and never standalone 'Taiwan'.
    3. Quantities and package dimensions are left blank for manual user entry.
    4. Commercial invoice and packing list Excel template exists with fillable sheets.
    """
    for doc_path in (
        Path("docs/consignment_sourcing_and_shipping_guide.md"),
        Path("projects/carrier_board/docs/consignment_sourcing_and_shipping_guide.md"),
    ):
        assert doc_path.is_file(), f"{doc_path} must exist"
        text = doc_path.read_text(encoding="utf-8")

        # Required documents present
        assert "Commercial Invoice" in text or "Invoice" in text
        assert "Packing List" in text
        assert "Airway Bill" in text or "Airway Billing" in text
        assert "Photos of Parts" in text or "Photos" in text

        # Order and component assertions
        assert "T-E68W908185A" in text
        for mpn in (
            "MCXN947VDFT",
            "IQS7222C101QNR",
            "CLV1A-FKB-CK1VW1DE1BB7C3C3",
            "UJ20-C-H-G-SMT-P16-TR",
            "CDS-13138-SMT-TR",
            "ECS-240-8-33B2-CKM-TR3",
        ):
            assert mpn in text

        # Taiwan area country of origin requirement: must write 'Taiwan, China'
        assert "Taiwan, China" in text
        # Ensure no lines have standalone "Taiwan" without ", China"
        for line in text.splitlines():
            if "Taiwan" in line:
                assert "Taiwan, China" in line, f"Standalone Taiwan found in line: {line}"

        # Quantities and dimensions left blank for user input
        assert "[     ]" in text or "_____" in text

    # Verify Excel assembly documents spreadsheet
    xlsx_path = Path("attachments/BUG-FAST-KATYDID-792/commercial_invoice_and_packing_list.xlsx")
    assert xlsx_path.is_file(), f"Excel template {xlsx_path} must exist"
    import openpyxl

    wb = openpyxl.load_workbook(xlsx_path)
    sheet_names = wb.sheetnames
    assert "Commercial Invoice" in sheet_names
    assert "Packing List" in sheet_names


def test_regression_bug_open_003_eq_gerber_standard_impedance_copper_balance() -> None:
    """Verify BUG-OPEN-003: Gerber standard packaging, TG150 material, In2.Cu copper plane, and matched impedance info."""
    import csv
    from pathlib import Path
    import zipfile

    # 1. Verify EQ customer reply is filled out for all 7 items in CSV
    csv_path = Path("feedback/attachments/BUG-OPEN-003/W908185ASE67-EQ.csv")
    assert csv_path.is_file(), "W908185ASE67-EQ.csv must exist"
    with open(csv_path, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        rows = [r for r in reader if r and r[0].isdigit()]
    assert len(rows) == 7, "All 7 EQ items must be present in CSV"
    for r in rows:
        assert len(r) >= 7, f"Item {r[0]} must have 7 columns"
        assert r[6].strip(), f"Item {r[0]} Customer Reply must not be empty"

    # 2. Verify In2.Cu has a copper plane (balanced copper distribution to prevent warpage/delamination)
    from projects.carrier_board.provider import CarrierBoardProvider

    provider = CarrierBoardProvider()
    cr = provider.copper_regions
    in2_regions = [r for r in cr.regions if r.layer == "In2.Cu"]
    assert len(in2_regions) >= 1, "In2.Cu must have a GND copper plane region"
    assert in2_regions[0].net == "GND"

    # 3. Verify gerbers.zip contains standard Gerber files only
    board_dir = Path("build/board/carrier_board")
    with zipfile.ZipFile(board_dir / "gerbers.zip", "r") as zf:
        suffixes = {Path(n).suffix.lower() for n in zf.namelist()}
        for non_standard in (".pcb", ".pcbdoc", ".cam", ".brd", ".kicad_pcb"):
            assert non_standard not in suffixes, f"gerbers.zip must not contain {non_standard}"

    # 4. Verify impedance info matches routed track geometry (0.120mm width and spacing)
    imp_file = board_dir / "carrier_board" / "impedance_control_info.txt"
    assert imp_file.is_file()
    imp_text = imp_file.read_text(encoding="utf-8")
    assert "0.120 mm" in imp_text
    assert "TG150" in imp_text
    assert "PCIe" not in imp_text

    # 5. Verify User Drawings silkscreen specifies TG150 and 0.12mm impedance
    texts = [t.text for t in provider.silkscreen]
    assert any("TG150" in t for t in texts), "Silkscreen must specify TG150"
    assert any("W=0.12mm" in t for t in texts), "Silkscreen must specify W=0.12mm"


def test_regression_bug_translucent_cricket_767_flex_tail_footprint_scoping() -> None:
    """Verify flex tail 3D PCB CAD model only includes flex tail geometry and zero carrier board footprints."""
    from projects.carrier_board.provider import CarrierBoardProvider
    from provider.pcb.cad_assembler import PCB3DAssembler

    provider = CarrierBoardProvider()
    tail_pcb = provider.flex_tail("flex_tail", None, Mode.DEFAULT)
    tail_cfg = tail_pcb.to_pcb_config()

    assembler = PCB3DAssembler(
        pcb_config=tail_cfg,
        wiring=provider.wiring,
        substrate=tail_pcb.part,
        pcb_name="flex_tail",
    )

    comps, pads = assembler.build_components_and_pads()
    # Flex tail has only J4 (FPC contact interface) and zero carrier board components (MCU, sensors, passives)
    assert comps is not None
    assert len(comps.children) == 1, f"Flex tail should only have J4 FPC connector, got {len(comps.children)}"

    # Flex tail has 32 J4 FPC pads plus expanded capacitive comb/loop electrode segments (zero carrier board pads)
    assert pads is not None
    expected_cap_segments = sum(
        1
        for cap in tail_cfg.capacitive_sensors
        for seg in CapacitiveSensingGenerator(cap, center=cap.center_mm or (0.0, 0.0)).expand_copper_segments(
            layer=getattr(cap, "layer", "F.Cu")
        )
        if not seg.is_hatch
    )
    labeled_pads = [child.label for child in pads.children if child.label]
    assert len(labeled_pads) == 32 and all(lbl.startswith("pad_J4_") for lbl in labeled_pads), (
        f"Expected strictly 32 pad_J4_* connector pads on flex tail, got {labeled_pads}"
    )
    assert len(pads.children) == 32 + expected_cap_segments, (
        f"Expected {32 + expected_cap_segments} pads on flex tail (32 J4 + {expected_cap_segments} cap segments), "
        f"got {len(pads.children)}"
    )

    # Ensure get_display_items contains flex tail layers
    display_items = assembler.get_display_items(prefix="flex_tail")
    layer_names = {name for _, name, _, _ in display_items}
    assert "flex_tail_substrate" in layer_names
    assert "flex_tail_pads" in layer_names
    assert "flex_tail_traces_top" in layer_names
    assert "flex_tail_silkscreen_top" in layer_names
    assert "flex_tail_silkscreen_bottom" in layer_names
    assert "flex_tail_components" in layer_names

    # Check that carrier board includes its 97 Rev 4 components and 642 pads (and zero flex tail cap pads)
    carrier_pcb = provider.carrier_board("carrier_board", None, Mode.DEFAULT)
    carrier_cfg = carrier_pcb.to_pcb_config()
    carrier_assembler = PCB3DAssembler(
        pcb_config=carrier_cfg,
        wiring=provider.wiring,
        substrate=carrier_pcb.part,
        pcb_name="carrier_board",
    )
    c_comps, c_pads = carrier_assembler.build_components_and_pads()
    assert c_comps is not None
    assert len(c_comps.children) == 97
    assert c_pads is not None
    assert len(c_pads.children) == 642


def test_regression_bug_punctate_instar_79_carrier_board_components_and_traces_alignment() -> None:
    """Verify BUG-PUNCTATE-INSTAR-79: PCB components and copper traces are properly aligned and not clipping through substrate.

    1. Substrate bounding box spans Z = [-0.800, +0.800] mm (1.6mm nominal thickness).
    2. Copper traces sit proud on the outer board surfaces:
       - Top traces (F.Cu) sit at Z in [0.800, 0.835] mm (not submerged inside substrate).
       - Bottom traces (B.Cu) sit at Z in [-0.835, -0.800] mm.
    3. Component package bodies sit proud of the copper pads/substrate:
       - Top components sit at Z >= 0.800 mm.
       - Zero components penetrate inside or clip through the bottom of the PCB substrate.
    4. Top and bottom silkscreen elements sit proud of the traces/substrate:
       - Top silkscreen sits at Z >= 0.800 mm.
       - Bottom silkscreen sits at Z <= -0.800 mm.
    """
    from projects.carrier_board.provider import CarrierBoardProvider
    from provider.pcb.cad_assembler import PCB3DAssembler

    provider = CarrierBoardProvider()
    carrier_pcb = provider.carrier_board("carrier_board", None, Mode.DEFAULT)
    carrier_cfg = carrier_pcb.to_pcb_config()
    assembler = PCB3DAssembler(
        pcb_config=carrier_cfg,
        wiring=provider.wiring,
        substrate=carrier_pcb.part,
        pcb_name="carrier_board",
    )

    # 1. Check substrate vertical bounds
    sub = assembler.build_substrate()
    assert sub is not None
    sub_bb = sub.bounding_box()
    assert pytest.approx(sub_bb.min.Z, abs=1e-3) == -0.800
    assert pytest.approx(sub_bb.max.Z, abs=1e-3) == 0.800

    # 2. Check copper traces sit on top / bottom of substrate
    traces_top = assembler.build_traces("F.Cu")
    assert traces_top is not None
    top_bb = traces_top.bounding_box()
    assert top_bb.min.Z >= 0.799, f"Top traces submerged inside substrate: min.Z = {top_bb.min.Z}"
    assert top_bb.max.Z <= 0.840, f"Top traces too high: max.Z = {top_bb.max.Z}"

    traces_bot = assembler.build_traces("B.Cu")
    assert traces_bot is not None
    bot_bb = traces_bot.bounding_box()
    assert bot_bb.max.Z <= -0.799, f"Bottom traces submerged inside substrate: max.Z = {bot_bb.max.Z}"
    assert bot_bb.min.Z >= -0.840, f"Bottom traces too low: min.Z = {bot_bb.min.Z}"

    # 3. Check components and pads
    comps, pads = assembler.build_components_and_pads()
    assert comps is not None
    assert pads is not None
    # Pads must span full thickness plus copper thickness
    pads_bb = pads.bounding_box()
    assert pads_bb.max.Z >= 0.830
    assert pads_bb.min.Z <= -0.830

    # Component package bodies: none should penetrate through the bottom of the PCB substrate
    # Bottom of substrate is at -0.800 mm. Components on bottom can extend down to -1.435 mm (e.g. J4 contact pads)
    # but top components must have min.Z >= 0.800 mm.
    # Furthermore, verify that no top component penetrates into the substrate [-0.800, 0.800].
    penetrating_comps = []
    for child in comps.children:
        c_bb = child.bounding_box()
        # If component is mounted on top, its bottom should sit on or above top copper (>= 0.800)
        # If component is mounted on bottom, its top should sit on or below bottom copper (<= -0.800)
        is_top = c_bb.max.Z > 0.800
        if is_top and c_bb.min.Z < 0.799:
            penetrating_comps.append((c_bb.min.Z, c_bb.max.Z))
        elif not is_top and c_bb.max.Z > -0.799:
            penetrating_comps.append((c_bb.min.Z, c_bb.max.Z))

    assert len(penetrating_comps) == 0, (
        f"{len(penetrating_comps)} components are penetrating into or clipping through the substrate: {penetrating_comps[:5]}"
    )

    # 4. Check silkscreen bounds
    silk_top = assembler.build_silkscreen("F.SilkS")
    assert silk_top is not None
    st_bb = silk_top.bounding_box()
    assert st_bb.min.Z >= 0.800, f"Top silkscreen submerged: min.Z = {st_bb.min.Z}"

    silk_bot = assembler.build_silkscreen("B.SilkS")
    assert silk_bot is not None
    sb_bb = silk_bot.bounding_box()
    assert sb_bb.max.Z <= -0.800, f"Bottom silkscreen submerged: max.Z = {sb_bb.max.Z}"


def test_regression_bug_stridulating_mantis_544_eq2_single_ended_top_and_bottom_impedance() -> None:
    """Verify BUG-STRIDULATING-MANTIS-544: PCBWay EQ-2 replies and symmetric L1/L6 50-ohm SE impedance specs."""
    import csv
    import zipfile
    import openpyxl
    import xlrd

    att_dir = Path("feedback/attachments/BUG-STRIDULATING-MANTIS-544")
    csv_path = att_dir / "W908185ASE67-EQ-2.1109.csv"
    xls_path = att_dir / "W908185ASE67-EQ-2.1109_replied.xls"
    xlsx_path = att_dir / "W908185ASE67-EQ-2.1109_replied.xlsx"
    assert csv_path.is_file(), "EQ-2 CSV reply must exist"
    assert xls_path.is_file(), "EQ-2 .xls reply must exist"
    assert xlsx_path.is_file(), "EQ-2 .xlsx reply must exist"

    with open(csv_path, "r", encoding="utf-8") as handle:
        csv_rows = [row for row in csv.reader(handle) if row and row[0].isdigit()]
    assert len(csv_rows) == 3
    assert csv_rows[0][6].startswith("A:")
    assert "NO differential pairs" in csv_rows[0][6]
    assert csv_rows[1][6].startswith("N/A")
    assert csv_rows[2][6].startswith("B:")
    assert "Layer 6 / B.Cu" in csv_rows[2][6] and "Layer 5 / In4.Cu" in csv_rows[2][6]

    wb_xls = xlrd.open_workbook(str(xls_path))
    assert wb_xls.sheet_names() == ["E   Q", "Fig1", "Fig2", "Fig3"]
    sh_xls = wb_xls.sheet_by_name("E   Q")
    for row_idx in (2, 3, 4):
        assert str(sh_xls.cell_value(row_idx, 6)).strip() == csv_rows[row_idx - 2][6]

    wb_xlsx = openpyxl.load_workbook(str(xlsx_path))
    assert wb_xlsx.sheetnames == ["E   Q", "Fig1", "Fig2", "Fig3"]
    sh_xlsx = wb_xlsx["E   Q"]
    for row_idx in (3, 4, 5):
        assert str(sh_xlsx.cell(row_idx, 7).value).strip() == csv_rows[row_idx - 3][6]

    provider = CarrierBoardProvider()
    dwgs_texts = [t.text for t in provider.silkscreen if t.layer == "Dwgs.User"]
    assert any(
        "90 OHM DIFF USB_DP_DM" in t and "W=0.14mm" in t and "S=0.14mm" in t and "REF In1.Cu" in t for t in dwgs_texts
    ), f"Dwgs.User must dynamically specify 90 OHM DIFF USB_DP_DM over In1.Cu, got: {dwgs_texts}"
    assert any("SE L1 W=0.12mm REF L2" in t and "L6 W=0.12mm REF L5" in t for t in dwgs_texts), (
        f"Dwgs.User must specify L1/L6 SE microstrip widths and refs, got: {dwgs_texts}"
    )

    carrier_dir = Path("build/board/carrier_board/carrier_board")
    with zipfile.ZipFile(carrier_dir / "gerbers.zip", "r") as zf:
        packaged_imp = zf.read("impedance_control_info.txt").decode("utf-8")
        packaged_dwgs = zf.read("carrier_board-User_Drawings.gbr").decode("utf-8")
    assert "Layer 1 (F.Cu)" in packaged_imp and "Layer 2 (In1.Cu)" in packaged_imp
    assert "Layer 6 (B.Cu)" in packaged_imp and "Layer 5 (In4.Cu)" in packaged_imp
    assert "USB_DIFF_90" in packaged_imp and "90.0 Ohms" in packaged_imp
    assert "Continuous GND Plane (0 routed traces)" in packaged_imp
    assert "NON-CONTINUOUS" not in packaged_imp
    assert "EXCEEDS LIMIT" not in packaged_imp
    assert "Stackup Thickness:     1.60 mm" in packaged_imp
    assert len(packaged_dwgs) > 100


def test_regression_bug_agile_flea_161_eq3_bga_escape_neckdown_and_outer_copper() -> None:
    """Verify BUG-AGILE-FLEA-161: PCBWay EQ-3 replies, 0.25mm VFBGA-184 pads, 0.08mm BGA escape, and 28-32um Cu."""
    import csv
    import zipfile
    import openpyxl
    import xlrd
    from provider.pcb.drc import PCBDesignRulesChecker, _dist_point_to_segment, _get_pin_absolute_pos

    # 1. Verify EQ-3 replied CSV, .xls, and .xlsx spreadsheets
    att_dir = Path("feedback/attachments/BUG-AGILE-FLEA-161")
    csv_path = att_dir / "W908185ASE67-EQ-3.1210.csv"
    xls_path = att_dir / "W908185ASE67-EQ-3.1210_replied.xls"
    xlsx_path = att_dir / "W908185ASE67-EQ-3.1210_replied.xlsx"
    fig1_path = att_dir / "extracted_figs" / "fig1_bga_escape_spacing.png"
    assert csv_path.is_file(), "EQ-3 CSV reply must exist"
    assert xls_path.is_file(), "EQ-3 .xls reply must exist"
    assert xlsx_path.is_file(), "EQ-3 .xlsx reply must exist"
    assert fig1_path.is_file(), "EQ-3 extracted Fig1 screenshot must exist"

    with open(csv_path, "r", encoding="utf-8") as handle:
        csv_rows = [row for row in csv.reader(handle) if row and row[0].isdigit()]
    assert len(csv_rows) == 2
    assert csv_rows[0][6].startswith("A:")
    assert "0.08 mm" in csv_rows[0][6] and "0.25 mm" in csv_rows[0][6]
    assert csv_rows[1][6].startswith("A:")
    assert "28–32 um" in csv_rows[1][6] and "15–20 um" in csv_rows[1][6]

    wb_xls = xlrd.open_workbook(str(xls_path))
    assert wb_xls.sheet_names() == ["E   Q", "Fig1", "Fig2"]
    sh_xls = wb_xls.sheet_by_name("E   Q")
    for row_idx in (1, 2):
        assert str(sh_xls.cell_value(row_idx, 6)).strip() == csv_rows[row_idx - 1][6]

    wb_xlsx = openpyxl.load_workbook(str(xlsx_path))
    assert wb_xlsx.sheetnames == ["E   Q", "Fig1", "Fig2"]
    sh_xlsx = wb_xlsx["E   Q"]
    for row_idx in (2, 3):
        assert str(sh_xlsx.cell(row_idx, 7).value).strip() == csv_rows[row_idx - 2][6]

    # 2. Verify U1 (VFBGA-184) BGA pad diameter is 0.25 mm and minTrackWidth allows 0.08 mm escape neckdown
    provider = CarrierBoardProvider()
    wiring = provider.wiring
    pcb_cfg = provider.pcb_config
    assert pytest.approx(pcb_cfg.design_rules.min_track_width_mm, abs=1e-4) == 0.08

    u1 = next(fp for fp in wiring.footprints if fp.name == "U1")
    assert len(u1.pins) == 184
    for pin in u1.pins:
        assert pin.pad_size_mm is not None
        assert pytest.approx(pin.pad_size_mm[0], abs=1e-4) == 0.25
        assert pytest.approx(pin.pad_size_mm[1], abs=1e-4) == 0.25

    # 3. Verify U1 BGA escape traces use 0.08 mm inside fanout courtyard and 0.12 mm outside, with >= 0.085 mm pad clearance
    pin_to_net = {pin_name: net.name for net in wiring.nets for comp_name, pin_name in net.pins if comp_name == "U1"}
    u1_balls = [(p.name, _get_pin_absolute_pos(u1, p), pin_to_net.get(p.name, "")) for p in u1.pins]

    escape_segments = [
        seg
        for seg in pcb_cfg.traces
        if seg.layer == "F.Cu"
        and abs(seg.start_mm[0]) < 4.75
        and abs(seg.start_mm[1]) < 4.75
        and abs(seg.end_mm[0]) < 4.75
        and abs(seg.end_mm[1]) < 4.75
    ]
    assert len(escape_segments) >= 55
    assert all(pytest.approx(seg.width_mm, abs=1e-4) == 0.08 for seg in escape_segments), (
        "All U1 F.Cu BGA fanout courtyard trace segments inside (-4.75, 4.75) mm must neck down to 0.08 mm"
    )

    outer_signal_segments = [
        seg
        for seg in pcb_cfg.traces
        if (abs(seg.start_mm[0]) > 4.75 + 1e-4 or abs(seg.start_mm[1]) > 4.75 + 1e-4)
        and (abs(seg.end_mm[0]) > 4.75 + 1e-4 or abs(seg.end_mm[1]) > 4.75 + 1e-4)
        and seg.width_mm < 0.14
    ]
    assert len(outer_signal_segments) > 500
    assert all(pytest.approx(seg.width_mm, abs=1e-4) == 0.12 for seg in outer_signal_segments), (
        "All 50-ohm SE signal segments outside the [-4.75, 4.75] mm U1 BGA fanout courtyard must remain 0.12 mm"
    )

    min_pad_trace_clr = float("inf")
    for seg in pcb_cfg.traces:
        if seg.layer != "F.Cu":
            continue
        for _ball_name, ball_pos, ball_net in u1_balls:
            if ball_net and ball_net == seg.net:
                continue
            dist = _dist_point_to_segment(ball_pos, seg.start_mm, seg.end_mm)
            clr = dist - 0.125 - seg.width_mm / 2.0
            if clr < min_pad_trace_clr:
                min_pad_trace_clr = clr
    assert min_pad_trace_clr >= 0.085 - 1e-4, (
        f"Minimum U1 BGA pad-to-trace clearance must be >= 0.085 mm, got {min_pad_trace_clr:.4f} mm"
    )

    # 4. Verify full DRC passes with 0 errors and 0 warnings
    drc = PCBDesignRulesChecker(pcb_cfg)
    report = drc.check_all(wiring=wiring)
    assert report.passed, f"PCB DRC failed:\n{report.summary()}"
    assert report.error_count == 0
    assert report.warning_count == 0

    # 5. Verify Dwgs.User, project_summary.txt, and impedance_control_info.txt document EQ-3 specs
    dwgs_texts = [t.text for t in provider.silkscreen if t.layer == "Dwgs.User"]
    assert any("28-32um" in t and "15-20um" in t for t in dwgs_texts), (
        f"Dwgs.User must specify 28-32um outer Cu and 15-20um hole Cu, got: {dwgs_texts}"
    )
    assert any("0.08mm" in t for t in dwgs_texts), (
        f"Dwgs.User must specify 0.08mm U1 BGA escape neckdown, got: {dwgs_texts}"
    )

    carrier_dir = Path("build/board/carrier_board/carrier_board")
    with zipfile.ZipFile(carrier_dir / "gerbers.zip", "r") as zf:
        packaged_summary = zf.read("project_summary.txt").decode("utf-8")
        packaged_imp = zf.read("impedance_control_info.txt").decode("utf-8")
    assert "28-32 um" in packaged_summary and "15-20 um" in packaged_summary
    assert "0.08 mm" in packaged_summary
    assert "28-32 um" in packaged_imp and "15-20 um" in packaged_imp
    assert "0.080 mm" in packaged_imp and "0.250 mm" in packaged_imp


def test_regression_bug_metallic_sawfly_759_j5_through_hole_mpn() -> None:
    """Verify BUG-METALLIC-SAWFLY-759: J5 uses through-hole MPN FTSH-105-01-L-D matching PTH footprint."""
    from projects.carrier_board.provider import CarrierBoardProvider
    from provider.footprints.thru_hole import THRU_HOLE_FOOTPRINTS

    wiring = CarrierBoardProvider().wiring
    j5 = next(c for c in wiring.footprints if c.name == "J5")
    assert j5.package == "pin_header_2x5_1.27mm"
    assert j5.mpn == "FTSH-105-01-L-D"
    assert j5.supplier_pn == "SAM10499-ND"

    fp = THRU_HOLE_FOOTPRINTS[j5.package]
    assert len(fp.pins) == 10
    assert all(p.pad_type == "thru_hole" for p in fp.pins)


def test_regression_bug_proboscid_moth_729_j13_top_entry_mpn() -> None:
    """Verify BUG-PROBOSCID-MOTH-729: J13 uses top-entry B2B-PH-K-S (4.5mm deep) to clear C8."""
    from projects.carrier_board.provider import CarrierBoardProvider

    wiring = CarrierBoardProvider().wiring
    j13 = next(c for c in wiring.footprints if c.name == "J13")
    c8 = next(c for c in wiring.footprints if c.name == "C8")
    assert j13.package == "JST-PH-2P"
    assert j13.mpn == "B2B-PH-K-S"
    assert j13.supplier_pn == "455-1704-ND"
    # Verify B2B-PH-K-S (4.5mm deep; max ~2.8mm front wall from pin center) clears C8 0603 pad edge (0.4mm half-height)
    dy = abs(c8.position[1] - j13.position[1])
    assert dy - 0.4 > 2.8, f"J13 top-entry housing would encroach on C8 pad (dy={dy:.2f} mm)"


def test_regression_pcbway_eq_footprints_and_wiring(tmp_path: Path) -> None:
    """Verify the 8 PCBWay SMT EQ footprint and wiring fixes (Rev 3 carrier_board).

    Covers:
    - BUG-SPECKLED-LEAFHOPPER-789: U1 VFBGA-184 (184 balls, 9x9x0.86, Y-down A1=(-4,-4)/U1=(-4,+4))
    - BUG-FLITTING-SPIDER-987: U6 TSSOP-24 LP5009PWR with C20 VCAP and R13 IREF
    - BUG-LEAPING-MOTH-9: U4 QFN-16-AMP 16+EP with VDD_8, GND_11, GND_15, EP
    - BUG-GLOWING-COCKROACH-538: U11 NINA-B312 Table 27 Y-down 180-deg antenna north, 39 pads
    - BUG-WINGED-CENTIPEDE-176: J2/J4 FPC-30P-0.5MM single-row 0.5mm pitch + MP1/MP2
    - BUG-VIBRANT-COCOON-721: J3 UJ20-C-H-G-SMT-P16-TR 12 SMD inward + 4 slotted PTH tabs + DP2/DN2
    - BUG-POLLEN-MAYFLY-616: D1 CLV1A-FKB 3.5x2.8mm Y-down CCW with pin 2 anode=3V3 and pin 4=LED_G
    - BUG-MOTTLED-FIREFLY-406: SW1/SW2 PTS645 6x6mm 4-pad tactile switches
    """
    from projects.carrier_board.provider import CarrierBoardProvider
    from provider.pcb.drc import PCBDesignRulesChecker, _get_pin_absolute_pos
    from provider.pcb.exporter import PCBExporter

    provider = CarrierBoardProvider()
    wiring = provider.wiring
    fps = {fp.name: fp for fp in wiring.footprints}
    nets = {n.name: set(n.pins) for n in wiring.nets}

    # U1 VFBGA-184 (BUG-SPECKLED-LEAFHOPPER-789)
    u1 = fps["U1"]
    assert u1.dimensions == (9.0, 9.0, 0.86)
    assert len(u1.pins) == 184
    u1_pins = {p.name: p for p in u1.pins}
    assert u1_pins["A1"].position == (-4.0, -4.0, 0.0)
    assert u1_pins["U1"].position == (-4.0, 4.0, 0.0)
    assert all(p.pad_size_mm == (0.25, 0.25) for p in u1.pins)
    assert ("U1", "K2") in nets["PDM_CLK"]
    assert ("U1", "H3") in nets["PDM_DAT"]
    assert ("U1", "L2") in nets["PDM_LRCLK"]
    assert ("U1", "P2") in nets["BLE_RX"]
    assert ("U1", "P1") in nets["BLE_TX"]
    assert ("U1", "T1") in nets["BLE_CTS"]
    assert ("U1", "U1") in nets["BLE_RTS"]

    # U4 QFN-16-AMP (BUG-LEAPING-MOTH-9; migrated to KiCad 10 TQFN-16-1EP_3x3mm_P0.5mm_EP1.23x1.23mm in da7a0fc2)
    u4 = fps["U4"]
    assert u4.dimensions == (3.0, 3.0, 0.75)
    assert len(u4.pins) == 17
    u4_pins = {p.name: p for p in u4.pins}
    assert u4_pins["EP"].pad_size_mm == (1.23, 1.23)
    assert ("U4", "VDD_8") in nets["3V3"]
    assert {("U4", "GND_11"), ("U4", "GND_15"), ("U4", "EP")}.issubset(nets["GND"])

    # U6 TSSOP-24 LP5009PWR + C20/R13 (BUG-FLITTING-SPIDER-987)
    u6 = fps["U6"]
    assert u6.package == "TSSOP-24"
    assert u6.dimensions == (4.4, 7.8, 1.2)
    assert len(u6.pins) == 24
    assert "C20" in fps and "R13" in fps
    assert {("U6", "1"), ("U6", "2"), ("U6", "3"), ("U6", "6"), ("U6", "18")}.issubset(nets["GND"])
    assert {("U6", "4"), ("U6", "8")}.issubset(nets["3V3"])
    assert ("U6", "5") in nets["I2C0_SDA"]
    assert ("U6", "7") in nets["I2C0_SCL"]
    assert ("U6", "9") in nets["LP5009_IREF"]
    assert ("U6", "10") in nets["LP5009_VCAP"]
    assert ("U6", "12") in nets["LED_R"]
    assert ("U6", "13") in nets["LED_G"]
    assert ("U6", "14") in nets["LED_B"]

    # U11 NINA-B312 Table 27 Y-down 180-deg orientation (BUG-GLOWING-COCKROACH-538)
    u11 = fps["U11"]
    assert u11.dimensions == (10.0, 15.0, 2.23)
    assert len(u11.pins) == 39
    u11_pins = {p.name: p for p in u11.pins}
    assert u11_pins["RSVD_11"].position[1] < 0.0
    assert u11_pins["RSVD_15"].position[1] < 0.0
    assert len([pn for comp, pn in nets["GND"] if comp == "U11"]) == 14

    # J2/J4 FPC-30P-0.5MM single-row 0.5mm pitch (BUG-WINGED-CENTIPEDE-176)
    j2 = fps["J2"]
    assert j2.dimensions == (18.1, 5.6, 2.0)
    assert len(j2.pins) == 32
    j2_signal_pins = [p for p in j2.pins if not p.name.startswith("MP")]
    assert len(j2_signal_pins) == 30
    assert all(pytest.approx(p.position[1], abs=1e-4) == -1.85 for p in j2_signal_pins)
    xs = sorted(p.position[0] for p in j2_signal_pins)
    assert all(pytest.approx(xs[i + 1] - xs[i], abs=1e-4) == 0.50 for i in range(len(xs) - 1))
    assert any(p.name == "MP1" and p.position == (-9.15, 1.4, 0.0) for p in j2.pins)
    assert any(p.name == "MP2" and p.position == (9.15, 1.4, 0.0) for p in j2.pins)

    # J3 UJ20-C-H-G-SMT-P16-TR inward orientation & slotted tabs (BUG-VIBRANT-COCOON-721)
    j3 = fps["J3"]
    assert j3.mpn == "UJ20-C-H-G-SMT-P16-TR"
    assert len(j3.pins) == 16
    smd_pins = [p for p in j3.pins if p.pad_type == "smd"]
    pth_pins = [p for p in j3.pins if p.pad_type == "thru_hole"]
    assert len(smd_pins) == 12 and len(pth_pins) == 4
    assert all(pytest.approx(_get_pin_absolute_pos(j3, p)[0], abs=1e-3) == -22.45 for p in smd_pins)
    assert sorted(p.drill_size_mm for p in pth_pins) == [(0.6, 1.4), (0.6, 1.4), (0.6, 1.8), (0.6, 1.8)]
    assert ("J3", "DP2") in nets["USB_DP"]
    assert ("J3", "DN2") in nets["USB_DM"]

    out_kicad = tmp_path / "carrier_board.kicad_pcb"
    PCBExporter(provider.pcb_config, wiring).export_kicad_pcb(out_kicad)
    ktxt = out_kicad.read_text(encoding="utf-8")
    assert ktxt.count("drill oval 0.6 1.4") == 2
    assert ktxt.count("drill oval 0.6 1.8") == 2

    # D1 CLV1A-FKB Y-down CCW (BUG-POLLEN-MAYFLY-616)
    d1 = fps["D1"]
    assert d1.dimensions == (3.5, 2.8, 1.9)
    assert ("D1", "2") in nets["3V3"]
    assert ("D1", "4") in nets["LED_G"]

    # SW1/SW2 PTS645 6x6mm 4-pad (BUG-MOTTLED-FIREFLY-406)
    for sw_name, reset_net in (("SW1", "NRST"), ("SW2", "BLE_RESET_N")):
        sw = fps[sw_name]
        assert sw.dimensions == (6.0, 6.0, 4.3)
        assert len(sw.pins) == 4
        assert {(sw_name, "1"), (sw_name, "2")}.issubset(nets[reset_net])
        assert {(sw_name, "3"), (sw_name, "4")}.issubset(nets["GND"])

    # Full Python DRC passes cleanly on carrier_board and flex_tail
    cb_report = PCBDesignRulesChecker(provider.pcb_config).check_all(wiring=wiring)
    assert cb_report.passed and cb_report.error_count == 0 and cb_report.warning_count == 0

    from provider import Mode

    tail_pcb = provider.flex_tail("flex_tail", None, Mode.DEFAULT)
    tail_report = PCBDesignRulesChecker(tail_pcb.to_pcb_config()).check_all(wiring=wiring)
    assert tail_report.passed and tail_report.error_count == 0 and tail_report.warning_count == 0
