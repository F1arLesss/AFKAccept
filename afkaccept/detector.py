"""Pure-Python button detection based on RGB/HSV filtering and box geometry."""

from __future__ import annotations

from dataclasses import dataclass

from .config import GameProfile


@dataclass(frozen=True)
class DetectionCandidate:
    """Detected (or rejected diagnostic) green button candidate."""

    # Coordinates relative to the captured ROI.
    roi_x: int
    roi_y: int
    width: int
    height: int
    # Screen-space coordinates for clicking and reporting.
    screen_x: int
    screen_y: int
    click_x: int
    click_y: int
    # Metrics used for scoring and diagnostics.
    confidence: float
    fill_ratio: float
    aspect_ratio: float
    center_x_ratio: float
    width_ratio: float
    height_ratio: float
    green_pixels: int
    accepted: bool
    reject_reason: str = ""


@dataclass(frozen=True)
class FrameInspection:
    """Detailed outcome for a single analyzed frame."""

    best_match: DetectionCandidate | None
    best_rejected: DetectionCandidate | None
    total_green_cells: int
    sampled_width: int
    sampled_height: int
    step: int


def compute_roi_rect(
    client_left: int,
    client_top: int,
    client_width: int,
    client_height: int,
    profile: GameProfile,
) -> tuple[int, int, int, int]:
    """Return (left, top, width, height) in screen coordinates for the game ROI."""
    x0, y0, x1, y1 = profile.roi
    left = client_left + int(round(client_width * x0))
    top = client_top + int(round(client_height * y0))
    right = client_left + int(round(client_width * x1))
    bottom = client_top + int(round(client_height * y1))
    width = max(1, right - left)
    height = max(1, bottom - top)
    return left, top, width, height


def rgb_to_hsv_deg(r: int, g: int, b: int) -> tuple[float, float, float]:
    """Convert 8-bit RGB to (H in [0, 360), S in [0, 1], V in [0, 1])."""
    max_c = r if r >= g and r >= b else (g if g >= b else b)
    min_c = r if r <= g and r <= b else (g if g <= b else b)
    delta = max_c - min_c
    val = max_c / 255.0
    if max_c == 0 or delta == 0:
        return 0.0, 0.0, val
    sat = delta / max_c
    if max_c == r:
        hue = 60.0 * (((g - b) / delta) % 6.0)
    elif max_c == g:
        hue = 60.0 * (((b - r) / delta) + 2.0)
    else:
        hue = 60.0 * (((r - g) / delta) + 4.0)
    return hue, sat, val


def _is_button_green(r: int, g: int, b: int, profile: GameProfile) -> bool:
    if g < profile.min_g:
        return False
    if g <= r + profile.min_rg_diff or g <= b + profile.min_gb_diff:
        return False
    hue, sat, val = rgb_to_hsv_deg(r, g, b)
    return (
        profile.hue_min <= hue <= profile.hue_max
        and sat >= profile.min_sat
        and val >= profile.min_val
    )


class _Box:
    __slots__ = ("min_x", "min_y", "max_x", "max_y", "cells")

    def __init__(self, min_x: int, min_y: int, max_x: int, max_y: int, cells: list[tuple[int, int]]) -> None:
        self.min_x = min_x
        self.min_y = min_y
        self.max_x = max_x
        self.max_y = max_y
        self.cells = cells

    def close_to(self, other: "_Box", gap_x: int, gap_y: int) -> bool:
        return not (
            self.max_x + gap_x < other.min_x
            or other.max_x + gap_x < self.min_x
            or self.max_y + gap_y < other.min_y
            or other.max_y + gap_y < self.min_y
        )

    def merge(self, other: "_Box") -> None:
        if other.min_x < self.min_x:
            self.min_x = other.min_x
        if other.min_y < self.min_y:
            self.min_y = other.min_y
        if other.max_x > self.max_x:
            self.max_x = other.max_x
        if other.max_y > self.max_y:
            self.max_y = other.max_y
        self.cells.extend(other.cells)


def _extract_components(mask: list[bytearray], grid_w: int, grid_h: int) -> list[_Box]:
    visited = [bytearray(grid_w) for _ in range(grid_h)]
    boxes: list[_Box] = []
    neighbors = ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, -1), (-1, 1), (1, 1))

    for sy in range(grid_h):
        row = mask[sy]
        vrow = visited[sy]
        for sx in range(grid_w):
            if not row[sx] or vrow[sx]:
                continue
            vrow[sx] = 1
            stack = [(sx, sy)]
            cells: list[tuple[int, int]] = []
            min_x = max_x = sx
            min_y = max_y = sy

            while stack:
                cx, cy = stack.pop()
                cells.append((cx, cy))
                if cx < min_x:
                    min_x = cx
                elif cx > max_x:
                    max_x = cx
                if cy < min_y:
                    min_y = cy
                elif cy > max_y:
                    max_y = cy

                for dx, dy in neighbors:
                    nx = cx + dx
                    ny = cy + dy
                    if 0 <= nx < grid_w and 0 <= ny < grid_h and mask[ny][nx] and not visited[ny][nx]:
                        visited[ny][nx] = 1
                        stack.append((nx, ny))

            if len(cells) >= 3:
                boxes.append(_Box(min_x, min_y, max_x, max_y, cells))

    return boxes


def _merge_boxes(boxes: list[_Box], gap_x: int, gap_y: int) -> list[_Box]:
    if len(boxes) <= 1 or (gap_x <= 0 and gap_y <= 0):
        return boxes
    merged = list(boxes)
    changed = True
    while changed:
        changed = False
        out: list[_Box] = []
        used = [False] * len(merged)
        for i, box in enumerate(merged):
            if used[i]:
                continue
            used[i] = True
            current = _Box(box.min_x, box.min_y, box.max_x, box.max_y, list(box.cells))
            inner_changed = True
            while inner_changed:
                inner_changed = False
                for j in range(i + 1, len(merged)):
                    if used[j]:
                        continue
                    if current.close_to(merged[j], gap_x, gap_y):
                        current.merge(merged[j])
                        used[j] = True
                        inner_changed = True
                        changed = True
            out.append(current)
        merged = out
    return merged


def _has_quadrant_balance(box: _Box) -> bool:
    """Require matching green pixels in both halves vertically and horizontally."""
    mid_x = (box.min_x + box.max_x) / 2.0
    mid_y = (box.min_y + box.max_y) / 2.0
    left = right = top = bottom = 0
    for cx, cy in box.cells:
        if cx <= mid_x:
            left += 1
        else:
            right += 1
        if cy <= mid_y:
            top += 1
        else:
            bottom += 1
    total = len(box.cells)
    min_share = max(2, int(total * 0.12))
    return left >= min_share and right >= min_share and top >= min_share and bottom >= min_share


def _rectangle_metrics(
    mask: list[bytearray],
    grid_w: int,
    grid_h: int,
    box: _Box,
) -> tuple[float, float, float, float]:
    """Return (min_edge_cov, avg_edge_cov, min_corner_cov, outside_green_ratio)."""
    bw = box.max_x - box.min_x + 1
    bh = box.max_y - box.min_y + 1
    strip_y = min(2, bh)
    strip_x = min(2, bw)

    # Edge coverage: check a 2-cell inner band so subtle glow/anti-aliasing still counts.
    top_cov = sum(
        1 for x in range(box.min_x, box.max_x + 1)
        if any(mask[box.min_y + dy][x] for dy in range(strip_y))
    ) / bw
    bot_cov = sum(
        1 for x in range(box.min_x, box.max_x + 1)
        if any(mask[box.max_y - dy][x] for dy in range(strip_y))
    ) / bw
    left_cov = sum(
        1 for y in range(box.min_y, box.max_y + 1)
        if any(mask[y][box.min_x + dx] for dx in range(strip_x))
    ) / bh
    right_cov = sum(
        1 for y in range(box.min_y, box.max_y + 1)
        if any(mask[y][box.max_x - dx] for dx in range(strip_x))
    ) / bh
    min_edge = min(top_cov, bot_cov, left_cov, right_cov)
    avg_edge = (top_cov + bot_cov + left_cov + right_cov) / 4.0

    # Corner occupancy: real UI buttons fill all 4 corners unlike belts/foliage/heroes.
    cw = max(1, min(bw // 2 if bw >= 2 else 1, max(2, bw // 5)))
    ch = max(1, min(bh // 2 if bh >= 2 else 1, max(2, bh // 3)))

    def patch_density(x0: int, y0: int, x1: int, y1: int) -> float:
        hits = 0
        total = 0
        for y in range(y0, y1):
            row = mask[y]
            for x in range(x0, x1):
                hits += row[x]
                total += 1
        return hits / max(1, total)

    tl = patch_density(box.min_x, box.min_y, box.min_x + cw, box.min_y + ch)
    tr = patch_density(box.max_x - cw + 1, box.min_y, box.max_x + 1, box.min_y + ch)
    bl = patch_density(box.min_x, box.max_y - ch + 1, box.min_x + cw, box.max_y + 1)
    br = patch_density(box.max_x - cw + 1, box.max_y - ch + 1, box.max_x + 1, box.max_y + 1)
    min_corner = min(tl, tr, bl, br)

    # Exterior contrast: buttons sit on a dark/neutral modal panel, not inside a green cloud.
    pad = 2
    gap = 1
    out_hits = 0
    out_total = 0
    # Top and bottom bands outside the box.
    for y in range(max(0, box.min_y - gap - pad), max(0, box.min_y - gap)):
        row = mask[y]
        for x in range(box.min_x, box.max_x + 1):
            out_hits += row[x]
            out_total += 1
    for y in range(min(grid_h, box.max_y + 1 + gap), min(grid_h, box.max_y + 1 + gap + pad)):
        row = mask[y]
        for x in range(box.min_x, box.max_x + 1):
            out_hits += row[x]
            out_total += 1
    # Left and right bands outside the box.
    for y in range(box.min_y, box.max_y + 1):
        row = mask[y]
        for x in range(max(0, box.min_x - gap - pad), max(0, box.min_x - gap)):
            out_hits += row[x]
            out_total += 1
        for x in range(min(grid_w, box.max_x + 1 + gap), min(grid_w, box.max_x + 1 + gap + pad)):
            out_hits += row[x]
            out_total += 1

    outside_ratio = (out_hits / out_total) if out_total > 0 else 0.0
    return min_edge, avg_edge, min_corner, outside_ratio


def _score_candidate(
    fill_ratio: float,
    aspect: float,
    center_x_ratio: float,
    width_ratio: float,
    avg_edge: float,
) -> float:
    center_score = max(0.0, 1.0 - abs(center_x_ratio - 0.5) / 0.25)
    aspect_score = max(0.0, 1.0 - abs(aspect - 3.6) / 3.5)
    fill_score = min(1.0, fill_ratio / 0.72)
    size_score = max(0.0, 1.0 - abs(width_ratio - 0.14) / 0.26)
    edge_score = min(1.0, avg_edge / 0.90)
    raw = (
        0.28 * fill_score
        + 0.27 * edge_score
        + 0.20 * center_score
        + 0.15 * aspect_score
        + 0.10 * size_score
    )
    return round(max(0.0, min(1.0, raw)) * 100.0, 1)


def inspect_frame(
    bgra: bytes,
    width: int,
    height: int,
    client_left: int,
    client_top: int,
    client_width: int,
    client_height: int,
    roi_left: int,
    roi_top: int,
    profile: GameProfile,
) -> FrameInspection:
    """Analyze a BGRA ROI buffer and return the best match plus diagnostic info."""
    if width <= 0 or height <= 0 or client_width <= 0 or client_height <= 0:
        return FrameInspection(None, None, 0, 0, 0, 1)
    if len(bgra) < width * height * 4:
        return FrameInspection(None, None, 0, 0, 0, 1)

    step = max(2, min(6, width // 220)) if width >= 440 else 1
    grid_w = (width + step - 1) // step
    grid_h = (height + step - 1) // step
    row_bytes = width * 4

    mask = [bytearray(grid_w) for _ in range(grid_h)]
    total_green = 0
    for gy in range(grid_h):
        py = gy * step
        row_offset = py * row_bytes
        mrow = mask[gy]
        for gx in range(grid_w):
            idx = row_offset + gx * step * 4
            b = bgra[idx]
            g = bgra[idx + 1]
            r = bgra[idx + 2]
            if _is_button_green(r, g, b, profile):
                mrow[gx] = 1
                total_green += 1

    if total_green < 3:
        return FrameInspection(None, None, total_green, grid_w, grid_h, step)

    # Scale merge gap conservatively if step is fine-grained on small frames.
    # Never merge button fragments into oversized outer glow/halo bounding boxes.
    gap_scale = 1 if step >= 3 else 2
    max_merge_w = max(1, int(client_width * profile.max_w_ratio / step))
    max_merge_h = max(1, int(client_height * profile.max_h_ratio / step))
    raw_boxes = _extract_components(mask, grid_w, grid_h)
    mergeable: list[_Box] = []
    oversized: list[_Box] = []
    for box in raw_boxes:
        bw_cells = box.max_x - box.min_x + 1
        bh_cells = box.max_y - box.min_y + 1
        if bw_cells > max_merge_w or bh_cells > max_merge_h:
            oversized.append(box)
        else:
            mergeable.append(box)
    boxes = _merge_boxes(mergeable, profile.merge_gap_x * gap_scale, profile.merge_gap_y * gap_scale)
    boxes.extend(oversized)

    best_match: DetectionCandidate | None = None
    best_rejected: DetectionCandidate | None = None

    # Precompute button-like rectangles so a shop/armory row of price buttons is rejected.
    button_like_rects: list[tuple[int, int, int, int, int, int]] = []
    for box in boxes:
        rx = box.min_x * step
        ry = box.min_y * step
        bw = min(width, (box.max_x + 1) * step) - rx
        bh = min(height, (box.max_y + 1) * step) - ry
        area = max(1, (box.max_x - box.min_x + 1) * (box.max_y - box.min_y + 1))
        if (
            len(box.cells) >= profile.min_green_pixels
            and profile.min_w_ratio <= bw / client_width <= profile.max_w_ratio
            and profile.min_h_ratio <= bh / client_height <= profile.max_h_ratio
            and profile.min_aspect <= bw / max(1, bh) <= profile.max_aspect
            and len(box.cells) / area >= profile.min_fill_ratio
        ):
            button_like_rects.append((rx, ry, bw, bh, rx + bw // 2, ry + bh // 2))

    def has_row_sibling(rx: int, ry: int, bw: int, bh: int, cy: int) -> bool:
        for ox, oy, obw, obh, _ocx, ocy in button_like_rects:
            if ox == rx and oy == ry and obw == bw and obh == bh:
                continue
            same_row = abs(ocy - cy) <= max(10, int(max(bh, obh) * 0.65))
            similar_height = 0.6 <= (obh / max(1, bh)) <= 1.65
            similar_width = 0.55 <= (obw / max(1, bw)) <= 1.85
            if same_row and similar_height and similar_width:
                return True
        return False

    for box in boxes:
        roi_x = box.min_x * step
        roi_y = box.min_y * step
        box_w = min(width, (box.max_x + 1) * step) - roi_x
        box_h = min(height, (box.max_y + 1) * step) - roi_y
        area_cells = max(1, (box.max_x - box.min_x + 1) * (box.max_y - box.min_y + 1))
        green_count = len(box.cells)
        fill_ratio = green_count / area_cells
        aspect = box_w / max(1, box_h)
        width_ratio = box_w / client_width
        height_ratio = box_h / client_height
        screen_x = roi_left + roi_x
        screen_y = roi_top + roi_y
        click_x = screen_x + box_w // 2
        click_y = screen_y + box_h // 2
        center_x_ratio = (click_x - client_left) / client_width
        min_edge, avg_edge, min_corner, outside_ratio = _rectangle_metrics(mask, grid_w, grid_h, box)
        confidence = _score_candidate(fill_ratio, aspect, center_x_ratio, width_ratio, avg_edge)

        reject_reason = ""
        if green_count < profile.min_green_pixels:
            reject_reason = f"мало зелёных точек ({green_count} < {profile.min_green_pixels})"
        elif not (profile.min_w_ratio <= width_ratio <= profile.max_w_ratio):
            reject_reason = f"ширина {width_ratio:.1%} вне [{profile.min_w_ratio:.1%}, {profile.max_w_ratio:.1%}]"
        elif not (profile.min_h_ratio <= height_ratio <= profile.max_h_ratio):
            reject_reason = f"высота {height_ratio:.1%} вне [{profile.min_h_ratio:.1%}, {profile.max_h_ratio:.1%}]"
        elif not (profile.min_aspect <= aspect <= profile.max_aspect):
            reject_reason = f"пропорции {aspect:.2f} вне [{profile.min_aspect:.2f}, {profile.max_aspect:.2f}]"
        elif not (profile.center_x_min <= center_x_ratio <= profile.center_x_max):
            reject_reason = f"центр X={center_x_ratio:.1%} вне [{profile.center_x_min:.1%}, {profile.center_x_max:.1%}]"
        elif fill_ratio < profile.min_fill_ratio:
            reject_reason = f"заполнение {fill_ratio:.0%} < {profile.min_fill_ratio:.0%}"
        elif not _has_quadrant_balance(box):
            reject_reason = "неравномерная форма (не похоже на прямоугольную кнопку)"
        elif min_edge < profile.min_edge_coverage or avg_edge < min(0.95, profile.min_edge_coverage + 0.12):
            reject_reason = f"рваные края (мин {min_edge:.0%}, средн {avg_edge:.0%})"
        elif min_corner < profile.min_corner_coverage:
            reject_reason = f"пустые углы (мин {min_corner:.0%} < {profile.min_corner_coverage:.0%})"
        elif outside_ratio > profile.max_outside_ratio:
            reject_reason = f"зелёный фон вокруг ({outside_ratio:.0%} > {profile.max_outside_ratio:.0%})"
        elif has_row_sibling(roi_x, roi_y, box_w, box_h, roi_y + box_h // 2):
            reject_reason = "найдена похожая зелёная кнопка в том же ряду (похоже на магазин/арсенал)"

        candidate = DetectionCandidate(
            roi_x=roi_x,
            roi_y=roi_y,
            width=box_w,
            height=box_h,
            screen_x=screen_x,
            screen_y=screen_y,
            click_x=click_x,
            click_y=click_y,
            confidence=confidence,
            fill_ratio=round(fill_ratio, 3),
            aspect_ratio=round(aspect, 2),
            center_x_ratio=round(center_x_ratio, 3),
            width_ratio=round(width_ratio, 3),
            height_ratio=round(height_ratio, 3),
            green_pixels=green_count,
            accepted=(reject_reason == ""),
            reject_reason=reject_reason,
        )

        if candidate.accepted:
            if best_match is None or candidate.confidence > best_match.confidence:
                best_match = candidate
        else:
            if best_rejected is None or candidate.green_pixels > best_rejected.green_pixels:
                best_rejected = candidate

    return FrameInspection(
        best_match=best_match,
        best_rejected=best_rejected,
        total_green_cells=total_green,
        sampled_width=grid_w,
        sampled_height=grid_h,
        step=step,
    )


def detect_accept_button(
    bgra: bytes,
    width: int,
    height: int,
    client_left: int,
    client_top: int,
    client_width: int,
    client_height: int,
    roi_left: int,
    roi_top: int,
    profile: GameProfile,
) -> DetectionCandidate | None:
    """Return the highest-scoring Accept button candidate, or None."""
    return inspect_frame(
        bgra=bgra,
        width=width,
        height=height,
        client_left=client_left,
        client_top=client_top,
        client_width=client_width,
        client_height=client_height,
        roi_left=roi_left,
        roi_top=roi_top,
        profile=profile,
    ).best_match
