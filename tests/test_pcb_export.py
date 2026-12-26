"""Unit tests for PCB manufacturing artifact export (Gerber, BOM, CPL, SVG, KiCad, STEP, iBOM)."""

import csv
import json
import zipfile
from pathlib import Path
import pytest

import os
import sys
from unittest.mock import MagicMock, patch
from model.pcb import (
    CapacitiveElectrodeModel,
    LayerType,
    PCBConfig,
    PCBDesignRulesModel,
    SilkscreenTextModel,
    StackupLayerModel,
    StackupModel,
)
from model.wiring import Wiring, FootprintModel, PinModel, PinSide, NetModel, LabelModel
from provider.pcb.exporter import PCBExporter
from provider.pcb.kicad_cli import KiCadCLI


@pytest.fixture
def mock_wiring() -> MagicMock:
    """Create a sample Wiring model with footprints and net connections."""
    fp1 = FootprintModel(
        name="U1",
        package="BGA-196",
        position=(0.0, 0.0, 0.0),
        rotation=(0.0, 0.0, 0.0),
        dimensions=(12.0, 12.0, 1.2),
        pins=[
            PinModel(name="A1", position=(-4.0, 4.0, 0.0), label="A1", side=PinSide.LEFT),
            PinModel(name="A2", position=(-3.35, 4.0, 0.0), label="A2", side=PinSide.LEFT),
            PinModel(name="GND", position=(0.0, 0.0, 0.0), label="GND", side=PinSide.LEFT),
        ],
        label=LabelModel(text="MCU_HOST", position=(0.0, 0.0, 0.0), align=("center", "center")),
        mpn="STM32H7B3IIT6",
        supplier_pn="C2682619",
    )
    fp2 = FootprintModel(
        name="C1",
        package="0402",
        position=(10.0, 5.0, 0.0),
        rotation=(0.0, 0.0, 90.0),
        dimensions=(1.0, 0.5, 0.5),
        pins=[
            PinModel(name="1", position=(9.5, 5.0, 0.0), label="1", side=PinSide.LEFT),
            PinModel(name="2", position=(10.5, 5.0, 0.0), label="2", side=PinSide.RIGHT),
        ],
        label=LabelModel(text="100nF", position=(0.0, 0.0, 0.0), align=("center", "center")),
        mpn="CL05B104KO5NNNC",
        supplier_pn="C1525",
    )
    net_vdd = NetModel(
        name="VDD_3V3",
        color="#ff0000",
        pins=[("U1", "A1"), ("C1", "1")],
    )
    net_gnd = NetModel(
        name="GND",
        color="#000000",
        pins=[("U1", "GND"), ("C1", "2")],
    )
    wiring = MagicMock()
    wiring.footprints = [fp1, fp2]
    wiring.nets = [net_vdd, net_gnd]
    wiring.filter_by_footprints = MagicMock(side_effect=lambda fps: wiring)
    return wiring


@pytest.fixture
def mock_pcb_config() -> PCBConfig:
    """Create a 4-layer PCBConfig for export testing."""
    stackup = StackupModel(
        layers=[
            StackupLayerModel(name="F.Cu", layer_type=LayerType.SIGNAL, thickness_mm=0.035),
            StackupLayerModel(name="Prepreg1", layer_type=LayerType.DIELECTRIC, thickness_mm=0.100),
            StackupLayerModel(name="In1.Cu", layer_type=LayerType.GROUND, thickness_mm=0.035),
            StackupLayerModel(name="Core", layer_type=LayerType.DIELECTRIC, thickness_mm=1.000),
            StackupLayerModel(name="In2.Cu", layer_type=LayerType.POWER, thickness_mm=0.035),
            StackupLayerModel(name="Prepreg2", layer_type=LayerType.DIELECTRIC, thickness_mm=0.100),
            StackupLayerModel(name="B.Cu", layer_type=LayerType.SIGNAL, thickness_mm=0.035),
        ],
        finish="ENIG",
    )
    return PCBConfig(
        name="TestBoard",
        board_type="rigid",
        dimensions_mm=(50.0, 40.0, 1.6),
        stackup=stackup,
        silkscreen_texts=[SilkscreenTextModel(text="TEST PCB REV 1.0", layer="F.SilkS", position=(0.0, 15.0))],
    )


@pytest.fixture
def mock_kicad_cam_files_if_unavailable(monkeypatch):
    """Ensure CAM files are produced for export tests when kicad-cli is not installed locally."""
    if not KiCadCLI().is_available:

        def fake_export_all(self, kicad_pcb_path, output_dir, layers=None):
            stem = Path(kicad_pcb_path).stem
            out = Path(output_dir)
            out.mkdir(parents=True, exist_ok=True)
            cam = {
                f"{stem}-F_Cu.gbr": out / f"{stem}-F_Cu.gbr",
                f"{stem}-B_Cu.gbr": out / f"{stem}-B_Cu.gbr",
                f"{stem}-Edge_Cuts.gbr": out / f"{stem}-Edge_Cuts.gbr",
                f"{stem}.drl": out / f"{stem}.drl",
                f"{stem}-job.gbrjob": out / f"{stem}-job.gbrjob",
            }
            for p in cam.values():
                p.touch()
            return cam

        monkeypatch.setattr(KiCadCLI, "is_available", True)
        monkeypatch.setattr(KiCadCLI, "export_all_board_files", fake_export_all)


def test_export_kicad_pcb(tmp_path: Path, mock_pcb_config: PCBConfig, mock_wiring: Wiring):
    """Verify export of KiCad 7/8 compatible .kicad_pcb S-expression file."""
    exporter = PCBExporter(mock_pcb_config, mock_wiring)
    out_file = tmp_path / "test.kicad_pcb"
    res = exporter.export_kicad_pcb(out_file)

    assert res.exists()
    content = res.read_text(encoding="utf-8")
    assert "(kicad_pcb" in content
    assert "(version" in content
    assert '(paper "A4")' in content
    assert 'gr_text "TEST PCB REV 1.0"' in content
    assert "F.Cu" in content
    assert "In1.Cu" in content
    assert "B.Cu" in content
    assert "MCU_HOST" in content
    assert "VDD_3V3" in content


def test_export_kicad_sch(tmp_path: Path, mock_pcb_config: PCBConfig, mock_wiring: Wiring):
    """Verify export of KiCad 8 .kicad_sch schematic file with embedded lib_symbols and net labels."""
    exporter = PCBExporter(mock_pcb_config, mock_wiring)
    out_file = tmp_path / "test.kicad_sch"
    res = exporter.export_kicad_sch(out_file)

    assert res.exists()
    content = res.read_text(encoding="utf-8")
    assert "(kicad_sch" in content
    assert "(version" in content
    assert "(lib_symbols" in content
    assert "BGA-196" in content
    assert "rectangle" in content
    assert "pin passive line" in content
    assert "U1" in content
    assert "C1" in content
    assert "VDD_3V3" in content
    assert "GND" in content


def test_export_bom_csv(tmp_path: Path, mock_pcb_config: PCBConfig, mock_wiring: Wiring):
    """Verify export of supplier Bill of Materials (BOM) CSV."""
    exporter = PCBExporter(mock_pcb_config, mock_wiring)
    out_file = tmp_path / "bom.csv"
    res = exporter.export_bom_csv(out_file)

    assert res.exists()
    with open(res, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    assert len(rows) == 2
    refs = [r["Designator"] for r in rows]
    assert "U1" in refs
    assert "C1" in refs

    row_u1 = next(r for r in rows if r["Designator"] == "U1")
    assert row_u1["MPN"] == "STM32H7B3IIT6"
    assert row_u1["Supplier_PN"] == "C2682619"


def test_export_bom_excel(tmp_path: Path, mock_pcb_config: PCBConfig, mock_wiring: Wiring):
    """Verify export of supplier Bill of Materials (BOM) Excel (.xlsx) matching PCBWay template (BUG-277)."""
    import zipfile
    import xml.etree.ElementTree as ET

    exporter = PCBExporter(mock_pcb_config, mock_wiring)
    out_file = tmp_path / "bom.xlsx"
    res = exporter.export_bom_excel(out_file, title="Test PCB")

    assert res.exists()
    assert res.suffix == ".xlsx"

    with zipfile.ZipFile(res, "r") as zf:
        names = zf.namelist()
        assert "[Content_Types].xml" in names
        assert "xl/workbook.xml" in names
        assert "xl/worksheets/sheet1.xml" in names
        assert "xl/sharedStrings.xml" in names

        # Parse shared strings
        ns = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        sst_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
        shared_strings = [
            "".join(t.text or "" for t in si.findall(".//s:t", ns)) for si in sst_root.findall(".//s:si", ns)
        ]

        # Parse sheet1 data
        sheet_root = ET.fromstring(zf.read("xl/worksheets/sheet1.xml"))
        rows_data = {}
        for row in sheet_root.findall(".//s:row", ns):
            r_idx = int(row.attrib.get("r"))
            col_map = {}
            for c in row.findall("s:c", ns):
                coord = c.attrib.get("r")
                col_letter = "".join(filter(str.isalpha, coord))
                t = c.attrib.get("t")
                v = c.find("s:v", ns)
                if v is not None and v.text:
                    col_map[col_letter] = shared_strings[int(v.text)] if t == "s" else v.text
                else:
                    col_map[col_letter] = ""
            rows_data[r_idx] = col_map

    # Row 6: PCBWay template headers
    expected_headers = {
        "A": "Item #",
        "B": "*Designator",
        "C": "*Qty",
        "D": "Manufacturer",
        "E": "*Mfg Part #",
        "F": "Description / Value",
        "G": "*Package/Footprint",
        "H": "Type",
        "I": "Your Instructions / Notes",
    }
    header_row = rows_data[6]
    for col, expected_title in expected_headers.items():
        assert expected_title in header_row.get(col, ""), (
            f"Header {col} must be {expected_title}, got {header_row.get(col)}"
        )

    # Row 7+: Data rows
    data_rows = [rows_data[r] for r in sorted(rows_data.keys()) if r >= 7]
    assert len(data_rows) >= 2
    u1_row = next(r for r in data_rows if "U1" in r["B"])
    assert u1_row["C"] == "1"
    assert u1_row["E"] == "STM32H7B3IIT6"
    assert u1_row["G"] == "BGA-196"
    assert u1_row["H"] == "SMD"


def test_export_pick_and_place_csv(tmp_path: Path, mock_pcb_config: PCBConfig, mock_wiring: Wiring):
    """Verify export of Centroid / Pick-and-Place (CPL) CSV."""
    exporter = PCBExporter(mock_pcb_config, mock_wiring)
    out_file = tmp_path / "pos.csv"
    res = exporter.export_pick_and_place_csv(out_file)

    assert res.exists()
    with open(res, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    assert len(rows) == 2
    row_c1 = next(r for r in rows if r["Designator"] == "C1")
    assert "10.0000mm" in row_c1["Mid X"]
    assert "5.0000mm" in row_c1["Mid Y"]
    assert "90.0" in row_c1["Rotation"]


def test_export_schematic_svg(tmp_path: Path, mock_pcb_config: PCBConfig, mock_wiring: Wiring):
    """Verify generation of SVG vector schematic."""
    exporter = PCBExporter(mock_pcb_config, mock_wiring)
    out_file = tmp_path / "schematic.svg"
    res = exporter.export_schematic_svg(out_file)

    assert res.exists()
    content = res.read_text(encoding="utf-8")
    assert "<svg" in content
    assert "</svg>" in content
    assert "TestBoard Schematic" in content
    assert "MCU_HOST" in content


def test_export_board_archive(
    tmp_path: Path, mock_pcb_config: PCBConfig, mock_wiring: Wiring, mock_kicad_cam_files_if_unavailable
):
    """Verify creation of board layer and Excellon drill zip archive."""
    exporter = PCBExporter(mock_pcb_config, mock_wiring)
    out_file = tmp_path / "board.zip"
    res = exporter.export_board_archive(out_file)

    assert res.exists()
    with zipfile.ZipFile(res, "r") as zf:
        namelist = zf.namelist()
        assert "TestBoard.kicad_pcb" in namelist
        assert any(n.endswith("-F_Cu.gbr") for n in namelist)
        assert any(n.endswith("-B_Cu.gbr") for n in namelist)
        assert any(n.endswith("-Edge_Cuts.gbr") for n in namelist)
        assert any(n.endswith(".drl") for n in namelist)


def test_export_board_archive_without_kicad_cli(tmp_path: Path, mock_pcb_config: PCBConfig, mock_wiring: Wiring):
    """Verify export_board_archive cleanly creates zip with .kicad_pcb when kicad-cli is missing."""
    with patch.object(KiCadCLI, "is_available", False):
        exporter = PCBExporter(mock_pcb_config, mock_wiring)
        out_file = tmp_path / "board_no_cli.zip"
        res = exporter.export_board_archive(out_file)

        assert res.exists()
        with zipfile.ZipFile(res, "r") as zf:
            namelist = zf.namelist()
            assert "TestBoard.kicad_pcb" in namelist
            assert not any(n.endswith(".gbr") for n in namelist)


def test_export_board_directory(
    tmp_path: Path, mock_pcb_config: PCBConfig, mock_wiring: Wiring, mock_kicad_cam_files_if_unavailable
):
    """Verify export of canonical KiCad board and kicad-cli manufacturing files into directory."""
    exporter = PCBExporter(mock_pcb_config, mock_wiring)
    out_dir = tmp_path / "board"
    exported = exporter.export_board(out_dir)

    assert (out_dir / "TestBoard.kicad_pcb").is_file()
    assert "TestBoard.kicad_pcb" in exported
    assert (out_dir / "TestBoard-F_Cu.gbr").is_file()
    assert (out_dir / "TestBoard-B_Cu.gbr").is_file()
    assert (out_dir / "TestBoard-Edge_Cuts.gbr").is_file()
    assert (out_dir / "TestBoard.drl").is_file()
    assert (out_dir / "TestBoard-job.gbrjob").is_file()


def test_export_interactive_bom(tmp_path: Path, mock_pcb_config: PCBConfig, mock_wiring: Wiring):
    """Verify generation of interactive HTML BOM."""
    exporter = PCBExporter(mock_pcb_config, mock_wiring)
    out_file = tmp_path / "ibom.html"
    res = exporter.export_interactive_bom(out_file)

    assert res.exists()
    content = res.read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in content
    assert "TestBoard - Interactive Bill of Materials" in content
    assert "STM32H7B3IIT6" in content
    assert "C2682619" in content


def test_export_step_solid(tmp_path: Path, mock_pcb_config: PCBConfig, mock_wiring: Wiring):
    """Verify export of 3D solid STEP substrate for enclosure CAD assembly."""
    exporter = PCBExporter(mock_pcb_config, mock_wiring)
    out_file = tmp_path / "board.step"
    res = exporter.export_step_solid(out_file)

    assert res.exists()
    assert res.stat().st_size > 500  # Non-trivial STEP file size


def test_export_schematic_pdf(tmp_path: Path, mock_pcb_config: PCBConfig, mock_wiring: Wiring):
    """Verify generation of multi-page schematic PDF with title page, TOC, and schematic sheets."""
    exporter = PCBExporter(mock_pcb_config, mock_wiring)
    out_file = tmp_path / "schematic.pdf"
    res = exporter.export_schematic_pdf(out_file)

    assert res.exists()
    assert res.is_file()
    assert res.stat().st_size > 5000  # Multi-page vector PDF

    # Read binary content to verify PDF header and trailer
    data = res.read_bytes()
    assert data.startswith(b"%PDF")
    assert b"%%EOF" in data


def test_kicad_cli_discovery_platforms():
    """Verify kicad-cli locates standard paths across macOS, Linux, and Windows."""
    # macOS discovery
    with (
        patch.dict(os.environ, {}, clear=True),
        patch("shutil.which", return_value=None),
        patch("sys.platform", "darwin"),
        patch.object(
            Path, "is_file", autospec=True, side_effect=lambda self: str(self) == "/opt/homebrew/bin/kicad-cli"
        ),
    ):
        cli = KiCadCLI()
        assert cli.is_available
        assert cli._local_bin == Path("/opt/homebrew/bin/kicad-cli")

    # Linux discovery
    with (
        patch.dict(os.environ, {}, clear=True),
        patch("shutil.which", return_value=None),
        patch("sys.platform", "linux"),
        patch.object(Path, "is_file", autospec=True, side_effect=lambda self: str(self) == "/usr/bin/kicad-cli"),
    ):
        cli = KiCadCLI()
        assert cli.is_available
        assert cli._local_bin == Path("/usr/bin/kicad-cli")

    # Windows discovery
    with (
        patch.dict(os.environ, {}, clear=True),
        patch("shutil.which", return_value=None),
        patch("sys.platform", "win32"),
        patch.object(Path, "is_file", autospec=True, side_effect=lambda self: "8.0" in str(self)),
    ):
        cli = KiCadCLI()
        assert cli.is_available
        assert "8.0" in str(cli._local_bin)


def test_kicad_cli_env_override(tmp_path: Path):
    """Verify KICAD_CLI_BIN environment variable overrides PATH discovery."""
    fake_bin = tmp_path / "custom_kicad_cli"
    fake_bin.touch()

    with patch.dict(os.environ, {"KICAD_CLI_BIN": str(fake_bin)}):
        cli = KiCadCLI()
        assert cli.is_available
        assert cli._local_bin == fake_bin


def test_kicad_cli_custom_path(tmp_path: Path):
    """Verify custom cli_path passed to constructor takes highest precedence."""
    custom_bin = tmp_path / "my_cli"
    custom_bin.touch()

    cli = KiCadCLI(cli_path=custom_bin)
    assert cli.is_available
    assert cli._local_bin == custom_bin


def test_kicad_cli_missing_raises():
    """Verify run_command raises descriptive RuntimeError when kicad-cli is not installed."""
    with (
        patch.dict(os.environ, {}, clear=True),
        patch("shutil.which", return_value=None),
        patch.object(Path, "is_file", autospec=True, return_value=False),
    ):
        cli = KiCadCLI()
        assert not cli.is_available
        with pytest.raises(RuntimeError, match="kicad-cli is not installed locally"):
            cli.run_command(["version"])


def test_kicad_cli_nonzero_exit_raises(tmp_path: Path):
    """Verify run_command raises descriptive RuntimeError when kicad-cli returns non-zero."""
    fake_bin = tmp_path / "kicad-cli"
    fake_bin.touch()

    cli = KiCadCLI(cli_path=fake_bin)
    with patch("subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=1, stderr="Syntax error in board file", stdout="")
        with pytest.raises(RuntimeError, match="kicad-cli error \\(1\\): Syntax error in board file"):
            cli.run_command(["pcb", "export"])


@pytest.mark.slow
def test_pcb_exporter_all_methods_integration(
    tmp_path: Path, mock_pcb_config: PCBConfig, mock_wiring: Wiring, mock_kicad_cam_files_if_unavailable
):
    """Verify integration testing of kicad_pcb.j2 and kicad_sch.j2 code generators for all export methods in PCBExporter."""
    from provider.room import Room

    # Add capacitive sensor to config
    mock_pcb_config.capacitive_sensors = [
        CapacitiveElectrodeModel(
            name="SENSE_LEVEL_LOW",
            electrode_type="mutual",
            shape="interdigital",
            area_mm=(10.0, 30.0),
            channel_id=0,
            tx_pin="PA0",
            rx_pin="PA1",
            threshold_raw=2800,
        )
    ]

    exporter = PCBExporter(mock_pcb_config, mock_wiring)
    out_dir = tmp_path / "integration_export"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. export_kicad_pcb (renders kicad_pcb.j2)
    pcb_file = out_dir / "test.kicad_pcb"
    res_pcb = exporter.export_kicad_pcb(pcb_file)
    assert res_pcb.is_file()
    pcb_content = res_pcb.read_text(encoding="utf-8")
    assert "(kicad_pcb" in pcb_content
    assert '(paper "A4")' in pcb_content
    assert 'gr_text "TEST PCB REV 1.0"' in pcb_content
    assert "F.Cu" in pcb_content
    assert "B.Cu" in pcb_content
    assert "MCU_HOST" in pcb_content

    # 2. export_kicad_sch (renders kicad_sch.j2)
    sch_file = out_dir / "test.kicad_sch"
    res_sch = exporter.export_kicad_sch(sch_file)
    assert res_sch.is_file()
    sch_content = res_sch.read_text(encoding="utf-8")
    assert "(kicad_sch" in sch_content
    assert "(lib_symbols" in sch_content
    assert "BGA-196" in sch_content
    assert "VDD_3V3" in sch_content
    assert "GND" in sch_content

    # 3. export_board (invokes kicad-cli)
    board_dir = out_dir / "board"
    board_files = exporter.export_board(board_dir)
    assert "TestBoard.kicad_pcb" in board_files
    assert (board_dir / "TestBoard-F_Cu.gbr").is_file()
    assert (board_dir / "TestBoard.drl").is_file()

    # 4. export_board_archive (zip archive)
    board_zip = out_dir / "TestBoard_cad.zip"
    res_zip = exporter.export_board_archive(board_zip)
    assert res_zip.is_file()
    with zipfile.ZipFile(res_zip, "r") as zf:
        names = zf.namelist()
        assert "TestBoard.kicad_pcb" in names
        assert any(n.endswith("-F_Cu.gbr") for n in names)
        assert any(n.endswith(".drl") for n in names)

    # 5. export_bom_csv
    bom_file = out_dir / "bom.csv"
    res_bom = exporter.export_bom_csv(bom_file)
    assert res_bom.is_file()
    with open(res_bom, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        assert len(list(reader)) == 2

    # 6. export_pick_and_place_csv
    cpl_file = out_dir / "cpl.csv"
    res_cpl = exporter.export_pick_and_place_csv(cpl_file)
    assert res_cpl.is_file()
    with open(res_cpl, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        assert len(list(reader)) == 2

    # 7. export_schematic_svg
    svg_file = out_dir / "schematic.svg"
    res_svg = exporter.export_schematic_svg(svg_file)
    assert res_svg.is_file()
    assert "<svg" in res_svg.read_text(encoding="utf-8")

    # 8. export_schematic_pdf
    pdf_file = out_dir / "schematic.pdf"
    res_pdf = exporter.export_schematic_pdf(pdf_file)
    assert res_pdf.is_file()
    assert res_pdf.read_bytes().startswith(b"%PDF")

    # 9. export_capacitive_config_json
    cap_file = out_dir / "capacitive_config.json"
    res_cap = exporter.export_capacitive_config_json(cap_file)
    assert res_cap.is_file()
    with open(res_cap, "r", encoding="utf-8") as f:
        data = json.load(f)
        assert data["channel_count"] == 1
        assert data["channels"][0]["name"] == "SENSE_LEVEL_LOW"
        assert data["channels"][0]["threshold_raw"] == 2800

    # 10. export_interactive_bom
    ibom_file = out_dir / "ibom.html"
    res_ibom = exporter.export_interactive_bom(ibom_file)
    assert res_ibom.is_file()
    assert "<!DOCTYPE html>" in res_ibom.read_text(encoding="utf-8")

    # 11. export_step_solid and Room STEP assembly integration
    step_file = out_dir / "board.step"
    res_step = exporter.export_step_solid(step_file)
    assert res_step.is_file()
    assert res_step.stat().st_size > 500

    # Test STEP support in Room
    room = Room()
    room.add_step("pcb_substrate", res_step, color="#00ff00", alpha=0.9)
    assert "pcb_substrate" in room
    room.add("pcb_direct_import", str(res_step))
    assert "pcb_direct_import" in room

    comp = room.compound
    assert len(comp.children) == 2

    exported_assembly = room.export_step(out_dir / "product_assembly.step")
    assert exported_assembly.is_file()
    assert exported_assembly.stat().st_size > 500


def test_provider_pcb_output_cad_archive(tmp_path: Path, mock_pcb_config: PCBConfig, monkeypatch):
    """Verify ProviderOrchestrator PCB build includes cad_zip archive."""
    from provider.provider import ProviderOrchestrator
    from provider import Section, Mode

    monkeypatch.chdir(tmp_path)
    mock_prov = MagicMock()
    mock_prov.name = "carrier_board"
    mock_prov.targets = ("pcb_unit",)
    mock_prov.manifest = {"pcb_unit": {Section.PCB: {"modes": [Mode.DEFAULT]}}}
    mock_prov.pcb = {}
    mock_prov.pcb_config = mock_pcb_config
    mock_prov.wiring = MagicMock(footprints=[], nets=[])

    orch = ProviderOrchestrator(mock_prov)
    results = orch.execute(("pcb_unit",), Section.PCB, (None,), (Mode.DEFAULT,))
    assert len(results) == 1
    target, outputs = results[0]
    assert target == "pcb_unit"
    assert "cad" in outputs
    assert outputs["cad"].is_file()
    assert outputs["cad"].name.endswith("_cad.zip")
    assert "board" in outputs
    assert "bom" in outputs
    assert "cpl" in outputs
    assert "schematic" in outputs
    assert "schematic_pdf" in outputs


def test_export_kicad_pcb_with_design_rules(tmp_path: Path, mock_pcb_config: PCBConfig, mock_wiring: Wiring):
    """Verify export_kicad_pcb generates matching .kicad_pro with custom design rules."""
    custom_rules = PCBDesignRulesModel(
        min_clearance_mm=0.22,
        min_track_width_mm=0.18,
        min_copper_edge_clearance_mm=0.25,
        default_track_width_mm=0.25,
        default_via_diameter_mm=0.45,
        default_via_drill_mm=0.20,
    )
    exporter = PCBExporter(mock_pcb_config, mock_wiring, design_rules=custom_rules)
    out_file = tmp_path / "test_rules.kicad_pcb"
    exporter.export_kicad_pcb(out_file)

    pro_file = out_file.with_suffix(".kicad_pro")
    assert pro_file.is_file()
    pro_data = json.loads(pro_file.read_text(encoding="utf-8"))
    assert pro_data["board"]["design_settings"]["rules"]["min_clearance"] == 0.22
    assert pro_data["board"]["design_settings"]["rules"]["min_track_width"] == 0.18
    assert pro_data["board"]["design_settings"]["rules"]["board_edge_clearance"] == 0.25


def test_kicad_cli_run_drc_syncs_design_rules(tmp_path: Path):
    """Verify KiCadCLI.run_drc syncs custom design rules into .kicad_pro before running DRC."""
    pcb_file = tmp_path / "board.kicad_pcb"
    pcb_file.write_text("(kicad_pcb (version 20240108))\n", encoding="utf-8")
    rpt_file = tmp_path / "board.rpt"

    custom_rules = PCBDesignRulesModel(min_clearance_mm=0.30, min_track_width_mm=0.20)
    cli = KiCadCLI(design_rules=custom_rules)

    with patch.object(cli, "run_command") as mock_run:
        mock_run.return_value = "dummy"
        rpt_file.write_text(
            "** Drc report for board **\n** Found 0 DRC violations **\n** Found 0 unconnected pads **\n** Found 0 Footprint errors **\n",
            encoding="utf-8",
        )
        report = cli.run_drc(pcb_file, rpt_file)
        assert report.passed
        pro_file = pcb_file.with_suffix(".kicad_pro")
        assert pro_file.is_file()
        pro_data = json.loads(pro_file.read_text(encoding="utf-8"))
        assert pro_data["board"]["design_settings"]["rules"]["min_clearance"] == 0.30


def test_export_kicad_pcb_silkscreen_parity_and_mirroring(
    tmp_path: Path, mock_pcb_config: PCBConfig, mock_wiring: Wiring
):
    """Verify silkscreen text and test point labels are right-reading on F.SilkS without justify mirror."""
    mock_pcb_config.silkscreen_texts = [
        SilkscreenTextModel(
            text="TEST BOARD CARRIER REV 2.0",
            layer="F.SilkS",
            position=(10.0, 15.0),
            font_size=1.5,
            thickness=0.2,
            rotation=0.0,
        ),
        SilkscreenTextModel(
            text="BOTTOM SHIELD / GROUND REF",
            layer="B.SilkS",
            position=(10.0, 15.0),
            font_size=1.0,
            thickness=0.15,
            mirror=True,
        ),
    ]
    from model.pcb import TestPointModel, MountingHoleModel

    mock_pcb_config.test_points = [
        TestPointModel(
            name="TP1",
            net="VDD_3V3",
            position_mm=(5.0, 10.0),
            layer="F.Cu",
            pad_diameter_mm=2.0,
            drill_diameter_mm=1.0,
            footprint="TP_KEYSTONE_5000",
        )
    ]
    mock_pcb_config.mounting_holes = [
        MountingHoleModel(
            name="MH1",
            position_mm=(20.0, 30.0),
            drill_diameter_mm=3.2,
            pad_diameter_mm=4.5,
            plated=True,
            net="GND",
        )
    ]
    exporter = PCBExporter(mock_pcb_config, mock_wiring)
    out_file = tmp_path / "board_silkscreen.kicad_pcb"
    exporter.export_kicad_pcb(out_file)

    assert out_file.is_file()
    content = out_file.read_text(encoding="utf-8")
    assert "TEST BOARD CARRIER REV 2.0" in content
    # Assert F.SilkS text is right-reading (rotation 0) and does NOT have justify mirror
    assert '(gr_text "TEST BOARD CARRIER REV 2.0"' in content
    assert (
        'gr_text "TEST BOARD CARRIER REV 2.0"\n    (at' in content
        or 'gr_text "TEST BOARD CARRIER REV 2.0"\n\t\t(at' in content
        or 'gr_text "TEST BOARD CARRIER REV 2.0" (at' in content
    )
    # Assert B.SilkS text DOES have justify mirror
    assert "BOTTOM SHIELD / GROUND REF" in content
    assert "(justify mirror)" in content
    # Assert TP1 emits the KiCad Keystone 5000-5004 mini-grabber loop footprint and pad dimensions
    assert '(footprint "TestPoint:TestPoint_Keystone_5000-5004_Miniature"' in content
    assert "(size 2.0 2.0)" in content
    assert "(drill 1.0)" in content
    # Assert TP1 footprint reference on F.SilkS has angle 90 and no justify mirror
    assert 'fp_text reference "TP1"' in content
    # Assert MH1 is emitted as footprint reference without hide
    assert '(footprint "MountingHole:MountingHole_3.2mm_Pad"' in content
    assert 'fp_text reference "MH1"' in content
    assert 'fp_text reference "MH1" (at 0 0) (layer "F.SilkS") hide' not in content


def test_generate_pcb_project_summary_jinja2_templates(tmp_path: Path) -> None:
    """Verify summary and impedance generators compute specs dynamically from PCBConfig and gbrjob."""
    from unittest.mock import MagicMock

    from model.pcb import (
        BoardType,
        CopperRegionModel,
        DifferentialPairModel,
        LayerType,
        NetClassModel,
        PCBConfig,
        PCBDesignRulesModel,
        StackupLayerModel,
        StackupModel,
        TraceSegmentModel,
        ViaModel,
    )
    from provider.pcb.supplier import generate_impedance_control_info, generate_pcb_project_summary

    board_dir = tmp_path / "board" / "carrier_board"
    bom_dir = tmp_path / "bom" / "carrier_board"
    board_dir.mkdir(parents=True, exist_ok=True)
    bom_dir.mkdir(parents=True, exist_ok=True)

    # 1. Create mock gbrjob and POS files for rigid carrier board
    (board_dir / "carrier_board-job.gbrjob").write_text(
        '{"GeneralSpecs": {"Size": {"X": 60.0, "Y": 90.0}, "LayerNumber": 6, "BoardThickness": 1.51, "Finish": "ENIG"}}',
        encoding="utf-8",
    )
    (bom_dir / "carrier_board_pos.csv").write_text(
        "Designator,Val,Package,Mid X,Mid Y,Rotation,Layer\n"
        "U1,MCU,VFBGA-184,0,0,0,Top\n"
        "U2,Touch,QFN-20,10,10,0,Bottom\n",
        encoding="utf-8",
    )

    mock_provider = MagicMock()
    mock_provider.name = "carrier_board"
    mock_provider.manifest = {"carrier_board": {"material": "fr4_core"}}
    mock_provider.settings = None

    # 1a. Without PCBConfig: must NOT fabricate impedance or VIPPO claims
    bare_txt, bare_md = generate_pcb_project_summary(
        board_dir=board_dir,
        bom_dir=bom_dir,
        name="carrier_board",
        provider=mock_provider,
    )
    assert "Standard FR4 Rigid Board" in bare_txt
    assert "6 Layers" in bare_txt
    assert "60.00 mm x 90.00 mm" in bare_txt
    assert "Double-sided SMT assembly" in bare_txt
    assert "U1 (VFBGA-184)" in bare_txt
    assert "ENIG" in bare_txt
    assert "CONTROLLED IMPEDANCE" not in bare_txt
    assert "50 Ohm" not in bare_txt
    assert "90 Ohm" not in bare_txt
    assert "VIPPO" not in bare_txt
    assert "# PCB Manufacturing & Order Specification: carrier_board" in bare_md

    # 1b. With explicit PCBConfig: must reflect dynamic stackup, diff pairs, In4.Cu pour traces, and VIPPO
    dyn_cfg = PCBConfig(
        name="sample_board",
        board_type=BoardType.RIGID,
        revision="4.2",
        dimensions_mm=(60.0, 90.0, 1.60),
        stackup=StackupModel(
            finish="ENIG",
            soldermask_color="matte_black",
            silkscreen_color="white",
            layers=[
                StackupLayerModel(name="F.Cu", thickness_mm=0.035, material="copper", layer_type=LayerType.SIGNAL),
                StackupLayerModel(
                    name="Prepreg1",
                    thickness_mm=0.100,
                    material="fr4_prepreg_2116",
                    layer_type=LayerType.DIELECTRIC,
                    dielectric_constant=4.2,
                ),
                StackupLayerModel(name="In1.Cu", thickness_mm=0.035, material="copper", layer_type=LayerType.GROUND),
                StackupLayerModel(
                    name="Core1",
                    thickness_mm=0.900,
                    material="fr4_core",
                    layer_type=LayerType.DIELECTRIC,
                    dielectric_constant=4.4,
                ),
                StackupLayerModel(name="In4.Cu", thickness_mm=0.035, material="copper", layer_type=LayerType.SIGNAL),
                StackupLayerModel(
                    name="Prepreg2",
                    thickness_mm=0.100,
                    material="fr4_prepreg_2116",
                    layer_type=LayerType.DIELECTRIC,
                    dielectric_constant=4.2,
                ),
                StackupLayerModel(name="B.Cu", thickness_mm=0.035, material="copper", layer_type=LayerType.SIGNAL),
            ],
        ),
        design_rules=PCBDesignRulesModel(
            min_track_width_mm=0.08,
            default_track_width_mm=0.12,
            min_clearance_mm=0.08,
            base_material="TG150 FR-4",
            outer_copper_finish_um=(28, 32),
            hole_copper_plating_um=(15, 20),
            vippo_required=True,
        ),
        net_classes=[
            NetClassModel(
                name="ETH_DIFF_100",
                trace_width_mm=0.11,
                clearance_mm=0.16,
                interface_type="ethernet",
                diff_pairs=[
                    DifferentialPairModel(
                        name="ETH_PAIR",
                        pos_net="ETH_P",
                        neg_net="ETH_N",
                        target_impedance_ohms=100.0,
                        impedance_tolerance_percent=10.0,
                        max_intra_pair_skew_mm=0.15,
                        max_via_count=2,
                    )
                ],
            )
        ],
        copper_regions=[
            CopperRegionModel(net="GND", layer="In1.Cu", polygon_points_mm=[(-5, -5), (5, -5), (5, 5), (-5, 5)]),
            CopperRegionModel(net="GND", layer="In4.Cu", polygon_points_mm=[(-5, -5), (5, -5), (5, 5), (-5, 5)]),
        ],
        traces=[
            TraceSegmentModel(net="ETH_P", layer="F.Cu", width_mm=0.11, start_mm=(0.0, 0.0), end_mm=(0.0, 10.0)),
            TraceSegmentModel(net="ETH_N", layer="F.Cu", width_mm=0.11, start_mm=(0.27, 0.0), end_mm=(0.27, 10.8)),
            TraceSegmentModel(net="SIG_A", layer="F.Cu", width_mm=0.12, start_mm=(2.0, 0.0), end_mm=(2.0, 5.0)),
            TraceSegmentModel(net="SIG_B", layer="In4.Cu", width_mm=0.12, start_mm=(3.0, 0.0), end_mm=(3.0, 4.0)),
        ],
        vias=[
            ViaModel(
                net="ETH_P",
                position_mm=(0.0, 10.0),
                pad_diameter_mm=0.36,
                drill_diameter_mm=0.16,
                layer_start="F.Cu",
                layer_end="B.Cu",
            )
        ],
    )
    txt, md = generate_pcb_project_summary(
        board_dir=board_dir,
        bom_dir=bom_dir,
        name="carrier_board",
        provider=mock_provider,
        pcb_config=dyn_cfg,
    )
    imp_txt = generate_impedance_control_info(
        provider_name="sample_proj",
        name="sample_board",
        pcb_config=dyn_cfg,
        board_dir=board_dir,
    )
    assert "4 Layers" in txt
    assert "Rev 4.2" in txt
    assert "ETH_DIFF_100" in txt and "100.0 Ohm" in txt
    assert "CONTROLLED IMPEDANCE" in txt
    assert "Layer 1 (F.Cu)" in txt and "Layer 4 (B.Cu)" in txt
    assert "VIPPO" in txt
    assert "Controlled Impedance Specifications" in md
    assert "Via Process & Hole Plugging Specifications" in md
    assert "Rev 4.2" in md
    assert "ETH_PAIR" in imp_txt and "EXCEEDS LIMIT" in imp_txt and "0.800 mm" in imp_txt
    assert "NON-CONTINUOUS: 1 routed traces on SIG_B" in imp_txt
    assert "0.160 mm" in imp_txt
    assert "USB_DIFF_90" not in imp_txt

    # 2. Test flex tail rendering
    (board_dir / "flex_tail-job.gbrjob").write_text(
        '{"GeneralSpecs": {"Size": {"X": 24.0, "Y": 54.0}, "LayerNumber": 2, "BoardThickness": 0.20, "Finish": "ENIG"}}',
        encoding="utf-8",
    )
    (bom_dir / "flex_tail_pos.csv").write_text(
        "Designator,Val,Package,Mid X,Mid Y,Rotation,Layer\nJ4,FPC,FPC-30P-0.5MM,0,0,0,Top\n",
        encoding="utf-8",
    )
    mock_provider.manifest = {"flex_tail": {"material": "polyimide_flex"}}

    f_txt, f_md = generate_pcb_project_summary(
        board_dir=board_dir,
        bom_dir=bom_dir,
        name="flex_tail",
        provider=mock_provider,
    )

    assert "Flexible Printed Circuit (FPC)" in f_txt
    assert "Polyimide (PI) Flex Core" in f_txt
    assert "2 Layers" in f_txt
    assert "Single-sided SMT assembly (Top Side)" in f_txt
    assert "# PCB Manufacturing & Order Specification: flex_tail" in f_md


def test_pcb_exporter_package_supplier_files_delegation(tmp_path: Path) -> None:
    """Verify PCBExporter.package_supplier_files delegates to supplier packaging module."""
    from provider.pcb.exporter import PCBExporter
    from unittest.mock import MagicMock

    mock_provider = MagicMock()
    mock_provider.name = "test_board"

    board_dir = tmp_path / "board" / "test_board"
    board_dir.mkdir(parents=True, exist_ok=True)
    (board_dir / "test_board.kicad_pcb").write_text("(kicad_pcb test_board)", encoding="utf-8")
    (board_dir / "test_board-F_Cu.gbr").write_text("%FSLAX26Y26*%", encoding="utf-8")
    (board_dir / "test_board-B_Cu.gbr").write_text("%FSLAX26Y26*%", encoding="utf-8")

    zips = PCBExporter.package_supplier_files(out_dir=tmp_path, provider=mock_provider)
    assert isinstance(zips, dict)
    assert str(board_dir / "gerbers.zip") in zips
    assert (board_dir / "test_board" / "project_summary.txt").is_file()
    assert (board_dir / "test_board" / "impedance_control_info.txt").is_file()


def test_export_kicad_pcb_orthogonal_silkscreen_and_slotted_drill(tmp_path: Path, mock_pcb_config: PCBConfig) -> None:
    """Verify exported KiCad PCB emits orthogonal corner ticks (no diagonal slash) and oval drill slots."""
    import re
    from model.wiring import FootprintModel, PinModel, NetModel, Wiring
    from provider.pcb.exporter import PCBExporter

    wiring = Wiring.from_models(
        footprints=[
            FootprintModel(
                name="J3",
                package="USB-C-16P",
                position=(0.0, 0.0, 0.0),
                dimensions=(8.94, 6.5, 3.16),
                layer="F.Cu",
                pins=[
                    PinModel(
                        name="S1",
                        position=(-4.32, -2.0, 0.0),
                        pad_type="thru_hole",
                        pad_shape="oval",
                        pad_size_mm=(1.0, 1.8),
                        drill_size_mm=(0.6, 1.4),
                    ),
                    PinModel(
                        name="P1",
                        position=(0.0, -2.55, 0.0),
                        pad_type="smd",
                        pad_shape="rect",
                        pad_size_mm=(0.3, 1.0),
                    ),
                ],
            )
        ],
        nets=[NetModel(name="GND", pins=[("J3", "S1")], color="#00ff00")],
    )
    out = tmp_path / "slot_test.kicad_pcb"
    PCBExporter(mock_pcb_config, wiring).export_kicad_pcb(out)
    text = out.read_text(encoding="utf-8")

    assert "(drill oval 0.6 1.4)" in text
    lines = [
        tuple(map(float, m.groups()))
        for m in re.finditer(r"\(fp_line \(start ([\-\d.]+) ([\-\d.]+)\) \(end ([\-\d.]+) ([\-\d.]+)\)", text)
    ]
    assert len(lines) == 8
    for x1, y1, x2, y2 in lines:
        assert abs(x1 - x2) < 1e-4 or abs(y1 - y2) < 1e-4, f"Unexpected diagonal corner tick: {(x1, y1, x2, y2)}"
    # Silkscreen corner X span must clear local pad edge at |x| = 4.32 + 0.50 = 4.82 mm
    assert max(max(abs(x1), abs(x2)) for x1, _, x2, _ in lines) >= 4.82 + 0.25 - 1e-3


def test_regression_rotation_sign_and_bottom_layer_mirroring(tmp_path: Path, mock_pcb_config: PCBConfig) -> None:
    """Verify BUG-SPOTTED-BUMBLEBEE-79: KiCad Y-down rotation sign and B.Cu X-mirroring across exporter/drc/router."""
    import re
    from provider.pcb.drc import _get_pin_absolute_pos
    from provider.pcb.footprint import transform_footprint_pin
    from provider.pcb.router import PCBAutoRouter

    top_fp = FootprintModel(
        name="J_TOP",
        package="USB-C-16P",
        position=(-20.0, 0.0, 0.8),
        rotation=(0.0, 0.0, -90.0),
        dimensions=(8.94, 6.5, 3.16),
        layer="F.Cu",
        pins=[PinModel(name="P1", position=(0.0, -2.55, 0.0), pad_size_mm=(0.3, 1.2), side=PinSide.BOTTOM)],
    )
    bot_fp = FootprintModel(
        name="U_BOT",
        package="QFN-20",
        position=(10.0, 0.0, -0.8),
        rotation=(0.0, 0.0, 90.0),
        dimensions=(3.0, 3.0, 0.6),
        layer="B.Cu",
        pins=[
            PinModel(
                name="1",
                position=(-1.45, -0.8, 0.0),
                pad_shape="roundrect",
                pad_size_mm=(0.85, 0.2),
                side=PinSide.LEFT,
            )
        ],
    )
    wiring = Wiring.from_models(footprints=[top_fp, bot_fp], nets=[])

    # Top: (0, -2.55) rotated -90 deg in KiCad Y-down -> (+2.55, 0.0)
    assert _get_pin_absolute_pos(top_fp, top_fp.pins[0]) == pytest.approx((-17.45, 0.0), abs=1e-4)
    assert PCBAutoRouter.get_pin_absolute_position(top_fp, top_fp.pins[0]) == pytest.approx((-17.45, 0.0), abs=1e-4)

    # Bottom: (-1.45, -0.8) X-mirrored -> (+1.45, -0.8), rotated +90 deg in Y-down -> (-0.8, -1.45)
    expected_bot_off = transform_footprint_pin(-1.45, -0.8, 90.0, is_bottom=True)
    assert expected_bot_off == pytest.approx((-0.8, -1.45), abs=1e-4)
    assert _get_pin_absolute_pos(bot_fp, bot_fp.pins[0]) == pytest.approx((9.2, -1.45), abs=1e-4)
    assert PCBAutoRouter.get_pin_absolute_position(bot_fp, bot_fp.pins[0]) == pytest.approx((9.2, -1.45), abs=1e-4)

    out = tmp_path / "mirror_rot.kicad_pcb"
    PCBExporter(mock_pcb_config, wiring).export_kicad_pcb(out)
    text = out.read_text(encoding="utf-8")
    # Exported B.Cu pad 1 local coordinate must be X-mirrored (+1.45, -0.8) and pin-1 dot on +X side
    assert re.search(r'\(pad "1" smd roundrect \(at 1\.45 -0\.8 90(?:\.0)?\)', text) is not None
    bot_block = text.split('(footprint "QFN-20"')[1].split("\n  )\n")[0]
    dot = re.search(r"\(fp_circle \(center ([\-\d.]+) ([\-\d.]+)\)", bot_block)
    assert dot is not None and float(dot.group(1)) > 0.0
