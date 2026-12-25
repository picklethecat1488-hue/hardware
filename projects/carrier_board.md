# Carrier Board

This project designs a modular hardware evaluation and sensor test board featuring a multi-layer rigid carrier PCB and a flexible tail PCB with mutual/self-capacitive proximity electrodes. The board is powered by the **NXP MCX N947** dual-core Arm Cortex-M33 microcontroller (`MCXN947VDF` in VFBGA-184), with high-speed dual-channel Octal/Quad FlexSPI storage (**Winbond W25N01GV** 1Gb SLC NAND), autonomous battery charging & power path management (**TI BQ24074**), precision fuel gauging (**ADI MAX17048**), constant-current logarithmic RGB LED indication (**TI LP5009**), high-speed USB-to-UART telemetry (**FTDI FT232RNQ**), multi-channel capacitive touch and proximity sensing (**Azoteq IQS7222A001QNR / IQS7211A**), and digital Class-D audio amplification (**ADI MAX98357A**).

The mechanical enclosure features an upper lid with an optical window for status LED viewing, an integrated battery retention mount cradle and pass-through cutout for battery connector J13, and a rigid lower housing featuring snap-in flared mounting posts, anti-skid rubber feet, separated SWD and USB-C cutouts with >=5mm solid wall barrier, 0.8mm corner fillets on all side cutouts, and peripheral access ports for I2C, I3C, and SPI. The carrier board reflects Revision 2.0 with the Antigravity silkscreen logo, component alignment markers, and optical fiducials.

![Carrier Board](carrier_board_schematic.svg)

*Carrier board top-level schematic and subassembly overview.*

## Build Files

After running `build.py`, you should see these files in your build output organized by subdirectories under the build folder:

- **build/svg/carrier_board/carrier_board_schematic.svg** - Complete carrier PCB schematic diagram with multi-sheet hierarchy.
- **build/svg/carrier_board/flex_tail_schematic.svg** - Flexible tail PCB schematic showing capacitive sensor electrodes and connector pinout.
- **build/svg/carrier_board/carrier_board_wiring_diagram.svg** - Top-down system wiring diagram illustrating inter-module power and bus connectivity.
- **build/pcb/carrier_board/carrier_board.kicad_pcb** - 6-layer impedance-matched rigid carrier board layout (Rev 2.0).
- **build/pcb/carrier_board/flex_tail.kicad_pcb** - 2-layer polyimide flexible tail PCB layout.
- **build/gerber/carrier_board/carrier_board/** - RS-274X Gerber manufacturing files, Excellon drill files, and IPC-D-356 netlists.
- **build/gerber/carrier_board/flex_tail/** - Gerber and NC drill manufacturing files for flexible PCB fabrication.
- **build/stl/carrier_board/carrier_enclosure.stl** - 3D printable protective enclosure shell for the carrier assembly.
- **build/urdf/carrier_board/product.urdf** - Full kinematic and simulation URDF model.

## Visualization & Simulation

To view the complete carrier board mechanical assembly in the 3D CAD viewer:
```bash
python tools/scope.py carrier_board/product
```

To visualize the routed carrier PCB with copper zones, silkscreen, and components:
```bash
python tools/scope.py carrier_board/carrier_board:pcb
```

To visualize the routed flexible tail with capacitive sensor pads:
```bash
python tools/scope.py carrier_board/flex_tail:pcb
```

To view the top-down 2D wiring layout:
```bash
python tools/scope.py carrier_board/carrier_board:diagram
```

## System Block Diagram

```mermaid
graph TD
    %% Power In & Charging
    USBC["USB-C Receptacle (J3)"] -->|VBUS: 5V| CHG["TI BQ24074 Charger (U3)"]
    BAT[("1S Li-Ion / LiPo Cell")] <-->|VBAT| CHG
    BAT <-->|Analog Sensing| FUEL["MAX17048 Fuel Gauge (U7)"]
    CHG -->|SYS_3V3 (Switched / Reg)| LDO["TPS7A0533 3.3V LDO"]
    
    %% Power Rails & Gating
    LDO -->|SYS_3V3 Always-On| MCU["NXP MCX N947 (U1, VFBGA-184)"]
    MCU -->|PWR_EN_AUDIO (L4)| Q2["Audio Load Switch (TPS22918)"]
    MCU -->|PWR_EN_SENSORS (L5)| Q3["Sensors Load Switch (TPS22918)"]
    MCU -->|PWR_EN_DEBUG (M4)| Q4["Debug Load Switch (TPS22918)"]
    
    Q2 -->|SW_3V3_AUDIO| AUDIO["MAX98357A Amp (U4) & SPK1"]
    Q3 -->|SW_3V3_SENSORS| TOUCH["Azoteq IQS7222A Touch (U2)"]
    Q4 -->|SW_3V3_DEBUG| FTDI["FT232RNQ USB-UART (U9)"]
    
    %% Microcontroller Busses
    MCU <-->|FlexSPI Dual Channel Port A: B17/D17/F17/J17/K17/M17| NAND["Winbond W25N01GV 1Gb NAND (U8)"]
    MCU <-->|FlexSPI Dual Channel Port B| JFLEX["Expansion Flash Header (J_FLEX)"]
    MCU <-->|Core I2C0 Bus: A10/B10| FUEL
    MCU <-->|Core I2C0 Bus: A10/B10| LED["TI LP5009 RGB Driver (U6)"]
    MCU <-->|Touch I2C1 Bus: C5/C6| TOUCH
    MCU <-->|Primary I3C0: A8/C8/B8| JI3C0["Primary I3C Header (J7)"]
    MCU <-->|Secondary I3C1: F4/F6/E4| JI3C1["Secondary I3C Header (J8)"]
    MCU <-->|Expansion I2C2: B1/A1| JI2C2["Expansion I2C Header (J6)"]
    MCU <-->|Expansion SPI0: T6/T7/R8/R9| JSPI0["Expansion SPI Header (J9)"]
    MCU <-->|Expansion UART1: A4/B3| JUART1["Expansion UART Header (J10)"]
    
    %% High-Speed Console & Debug
    USBC <-->|D+/D-| FTDI
    FTDI <-->|UART0 Console: B6/A6/F10/E10| MCU
    JSWD["10-Pin SWD Header (J5)"] <-->|SWD / Reset: A16/A17/B16/F3/C14| MCU
    
    %% Wakeup & Interrupts
    CHG -->|CHG_STAT: G5 (WUU0_IN15)| MCU
    CHG -->|CHG_PGOOD_WAKE: M10 (VBAT_WAKEUP)| MCU
    BLE["u-blox NINA-B312 BTLE (U11)"] <-->|UART1 1Mb/s: T1-T4| MCU
    TOUCH -->|CAP_INT: C4| MCU
```

## Bill of Materials (BOM)

| Designator | Component / Part | Description | Package / Footprint | Bus / Interface | Key Specifications |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`U1`** | **NXP MCX N947 (`MCXN947VDF`)** | Dual-core Arm Cortex-M33 MCU with eIQ Neutron NPU | VFBGA-184 ($11\times 11\text{ mm}$, $0.8\text{ mm}$ pitch) | Host Controller | 150 MHz, 2MB dual-bank Flash, 512KB SRAM, Dual FlexSPI, Dual I3C. Table 93 verified. |
| **`U8`** | **Winbond W25N01GVZEIG** | 1Gb (128MB) SLC Serial NAND Flash Memory | WSON-8 ($8\times 6\text{ mm}$) | FlexSPI Port A (`B17`, `D17`, `F17`, `J17`, `K17`, `M17`) | 104 MHz Quad-SPI, Dual-Channel SDR Overdrive mode ($C_L = 15\text{ pF}$, $1\text{ V/ns}$ slew rate). |
| **`U3`** | **TI BQ24074RGTR** | 1.5A Li-Ion Battery Charger with Dynamic Power Path | VQFN-16 ($3\times 3\text{ mm}$) | `/CHG` (`G5`), `/PGOOD` (`M10`) | Autonomous power routing, 4.2V charge voltage, input current limiting (100mA, 500mA, or resistor set). |
| **`U7`** | **ADI / Maxim MAX17048G+T10** | 1-Cell Li+ ModelGauge Fuel Gauge IC | TDFN-8 ($2\times 2\text{ mm}$) | Core `I2C0` (`0x36`) | Ultra-low $3\,\mu\text{A}$ operating current, state of charge (SoC) estimation, alert interrupt. |
| **`U6`** | **TI LP5009RUKR** | 9-Channel Constant-Current RGB LED Driver | WQFN-20 ($3\times 3\text{ mm}$) | Core `I2C0` (`0x14`) | Logarithmic dimming, auto-breathing animation engine, independent RGB color mixing. |
| **`U9`** | **FTDI FT232RNQ-REEL** | High-Speed USB 2.0 to UART Serial Bridge | QFN-32 ($5\times 5\text{ mm}$) | `FC1` UART0 (`B6`, `A6`, `F10`, `E10`) | Up to 3 Mbaud data rate, internal EEPROM, USB bus powered with reset & boot control GPIOs. |
| **`U2`** | **Azoteq IQS7222A (`IQS7222A001QNR`)** | ProxFusion Capacitive Touch & Proximity Controller | QFN-20 ($3\times 3\text{ mm}$, $0.4\text{ mm}$ pitch) | Touch `I2C1` (`0x44`), `CAP_INT` (`C4`)| Multi-channel ProxFusion engine driving 4 flex tail electrodes (3 mutual steps, 1 self-cap proximity) with dual internal LDOs (VREGD, VREGA). |
| **`U4`** | **ADI / Maxim MAX98357AETE+** | 3.2W Class-D Mono Audio Amplifier | TQFN-16 ($3\times 3\text{ mm}$) | `PDM0` Audio (`B14`, `A14`) | Integrated digital PCM/I2S/PDM input stage, filterless Class-D, 92% efficiency into $4\,\Omega$. |
| **`U5`** | **Piezo Sounder (PKM13EPYH4000)** | Surface-mount piezoelectric audio transducer | Custom Circular ($13\text{ mm}$ dia) | `PIEZO_PWM` (`D15`, `PWM0_X0`) | Resonant frequency 4.0 kHz, SPL $\ge 75\text{ dB}$, audible user feedback. |
| **`U11`** | **u-blox NINA-B312-02B (`NINA-B312`)** | Bluetooth Low Energy 5.0 Standalone Transceiver Module | MOD-BLE-PCB-ANT ($10\times 14\text{ mm}$) | High-speed 1Mb/s UART (`T1`..`T4`) | Integrated PCB antenna, cap-touch / proximity pairing trigger, status LED & buzzer signaling. |
| **`Q2`–`Q4`**| **TI TPS22918DBVR** | 5.5V, 2A Ultra-Low On-Resistance Power Switches | SOT-23-6 ($2.9\times 1.6\text{ mm}$) | `PWR_EN_AUDIO` (`L4`), `SENSORS` (`L5`), `DEBUG` (`M4`) | $R_{\text{ON}} = 52\text{ m}\Omega$, controlled rise time, active-high enable with 100k pull-up. |
| **`J3`** | **USB-C 16-Pin Receptacle** | USB Type-C 2.0 Power & Data Receptacle | USB-C Mid-Mount SMD | VBUS, GND, CC1/CC2, D+/D- | Edge-mounted (-X outward) with 5.1k pulldowns on CC pins. |
| **`J5`** | **JST-SH 10-Pin Micro-Header** | SWD Hardware Debug & Flash Programming Header | 1.0mm Pitch Side-Entry SMD | `SWD_CLK` (`A16`), `DIO` (`A17`), `SWO` (`B16`), `nRESET` (`F3`), `BOOT0` (`C14`) | Compact debug interface for J-Link, MCU-Link, or CMSIS-DAP probes. |
| **`J15`** | **10-Pin SWD Recovery Header (DNP)** | BTLE (U11) SWD Hardware Recovery & Programming Micro-Header | 1.27mm Pitch 2x5 Through-Hole (`pin_header_2x5_1.27mm`) | `SWDCLK`, `SWDIO`, `RESET_N`, `VCC_NINA`, `GND` | Unpopulated (DNP) factory recovery header for u-blox NINA-B312 firmware reprogramming. |
| **`SW1`** | **MCU Reset Switch** | Hardware tactile reset push-button switch | SMD Pushbutton (`SW_PUSH_SMD`) | `nRESET` (`F3`) | Manual hardware reset button for MCU. |
| **`SW2`** | **BLE Reset Switch** | Hardware tactile reset push-button switch | SMD Pushbutton (`SW_PUSH_SMD`) | `RESET_N` (U11 Pin 19) | Manual hardware reset button for u-blox NINA-B312 BLE module. |
| **`J7`, `J8`**| **JST-SH 5-Pin Micro-Headers** | Primary (`I3C0`) and Secondary (`I3C1`) I3C Headers | 1.0mm Pitch Side-Entry SMD | `I3C0` (`A8`, `C8`, `B8`), `I3C1` (`F4`, `F6`, `E4`) | High-speed MIPI I3C evaluation interface operating up to 12.5 Mbps. |
| **`J6`** | **JST-SH 4-Pin Micro-Header** | Expansion I2C Bus Header | 1.0mm Pitch Side-Entry SMD | `I2C2` (`B1`, `A1`) | External sensor expansion I2C with 3.3V and GND. |
| **`J9`** | **JST-PH 7-Pin Header (`B7B-PH-K-S`)** | Expansion SPI Bus Header | 2.0mm Pitch Thru-Hole (`JST-PH-7P`) | `SPI0` (`T6`, `T7`, `R8`, `R9`) | 4-wire SPI peripheral bus (SCK, MOSI, MISO, CS#) with 3.3V, interrupt, and dedicated GND. |
| **`J10`** | **JST-PH 7-Pin Header (`B7B-PH-K-S`)** | Expansion UART / Control Bus Header | 2.0mm Pitch Thru-Hole (`JST-PH-7P`) | FTDI auxiliary signals (`DSR_N`, `DCD_N`, `CBUS4`, `CBUS2`, `DTR_N`), `PERIPH_3V3`, `GND` | Dedicated asynchronous serial control link with 3.3V peripheral power and dedicated GND. |
| **`J14`** | **10-Pin GPIO & Modem Breakout Header** | General-Purpose GPIO & FTDI Breakout Header | 2.54mm Pitch Thru-Hole (`pin_header_1x10`) | `GPIO0`..`GPIO3`, `3V3`, `GND`, `CBUS3/5/6/7` | 4 digital GPIOs, 4 FTDI CBUS control pins, 3.3V power, and dedicated GND. |
| **`J16`** | **NFC Antenna Header** | 2-Pin Breakout Header for External NFC Antenna | 2.54mm Pitch Thru-Hole (`pin_header_1x2`) | `NFC1`, `NFC2` | Connects external 13.56 MHz flexible NFC antenna (Molex 146236-0001). |
| **`C18`, `C19`**| **Murata GRM1555C1H301JA01D** | NFC 13.56MHz Antenna Tuning Shunt Capacitors | 0402 SMD ($1.0\times 0.5\text{ mm}$) | `NFC1`, `NFC2` to `GND` | Symmetrical 300 pF C0G/NP0 50V shunt tuning capacitors; vertically stacked at $(7.0, -35.2)$ and $(7.0, -37.3)$ clear of U11 silkscreen border. |
| **`J13`** | **JST-PH 2-Pin Connector (`B2B-PH-K-S`)** | 1S Li-Ion / LiPo Battery Power Input Connector (top-entry) | 2.0mm Pitch Thru-Hole (`JST-PH-2P`) | `VBAT`, `GND` | Direct connection for 3.7V Li-Ion battery pack with polarized mating shroud (replaces side-entry `S2B-PH-K-S` to clear `C8`). |
| **`BAT1`** | **PKCELL LP352438 (Recommended Battery)** | 1S 3.7V 350mAh LiPo Rechargeable Pouch Cell | $3.5\times 24\times 38\text{ mm}$ Pouch | `VBAT`, `GND` via J13 | Integrated PCM protection circuit module; pre-terminated with polarized JST-PH 2-pin connector; fits top lid cradle. |
| **`TP1`** | **Test Point (GND)** | Ground probe through-hole test point | 1.4mm Pad / 0.8mm Drill | `GND` | Located at `(-18.0, -22.0)`. |
| **`TP2`..`TP4`** | **Test Points (Power)** | Power rail through-hole test points | 1.4mm Pad / 0.8mm Drill | `VBAT`, `VBUS`, `3V3` | 4mm pitch at `(-18.0, -26.0)`, `(-14.0, -26.0)`, `(-10.0, -26.0)`. |
| **`TP5`..`TP8`** | **Test Points (BTLE)** | BTLE high-speed 1Mb/s UART test points | 1.4mm Pad / 0.8mm Drill | `BLE_RTS`, `BLE_RX`, `BLE_TX`, `BLE_CTS` | 4mm pitch at `(-14.0, -22.0)`, `(-10.0, -22.0)`, `(-6.0, -22.0)`, `(-2.0, -22.0)`. |
| **`TP9`..`TP10`**| **Test Points (I2C)** | Capacitive touch I2C bus test points | 1.4mm Pad / 0.8mm Drill | `I2C_SDA`, `I2C_SCL` | 4mm pitch at `(14.0, -4.0)`, `(18.0, -4.0)` on bottom layer B.Cu. |
| **`TP11`..`TP14`**| **Test Points (Reserved)** | Unpopulated reserve test points (formerly MIPI D-PHY, removed in BUG-146) | 1.4mm Pad / 0.8mm Drill | Unconnected / Reserved | 4mm pitch at `(-14.0, 22.0)`, `(-10.0, 22.0)`, `(-6.0, 22.0)`, `(-2.0, 22.0)`. |

## Technical Integration Notes

1. **Host Microcontroller Architecture (`BUG-058`, `BUG-067`)**:
   * Dual-core Arm Cortex-M33 (Core 0: 150 MHz primary application core with DSP/FPU and eIQ Neutron NPU; Core 1: 150 MHz real-time sensor fusion & DSP coprocessor).
   * 2MB Dual-Bank Flash allows zero-downtime background firmware updates.
   * 512KB SRAM with ECC protection.
2. **Audio Subsystem Integration (`BUG-053`)**:
   * Digital PDM microphone/audio stream is generated via Flexcomm 7 (`FC7_P0` = `G1` PDM_DAT, `FC7_P1` = `G2` PDM_CLK) and routed to the MAX98357A amplifier.
   * The PKM13EPYH4000 piezo sounder connects directly to `SPK_P` and `SPK_N` differential outputs for high-volume audible signaling.
3. **RGB Indication Subsystem (`BUG-054`)**:
   * TI LP5009 drives a high-brightness RGB LED via constant-current sink outputs with logarithmic brightness curve adjustments and autonomous color fade loops, offloading the MCU.
4. **Autonomous Battery Management & Recommended Battery Model (`BUG-054`, `BUG-070`, `BUG-112`)**:
   * TI BQ24074 dynamically routes power from USB-C ($5\text{V}$) to system load while concurrently charging the 1S Li-Ion/LiPo battery at up to $1.5\text{ A}$.
   * Dynamic Power Path Management (DPPM) automatically reduces battery charge current if system load increases, preventing brownouts.
   * MAX17048 ModelGauge fuel gauge communicates over Core I2C0 (`0x36`) to report precise battery cell voltage, State of Charge (SoC), and time-to-empty without requiring sense resistor calibration.
   * **Recommended Battery Model**: **PKCELL LP352438** (1S 3.7V 350 mAh / 1.30 Wh LiPo pouch cell, nominal dimensions $3.5\times 24.0\times 38.0\text{ mm}$). Designed specifically to nest flush inside the enclosure lid's retention cradle ($24.0\times 38.0\times 3.5\text{ mm}$ cavity) with flying leads connecting through the lid cutout to J13. Includes integrated Protection Circuit Module (PCM) guarding against overcharge ($>4.28\text{ V}$), over-discharge ($<3.0\text{ V}$), and overcurrent ($>2.0\text{ A}$).
5. **High-Speed Dual-Channel FlexSPI Design (`BUG-062`)**:
   * **Channel A (Internal NAND)**: Connected to Winbond W25N01GV on Port 3 balls `B17` (SS0), `K17` (SCK), `J17` (IO0), `D17` (IO1), `F17` (IO2), and `M17` (IO3).
   * **Channel B (Expansion)**: Routed to `J_FLEX` header on Port 2 balls `H3` (SS0), `J3` (SCLK), `K3` (DATA0), `K1` (DATA1), `K2` (DATA2), `L2` (DATA3), and `H1` (DQS).
   * **Timing Specifications**: Designed for $100\text{ MHz}$ SDR Overdrive mode with calibrated capacitive load $C_L \le 15\text{ pF}$ and maximum slew rate $1.0\text{ V/ns}$. Trace lengths are matched within $\pm 0.5\text{ mm}$ with $50\,\Omega$ single-ended impedance.
6. **Switched Power Rails & Load Switch Gating (`BUG-060`)**:
   * Three dedicated TPS22918 load switches (`Q2`, `Q3`, `Q4`) isolate high-quiescent subsystems during sleep:
     - `PWR_EN_AUDIO` (`L4`): Controls power to MAX98357A amplifier ($I_Q = 2.4\text{ mA}$ active $\to 0.01\,\mu\text{A}$ off).
     - `PWR_EN_SENSORS` (`L5`): Controls power to Azoteq IQS7222A touch controller and external sensor headers.
     - `PWR_EN_DEBUG` (`M4`): Controls power to FT232RNQ bridge, eliminating parasitic leakage back-feeding into the MCU when USB is unpowered.
   * All load switch enable pins are equipped with 100k pull-ups to guarantee default-ON state during development and initial boot.
7. **Mechanical Enclosure & Assembly Features (`BUG-085`, `BUG-090`, `BUG-092`, `BUG-110`, `BUG-113`)**:
   * Lower enclosure features integral mounting posts with flared retention snap-heads replacing loose screws.
   * Upper enclosure lid incorporates an internal battery retention cradle ($24\times 38\times 3.5\text{ mm}$) and pass-through cutout for J13.
   * Side cutouts (USB-C, SWD, expansion) are radiused with 0.8mm corner fillets to avoid stress concentrations, with separate non-overlapping cutouts and solid wall separation between all expansion ports.
   * Expansion headers J9 and J10 use polarized 6-pin JST-PH connectors (`B6B-PH-K-S`) for easy insertion and keyed polarization.
   * Carrier board top layer features the prominent Antigravity logo in silkscreen.
8. **BTLE Wireless Subsystem (`U11`) & NFC Interface (`BUG-214`, `BUG-222`, `BUG-231`, `BUG-250`, `BUG-251`)**:
   * u-blox NINA-B312 Bluetooth 5.0 Low Energy standalone pre-flashed module (`NINA-B312-02B`) with integrated PCB antenna replaces the legacy PCIe/M.2 connector.
   * Interfaces with MCU via dedicated high-speed UART (`BLE_TX`, `BLE_RX`, `BLE_RTS`, `BLE_CTS`) with hardware flow control and low-power wakeup interrupts (`BLE_WAKE_N`).
   * Equipped with SWD recovery header `J15` (1.27mm pitch 2x5 DNP header) and manual tactile reset push-button switch `SW2`.
   * Native nRF52840 NFC-A tag interface (`NFC1`, `NFC2`) is routed through dual 300 pF shunt tuning capacitors (`C18`, `C19`, vertically stacked at $X = 7.0\text{ mm}$ outside U11 silkscreen border) to header `J16`. Recommended mating NFC antenna: **Molex 146236-0001** (13.56 MHz flexible NFC antenna with adhesive backing, $15.0 \times 25.0\text{ mm}$, pre-matched for 15 pF / 300 pF tuning).
   * RF keepout zone is preserved on all copper layers directly below the antenna structure to ensure omnidirectional radiation and maximum RF link budget.
9. **Capacitive Touch Sensing & Auxiliary Channel Routing**:
   * Azoteq IQS7222A ProxFusion controller drives the 5-button slider and proximity sensing electrodes via `J2` / `J4` (`CR0`..`CR7`).
   * The 9th sensing channel (`CT8`) is routed from `U2` pin 12 to `J2` pin 9 (`CAP_CT8`) to support optional future revisions to the flex ribbon without modifying the baseline flex connector.

## Assembly & SMT Manufacturing Guidelines

* Placement Topology: Double-sided SMT assembly
  * Primary Top Side (F.Cu): MCU (U1), BLE module (U11), Charger (U3), USB-C (J3), FPC (J2), Passives
  * Secondary Bottom Side (B.Cu): Cap touch controller (U2), decoupling passives
* Solder Paste and Stencil:
  * Alloy: Lead-free SAC305 (Sn96.5 / Ag3.0 / Cu0.5), RoHS 3 compliant
  * Powder size: Type 4 or Type 5 mesh suitable for 0.4mm BGA pads
  * Stencil foil: 0.10 mm (4.0 mil) laser-cut electro-polished stainless steel with nano-coating
* Reflow Thermal Profile:
  * Peak reflow temperature: 240 deg C to 245 deg C (Max 250 deg C)
  * Time above liquidus (217 deg C): 60 to 90 seconds
* Post-Reflow Inspection:
  * 100% 3D Automated Optical Inspection (AOI) for all SMT chips
  * 100% Automated X-ray Inspection (AXI) for BGA balls on U1 and QFN thermal ground pads on U2, U3, U4, U9

## Battery Life Estimation

Operating on the recommended **PKCELL LP352438 3.7V LiPo pouch cell (350 mAh / 1.30 Wh)** fitted inside the lid cradle, the system implements aggressive power gating across three distinct operating tiers (an external 18650 3000 mAh cell may also be connected via J13 for extended multi-month deployments):

### Power Consumption Breakdown

| Subsystem State | Active Components | Current Draw (at 3.7V) | Power Draw | Daily Duty Cycle |
| :--- | :--- | :--- | :--- | :--- |
| **Active Mode** (Processing, NAND R/W, Audio, Telemetry) | MCU active @ 150MHz, NAND R/W active, MAX98357A audio driving speaker, FT232RNQ active, RGB LED on | **~65 mA** | 240 mW | **2.0%** (28.8 mins/day) |
| **Sleep Mode** (Active Processing, Audio Disabled, Touch Low-Power) | MCU active @ 150MHz, NAND/FT232RNQ active, audio amplifier disabled (Q2 off), IQS7222A in low-power ProxFusion mode | **~35 mA** | 130 mW | **3.0%** (43.2 mins/day) |
| **Standby Mode** (Deep Sleep, Touch & Sensor Monitoring, PERIPH_3V3 Enabled) | MCU Deep Sleep (SRAM retained, RTC running), IQS7222A in Low-Power ProxFusion scan mode, PERIPH_3V3 buck regulator enabled with external peripherals in low-power idle (~150 µA), Q2/Q4 off | **~220 µA** | 0.81 mW | **95.0%** (idle evaluation monitoring) |
| **Deep Power Down** (Storage / Shipping / Off) | MCU Deep Power Down ($2.5\,\mu\text{A}$), BQ24074 in battery standby ($1.5\,\mu\text{A}$), MAX17048 ($3\,\mu\text{A}$), All load switches off | **~7.0 µA** | 0.026 mW | **Storage mode** (exited via USB plug-in or BTLE/button wake) |

### Calculations
* **Average Daily Operating Current**:
  $$I_{\text{avg}} = (I_{\text{active}} \times 0.02) + (I_{\text{sleep}} \times 0.03) + (I_{\text{standby}} \times 0.95) = (65\text{ mA} \times 0.02) + (35\text{ mA} \times 0.03) + (0.22\text{ mA} \times 0.95) = 1.30\text{ mA} + 1.05\text{ mA} + 0.209\text{ mA} = 2.559\text{ mA}$$
* **Estimated Runtime with Recommended PKCELL LP352438 (350 mAh)**:
  $$\text{Runtime} = \frac{350\text{ mAh}}{2.559\text{ mA}} \approx 137\text{ hours} \approx \mathbf{5.7\text{ days}}$$
* **Shelf Life in Deep Power Down with PKCELL LP352438 (350 mAh)**:
  $$\text{Shelf Life} = \frac{350\text{ mAh}}{0.007\text{ mA}} \approx 50000\text{ hours} \approx \mathbf{5.7\text{ years (limited by self-discharge)}}$$
* **Extended Deployment with External 18650 Cell (3000 mAh)**:
  $$\text{Runtime} = \frac{3000\text{ mAh}}{2.559\text{ mA}} \approx 1172\text{ hours} \approx \mathbf{48.8\text{ days}}$$
