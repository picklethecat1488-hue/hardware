<!-- bot-review: ignore-doc reason="Logistics, customs, and consignment shipping guide" -->
# Carrier Board Consignment Assembly Documents & Customs Declaration

**Order Reference**: PCBWay Order `#T-E68W908185A`  
**Project**: `carrier_board`  
**Shipper / Exporter**: `[Customer Name]`  
**Consignee**: PCBWay SMT Assembly Team, Order `#T-E68W908185A`, `[Supplier Delivery Facility Address]`, `[Postal Code]`  
**Date**: October 16, 2026  

---

## 1. Overview & Required Assembly Documents

This document package provides the complete set of supplier-required assembly, shipping, and customs documents requested by PCBWay for consigned component assembly under Order `#T-E68W908185A`.

The consigned components comprise 6 customer-supplied parts:
1. **`U1`**: NXP Semiconductors **`MCXN947VDFT`** (Dual-Core Cortex-M33 MCU, VFBGA-184)
2. **`U2`**: Azoteq **`IQS7222C101QNR`** (ProxFusion Touch Controller, QFN-20; substitute for `IQS7222A001QNR`)
3. **`D1`**: Cree LED **`CLV1A-FKB-CK1VW1DE1BB7C3C3`** (Tri-Color RGB 4-PLCC SMD LED)
4. **`J3`**: Same Sky (formerly CUI Devices) **`UJ20-C-H-G-SMT-P16-TR`** (USB Type-C 16-Pin Receptacle SMD RA, slotted shield tabs)
5. **`U5`**: Same Sky (formerly CUI Devices) **`CDS-13138-SMT-TR`** (13×13×4 mm 8 Ω Dynamic SMD Speaker; verify exact pad span against Same Sky PDF prior to stencil release)
6. **`Y1`**: ECS Inc **`ECS-240-8-33B2-CKM-TR3`** (24.000 MHz Crystal Resonator, XTAL-3225-4P)

Per customer instructions, all shipment quantities, carton dimensions, and package weights are formatted with blank fillable fields (`[     ]`) for manual completion prior to final dispatch. An editable spreadsheet workbook is also provided at `attachments/BUG-FAST-KATYDID-792/commercial_invoice_and_packing_list.xlsx`.

---

## 2. Document A: Commercial Invoice (商业发票)

**Shipper / Exporter**:
- Name / Company: `[Customer Name]`
- Address: `[Customer Address]`
- Phone / Contact: `[Customer Contact]`

**Consignee / Importer**:
- Company: PCBWay SMT Assembly Team
- Order Reference: `#T-E68W908185A`
- Facility Address: `[Supplier Delivery Facility Address]`
- Postal Code: `[Postal Code]`
- Country: China

**Invoice Metadata**:
- Invoice Number: `INV-T-E68W908185A-C01`
- Invoice Date: October 16, 2026
- Delivery Terms / Incoterms: **DDP (Delivery Duty Paid) Shenzhen, China**
- Reason for Export: **Consigned prototype components for PCB assembly (Temporary import for processing & re-export under Order #T-E68W908185A). Not for commercial resale.**

> **Customs Compliance Notice**: When parts are from the Taiwan area, customs regulations require writing **"Taiwan, China"** (never write standalone "Taiwan").

| Item # | Ref Des | Manufacturer | Manufacturer Part Number (MPN) | Detailed Description | Country of Origin | HS Tariff Code | Quantity (PCS) | Unit Price (USD) | Total Amount (USD) |
| :---: | :---: | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| 1 | `U1` | NXP Semiconductors | `MCXN947VDFT` | Integrated Circuit: Dual-Core Cortex-M33 MCU, VFBGA-184 | Taiwan, China | `8542.31.0000` | [     ] | $16.41 | [     ] |
| 2 | `U2` | Azoteq | `IQS7222C101QNR` | Integrated Circuit: ProxFusion Touch Controller, QFN-20 (sub for `IQS7222A001QNR`) | Taiwan, China | `8542.39.0000` | [     ] | $0.84 | [     ] |
| 3 | `D1` | Cree LED | `CLV1A-FKB-CK1VW1DE1BB7C3C3` | Light Emitting Diode: Tri-Color RGB LED, 4-PLCC SMD | China | `8541.41.0000` | [     ] | $0.255 | [     ] |
| 4 | `J3` | Same Sky | `UJ20-C-H-G-SMT-P16-TR` | Electrical Connector: 16-Pin USB Type-C Receptacle SMD | China | `8536.69.0000` | [     ] | $0.19 | [     ] |
| 5 | `U5` | Same Sky | `CDS-13138-SMT-TR` | Acoustic Speaker: 13×13×4 mm 8 Ω Dynamic Speaker, SMT | China | `8518.21.0000` | [     ] | $1.15 | [     ] |
| 6 | `Y1` | ECS Inc | `ECS-240-8-33B2-CKM-TR3` | Piezoelectric Crystal: 24.000 MHz Resonator, 3225-4P SMD | Taiwan, China | `8541.60.0000` | [     ] | $0.98 | [     ] |
| **TOTAL** | | | | **Total Consigned Parts** | | | **[     ] PCS** | | **$[     ] USD** |

**Exporter Certification**:  
I declare that the information above is true and correct, and that the declared contents and values are strictly for customs purposes for temporary assembly and processing.  
**Authorized Signature**: `_______________________________`  
**Date**: `_______________________________`

---

## 3. Document B: Packing List (装箱单)

**Consignment Shipment Packing List**:
- **Order Reference**: `T-E68W908185A`
- **Subassembly**: `carrier_board`
- **Carton Identifier**: `Carton No. 1 of 1`
- **Gross Weight**: `[     ] kg`
- **Net Weight**: `[     ] kg`
- **Carton Dimensions (L x W x H)**: `[     ] cm`
- **Total Volume**: `[     ] CBM`

| Carton No. | Package Type | Item # | Ref Des | Manufacturer Part Number (MPN) | Detailed Description | Quantity (PCS) | Moisture & ESD Handling Protection |
| :---: | :---: | :---: | :---: | :--- | :--- | :---: | :--- |
| Carton 1 | Moisture Barrier Bag | 1 | `U1` | `MCXN947VDFT` | NXP Dual-Core Cortex-M33 MCU (VFBGA-184) | [     ] | MSL 3 Moisture Barrier Bag, Desiccant, HIC |
| Carton 1 | Antistatic Bag | 2 | `U2` | `IQS7222C101QNR` | Azoteq ProxFusion Touch Controller (QFN-20) | [     ] | ESD Static Shielding Bag |
| Carton 1 | Antistatic Cut Tape | 3 | `D1` | `CLV1A-FKB-CK1VW1DE1BB7C3C3` | Cree Tri-Color RGB LED (PLCC-4) | [     ] | ESD Antistatic Carrier Tape |
| Carton 1 | Antistatic Tape/Bag | 4 | `J3` | `UJ20-C-H-G-SMT-P16-TR` | Same Sky USB Type-C Receptacle | [     ] | ESD Antistatic Packaging |
| Carton 1 | Rigid Protective Box | 5 | `U5` | `CDS-13138-SMT-TR` | Same Sky 13×13×4 mm 8 Ω Dynamic SMD Speaker | [     ] | Rigid Protective Tape / Box |
| Carton 1 | Antistatic Cut Tape | 6 | `Y1` | `ECS-240-8-33B2-CKM-TR3` | ECS 24.000 MHz Crystal Resonator (3225-4P) | [     ] | ESD Antistatic Carrier Tape |
| **TOTAL** | | | | | **Total Packed Units** | **[     ] PCS** | |

**Packing Inspector**: `[Customer Name]`  
**Date Packed**: `_______________________________`

---

## 4. Document C: Copy of Airway Billing (AWB) & Logistics Declaration (空运提单与申报说明)

**Airway Bill / Courier Logistics Declaration**:
- **Logistics Courier / Carrier**: `[     ]` (e.g. DHL Express, FedEx International Priority, UPS Worldwide Express)
- **Airway Bill (AWB) / Tracking Number**: `[     ]`
- **Dispatch Date**: `[     ]`
- **Logistics Shipping Method**: Express Air Courier (Door-to-Door, DDP)
- **Declared Customs Value**: `$[     ] USD`  
  *(Important: Declared value must strictly equal the total declared amount on Document A Commercial Invoice).*
- **Consignee & Delivery Address**:
  ```text
  Company:       PCBWay SMT Assembly Team
  Order Number:  T-E68W908185A
  Address:       [Supplier Delivery Facility Address]
  Postal Code:   [Postal Code]
  Country:       China
  ```
- **Customs Declaration Statement**:  
  *"Consigned electronic components for prototype PCB assembly under Order #T-E68W908185A. Temporary import for processing and re-export. Not for commercial resale. Declared value is strictly for customs purposes."*

---

## 5. Document D: Photos of Parts & Component Bag Labeling (零件实物照片与包装标签)

### 5.1 Category Photos of Parts (To be attached by customer in reply)
Take one high-resolution photo for each category of consigned parts prior to sealing the carton:
1. **Photo 1: Integrated Circuits (ICs)**
   - Includes: `U1` (`MCXN947VDFT`, VFBGA-184) and `U2` (`IQS7222C101QNR`, QFN-20).
   - Ensure manufacturer markings and pin 1 orientation indicators are clearly visible.
2. **Photo 2: Discrete Semiconductor / Optoelectronics (LEDs)**
   - Includes: `D1` (`CLV1A-FKB-CK1VW1DE1BB7C3C3`, PLCC-4 RGB LED).
   - Show tape packaging and component top marking.
3. **Photo 3: Electromechanical & Connectors**
   - Includes: `J3` (`UJ20-C-H-G-SMT-P16-TR`, USB-C 16P) and `U5` (`CDS-13138-SMT-TR`, 13×13×4 mm 8 Ω Dynamic SMD Speaker).
4. **Photo 4: Frequency Control & Crystals**
   - Includes: `Y1` (`ECS-240-8-33B2-CKM-TR3`, 24.000 MHz 3225-4P Crystal).

### 5.2 Component Bag Labels
Affix one clearly printed label to each individual component bag before packing into Carton 1:

```text
=====================================================
PCBWAY CONSIGNED COMPONENT
Order Number:     T-E68W908185A
Subassembly:      carrier_board
Reference Des:    U1
Manufacturer:     NXP Semiconductors
MPN:              MCXN947VDFT
Footprint:        VFBGA-184
Country of Origin: Taiwan, China
Quantity:         [     ] PCS
Customer Name:    [Customer Name]
=====================================================
```

```text
=====================================================
PCBWAY CONSIGNED COMPONENT
Order Number:     T-E68W908185A
Subassembly:      carrier_board
Reference Des:    U2
Manufacturer:     Azoteq
MPN:              IQS7222C101QNR
Footprint:        QFN-20
Country of Origin: Taiwan, China
Quantity:         [     ] PCS
Customer Name:    [Customer Name]
=====================================================
```

```text
=====================================================
PCBWAY CONSIGNED COMPONENT
Order Number:     T-E68W908185A
Subassembly:      carrier_board
Reference Des:    D1
Manufacturer:     Cree LED
MPN:              CLV1A-FKB-CK1VW1DE1BB7C3C3
Footprint:        LED_RGB_4P (PLCC-4)
Country of Origin: China
Quantity:         [     ] PCS
Customer Name:    [Customer Name]
=====================================================
```

```text
=====================================================
PCBWAY CONSIGNED COMPONENT
Order Number:     T-E68W908185A
Subassembly:      carrier_board
Reference Des:    J3
Manufacturer:     Same Sky
MPN:              UJ20-C-H-G-SMT-P16-TR
Footprint:        USB-C-16P
Country of Origin: China
Quantity:         [     ] PCS
Customer Name:    [Customer Name]
=====================================================
```

```text
=====================================================
PCBWAY CONSIGNED COMPONENT
Order Number:     T-E68W908185A
Subassembly:      carrier_board
Reference Des:    U5
Manufacturer:     Same Sky
MPN:              CDS-13138-SMT-TR
Footprint:        SPK-CDS-13138-SMT
Country of Origin: China
Quantity:         [     ] PCS
Customer Name:    [Customer Name]
=====================================================
```

```text
=====================================================
PCBWAY CONSIGNED COMPONENT
Order Number:     T-E68W908185A
Subassembly:      carrier_board
Reference Des:    Y1
Manufacturer:     ECS Inc
MPN:              ECS-240-8-33B2-CKM-TR3
Footprint:        XTAL-3225-4P
Country of Origin: Taiwan, China
Quantity:         [     ] PCS
Customer Name:    [Customer Name]
=====================================================
```

---

## Rev 4 Pilot-Build Reuse of Procured Rev 2 Parts

The Rev 4 BOM retains `NINA-B416-01B` (`U11`) as the default for future orders because `NINA-B312-02B` is EOL. For the Rev 4 pilot build using already-procured Rev 2 stock (non-returnable), PCBWay may apply the following reuse policy:

- **Direct Drop-In Reuse:** `U1` (`MCXN947VDF`), `U2` (`IQS7222C101QNR`), **`U11` (`NINA-B312-02B`, pin- and footprint-compatible with `NINA-B416-01B`; leave `RSVD_11`/`RSVD_15` NC)**, `U3`, `U4`, `U6` (`LP5009PWR` on corrected `TSSOP-24`), `U7`, `U8`, `U9` (`FT232RNQ-REEL` on corrected `QFN-32`), `D1`, `SW1`/`SW2`, `J2`, `J6–J10`, `J14`, `JP1–JP4`, `J16`, `D2–D7`, `R1–R12`, `C3–C8`, `C11`, `C13`, `C18–C19`.
- **Repurpose Spare Passives:** Apply removed Rev 2 `C15`/`C16` (`10 µF 0603`) and `C17`/`C1` (`0.1 µF 0402`) toward Rev 4 decoupling positions `C21–C37`. Leave `D8` (`SMF05CT1G`) unmounted / return as spare.
- **New Turnkey Parts Required:** `U12` (`BQ25185DLHR`, `WSON-10-DLH`), `U10` (`TPS22918DBVR`, `SOT-23-6` replacing `TLV62568DBVR`), `U5` (`CDS-13138-SMT-TR` 8 Ω dynamic speaker replacing piezo `PKM13EPYH4000-B0`), plus extra `0402`/`0603` passives (`R14–R25`, `C1=10 µF 0603`, `C9`/`C10=10 pF 0402`, `C12`/`C14=4.7 µF 0603`, remaining `C21–C37`).
- **Verify Before Stuffing:** Confirm `J3` (`C2765186`) shield-tab locations match `UJ20-C-H-G-SMT-P16-TR`; note `J5` is now through-hole `FTSH-105-01-L-D` (`0.80 mm` drills), `J13` is top-entry `B2B-PH-K-S`, and `Y1` is `3225` (`ECS-240-8-33B2-CKM-TR3`).
