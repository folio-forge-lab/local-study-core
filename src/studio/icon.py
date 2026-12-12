# -*- coding: utf-8 -*-
"""纯 Python 生成 Note Studio 的 .ico 图标（无第三方依赖）。

图标语义：蓝紫渐变圆角底 + 白色笔记页 + 蓝色横线 + 琥珀书签。
"""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

SIZES = (16, 24, 32, 48, 64, 128, 256)
MASTER = 256
SS = 2  # 超采样倍数


def _crc32(data: bytes) -> int:
    return zlib.crc32(data) & 0xFFFFFFFF


def _chunk(tag: bytes, data: bytes) -> bytes:
    return (struct.pack(">I", len(data)) + tag + data
            + struct.pack(">I", _crc32(tag + data)))


def _png_bytes(width: int, height: int, rgba: bytearray) -> bytes:
    raw = bytearray()
    stride = width * 4
    for y in range(height):
        raw.append(0)
        raw.extend(rgba[y * stride:(y + 1) * stride])
    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", header)
            + _chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + _chunk(b"IEND", b""))


def _inside_round_rect(x: float, y: float, rx: float, ry: float,
                       w: float, h: float, r: float) -> bool:
    if x < rx or y < ry or x > rx + w or y > ry + h:
        return False
    cx = min(max(x, rx + r), rx + w - r)
    cy = min(max(y, ry + r), ry + h - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def _blend(base: tuple[int, int, int, int], color: tuple[int, int, int],
           alpha: float) -> tuple[int, int, int, int]:
    r, g, b, a = base
    alpha = max(0.0, min(1.0, alpha))
    return (int(r * (1 - alpha) + color[0] * alpha),
            int(g * (1 - alpha) + color[1] * alpha),
            int(b * (1 - alpha) + color[2] * alpha),
            int(a * (1 - alpha) + 255 * alpha))


def _rounded_bar(x: float, y: float, x0: float, y0: float, x1: float,
                 thickness: float) -> bool:
    half = thickness / 2
    if x < x0 - half or x > x1 + half or y < y0 - half or y > y0 + half:
        return False
    if x < x0:
        return (x - x0) ** 2 + (y - y0) ** 2 <= half * half
    if x > x1:
        return (x - x1) ** 2 + (y - y0) ** 2 <= half * half
    return True


def _draw_master() -> bytearray:
    size = MASTER * SS
    pixels = bytearray(size * size * 4)
    radius = 54 * SS
    page = (56 * SS, 44 * SS, 144 * SS, 168 * SS, 18 * SS)
    lines = ((76, 82, 180, 8), (76, 106, 180, 8), (76, 130, 180, 8),
             (76, 154, 136, 7))
    for py in range(size):
        for px in range(size):
            x = px + 0.5
            y = py + 0.5
            rgba = (0, 0, 0, 0)
            if _inside_round_rect(x, y, 0, 0, size, size, radius):
                t = (x / size + y / size) / 2
                color = (int(37 + (124 - 37) * t),
                         int(99 + (58 - 99) * t),
                         int(235 + (237 - 235) * t))
                rgba = (color[0], color[1], color[2], 255)
            # 页面阴影
            if _inside_round_rect(x, y, page[0] + 5 * SS, page[1] + 7 * SS,
                                  page[2], page[3], page[4]):
                rgba = _blend(rgba, (15, 23, 42), 0.18)
            # 白色页面
            if _inside_round_rect(x, y, page[0], page[1], page[2], page[3],
                                  page[4]):
                rgba = (255, 255, 255, 255)
                # 页面浅蓝描边
                inner = _inside_round_rect(
                    x, y, page[0] + 2 * SS, page[1] + 2 * SS,
                    page[2] - 4 * SS, page[3] - 4 * SS, page[4] - 2 * SS)
                if not inner:
                    rgba = (219, 234, 254, 255)
            # 蓝色横线
            for index, (x0, y0, x1, width) in enumerate(lines):
                if _rounded_bar(x, y, x0 * SS, y0 * SS, x1 * SS, width * SS):
                    rgba = (37, 99, 235, 255)
            # 琥珀书签
            if _inside_round_rect(x, y, 160 * SS, 44 * SS, 26 * SS, 40 * SS,
                                  7 * SS):
                rgba = (245, 158, 11, 255)
                if _inside_round_rect(x, y, 166 * SS, 44 * SS, 14 * SS,
                                      18 * SS, 5 * SS):
                    rgba = (255, 255, 255, 255)
            offset = (py * size + px) * 4
            pixels[offset:offset + 4] = bytes(rgba)
    return pixels


def _downsample(master: bytearray, master_size: int, target: int) -> bytearray:
    out = bytearray(target * target * 4)
    scale = master_size / target
    for ty in range(target):
        y0 = int(ty * scale)
        y1 = max(y0 + 1, int((ty + 1) * scale))
        for tx in range(target):
            x0 = int(tx * scale)
            x1 = max(x0 + 1, int((tx + 1) * scale))
            r = g = b = a = count = 0
            for sy in range(y0, y1):
                row = sy * master_size * 4
                for sx in range(x0, x1):
                    offset = row + sx * 4
                    alpha = master[offset + 3]
                    r += master[offset] * alpha
                    g += master[offset + 1] * alpha
                    b += master[offset + 2] * alpha
                    a += alpha
                    count += 1
            offset = (ty * target + tx) * 4
            if a:
                out[offset] = int(r / a)
                out[offset + 1] = int(g / a)
                out[offset + 2] = int(b / a)
                out[offset + 3] = int(a / count)
        # 进度无回调；纯本地小图，毫秒级
    return out


def build_ico_bytes() -> bytes:
    master_size = MASTER * SS
    master = _draw_master()
    images: list[tuple[int, bytes]] = []
    for size in SIZES:
        pixels = _downsample(master, master_size, size)
        images.append((size, _png_bytes(size, size, pixels)))
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = bytearray()
    for size, data in images:
        dimension = 0 if size >= 256 else size
        entries.extend(struct.pack("<BBBBHHII", dimension, dimension, 0, 0,
                                   1, 32, len(data), offset))
        offset += len(data)
    return header + bytes(entries) + b"".join(data for _, data in images)


def ensure_icon(path: str | Path) -> Path:
    target = Path(path)
    if target.is_file() and target.stat().st_size > 1024:
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(build_ico_bytes())
    return target
