"""Behavioral regression tests for Carrier Board & Flex Tail Rev 4 audit remediation."""

from pathlib import Path

from provider import Mode
from projects.carrier_board.provider import CarrierBoardProvider
from provider.pcb.drc import PCBDesignRulesChecker
from provider.pcb.exporter import PCBExporter


def _wiring_maps():
    provider = CarrierBoardProvider()
    wiring = provider.wiring
    fps = {fp.name: fp for fp in wiring.footprints}
    nets = {n.name: set(n.pins) for n in wiring.nets}
    return provider, wiring, fps, nets


def test_rev4_u9_ft232rnq_qfn32_pinout() -> None:
    """Verify BUG-ANTENNAL-SPIDER-632: U9 matches authentic FT232RNQ QFN-32 pinout."""
    _, _, fps, nets = _wiring_maps()
    u9 = fps["U9"]
    assert u9.package == "QFN-32"
    assert u9.mpn == "FT232RNQ-REEL"
    assert ("U9", "1") in nets["3V3"]
    assert ("U9", "18") in nets["3V3"]
    assert ("U9", "19") in nets["VBUS"]
    assert ("U9", "2") in nets["UART0_TXD"]
    assert ("U9", "30") in nets["UART0_RXD"]
    assert ("U9", "8") in nets["UART0_RTS"]
    assert ("U9", "32") in nets["UART0_CTS"]
    assert ("U9", "14") in nets["USB_DP"]
    assert ("U9", "15") in nets["USB_DM"]
    assert ("U9", "16") in nets["FTDI_3V3"]
    assert ("U9", "21") in nets["FTDI_NRST"]
    assert ("U9", "22") in nets["FTDI_BOOT0"]
    assert {("U9", p) for p in ("4", "17", "20", "24", "26", "EP")}.issubset(nets["GND"])
    all_used_u9_pins = {pin for pins in nets.values() for comp, pin in pins if comp == "U9"}
    for nc_pin in ("5", "12", "13", "23", "25", "27", "28", "29"):
        assert nc_pin not in all_used_u9_pins, f"FT232RNQ NC/unused pin {nc_pin} must float"
    for obsolete_net in ("CBUS5", "CBUS6", "CBUS7"):
        assert obsolete_net not in nets


def test_rev4_bq25185_charger_u3_ldo_and_u7_fuel_gauge() -> None:
    """Verify BUG-HUNTER-LONGHORN-434: BQ25185DLHR power path, U3.4 NC, and U7.VDD on VBAT."""
    _, _, fps, nets = _wiring_maps()
    u12 = fps["U12"]
    assert u12.mpn == "BQ25185DLHR"
    assert u12.package == "WSON-10-DLH"
    assert ("U12", "1") in nets["VSYS"]
    assert ("U12", "2") in nets["VBAT"]
    assert ("U12", "3") in nets["CHG_STAT2"]
    assert {("U12", "4"), ("U12", "5"), ("U12", "EP")}.issubset(nets["GND"])
    assert ("U12", "6") in nets["CHG_TS_MR"] and ("R14", "1") in nets["CHG_TS_MR"]
    assert ("U12", "7") in nets["CHG_ILIM_VSET"] and ("R15", "1") in nets["CHG_ILIM_VSET"]
    assert ("U12", "8") in nets["CHG_ISET"] and ("R16", "1") in nets["CHG_ISET"]
    assert ("U12", "9") in nets["CHG_STAT1"]
    assert ("U12", "10") in nets["VBUS_CHG"]
    assert ("U3", "1") in nets["VSYS"] and ("U3", "3") in nets["VSYS"]
    assert ("U3", "5") in nets["3V3"]
    assert not any(("U3", "4") in pins for pins in nets.values()), "AP2112K-3.3 pin 4 (NC) must float"
    assert {("U7", "2"), ("U7", "3"), ("C22", "1")}.issubset(nets["VBAT"])
    assert {("U7", "5"), ("R17", "2")}.issubset(nets["FUEL_ALRT"])


def test_rev4_tps22918_load_switch_and_dynamic_speaker() -> None:
    """Verify BUG-FLEET-BLOWFLY-30 and BUG-HARVEST-GRUB-308: TPS22918DBVR, CDS-13138-SMT-TR, isolated AUDIO_EN."""
    _, _, fps, nets = _wiring_maps()
    u10 = fps["U10"]
    assert u10.mpn == "TPS22918DBVR"
    assert u10.package == "SOT-23-6"
    assert {("U10", "1"), ("U10", "2"), ("C23", "1")}.issubset(nets["PERIPH_3V3"])
    assert not any(("U10", "3") in pins for pins in nets.values()), "TPS22918 CT pin 3 must float"
    assert ("U10", "4") in nets["PERIPH_EN"]
    assert ("U10", "5") in nets["GND"]
    assert {("U10", "6"), ("C24", "1")}.issubset(nets["3V3"])

    u5 = fps["U5"]
    assert u5.mpn == "CDS-13138-SMT-TR"
    assert u5.package == "SPK-CDS-13138-SMT"
    assert {("U4", "OUTP"), ("U5", "1")} == nets["SPK_P"]
    assert {("U4", "OUTN"), ("U5", "2")} == nets["SPK_N"]
    assert nets["AUDIO_EN"] == {("U1", "L4"), ("U4", "SD_MODE")}


def test_rev4_mcxn947_power_boot_flexcomm_and_ble_migration() -> None:
    """Verify BUG-TARSIAL-SAWFLY-795 and BUG-HAIRY-TICK-347: MCXN947 rails, BOOT0, FC8 SPI, crossed BLE UART, NINA-B416."""
    _, _, fps, nets = _wiring_maps()
    expected_3v3 = {
        "G7",
        "H6",
        "H8",
        "K8",
        "L7",
        "G11",
        "H10",
        "H12",
        "N5",
        "P4",
        "K6",
        "P15",
        "R4",
        "R5",
        "R12",
        "T17",
    }
    expected_gnd = {
        "D6",
        "D9",
        "D12",
        "E5",
        "E13",
        "G2",
        "H5",
        "H9",
        "H13",
        "J4",
        "J8",
        "J10",
        "J14",
        "K9",
        "N13",
        "P12",
        "P14",
        "T16",
        "P6",
        "P7",
        "P9",
        "P16",
        "R6",
    }
    assert {("U1", b) for b in expected_3v3}.issubset(nets["3V3"])
    assert {("U1", b) for b in expected_gnd}.issubset(nets["GND"])
    assert {("U1", "K10"), ("U1", "L11"), ("C30", "1")} == nets["MCU_VDD_CORE"]
    assert {("U1", "N14"), ("C31", "1")} == nets["MCU_VDD_SYS"]
    assert {("U1", "R15"), ("R18", "1")} == nets["MCU_VDD_DCDC"]
    assert {("U1", "P17"), ("R19", "1")} == nets["MCU_DCDC_LX"]
    assert ("R6", "2") in nets["3V3"] and ("R6", "1") in nets["BOOT0"]
    assert {("JP3", "1"), ("R20", "2")} == nets["JP3_ISP_LIM"]
    assert ("R20", "1") in nets["GND"]
    assert ("U1", "K15") in nets["SPI0_CS_N"]
    assert ("U1", "J15") in nets["SPI0_MISO"]
    assert ("U1", "H17") in nets["SPI0_MOSI"]
    assert ("U1", "H15") in nets["SPI0_SCK"]
    assert {("U1", "P2"), ("U11", "RXD")} == nets["BLE_RX"]
    assert {("U1", "P1"), ("U11", "TXD")} == nets["BLE_TX"]
    assert {("U1", "T1"), ("U11", "CTS")} == nets["BLE_CTS"]
    assert {("U1", "U1"), ("U11", "RTS")} == nets["BLE_RTS"]
    assert ("J5", "10") in nets["NRST"]
    assert ("J5", "7") not in nets["GND"] and ("J5", "8") not in nets["GND"]
    assert fps["U11"].mpn == "NINA-B416-01B"
    assert {("C25", "1"), ("C26", "1")}.issubset(nets["3V3"])


def test_rev4_flex_tail_mirror_stiffener_and_drc() -> None:
    """Verify BUG-SPRINGING-DAMSELFLY-605: J4 X-mirrored tab, stiffener note, mirror_x sensors, and 0 DRC errors."""
    provider, wiring, fps, _ = _wiring_maps()
    j4 = fps["J4"]
    assert j4.package == "FPC-30P-0.5MM-TAB"
    j4_p1 = next(p for p in j4.pins if p.name in ("1", "GND"))
    assert j4_p1.position[0] > 0.0, "FPC-30P-0.5MM-TAB pin 1 must be mirrored to +X"
    ft = provider.flex_tail("flex_tail", None, Mode.DEFAULT)
    ft_cfg = ft.to_pcb_config()
    assert any("0.10mm PI" in st.text and "0.30mm" in st.text for st in ft_cfg.silkscreen_texts)
    interdigital = [s for s in ft_cfg.capacitive_sensors if s.shape == "interdigital"]
    assert len(interdigital) == 6 and all(s.mirror_x for s in interdigital)
    rep = PCBDesignRulesChecker(ft_cfg).check_all(wiring=wiring)
    assert rep.error_count == 0 and rep.warning_count == 0


def test_rev4_dfm_keepout_fiducials_paste_windowing_and_u8_ep(tmp_path: Path) -> None:
    """Verify BUG-CAMOUFLAGED-BUMBLEBEE-105 & BUG-STRIPED-DOBSONFLY-104: Rev 4 DFM invariants and KiCad export."""
    provider, wiring, _, _ = _wiring_maps()
    cb_cfg = provider.pcb_config
    assert cb_cfg.revision == "4.0"
    assert cb_cfg.design_rules.min_copper_edge_clearance_mm == 0.30
    assert cb_cfg.design_rules.min_hole_to_hole_mm == 0.20
    assert cb_cfg.design_rules.min_hole_clearance_mm == 0.15
    assert cb_cfg.design_rules.pad_to_mask_clearance_mm == 0.05

    # Inner copper regions exclude BLE antenna U-notch (-8.5..8.5, y <= -39.0)
    for region in cb_cfg.copper_regions:
        assert any(abs(x - (-8.5)) < 1e-3 and abs(y - (-39.0)) < 1e-3 for x, y in region.polygon_points_mm)
        assert any(abs(x - 8.5) < 1e-3 and abs(y - (-39.0)) < 1e-3 for x, y in region.polygon_points_mm)

    # Zero vias inside U8.EP (15.0+/-2.15, 4.0+/-1.7) and zero traces/vias inside BLE antenna keepout
    # (except U11.GND_12/14 escape stubs exiting straight north from y=-39.225 out of y<=-39.0)
    for via in cb_cfg.vias:
        vx, vy = via.position_mm
        assert not (12.85 <= vx <= 17.15 and 2.3 <= vy <= 5.7), f"Open via inside U8.EP at {via.position_mm}"
        assert not (-8.5 <= vx <= 8.5 and vy <= -39.0), f"Via inside BLE keepout at {via.position_mm}"
    for tr in cb_cfg.traces:
        if tr.net in ("GND", "3V3") and tr.layer == "F.Cu" and min(tr.start_mm[1], tr.end_mm[1]) >= -39.35:
            continue
        for px, py in (tr.start_mm, tr.end_mm):
            assert not (-8.5 <= px <= 8.5 and py <= -39.0), f"Trace endpoint inside BLE keepout: {tr}"

    # Export KiCad PCB and confirm optical fiducials & window-paned EP paste apertures
    pcb_path = tmp_path / "carrier_board_rev4.kicad_pcb"
    PCBExporter(cb_cfg, wiring).export_kicad_pcb(pcb_path)
    text = pcb_path.read_text(encoding="utf-8")
    for fid in ("FID1", "FID2", "FID3", "BFID1", "BFID2", "BFID3"):
        assert f'fp_text reference "{fid}"' in text or f'property "Reference" "{fid}"' in text, (
            f"Missing fiducial {fid} in exported KiCad PCB"
        )
    assert '(layers "F.Paste")' in text
    assert '(layers "B.Paste")' in text

    # Schematic DRC must pass 0/0
    sch_rep = PCBDesignRulesChecker(cb_cfg).check_schematic(wiring=wiring)
    assert len(sch_rep.errors) == 0 and len(sch_rep.warnings) == 0


def test_rev4_cat_fountain_pcb_wiring_and_schematic_metadata(tmp_path: Path) -> None:
    """Verify BUG-OBSIDIAN-TIGERBEETLE-134 and BUG-EMERALD-LOCUST-220."""
    from projects.cat_fountain.pcb import build_cat_fountain_wiring
    from provider.schematic_diagram import SchematicDiagram

    cf_wiring = build_cat_fountain_wiring()
    cf_nets = {n.name: set(n.pins) for n in cf_wiring.nets}
    assert ("current_monitor", "VCC") in cf_nets["vcc_logic"]
    assert ("fuel_gauge", "VIN") in cf_nets["vcc_bat"]
    assert ("pico", "GND_L") in cf_nets["gnd"]
    assert ("swd_adapter", "GND") in cf_nets["gnd"]
    assert "cm_jumper" not in cf_nets

    from unittest.mock import MagicMock

    provider, cb_wiring, _, _ = _wiring_maps()
    diag = SchematicDiagram(wiring=cb_wiring, pcb_config=provider.pcb_config)
    plans = diag._build_sheet_plans()
    mock_pdf = MagicMock()
    diag._render_pdf_schematic_sheet(mock_pdf, "carrier_board", plans[0], len(plans), cb_wiring.nets, 15, 28)
    fig = mock_pdf.savefig.call_args[0][0]
    rendered_text = "\n".join(t.get_text() for t in fig.axes[0].texts)
    assert "Status: REVIEW" in rendered_text
    assert "Status: APPROVED" not in rendered_text
    assert "Tool: hardware-pcb" in rendered_text
    assert "Tool: kicad-cli" not in rendered_text
