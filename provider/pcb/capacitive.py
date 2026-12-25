"""Capacitive sensing electrode and flexible PCB ground hatch geometry generator."""

import math
from dataclasses import dataclass, field
from typing import List, Tuple, Dict, Any
from model.pcb import CapacitiveElectrodeModel, FlexZoneModel


@dataclass
class HatchLine:
    """Represents a single cross-hatch line segment for capacitive ground pours."""

    start: Tuple[float, float]
    end: Tuple[float, float]
    width_mm: float


@dataclass
class SensorCopperSegment:
    """Represents a single copper trace segment expanded from a capacitive electrode."""

    start: Tuple[float, float]
    end: Tuple[float, float]
    width_mm: float
    layer: str
    net: str
    is_hatch: bool = False


@dataclass
class CapacitiveGeometry:
    """Full geometric representation of a capacitive sensor layout."""

    name: str
    tx_fingers: List[List[Tuple[float, float]]] = field(default_factory=list)
    rx_fingers: List[List[Tuple[float, float]]] = field(default_factory=list)
    guard_ring: List[Tuple[float, float]] = field(default_factory=list)
    hatch_lines: List[HatchLine] = field(default_factory=list)


class CapacitiveSensingGenerator:
    """Synthesizes capacitive electrode patterns, driven shield guard tracks, and hatched ground planes."""

    def __init__(self, config: CapacitiveElectrodeModel, center: Tuple[float, float] = (0.0, 0.0)):
        """Initialize generator with electrode model and placement coordinates."""
        self.config = config
        if center == (0.0, 0.0) and getattr(config, "center_mm", None):
            self.cx, self.cy = config.center_mm
        else:
            self.cx, self.cy = center

    def generate(self) -> CapacitiveGeometry:
        """Generate all copper geometric primitives for the capacitive sensor."""
        geom = CapacitiveGeometry(name=self.config.name)
        w, l = self.config.area_mm

        # 1. Generate Interdigital Comb Electrodes or Perimeter Loop
        if self.config.shape == "interdigital":
            geom.tx_fingers, geom.rx_fingers = self._generate_interdigital_combs(w, l)
        elif self.config.shape in ("loop", "perimeter_loop"):
            geom.rx_fingers = self._generate_perimeter_loop(w, l)
        else:
            # Solid touch pad rectangular bounds
            half_w = w / 2.0
            half_l = l / 2.0
            pad_poly = [
                (self.cx - half_w, self.cy - half_l),
                (self.cx + half_w, self.cy - half_l),
                (self.cx + half_w, self.cy + half_l),
                (self.cx - half_w, self.cy + half_l),
            ]
            geom.tx_fingers = [pad_poly]

        # 2. Generate Driven Shield Guard Ring if requested
        if self.config.drive_shield:
            geom.guard_ring = self._generate_guard_ring(w, l, offset_mm=0.8)

        # 3. Generate 45-degree Cross-Hatched Ground Fill
        if self.config.hatch_ground_pour:
            geom.hatch_lines = self._generate_hatched_ground(w, l)

        return geom

    def _poly_to_copper_segment(
        self,
        poly: List[Tuple[float, float]],
        *,
        net: str,
        layer: str,
        is_tx_segment: bool,
    ) -> SensorCopperSegment:
        """Convert an axis-aligned rectangular electrode bar polygon into a centerline copper segment."""
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        dx = max_x - min_x
        dy = max_y - min_y
        if dx >= dy:
            y_mid = (min_y + max_y) / 2.0
            width = max(0.15, dy)
            seg_x1 = min_x
            seg_x2 = max_x
            # Inset the free (unconnected) end of interdigital fingers so semicircular end caps
            # never shrink gap_mm to the opposing busbar. Loop legs stay symmetric.
            if self.config.shape == "interdigital":
                tx_on_west = not getattr(self.config, "mirror_x", False)
                if is_tx_segment == tx_on_west:
                    seg_x2 = max_x - width / 2.0
                else:
                    seg_x1 = min_x + width / 2.0
            return SensorCopperSegment(
                start=(round(seg_x1, 4), round(y_mid, 4)),
                end=(round(seg_x2, 4), round(y_mid, 4)),
                width_mm=round(width, 4),
                layer=layer,
                net=net,
            )

        x_mid = (min_x + max_x) / 2.0
        width = max(0.15, dx)
        return SensorCopperSegment(
            start=(round(x_mid, 4), round(min_y + width / 2.0, 4)),
            end=(round(x_mid, 4), round(max_y - width / 2.0, 4)),
            width_mm=round(width, 4),
            layer=layer,
            net=net,
        )

    def expand_copper_segments(
        self,
        *,
        tx_net: str = "",
        rx_net: str = "",
        hatch_net: str = "GND",
        layer: str = "F.Cu",
        hatch_layer: str = "B.Cu",
    ) -> List[SensorCopperSegment]:
        """Expand this capacitive electrode into renderable/exportable F.Cu and B.Cu copper segments."""
        geom = self.generate()
        resolved_tx = tx_net or getattr(self.config, "tx_pin", None) or ""
        resolved_rx = rx_net or getattr(self.config, "rx_pin", None) or ""
        segments: List[SensorCopperSegment] = []

        if self.config.shape == "interdigital":
            for poly in geom.tx_fingers:
                segments.append(self._poly_to_copper_segment(poly, net=resolved_tx, layer=layer, is_tx_segment=True))
            for poly in geom.rx_fingers:
                segments.append(self._poly_to_copper_segment(poly, net=resolved_rx, layer=layer, is_tx_segment=False))
        elif self.config.shape in ("loop", "perimeter_loop"):
            loop_net = resolved_rx or resolved_tx
            for poly in geom.rx_fingers:
                segments.append(self._poly_to_copper_segment(poly, net=loop_net, layer=layer, is_tx_segment=False))
        else:
            pad_net = resolved_rx or resolved_tx
            pad_w, pad_l = self.config.area_mm
            y_c = self.cy - pad_l / 2.0 + 0.15
            while y_c <= (self.cy + pad_l / 2.0):
                segments.append(
                    SensorCopperSegment(
                        start=(round(self.cx - pad_w / 2.0, 4), round(y_c, 4)),
                        end=(round(self.cx + pad_w / 2.0, 4), round(y_c, 4)),
                        width_mm=0.25,
                        layer=layer,
                        net=pad_net,
                    )
                )
                y_c += 0.30

        for hl in geom.hatch_lines:
            segments.append(
                SensorCopperSegment(
                    start=hl.start,
                    end=hl.end,
                    width_mm=hl.width_mm,
                    layer=hatch_layer,
                    net=hatch_net,
                    is_hatch=True,
                )
            )
        return segments

    def _generate_interdigital_combs(
        self, width_mm: float, length_mm: float
    ) -> Tuple[List[List[Tuple[float, float]]], List[List[Tuple[float, float]]]]:
        """Generate interleaved TX and RX comb fingers for mutual capacitance measurement."""
        tx_combs = []
        rx_combs = []

        half_w = width_mm / 2.0
        half_l = length_mm / 2.0
        busbar_width = 0.50
        finger_w = (self.config.pitch_mm - self.config.gap_mm) / 2.0
        gap = self.config.gap_mm

        # TX busbar on West (-X), RX busbar on East (+X); swap sides when mirror_x is enabled
        west_busbar = [
            (self.cx - half_w, self.cy - half_l),
            (self.cx - half_w + busbar_width, self.cy - half_l),
            (self.cx - half_w + busbar_width, self.cy + half_l),
            (self.cx - half_w, self.cy + half_l),
        ]
        east_busbar = [
            (self.cx + half_w - busbar_width, self.cy - half_l),
            (self.cx + half_w, self.cy - half_l),
            (self.cx + half_w, self.cy + half_l),
            (self.cx + half_w - busbar_width, self.cy + half_l),
        ]
        if self.config.mirror_x:
            tx_combs.append(east_busbar)
            rx_combs.append(west_busbar)
        else:
            tx_combs.append(west_busbar)
            rx_combs.append(east_busbar)

        # Interleaved fingers extending across Y axis
        finger_length = width_mm - (2.0 * busbar_width) - gap
        num_fingers = int(length_mm / self.config.pitch_mm)

        for i in range(num_fingers):
            y_pos = self.cy - half_l + (i * self.config.pitch_mm) + (self.config.pitch_mm / 2.0)
            is_tx_finger = i % 2 == 0
            extends_from_west = (not is_tx_finger) if self.config.mirror_x else is_tx_finger
            if extends_from_west:
                fx_start = self.cx - half_w + busbar_width
                fx_end = fx_start + finger_length
            else:
                fx_start = self.cx + half_w - busbar_width
                fx_end = fx_start - finger_length
            finger = [
                (fx_start, y_pos - finger_w / 2.0),
                (fx_end, y_pos - finger_w / 2.0),
                (fx_end, y_pos + finger_w / 2.0),
                (fx_start, y_pos + finger_w / 2.0),
            ]
            if is_tx_finger:
                tx_combs.append(finger)
            else:
                rx_combs.append(finger)

        return tx_combs, rx_combs

    def _generate_perimeter_loop(
        self, width_mm: float, length_mm: float, trace_w: float = 0.30
    ) -> List[List[Tuple[float, float]]]:
        """Generate perimeter loop rectangular trace segments enclosing the touch sensing area."""
        half_w = width_mm / 2.0
        half_l = length_mm / 2.0
        top = [
            (self.cx - half_w, self.cy + half_l - trace_w / 2.0),
            (self.cx + half_w, self.cy + half_l - trace_w / 2.0),
            (self.cx + half_w, self.cy + half_l + trace_w / 2.0),
            (self.cx - half_w, self.cy + half_l + trace_w / 2.0),
        ]
        left = [
            (self.cx - half_w - trace_w / 2.0, self.cy - half_l),
            (self.cx - half_w + trace_w / 2.0, self.cy - half_l),
            (self.cx - half_w + trace_w / 2.0, self.cy + half_l),
            (self.cx - half_w - trace_w / 2.0, self.cy + half_l),
        ]
        right = [
            (self.cx + half_w - trace_w / 2.0, self.cy - half_l),
            (self.cx + half_w + trace_w / 2.0, self.cy - half_l),
            (self.cx + half_w + trace_w / 2.0, self.cy + half_l),
            (self.cx + half_w - trace_w / 2.0, self.cy + half_l),
        ]
        return [top, left, right]

    def _generate_guard_ring(
        self, width_mm: float, length_mm: float, offset_mm: float = 0.8
    ) -> List[Tuple[float, float]]:
        """Generate active guard ring surrounding sensing electrode envelope."""
        half_w = (width_mm / 2.0) + offset_mm
        half_l = (length_mm / 2.0) + offset_mm
        return [
            (self.cx - half_w, self.cy - half_l),
            (self.cx + half_w, self.cy - half_l),
            (self.cx + half_w, self.cy + half_l),
            (self.cx - half_w, self.cy + half_l),
            (self.cx - half_w, self.cy - half_l),
        ]

    def _generate_hatched_ground(self, width_mm: float, length_mm: float) -> List[HatchLine]:
        """Generate 45-degree angled cross-hatching grid lines to prevent parasitic capacitance."""
        lines = []
        pitch = self.config.hatch_pitch_mm
        line_w = self.config.hatch_line_width_mm

        half_w = width_mm / 2.0
        half_l = length_mm / 2.0

        # Generate diagonal lines in local coordinates centered at (cx, cy)
        diag_span = half_w + half_l
        num_lines = int(math.ceil(diag_span / pitch))

        for i in range(-num_lines, num_lines + 1):
            offset = i * pitch

            # 1. +45 degree line: v - u = offset -> v = u + offset
            pts_pos: List[Tuple[float, float]] = []
            v_at_umin = -half_w + offset
            if -half_l <= v_at_umin <= half_l:
                pts_pos.append((-half_w, v_at_umin))
            v_at_umax = half_w + offset
            if -half_l <= v_at_umax <= half_l:
                pts_pos.append((half_w, v_at_umax))
            u_at_vmin = -half_l - offset
            if -half_w <= u_at_vmin <= half_w and not any(
                math.hypot(u_at_vmin - p[0], -half_l - p[1]) < 1e-4 for p in pts_pos
            ):
                pts_pos.append((u_at_vmin, -half_l))
            u_at_vmax = half_l - offset
            if -half_w <= u_at_vmax <= half_w and not any(
                math.hypot(u_at_vmax - p[0], half_l - p[1]) < 1e-4 for p in pts_pos
            ):
                pts_pos.append((u_at_vmax, half_l))

            if len(pts_pos) == 2:
                lines.append(
                    HatchLine(
                        start=(round(self.cx + pts_pos[0][0], 4), round(self.cy + pts_pos[0][1], 4)),
                        end=(round(self.cx + pts_pos[1][0], 4), round(self.cy + pts_pos[1][1], 4)),
                        width_mm=line_w,
                    )
                )

            # 2. -45 degree line: v + u = offset -> v = -u + offset
            pts_neg: List[Tuple[float, float]] = []
            v_at_umin_neg = half_w + offset
            if -half_l <= v_at_umin_neg <= half_l:
                pts_neg.append((-half_w, v_at_umin_neg))
            v_at_umax_neg = -half_w + offset
            if -half_l <= v_at_umax_neg <= half_l:
                pts_neg.append((half_w, v_at_umax_neg))
            u_at_vmin_neg = offset + half_l
            if -half_w <= u_at_vmin_neg <= half_w and not any(
                math.hypot(u_at_vmin_neg - p[0], -half_l - p[1]) < 1e-4 for p in pts_neg
            ):
                pts_neg.append((u_at_vmin_neg, -half_l))
            u_at_vmax_neg = offset - half_l
            if -half_w <= u_at_vmax_neg <= half_w and not any(
                math.hypot(u_at_vmax_neg - p[0], half_l - p[1]) < 1e-4 for p in pts_neg
            ):
                pts_neg.append((u_at_vmax_neg, half_l))

            if len(pts_neg) == 2:
                lines.append(
                    HatchLine(
                        start=(round(self.cx + pts_neg[0][0], 4), round(self.cy + pts_neg[0][1], 4)),
                        end=(round(self.cx + pts_neg[1][0], 4), round(self.cy + pts_neg[1][1], 4)),
                        width_mm=line_w,
                    )
                )

        return lines
