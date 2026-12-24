# 🔴 `[BUG-CAMOUFLAGED-BUMBLEBEE-105]` Rev 4 Audit: DFM hardening (DRC rules, SMT fiducials, EP paste mask windowing, pin-1/cathode silkscreen, REV 4.0)

- **UUID**: `05035324-db7d-4b93-a40d-3583bbd78419`
- **ID**: `BUG-CAMOUFLAGED-BUMBLEBEE-105`
- **Status**: `OPEN`
- **Severity**: `HIGH`
- **Category**: `PCB`
- **Component**: `carrier_board`

#### Description

Tighten unrealistically loose DRC rules (0.03mm hole-to-hole/hole-clearance -> 0.20/0.15mm, edge clearance 0.15 -> 0.30mm, mask expansion 0.0 -> 0.05mm, re-enable hole_to_hole/hole_near_hole/track_dangling/silk_edge_clearance while preserving EQ-3 0.08mm BGA escape), add 3 asymmetric 1.0mm/2.0mm SMT fiducials on F.Cu & B.Cu, segment exposed thermal pad paste masks (~55% window-paning) to prevent reflow float/voids, add pin-1 silkscreen dots on J6-J10/J14/J16/ICs and cathode marks on D2-D7, and bump pcb_rev/silkscreen to REV 4.0.
