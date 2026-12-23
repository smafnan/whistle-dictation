"""Polished metal that can move.

A shape is cast once: its outline is blown up into a rounded surface and every pixel
remembers which way that surface faces. After that it can be lit as often as needed from
a small picture of a photo studio (a ceiling light, a dark horizon, strip lights at the
sides), turned a little or shaken by waves. Casting a word takes about a tenth of a
second; lighting it, a few milliseconds. Only numpy is used.
"""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtGui import QImage

TABLE = 384          # the studio is kept as a square picture this many cells wide
REACH = 1.7          # it covers mirror directions from -REACH to +REACH
RIM = 0.38           # on the blurred outline: where the surface starts to rise; the picture ends just inside


def _box(a: np.ndarray, r: int) -> np.ndarray:
    if r < 1:
        return a
    for axis in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[axis] = (r + 1, r)
        total = np.cumsum(np.pad(a, pad, mode="edge"), axis=axis, dtype=np.float32)
        n = a.shape[axis]
        a = (np.take(total, np.arange(2 * r + 1, 2 * r + 1 + n), axis=axis)
             - np.take(total, np.arange(0, n), axis=axis)) / (2 * r + 1)
    return a


def blur(a: np.ndarray, radius: float, passes: int = 3) -> np.ndarray:
    for _ in range(passes):
        a = _box(a, max(1, int(round(radius))))
    return a


def smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def studio(floor_light: tuple[float, float, float] | None = None, night: bool = False) -> np.ndarray:
    """What a mirror sees in the studio, as a TABLE x TABLE picture (rows: up to down)."""
    axis = np.linspace(-REACH, REACH, TABLE, dtype=np.float32)
    u, v = np.meshgrid(axis, -axis)  # v is up
    sky = smoothstep(-0.05, 0.75, v)
    horizon = np.exp(-((v + 0.06) / 0.11) ** 2)
    floor = smoothstep(-1.0, -0.15, v)
    base = (0.30 + 0.70 * sky) * (1 - 0.86 * horizon)
    base = np.where(v < -0.06, 0.20 + 0.62 * (1 - floor) + 0.10, base)
    strips = np.exp(-((np.abs(u) - 0.62) / 0.10) ** 2) * smoothstep(-0.5, 0.2, v)
    side_dark = np.exp(-((np.abs(u) - 0.86) / 0.07) ** 2)
    lum = np.clip(base + 0.85 * strips - 0.55 * side_dark, 0.0, 1.0)
    if night:
        lum = np.clip(lum * 1.05 - 0.10, 0, 1) ** 1.25
    cool = np.stack([0.80 + 0.20 * lum, 0.86 + 0.14 * lum, np.ones_like(lum)], -1)
    warm = np.stack([np.ones_like(lum), 0.93 + 0.07 * lum, 0.84 + 0.16 * lum], -1)
    mix = smoothstep(-0.3, 0.3, v)[..., None]
    rgb = lum[..., None] * (cool * mix + warm * (1 - mix))
    if floor_light is not None:
        down = (smoothstep(0.05, -0.55, v) * 0.92)[..., None]
        glow = np.array(floor_light, dtype=np.float32) * (0.55 + 0.45 * lum[..., None])
        rgb = rgb * (1 - down) + glow * down
    return np.clip(rgb, 0, 1).astype(np.float32).reshape(-1, 3)


class Cast:
    """One shape in metal. `mask` is its coverage (0..1) in device pixels."""

    def __init__(self, mask: np.ndarray, bevel: float, dome: float = 0.0):
        mask = np.ascontiguousarray(mask, dtype=np.float32)
        self.height, self.width = mask.shape
        # One blurred outline shapes everything. The surface starts to rise a little outside the
        # shape and the picture ends where it has begun to, so every pixel of the rim lies on the
        # slope: no flat ground is left along the edge to mirror the ceiling as a white line, and
        # the corners of the picture are rounded exactly as the corners of the surface are.
        edge = blur(mask, bevel / 2.2)
        rise = np.sin(np.clip((edge - RIM) / (1.0 - RIM), 0, 1) * np.pi / 2) * bevel
        if dome:
            rise = rise + blur(mask, dome, 2) * dome * 0.9
        gy, gx = np.gradient(rise)
        nz = 1.0 / np.sqrt(gx * gx + gy * gy + 1.0)
        nx, ny = -gx * nz, -gy * nz
        alpha = np.clip(mask, 0, 1) * smoothstep(RIM + 0.02, RIM + 0.10, edge)
        inside = alpha > 0.004
        self._where = np.flatnonzero(inside)

        def pick(values: np.ndarray) -> np.ndarray:
            return np.ascontiguousarray(values[inside], dtype=np.float32)

        self._u = pick(2 * nx * nz * 1.25)
        self._v = pick(-2 * ny * nz * 1.125)
        spec = np.clip(nx * -0.45 + ny * -0.62 + nz * 0.64, 0, 1) ** 60
        self._alpha = pick(alpha)[:, None] * 255.0
        # Close to its edge the metal sees less of the room: the rim darkens softly instead of
        # ending in a hard bright line.
        near = 0.58 + 0.42 * smoothstep(RIM + 0.06, RIM + 0.30, edge)
        self._keep = pick((1 - 0.55 * smoothstep(0.55, 0.05, nz)) * near)[:, None]
        self._spec = pick(spec * 0.9)[:, None]
        rows, cols = np.nonzero(inside)
        # Two travelling waves, kept as their sine and cosine so that a frame costs a few multiplications.
        first, second = cols / 34.0 + rows / 90.0, cols / 13.0 - rows / 41.0 + 1.3
        self._waves = [(np.cos(p).astype(np.float32), np.sin(p).astype(np.float32)) for p in (first, second)]
        self.mask = mask
        self.alpha = np.ascontiguousarray(alpha, dtype=np.float32)  # the picture's own outline, corners rounded
        self.scale = 1.0  # device pixels per logical unit, set by cast_path
        self._out = np.zeros((self.height * self.width, 4), dtype=np.uint8)

    def light(self, table: np.ndarray, across: float = 0.0, up: float = 0.0, wave: float = 0.0,
              time: float = 0.0, scale: float = 1.0) -> QImage:
        """The shape lit from `table`; `across`/`up` turn the studio, `wave` (pixels) shakes the surface."""
        u, v = self._u + across, self._v + up
        if wave:
            (c1, s1), (c2, s2) = self._waves
            a, b = wave / scale, 0.45 * wave / scale
            t1, t2 = time * 5.2, time * 8.1
            g1 = c1 * math.cos(t1) - s1 * math.sin(t1)      # cos(phase + t)
            g2 = c2 * math.cos(t2) - s2 * math.sin(t2)
            u = u - 2.5 * (a / 34.0 * g1 + b / 13.0 * g2) * scale
            v = v + 2.25 * (a / 90.0 * g1 - b / 41.0 * g2) * scale
        k = (TABLE - 1) / (2 * REACH)
        iu = ((u + REACH) * k).astype(np.int32)
        iv = ((REACH - v) * k).astype(np.int32)
        np.clip(iu, 0, TABLE - 1, out=iu)
        np.clip(iv, 0, TABLE - 1, out=iv)
        rgb = table[iv * TABLE + iu]
        rgb *= self._keep
        rgb += self._spec
        np.clip(rgb, 0, 1, out=rgb)
        rgb *= self._alpha
        out = self._out
        out[self._where, 2::-1] = rgb.astype(np.uint8)
        out[self._where, 3] = self._alpha[:, 0].astype(np.uint8)
        image = QImage(out.data, self.width, self.height, 4 * self.width, QImage.Format.Format_ARGB32_Premultiplied)
        return image.copy()

    def shadow(self, radius: float, strength: float) -> QImage:
        """The shape's soft shadow, from the outline the picture itself has."""
        return _dark(np.clip(blur(self.alpha, radius) * strength, 0, 1))

    def contact(self, row: int, depth: int, strength: float) -> QImage:
        """The shadow on the floor under what stands on it at `row`: `depth` rows, darkest at the top.

        Only what touches the floor line casts it, so a word gets a short shadow under each stroke."""
        row = int(min(self.height - 1, max(1, row)))
        depth = max(2, int(depth))
        touch = self.alpha[max(0, row - max(2, depth // 3)):row + 1].max(axis=0)
        touch = blur(touch[None, :], depth * 0.45)[0]
        fall = np.exp(-(np.arange(depth, dtype=np.float32) / (depth * 0.36)) ** 2)
        return _dark(np.clip(touch[None, :] * fall[:, None] * strength, 0, 1))


def _dark(a: np.ndarray) -> QImage:
    """A picture of shadow as dense as `a` (0..1) says."""
    height, width = a.shape
    out = np.zeros((height, width, 4), dtype=np.uint8)
    out[..., 0], out[..., 1], out[..., 2] = (a * 26).astype(np.uint8), (a * 15).astype(np.uint8), (a * 13).astype(np.uint8)
    out[..., 3] = (a * 255).astype(np.uint8)
    return QImage(out.tobytes(), width, height, 4 * width, QImage.Format.Format_ARGB32_Premultiplied).copy()


def mask_of(image: QImage) -> np.ndarray:
    image = image.convertToFormat(QImage.Format.Format_Grayscale8)
    w, h = image.width(), image.height()
    buf = np.frombuffer(image.constBits(), dtype=np.uint8, count=image.sizeInBytes())
    return buf.reshape(h, image.bytesPerLine())[:, :w].astype(np.float32) / 255.0


def cast_path(path, scale: float, bevel: float, dome: float = 0.0, margin: float = 12.0):
    """Cast a QPainterPath given in logical units at `scale` device pixels per unit.

    Returns the cast and the logical rectangle its picture covers."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QPainter, QTransform

    shape = QTransform.fromScale(scale, scale).map(path)
    box = shape.boundingRect().adjusted(-margin * scale, -margin * scale, margin * scale, margin * scale).toAlignedRect()
    image = QImage(box.size(), QImage.Format.Format_Grayscale8)
    image.fill(0)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.translate(-box.topLeft())
    painter.fillPath(shape, QColor(255, 255, 255))
    painter.end()
    cast = Cast(mask_of(image), bevel * scale, dome * scale)
    cast.scale = scale
    return cast, QRectF(box.x() / scale, box.y() / scale, box.width() / scale, box.height() / scale)
