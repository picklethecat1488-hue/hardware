# 🔴 `[BUG-GLOWING-DOBSONFLY-136]` Rev 4 Audit: Mirrored CW footprints, wrong pad/drill dims, and manifest.yaml missing 0402/0603/1206

- **UUID**: `b983e64a-afa7-4a5c-a74b-75ecc63413b2`
- **ID**: `BUG-GLOWING-DOBSONFLY-136`
- **Status**: `OPEN`
- **Severity**: `CRITICAL`
- **Category**: `PCB`
- **Component**: `provider/footprints`

#### Description

In KiCad Y-down, QFN-32, SOT-23-5, WSON-8, TDFN-8 (used on carrier_board) and unused SOIC-8, QFN-24, BGA-196, TSSOP-16, VQFN-16, SOT-23-6 are mirrored clockwise; SOT-23 has wrong pin order; QFN-20 is Y-up; M.2-KEY-M is stale (VLOAD_SW/thru_hole); pin_header_2x5_1.27mm drill is 0.65mm (vs Samtec FTSH-105 0.76-0.81mm FHS); XTAL-3225-4P pads 1.2x0.9 vs 1.4x1.2; WSON-10 DLH (BQ25185) and CDS-13138-SMT speaker footprints needed; 0402/0603/1206 missing from provider/footprints/manifest.yaml.
