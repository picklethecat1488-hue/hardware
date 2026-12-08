# Cat Fountain

This project designs a custom 3D-printable automatic pet cat water fountain. It features a bottom water bowl, a mechanical water spout, a vertical delivery tube, and a spout nozzle at the top to create a gentle flowing stream of water for cats. The complete design will incorporate an upper drinking level and enclosed 2L water storage tank, as well as a compartment for the motor controller.

The design utilizes precise build123d joint placement to ensure alignment of the impeller on the central shaft pin, and rigid mounting sockets for the water tube and spout nozzle.

![Diagram](cat_fountain_diagram.svg)

*Exploded assembly diagram.*

## Build Files

After running `build.py`, you should see these files in your build output organized by subdirectories under the build folder:

- **build/svg/cat_fountain/cat_fountain_diagram.svg** - An exploded assembly diagram of the cat fountain.
- **build/svg/cat_fountain/cat_fountain_wiring_diagram.svg** - A detailed 2D wiring diagram showing schematic connections and orthogonal routing.
- **build/stl/cat_fountain/bowl.stl** / **impeller.stl** / etc. - The 3D printable STL files (in standard millimeters scale).
- **build/obj/cat_fountain/bowl.obj** / **impeller.obj** / etc. - The 3D visual OBJ files (in standard meters scale).
- **build/urdf/cat_fountain/product.urdf** - The URDF definition file for visualization/simulation.

## Visualization & Simulation

To view the cat fountain assembly in the CAD viewer:
```bash
python tools/scope.py cat_fountain/product
```

To run the physics simulation of the cat fountain:
```bash
python tools/scope.py cat_fountain/product:simulate
```

## System Block Diagram

```mermaid
graph TD
    %% Power Subsystem
    USBC["USB-C Charger Port"] -->|5V Power In| BQ["BQ25185 Charger & Boost"]
    BAT[("3.7V 1S LiPo / 18650 Battery")] <-->|JST-PH Cell Connection| MAX["MAX17048 Fuel Gauge"]
    MAX -->|Jumpered Cell Connection| BQ
    
    %% Power Distribution
    BQ -->|5V System Power| PICO["Raspberry Pi Pico W"]
    BQ -->|5V Motor Power| INA["INA219 Current Sensor"]
    INA -->|Monitored Power| DRV["TMC6300 Motor Driver"]
    
    %% I2C Bus Connections
    PICO -->|I2C0 Host Bus| I2CBus{I2C0 Bus: GP12/GP13}
    I2CBus <--> MAX
    I2CBus <--> INA
    I2CBus <--> TOF1["VL53L0X ToF (North)"]
    I2CBus <--> TOF2["VL53L0X ToF (East)"]
    I2CBus <--> TOF3["VL53L0X ToF (West)"]
    
    %% Control & Debug Lines
    SWD["Treedix JTAG/SWD Adapter"] <-->|3-Pin SWD: SWDIO/SWCLK/GND| PICO
    PICO -->|GP4: XSHUT| TOF1
    PICO -->|GP5: XSHUT| TOF2
    PICO -->|GP6: XSHUT| TOF3
    TOF1 -->|GP7: INT| PICO
    TOF2 -->|GP9: INT| PICO
    TOF3 -->|GP10: INT| PICO
    MAX -->|GP14: ALRT| PICO
    PICO -->|GP16, GP17, GP18, GP19, GP20, GP21: 6-PWM Control| DRV
    PICO -->|GP22: DIAG| DRV
    SENS["FORIOT A3144 Hall Sensor Module"] -->|GP26: SPEED_SENSE| PICO
    PICO -->|GP11: PIO/WS2812| LED["RGB NeoPixel LED"]
    
    %% Output & Magnetic Coupling
    DRV -->|Driven Power: U/V/W| MOTOR["BetaFPV 1102 BLDC Motor"]
    MOTOR -->|3x N52 Magnets Across 2.0mm Bowl Floor| IMP["Submerged Impeller on Full-Ceramic 692/MR62 ZrO2 Bearings"]
```

## Bill of Materials (BOM)

To build the cat fountain with I2C0 telemetry/sensor monitoring, 6-PWM PIO brushless pump commutation, SWD hardware debugging, and a submerged non-magnetic full-ceramic ball-bearing impeller mount, use the components below.

![Wiring Diagram](cat_fountain_wiring_diagram.svg)

*Wiring diagram showing component interconnections.*

| Component | Recommended Part | Description | I2C Address (Hex) | Key Features |
| :--- | :--- | :--- | :--- | :--- |
| **Microcontroller Board** | **Raspberry Pi Pico W (RP2040)** | Main controller running bare-metal Rust (`no_std`, Embassy dual-core async runtime: Core 0 system/sensors/telemetry + Core 1 PIO 6-PWM BLDC commutation & Hall RPM servo). | *Host Controller* | Dual ARM Cortex-M0+ (`125 MHz`), 2 MB QSPI NOR flash, hardware I2C0 (`GP12` SDA / `GP13` SCL @ `400 kHz`), PIO state machines. Press-fits onto 4 flared posts. |
| **SWD Debug Adapter** | **Treedix JTAG/SWD Adapter Breakout Board** | Compact `2x5`-pin (`1.27 mm` Cortex Debug) to `2.54 mm` / 3-pin SWD pitch-conversion breakout (`19.1 mm x 13.7 mm`) for `probe-rs` flashing and RTT logging. | *N/A (SWDIO / SWCLK / GND)* | Snaps toollessly into the `"SWD"` 4-wall axial snap-fit socket in the dry compartment. |
| **IR Proximity Sensors (Qty: 3)** | **Adafruit VL53L0X Time-of-Flight (ToF)** | Long-range laser distance sensors for cat approach and 2-finger gesture detection in North, East, and West ports. | `0x29` (default)<br>*Re-addressed to `0x30`, `0x31`, `0x32` at boot* | Measures precise distances up to 2 m, unaffected by ambient light. Uses `XSHUT` (`GP4`, `GP5`, `GP6`) and `INT` (`GP7`, `GP9`, `GP10`); press-fits onto 4 flared posts per port. |
| **RGB LED Indicator** | **Standard RGB NeoPixel (WS2812B / SK6812)** | High-brightness status LED indicating battery SoC, sleep/active state, and `TMC6300` over-temperature alerts. | *N/A (Driven via PIO GP11)* | Addressable RGB LED driven directly from RP2040 PIO behind the translucent push-fit `led_cover` diffuser. |
| **USB-C Charger & Boost** | **Adafruit BQ25185 Charger & Boost (PID 6106)** | USB-C power-path linear charger and 5V boost converter supplying `VSYS` and the motor power rail. | *N/A (Standalone)* | Standalone charger/power-path IC; `S1` (`FAULT`) & `S2` (`CHG`) left disconnected. Secured with `4x M2 x 4–5 mm` screws against USB-C insertion load. |
| **Battery Fuel Gauge** | **Adafruit MAX17048 LiPo Fuel Gauge (PID 5580)** | I2C battery fuel gauge tracking cell voltage (`mV`) and state of charge (`%`) with hardware low-battery interrupt. | `0x36` | Battery plugs directly into MAX17048 JST-PH, jumpered to BQ25185 `BAT+/BAT-`. Active-low `ALRT` wired to `GP14`; press-fits onto 2 flared posts + 2 support bosses. |
| **Battery** | **3.7V 1S LiPo Pouch or 18650 Li-ion Cell (2000–3500 mAh, JST-PH 2-Pin)** | Rechargeable 3.7V single-cell lithium battery (e.g., Adafruit `2500 mAh` LiPo pouch `25 x 35 x 6 mm` or protected `3000+ mAh` 18650 cell). | *N/A (Analog)* | Fits inside the dry compartment battery zone and supplies high-current supplement pulses alongside USB/5V power. |
| **I2C Current & Power Sensor** | [Adafruit INA219 High-Side Current Sensor (PID 904)](https://www.adafruit.com/product/904) | High-side bus voltage, current, and power monitor measuring live motor torque (`mA` -> `uN*m`) and electrical power (`mW`). | `0x40` | Measures up to `3.2 A` (`0.1 Ohm` shunt) for `20 Hz` closed-loop current regulation, dry-run detection, and predictive `TMC6300` thermal modeling. Press-fits onto 2 flared posts + 2 bosses. |
| **BLDC Motor Driver** | **SparkFun TMC6300 Breakout (ROB-21867)** | Low-voltage 3-phase BLDC MOSFET bridge driver (`2.0–11 V`, up to `2 A` RMS) with hardware over-temp/short `DIAG` output. | *N/A (6-PWM GP16..GP21, DIAG GP22)* | Compact `20.32 mm x 15.24 mm` (`0.80" x 0.60"`) hole-less PCB; snaps toollessly into the `"TMC6300"` 4-wall axial snap-fit socket. |
| **BLDC Motor (15W)** | **BetaFPV / LAVA 1102 (18000KV) Brushless Motor** | Ultra-lightweight 1S 12-pole (`6`-pole-pair, `0.5 Ohm`) outer-runner BLDC motor driving the dry-side `drive_hub`. | *N/A (Driven by TMC6300 U/V/W)* | `13.8–15.2 mm` bell OD, `1.5 mm` shaft, `2.9 g`; mounts to `motor_hub` via `3x M1.4 x 4 mm` screws on a `6.6 mm` BCD. |
| **Coupling Magnets (Qty: 6)** | **6 mm x 3 mm N52 Neodymium Disc Magnets** | Rare-earth permanent magnets coupling the dry `drive_hub` to the wet `impeller` across the `2.0 mm` bowl floor. | *N/A (Magnetic)* | `3` magnets on `drive_hub` and `3` on `impeller` (`R = 9.0 mm` pitch circle, `120 deg` spacing) for contactless 3-pulse/rev rotation and Hall sensing. |
| **Hall Speed Sensor** | [FORIOT A3144 Hall Effect Sensor Module](https://www.amazon.com/FORIOT-Effect-Sensor-3144E-A3144/dp/B0H69BSJ4Z) | Contactless magnetic RPM sensor (`LM393` comparator + `A3144` Hall element) detecting the `3` rotating `drive_hub` magnets (`3 pulses/rev`). | *N/A (Digital output on GP26)* | Press-fits onto `2` flared posts on the `motor_hub` forward tongue; bent `TO-92` element aligns directly with the `R = 9.0 mm` magnet pitch circle. |
| **Impeller Submerged Ball Bearings (Qty: 1–2)** | **Full-Ceramic ZrO2 Open Miniature Ball Bearing — `692` (`2 x 6 x 3.0 mm`) or `MR62` (`2 x 6 x 2.5 mm`), PTFE/PEEK Cage, Dry (Grease-Free)** | Non-magnetic, corrosion-proof, drinking-water-safe radial/thrust ball bearing(s) mounting the wet `impeller` onto the bowl's existing `Dia 2.0 mm` static guide post (e.g., **VXB `FULL-692-CERAMIC-ZR02`**, **Ortech `MR62-ZrO2`**, or **Boca `692-TP/C3 Z/S #5 LD`**). | *N/A (Submerged Mechanical)* | **100% non-magnetic (`mu_r = 1.0`)** so adjacent N52 magnets exert zero raceway pull/cogging (unlike ferromagnetic `440C` stainless); **open & ungreased** for zero grease leaching into pet water; `2.0 mm` ID slips onto existing `Dia 2.0 mm` bowl post while `Dia 4.7–6.0 mm` outer ring clears the `Dia 4.0 mm` bowl post shoulder without rubbing. |
| **Dry-Side Shaft Thrust Washer** | **PTFE (Teflon) / POM Thrust Washer (`1.5 mm ID x 3.0 mm OD x 0.8 mm`)** | Low-friction dry-side thrust spacer centered around the `1.5 mm` motor shaft collar (`R <= 1.5 mm`) between `drive_hub` and motor bell. | *N/A (Dry Mechanical)* | Concentrating dry-side axial magnetic preload at `R <= 1.5 mm` reduces dry-side collar friction torque by `> 90%` ($T_f \propto R$). |

### Technical Integration Notes

1. **Handling Multiple Proximity Sensors**:
   Since all three `VL53L0X` sensors share the same default I2C address (`0x29`), connect each sensor's `XSHUT` pin to its dedicated RP2040 GPIO (`GP4` North, `GP5` East, `GP6` West). At boot, `Board::init()` pulls all `XSHUT` pins LOW, then enables them sequentially to assign unique runtime I2C0 addresses (`0x30`, `0x31`, `0x32`).
2. **I2C0 Bus Voltage & Pull-Ups**:
   The Raspberry Pi Pico W operates at `3.3V` logic (`I2C0` on `GP12` SDA / `GP13` SCL at `400 kHz`). Ensure all breakouts are powered from `3V3` (with `INA219` monitoring the `5V` `SYS` motor supply high-side). The Adafruit breakouts include onboard I2C pull-ups.
3. **Motor Speed, 6-PWM PIO Commutation & Thermal/Stall Protection**:
   * The `TMC6300` brushless motor driver is driven via 6-PWM phase control on `GP16` (`UH`), `GP17` (`UL`), `GP18` (`VH`), `GP19` (`VL`), `GP20` (`WH`), and `GP21` (`WL`), with `GP22` monitoring the active-high hardware fault output (`DIAG`). High-side PWM chopping runs on RP2040 PIO0 (`on_count <= 14` = `<= 800 ns < 1.0 us` short-to-ground blanking limit with monotonic Vernier `(on, off)` duty steps), while `MotorController` executes dedicated sub-millisecond commutation (`80..2,500 RPM`) on **Core 1** without `SHARED_I2C` blocking. The breakout's `SEN` pin is left disconnected from the MCU because motor current is sampled at `20 Hz` by the `INA219`. Pump speed scales dynamically to drive the magnetically coupled 3-blade centrifugal volute pump when a cat approaches.
   * **Water Level / Refill Detection, Predictive Thermal Lockout & Hall Servo**: The `INA219` measures live bus voltage and current over I2C0, feeding both closed-loop duty regulation and a calibrated two-node electro-thermal observer (`DriverThermalModel`) that proactively locks out the motor at `125.0 C` (blinking the NeoPixel orange) strictly before the `TMC6300` hardware `150 C` `DIAG` latch trips. Real-time impeller speed feedback (`3 pulses/rev`) is provided by the **FORIOT A3144 Hall Effect Sensor Module** on `GP26`.
4. **Debug SWD & UART Pins**:
   * **SWD Debugging (`Treedix JTAG/SWD Adapter`)**: The 3-pin debug header on the Pico W (`SWCLK`, `GND`, `SWDIO`) routes through the snap-mounted **Treedix JTAG/SWD Adapter Breakout Board** (`2x5`-pin `1.27 mm` header) for live `probe-rs` flashing and dual-channel RTT (`defmt` telemetry + interactive `cli` shell).
   * **UART Console**: `GP0` (`TX`) and `GP1` (`RX`) remain reserved for `UART0` diagnostics.
5. **Passive Battery Temperature Monitoring**:
   * The Adafruit `BQ25185` operates as a standalone charger (`!CE` tied to `GND`). Cut the `TH` trace jumper on the rear of the breakout and wire a `10 kOhm` NTC thermistor (bonded to the battery cell) between `TH` and `GND` for hardware charge-temperature cutoff.
   * The RP2040 monitors internal compartment temperature via its on-die ADC temperature sensor and `MAX17048` / thermal controller tasks, shutting down the pump if compartment temperature exceeds `45 C`.
6. **Fuel Gauge Alert Interrupt**:
   * The active-low `ALRT` pin of the `MAX17048` is wired to `GP14` with an internal pull-up so low-battery events wake the controller asynchronously without polling.
7. **Battery and Charger Power Pathing**:
   * `S1` and `S2` on the `BQ25185` are left unconnected; charging/discharging trends and SoC are read from `MAX17048` (`0x36`).
   * The battery connects to `MAX17048`, which is jumpered to `BQ25185` `BAT+/BAT-`. `BQ25185` `SYS` (`5V` boosted/regulated rail) feeds Pico `VSYS` (pin 39) and `INA219` `VIN+` -> `VIN-` -> `TMC6300` `VCC`.
8. **Wiring Gauge Recommendations & Safety**:
   * **Low-Power Control and Logic (`Pico W`, `VL53L0X`, `MAX17048`, `INA219` I2C, `WS2812B`, `A3144`)**: Use **30 AWG** silicone or Kynar wire (`< 50 mA`).
   * **High-Power Motor Lines (`BQ25185 SYS` -> `INA219` -> `TMC6300 VCC/GND` and Motor Phases `U/V/W`)**: Use **20–22 AWG** stranded silicone or solid core wire to minimize resistive voltage drop during `0.8–1.2 A` motor load.
9. **Motor Hub Assembly, Groove-Style Retention, Press-Fit Posts & Axial Snap-Fit PCB Sockets**:
   * **Single-Unit Motor Drive Hub Assembly**: A cylindrical snap-groove socket beneath the bowl floor receives the `motor_hub` bracket carrying the `BetaFPV 1102` motor, `drive_hub` (`3x N52` magnets + centered `R <= 1.5 mm` thrust collar), and **FORIOT A3144 Hall sensor module** axially as a single toolless subassembly.
   * **Direct Hall Sensor Mount on `motor_hub`**: Two flared press-fit posts on the North (`+Y`) tongue of `motor_hub` hold the FORIOT A3144 PCB and locate the bent `TO-92` Hall element directly on the `R = 9.0 mm` magnet pitch circle.
   * **Toolless Flared Press-Fit Posts & 4-Wall Axial Snap-Fit PCB Sockets**:
     - `Pico W`, `3x VL53L0X`, `MAX17048`, `INA219`, and `FORIOT A3144` mount toollessly onto 3D-printed flared press-fit retaining posts (no `M2` screws needed; only `BQ25185` uses `4x M2` screws to resist external USB-C cable plugging forces).
     - Hole-less PCBs (`SparkFun TMC6300` at `15.24 x 20.32 mm` and `Treedix SWD Adapter` at `13.7 x 19.1 mm`) snap axially into 4-wall retention frames featuring `0.2 mm` top/bottom retaining lips and 4-sided Allen-key pop-out removal slots.
   * **Optimized Magnetic Coupling Air Gap**: `pump_well_wall = 2.0 mm` (`2.0–2.5 mm` range) balances axial magnetic pull ($F_z \propto 1/d^2$) against peak synchronous coupling torque.
10. **Submerged Impeller Full-Ceramic Ball Bearing Mount (`692` / `MR62` Drop-In Adaptation to Existing Bowl)**:
    * **Why Full-Ceramic $\text{ZrO}_2$ (Open, PTFE/PEEK Cage, Dry / Grease-Free) Is Required**:
      - **Zero Magnetic Cogging**: Standard `52100` chrome steel and `440C` "stainless" steel bearings (including "hybrid ceramic" bearings with `440C` steel rings!) are martensitic and strongly ferromagnetic. Placed `2.9 mm` radially inside the six `6 x 3 mm` N52 magnets, steel races magnetize immediately and bind. Full-ceramic $\text{ZrO}_2$ rings + $\text{ZrO}_2$/$\text{Si}_3\text{N}_4$ balls have $\mu_r = 1.0000$ (100% non-magnetic).
      - **Pet Drinking-Water Safe & Ultra-Low Drag**: Open, ungreased $\text{ZrO}_2$ + PTFE/PEEK bearings contain zero toxic grease to leach into the bowl, never rust, and use the surrounding water as their hydrodynamic lubricant (`< 5 uN*m` rolling drag vs `> 250 uN*m` plastic-on-epoxy sliding stiction, unlocking full `800..2,500 RPM` pumping). Avoid rubber-sealed (`2RS`) bearings, whose contact seals add `50–150 uN*m` of drag.
    * **Drop-In Fit on the Existing Bowl Guide Post (Zero Bowl Reprint Needed)**:
      - The bowl's existing static guide post (`impeller_shaft_radius = 1.0 mm`) is **`Dia 2.0 mm` OD x `10.0 mm` tall** above a **`Dia 4.0 mm` OD x `2.0 mm` tall** bottom shoulder.
      - **`692` (`2.0 mm ID x 6.0 mm OD x 3.0 mm W`)** or **`MR62` (`2.0 mm ID x 6.0 mm OD x 2.5 mm W`)**:
        1. **Inner Bore (`d = 2.00 mm`)**: Slides directly onto the existing `Dia 2.0 mm` static bowl post (lightly wet-sand any excess epoxy film on the post with 600-grit paper for a smooth stationary inner-race slip fit).
        2. **Shoulder Clearance (Why `6 mm` OD Beats `5 mm` `MR52`)**: The `Dia 4.0 mm` (`R = 2.0 mm`) bowl post shoulder contacts *only* the stationary inner race ($d_1 \approx 3.3\text{ mm}$) while completely clearing the rotating outer ring bore ($D_1 \approx 4.7\text{–}4.8\text{ mm} > 4.0\text{ mm}$), preventing bottom outer-race rubbing without micro-shims.
        3. **Impeller Bore Adaptation**: The 3 magnet pockets sit at `R = 9.0 - 3.1 = 5.90 mm` (`Dia 11.80 mm`), leaving **`2.90 mm` of solid PETG wall** outside a `Dia 6.08–6.12 mm` press-fit bearing bore. Widening `impeller_sleeve_radius` from `2.75 mm` (`Dia 5.5 mm`) to **`4.25 mm` (`Dia 8.5 mm`)** across the `10.0 mm` sleeve lets you press-fit **two bearings** (`bottom` at `Z = 0..3.0 mm` and `top` at `Z = 7.0..10.0 mm` separated by an internal `Dia 5.0 mm` outer-race spacer lip, or `1` bottom counterbored bearing on an existing printed impeller hub) to eliminate both axial thrust stiction and single-volute tipping moments.


### 3D-Printed Parts & Materials

The following parts are manufactured to form the physical structure and assembly of the cat fountain:

| Part Name | Qty | Recommended Material | Description / Use Case |
| :--- | :--- | :--- | :--- |
| **Bowl** | 1 | UTR-8100 Translucent (SLA) | Main 2L water reservoir with integrated vertical delivery tube, `Dia 2.0 mm` static impeller post on `Dia 4.0 mm` shoulder, raised volute casing, dry-compartment press-fit/snap PCB mounts, and cylindrical snap-groove socket for `motor_hub`. |
| **Lid** | 1 | UTR-8100 Translucent (SLA) | Top drinking terrace shelf with sloped basin, slotted canopy dome over the delivery tube, and perimeter snap ridge. |
| **Impeller** | 1 | PETG | Low-inertia 3-lobed convex-hull magnetic centrifugal impeller with **3 radial blades** and central sleeve counterbored (`Dia 6.08–6.12 mm` press fit) for `1–2x` `692`/`MR62` (`2 x 6 x 2.5/3.0 mm`) full-ceramic $\text{ZrO}_2$ ball bearings. |
| **Bottom Cover** | 1 | UTR-8100 Translucent (SLA) | Snap-fit dry-compartment base cover with funnel drain hole, `-Y` cable access notch, and `4x` `Dia 11.0 mm` bumper-foot recesses. |
| **LED Cover** | 1 | UTR-8100 Translucent (SLA) | Translucent push-fit light-pipe diffuser plug for the status RGB NeoPixel LED. |
| **Drive Hub** | 1 | PETG | Dry-side 3-lobed rotating magnet carrier (`3x 6x3 mm` N52 magnets), triangular motor-bell anti-slip strut grooves, and centered `R <= 1.5 mm` thrust collar on the `1.5 mm` motor shaft. |
| **Pump Cover** | 1 | UTR-8100 Translucent (SLA) | Wet-side volute casing cap with South-facing side intake window, deep `-Z` annular snap-fit lip, and North C-clip vertical tube alignment sleeve. |
| **Motor Hub** | 1 | PETG | Single-unit removable bracket securing the `BetaFPV 1102` motor (`3x M1.4` on `6.6 mm` BCD) and `FORIOT A3144` Hall sensor PCB (`2x` flared press-fit posts), snapping axially into the bowl's underside socket. |

> [!NOTE]
> **Manufacturing & Post-Processing Details**:
> 1. **Translucent Body**: Structural wet/enclosure components (`Bowl`, `Lid`, `Bottom Cover`, `LED Cover`, `Pump Cover`) are SLA-printed in `UTR-8100` translucent resin for water-level visibility and tight snap-fit tolerances.
> 2. **Food Safety Post-Processing**: Untreated SLA photopolymer resin is not pet-safe. All resin components contacting drinking water (`Bowl`, `Lid`, `Pump Cover`) must be sealed with an FDA food-contact-compliant clear epoxy (e.g., Max CLR) and fully cured before use.
> 3. **Impeller, Ceramic Bearing Press-Fit & Drive Hub Post-Processing**: Print `Impeller`, `Drive Hub`, and `Motor Hub` in `PETG`. Ream or size the impeller's bearing pocket(s) to `Dia 6.08–6.12 mm` so the `6.00 mm` OD `692`/`MR62` full-ceramic $\text{ZrO}_2$ outer race presses in snugly by hand without cracking the sleeve, and ensure the `Dia 2.0 mm` bowl guide post is lightly wet-sanded free of epoxy drips so the bearing's `2.00 mm` inner race slides down flush onto the `Dia 4.0 mm` post shoulder.
> 4. **Resin Coating & Tolerance Hand Filing**: Food-grade epoxy adds `~0.1–0.2 mm` of film build. Lightly wet-sand mating snap ridges/grooves (`Pump Cover`, `Bottom Cover`, `Lid`) after curing to maintain smooth toolless engagement.
> 5. **Drive Hub Centered Thrust Collar & Shaft Fit**: `Drive Hub` incorporates a centered `R <= 1.5 mm` (`0.8 mm` tall) thrust collar + PTFE/POM micro-washer around the `1.70 mm` (`0.85 mm` radius) printed shaft bore for a snug press-fit onto the `1.50 mm` `BetaFPV 1102` shaft (secure with a micro-drop of medium CA or Loctite 609, keeping adhesive clear of the motor bearing).
> 6. **Impeller Elevation & Outer-Race Clearance**: Seating the bottom `692`/`MR62` ceramic bearing's inner race on the bowl's `2.0 mm`-tall `Dia 4.0 mm` post shoulder elevates the entire impeller magnet disk `>= 2.0 mm` above the bowl floor while the bearing's rotating `Dia 4.7–6.0 mm` outer race overhangs the `Dia 4.0 mm` shoulder completely friction-free.
> 7. **Pump Cover Slide-On Mounting & Intake**: `Pump Cover` slides down the vertical delivery tube via its C-clip alignment sleeve and snaps into the lowered volute rim groove, drawing water through its South-facing intake window directly into the eye of the 3 radial impeller blades.
> 8. **Rubber Feet Depressions**: Press `4x` self-adhesive `Dia 10–11 mm` silicone bumper feet into the bottom cover recesses (`78 mm` pitch radius, `1.0 mm` depth).

### Fasteners, Bearings & Mechanical Hardware

Only `7` off-the-shelf mechanical hardware line items are required because almost all PCB and enclosure joints use integrated 3D-printed snap sockets or flared press-fit posts:

| Component | Qty | Size / Spec | Use Case |
| :--- | :--- | :--- | :--- |
| **Impeller Ceramic Ball Bearings** | 1–2 | **`692` (`2 x 6 x 3.0 mm`) or `MR62` (`2 x 6 x 2.5 mm`) Full-Ceramic $\text{ZrO}_2$**, Open, PTFE/PEEK Cage, Grease-Free (e.g. VXB `FULL-692-CERAMIC-ZR02`) | Presses into the `Impeller` central bore (`Dia 6.1 mm`) and slips onto the `Bowl`'s `Dia 2.0 mm` static post (`Dia 4.0 mm` shoulder); use `2` stacked (`bottom + top`) for zero tilt under volute load. |
| **Dry-Side Shaft Thrust Washer** | 1 | PTFE / POM Washer, `1.5 mm ID x 3.0 mm OD x 0.8 mm` | Rides on the `1.5 mm` motor shaft collar (`R <= 1.5 mm`) between `drive_hub` and `BetaFPV 1102` bell. |
| **Motor Mounting Screws** | 3 | `M1.4 x 4 mm` Stainless / Non-Magnetic Machine Screws | Secures the `BetaFPV 1102` motor base (`Dia 6.6 mm` 3-hole BCD) to the `motor_hub` bracket. |
| **Charger Board Screws** | 4 | `M2 x 4 mm` or `5 mm` Machine Screws | Secures the `Adafruit BQ25185` USB-C charger breakout to the dry-compartment ceiling bosses against cable insertion force. |
| **Anti-Slip Bumper Feet** | 4 | Self-Adhesive Silicone Bumper Feet, `Dia 10–11 mm x 1.5–2.0 mm` | Seats into the `4x Dia 11.0 mm x 1.0 mm` recesses on the underside of `Bottom Cover`. |
| **Bottom Cover O-Ring (Optional)** | 1 | Silicone O-Ring, `2 mm` CS, `~190 mm ID / 194 mm OD` | Optional perimeter splash seal around `Bottom Cover`. |
| **All Other PCB & Enclosure Mounts** | None | Integrated Flared Press-Fit Posts & 4-Wall Axial Snap Sockets | `Pico W`, `3x VL53L0X`, `MAX17048`, `INA219`, and `FORIOT A3144` press-fit without screws; `TMC6300` and `Treedix SWD` snap axially into 4-wall sockets; `Lid`, `Bottom Cover`, `Pump Cover`, and `Motor Hub` use annular snap rings. |

## Battery Life Estimation

To maximize portable operation on a single **18650 3.7V Li-ion battery (3000 mAh / 11.1 Wh)**, the system implements a strict low-power duty cycle. Below is the power consumption breakdown and the firmware settings required to achieve an estimated **7.0 days of battery life**.

### Power Consumption Breakdown

| Subsystem State | Components Active | Current Draw (at 3.7V) | Power Draw | Daily Duty Cycle |
| :--- | :--- | :--- | :--- | :--- |
| **Active Mode** (Cat detected, pump running) | Pico W (active), TMC6300 + BetaFPV 1102 BLDC Motor (typical load), INA219 (measuring), 3x VL53L0X (measuring), RGB LED (pulsing status) | **~670 mA** | 2480 mW | **2.08%** (15 events/day, 2 mins each) |
| **Sleep Mode** (Idle, monitoring proximity) | Pico W (light sleep), TMC6300 (disabled), INA219 (power-down), 3x VL53L0X (shutdown), RGB LED (off) | **~4.1 mA** | 15 mW | **97.92%** (wakes up 50ms every 5s to poll) |

### Calculations
* **Average Daily Current Draw**: 
  $$I_{\text{avg}} = (I_{\text{active}} \times 0.0208) + (I_{\text{sleep}} \times 0.9792) = (670\text{ mA} \times 0.0208) + (4.1\text{ mA} \times 0.9792) = 13.94\text{ mA} + 4.01\text{ mA} = 17.95\text{ mA}$$
* **Estimated Runtime**:
  $$\text{Runtime} = \frac{3000\text{ mAh}}{17.95\text{ mA}} \approx 167\text{ hours} \approx \mathbf{7.0\text{ days}}$$

### Required Settings for Optimal Battery Life

To achieve this estimate, the firmware and hardware must be configured with the following power-saving settings:

1. **Microcontroller Sleep Management**:
   * The Raspberry Pi Pico W must disable the onboard Wi-Fi/Bluetooth chip (`cyw43_arch_gpio_put` to set the power pin LOW) when offline.
   * Put the RP2040 microcontroller into **light sleep mode** using a hardware timer (RTC) to wake up every **5.0 seconds** to poll for cat presence.
2. **Proximity Sensor Hardware Shutdown**:
   * Pull the `XSHUT` (shutdown) pins of all three `VL53L0X` sensors **LOW** when the Pico enters sleep. This forces the sensors into a hardware standby drawing only **$5\mu\text{A}$** each, instead of leaving them active at $20\text{ mA}$ each.
   * On wakeup, enable only one sensor at a time (pull `XSHUT` HIGH), take a single-shot measurement, and immediately disable it again.
3. **Motor Driver & Current Sensor Standby State**:
   * When no cat is present, pull all TMC6300 phase control inputs (`GP16`..`GP21`) **LOW** to put it in standby and cut off motor current draw (standby current < 1µA).
   * Put the INA219 current sensor into **power-down mode** over I2C to reduce its standby current to just 15µA.
   * Wake up the INA219 only when active pumping is triggered.
4. **Status LED Duty Cycling**:
   * The RGB NeoPixel status LED should remain **OFF** during sleep mode. For battery level indication, blink the LED briefly (e.g. 50ms pulse) once every 10 seconds rather than leaving it on continuously.
5. **Asynchronous Battery Monitoring**:
   * By utilizing the MAX17048 `ALRT` hardware interrupt wired to `GP14`, the Pico W avoids waking up periodically to poll the battery state of charge over I2C. The microcontroller can remain in a low-power state and receive battery alerts asynchronously.


