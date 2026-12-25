# 🟢 `[BUG-CAMOUFLAGED-BUMBLEBEE-105]` Rev 4 Audit: DFM hardening (DRC rules, SMT fiducials, EP paste mask windowing, pin-1/cathode silkscreen, REV 4.0)

- **UUID**: `05035324-db7d-4b93-a40d-3583bbd78419`
- **ID**: `BUG-CAMOUFLAGED-BUMBLEBEE-105`
- **Status**: `RESOLVED`
- **Severity**: `HIGH`
- **Category**: `PCB`
- **Component**: `carrier_board`
- **Resolved**: `2026-12-25 05:19:42 UTC`

#### Description

Tighten unrealistically loose DRC rules (0.03mm hole-to-hole/hole-clearance -> 0.20/0.15mm, edge clearance 0.15 -> 0.30mm, mask expansion 0.0 -> 0.05mm, re-enable hole_to_hole/hole_near_hole/track_dangling/silk_edge_clearance while preserving EQ-3 0.08mm BGA escape), add 3 asymmetric 1.0mm/2.0mm SMT fiducials on F.Cu & B.Cu, segment exposed thermal pad paste masks (~55% window-paning) to prevent reflow float/voids, add pin-1 silkscreen dots on J6-J10/J14/J16/ICs and cathode marks on D2-D7, and bump pcb_rev/silkscreen to REV 4.0.

#### Attached Commits

- `740fd307`

#### Review Tasks & Functional Checklist

- [ ] <!-- task:11f60210 --> Check carrier_board-drc.rpt reports 0 violations | `cat build/rpt/carrier_board-drc.rpt`
- [ ] <!-- task:60c171ff --> Inspect generated carrier_board Gerbers and fiducials | `ls -lh build/board/carrier_board/gerbers.zip build/board/carrier_board/bom_templates.zip`

#### Resolution Notes

Hardened Rev 4 DFM rules preserving EQ-3 BGA escape (0.25mm pads, 0.08mm neckdown, 0.12mm outer signals after widening all 0.10mm segments, 0.36/0.16mm vias), added ~55% EP paste window-paning, fixed w shadowing in exporter.py so asymmetric copper+mask fiducials FID1..3 and BFID1..3 emit cleanly, added pin-1 dots and offset D2-D7 cathode bars, and bumped revision to REV 4.0.
