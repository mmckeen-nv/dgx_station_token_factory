#!/usr/bin/env python3
"""
SRTM elevation tile analysis for N37W123 (San Francisco Bay Area).

Pure standard-library pipeline (no numpy). Reads a 1-arc-second SRTM HGT tile
(3601 x 3601, big-endian int16, row-major from the NW corner) and produces:

  * elevation statistics (min/max/mean/std/median/percentiles via histogram)
  * a downsampled terrain grid + mesh (block-averaged, void-aware)
  * terrain profiles (E-W, N-S, diagonal)
  * a hillshade grayscale PNG and a color-coded elevation PNG
  * results.json, stats.csv, profiles.csv, mesh.json

Missing-data treatment: SRTM uses -32768 as the void sentinel. Blocks/rows are
averaged over valid (non-void) samples only; void cells are emitted as null.
"""

import array
import heapq
import json
import math
import os
import struct
import sys
import zlib

# --------------------------------------------------------------------------
# Tile geometry (SRTM naming: N37W123 -> lat 37..38 N, lon 122..123 W)
# --------------------------------------------------------------------------
TILE = "N37W123"
NORTH = 38.0
SOUTH = 37.0
WEST = -123.0
EAST = -122.0
SIDE = 3601                 # samples per side (1 arc-second)
VOID = -32768               # SRTM missing-data sentinel

SRC_HGT = os.environ.get("TERRAIN_HGT", "/workspace/data/N37W123.hgt")
OUT_DIR = os.getcwd()


# --------------------------------------------------------------------------
# I/O
# --------------------------------------------------------------------------
def read_hgt(path=SRC_HGT):
    """Read an HGT tile into a compact list of native int16 elevations."""
    with open(path, "rb") as f:
        raw = f.read()
    expected = SIDE * SIDE * 2
    if len(raw) != expected:
        raise ValueError(
            f"HGT size {len(raw)} != expected {expected} for {SIDE}x{SIDE} int16"
        )
    a = array.array("h")
    a.frombytes(raw)
    if sys.byteorder == "little":
        a.byteswap()          # file is big-endian
    return a


def latlon_to_index(lat, lon):
    """Nearest-grid index for a geographic coordinate (may fall outside tile)."""
    i = int(round((NORTH - lat) * (SIDE - 1)))
    j = int(round((lon - WEST) * (SIDE - 1)))
    return i, j


# --------------------------------------------------------------------------
# Statistics (histogram-based so percentiles need no full sort)
# --------------------------------------------------------------------------
def compute_stats(a):
    """Return a dict of elevation statistics over valid (non-void) samples."""
    n = len(a)
    n_void = 0
    hist = [0] * 65536
    s = 0.0
    s2 = 0.0
    lo = None
    hi = None
    for v in a:
        if v == VOID:
            n_void += 1
            continue
        hist[v + 32768] += 1
        s += v
        s2 += v * v
        if lo is None or v < lo:
            lo = v
        if hi is None or v > hi:
            hi = v
    n_valid = n - n_void
    mean = s / n_valid if n_valid else 0.0
    var = (s2 / n_valid - mean * mean) if n_valid else 0.0
    std = math.sqrt(var) if var > 0 else 0.0

    def pct(p):
        target = int(round(p / 100.0 * n_valid))
        target = max(0, min(n_valid - 1, target))
        cum = 0
        for b, c in enumerate(hist):
            cum += c
            if cum > target:
                return b - 32768
        return hi

    return {
        "tile": TILE,
        "samples": n,
        "valid_samples": n_valid,
        "void_samples": n_void,
        "void_percent": round(100.0 * n_void / n, 4),
        "min_m": lo,
        "max_m": hi,
        "mean_m": round(mean, 3),
        "std_m": round(std, 3),
        "median_m": pct(50),
        "p05_m": pct(5),
        "p25_m": pct(25),
        "p75_m": pct(75),
        "p95_m": pct(95),
        "land_samples": sum(1 for v in a if v >= 0),
        "water_samples": sum(1 for v in a if v < 0 and v != VOID),
    }


def compute_histogram(a, bins, lo, hi):
    """Equal-width histogram of valid elevations (for the dashboard)."""
    counts = [0] * bins
    span = hi - lo
    if span <= 0:
        return counts
    for v in a:
        if v == VOID:
            continue
        b = int((v - lo) * bins / span)
        if b >= bins:
            b = bins - 1
        elif b < 0:
            b = 0
        counts[b] += 1
    return counts


# --------------------------------------------------------------------------
# Downsampling (block average, void-aware)
# --------------------------------------------------------------------------
def downsample(a, n_target):
    """Block-average the tile to n_target x n_target cells.

    Uses k = SIDE // n_target samples per block, covering the first
    k*n_target samples of each axis (drops at most one trailing arc-second).
    Returns a list of rows; each cell is a float or None (all-void block).
    """
    k = SIDE // n_target
    if k < 1:
        raise ValueError("n_target too large for tile")
    rows = []
    for bi in range(n_target):
        row = []
        i0 = bi * k
        for bj in range(n_target):
            j0 = bj * k
            s = 0.0
            c = 0
            for ii in range(i0, i0 + k):
                base = ii * SIDE + j0
                for jj in range(k):
                    v = a[base + jj]
                    if v != VOID:
                        s += v
                        c += 1
            row.append(round(s / c, 2) if c else None)
        rows.append(row)
    return rows


def downsample_minmax(a, n_target):
    """Block min/max (for color scaling) and void fraction per cell."""
    k = SIDE // n_target
    out = []
    for bi in range(n_target):
        row = []
        i0 = bi * k
        for bj in range(n_target):
            j0 = bj * k
            lo = None
            hi = None
            nv = 0
            for ii in range(i0, i0 + k):
                base = ii * SIDE + j0
                for jj in range(k):
                    v = a[base + jj]
                    if v == VOID:
                        nv += 1
                        continue
                    if lo is None or v < lo:
                        lo = v
                    if hi is None or v > hi:
                        hi = v
            row.append((lo, hi, nv))
        out.append(row)
    return out


# --------------------------------------------------------------------------
# Profiles
# --------------------------------------------------------------------------
def profile_row(a, i):
    """E-W profile along grid row i (constant latitude)."""
    lat = NORTH - i / (SIDE - 1)
    return [
        {"lat": round(lat, 5), "lon": round(WEST + j / (SIDE - 1), 5),
         "elev_m": a[i * SIDE + j]}
        for j in range(SIDE)
    ]


def profile_col(a, j):
    """N-S profile along grid column j (constant longitude)."""
    lon = WEST + j / (SIDE - 1)
    return [
        {"lat": round(NORTH - i / (SIDE - 1), 5), "lon": round(lon, 5),
         "elev_m": a[i * SIDE + j]}
        for i in range(SIDE)
    ]


def profile_diagonal(a, step=1):
    """NW->SE diagonal profile."""
    pts = []
    for i in range(0, SIDE, step):
        j = i
        pts.append({
            "lat": round(NORTH - i / (SIDE - 1), 5),
            "lon": round(WEST + j / (SIDE - 1), 5),
            "elev_m": a[i * SIDE + j],
        })
    return pts


# --------------------------------------------------------------------------
# Hillshade + color relief (pure-Python PNG writer)
# --------------------------------------------------------------------------
def _png_chunk(tag, data):
    return (struct.pack(">I", len(data)) + tag + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))


def write_png_gray(path, width, height, rows):
    """rows: list of list-of-int (0..255) grayscale, row-major."""
    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    raw = b"".join(b"\x00" + bytes(r) for r in rows)
    idat = zlib.compress(raw, 9)
    with open(path, "wb") as f:
        f.write(sig + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat)
                + _png_chunk(b"IEND", b""))


def write_png_rgb(path, width, height, rows):
    """rows: list of list-of-(r,g,b) tuples, row-major."""
    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + bytes(v for px in r for v in px) for r in rows)
    idat = zlib.compress(raw, 9)
    with open(path, "wb") as f:
        f.write(sig + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat)
                + _png_chunk(b"IEND", b""))


def hillshade(a, n, azimuth=315.0, altitude=45.0, z=1.0):
    """Grayscale hillshade at n x n. Returns list of rows of 0..255."""
    k = SIDE // n
    az = math.radians(azimuth)
    alt = math.radians(altitude)
    rows = []
    for bi in range(n):
        row = []
        i0 = bi * k
        for bj in range(n):
            j0 = bj * k
            # central sample with edge clamping
            def h(di, dj):
                ii = max(0, min(SIDE - 1, i0 + di))
                jj = max(0, min(SIDE - 1, j0 + dj))
                v = a[ii * SIDE + jj]
                return 0.0 if v == VOID else float(v)
            c = h(0, 0)
            # slope from neighbors (8-cell), in meters per cell
            dzdx = (h(0, 1) - h(0, -1)) / 2.0
            dzdy = (h(1, 0) - h(-1, 0)) / 2.0
            slope = math.atan(z * math.hypot(dzdx, dzdy) / k)
            aspect = math.atan2(dzdy, -dzdx)
            shade = (math.cos(alt) * math.cos(slope)
                     + math.sin(alt) * math.sin(slope) * math.cos(az - aspect))
            shade = max(0.0, min(1.0, shade))
            row.append(int(round(255 * shade)))
        rows.append(row)
    return rows


def color_relief(a, n, lo, hi):
    """Color-coded elevation PNG rows (hypsometric tint)."""
    rows = []
    k = SIDE // n
    for bi in range(n):
        row = []
        i0 = bi * k
        for bj in range(n):
            j0 = bj * k
            v = a[i0 * SIDE + j0]
            if v == VOID:
                row.append((0, 0, 0))
                continue
            t = (v - lo) / (hi - lo) if hi > lo else 0.0
            t = max(0.0, min(1.0, t))
            row.append(_hypsometric(t))
        rows.append(row)
    return rows


def _hypsometric(t):
    """Sea-to-peak colormap: deep blue -> shallow -> green -> brown -> white."""
    stops = [
        (0.00, (10, 30, 90)), (0.25, (40, 90, 160)), (0.40, (60, 150, 120)),
        (0.50, (140, 180, 100)), (0.60, (170, 150, 90)), (0.75, (150, 110, 70)),
        (0.90, (200, 190, 180)), (1.00, (255, 255, 255)),
    ]
    for s in range(len(stops) - 1):
        t0, c0 = stops[s]
        t1, c1 = stops[s + 1]
        if t0 <= t <= t1:
            f = (t - t0) / (t1 - t0)
            return tuple(int(round(c0[i] + (c1[i] - c0[i]) * f)) for i in range(3))
    return stops[-1][1]


def combine_shaded(hs_rows, cr_rows):
    """Multiply hypsometric color by hillshade shading -> shaded-relief RGB.

    hs_rows: list of rows of int (0..255). cr_rows: list of rows of (r,g,b).
    Returns list of rows of (r,g,b) with the terrain lighting baked in.
    """
    rows = []
    for hs_row, cr_row in zip(hs_rows, cr_rows):
        row = []
        for shade, (r, g, b) in zip(hs_row, cr_row):
            f = 0.30 + 0.70 * (shade / 255.0)
            row.append((int(round(r * f)), int(round(g * f)), int(round(b * f))))
        rows.append(row)
    return rows


def landmask(a, n):
    """Binary land/water mask at n x n (central sample per block).

    255 = land (elev >= 0), 0 = water (elev < 0), 128 = void.
    """
    k = SIDE // n
    rows = []
    for bi in range(n):
        row = []
        i0 = bi * k
        for bj in range(n):
            j0 = bj * k
            v = a[i0 * SIDE + j0]
            if v == VOID:
                row.append(128)
            elif v >= 0:
                row.append(255)
            else:
                row.append(0)
        rows.append(row)
    return rows


# --------------------------------------------------------------------------
# Slope (degrees) from central differences, geographic spacing
# --------------------------------------------------------------------------
METERS_PER_DEG_LAT = 111320.0          # meters per degree of latitude
METERS_PER_ARCSEC_LAT = METERS_PER_DEG_LAT / 3600.0


def slope_raster(a, n):
    """Terrain slope in degrees at n x n (central difference over one block).

    Uses the WGS84 arc-second ground spacing (latitude-corrected for the
    east-west direction). Returns (rows, stats); rows is a list of rows of
    float-or-None (None only for cells touching a void sample).
    """
    k = SIDE // n
    rows = []
    vals = []
    for bi in range(n):
        row = []
        i0 = bi * k
        lat = NORTH - i0 / (SIDE - 1)
        coslat = math.cos(math.radians(lat))
        dx_m = k * METERS_PER_ARCSEC_LAT * coslat
        dy_m = k * METERS_PER_ARCSEC_LAT
        for bj in range(n):
            j0 = bj * k

            def g(di, dj):
                ii = max(0, min(SIDE - 1, i0 + di))
                jj = max(0, min(SIDE - 1, j0 + dj))
                v = a[ii * SIDE + jj]
                return None if v == VOID else float(v)

            hw = g(0, -k)
            he = g(0, k)
            hn = g(-k, 0)
            hs = g(k, 0)
            if hw is None or he is None or hn is None or hs is None:
                row.append(None)
                continue
            dzdx = (he - hw) / (2 * dx_m)
            dzdy = (hs - hn) / (2 * dy_m)
            deg = math.degrees(math.atan(math.hypot(dzdx, dzdy)))
            row.append(round(deg, 2))
            vals.append(deg)
        rows.append(row)

    if not vals:
        return rows, {"cells": 0}
    sv = sorted(vals)
    mean = sum(vals) / len(vals)
    var = sum((v - mean) ** 2 for v in vals) / len(vals)

    def pct(p):
        idx = int(round(p / 100.0 * (len(sv) - 1)))
        return sv[idx]

    stats = {
        "cells": len(vals),
        "min_deg": round(min(vals), 3),
        "max_deg": round(max(vals), 3),
        "mean_deg": round(mean, 3),
        "median_deg": round(pct(50), 3),
        "p95_deg": round(pct(95), 3),
        "std_deg": round(math.sqrt(var), 3),
    }
    # slope histogram (64 bins from 0 to max)
    BINS = 64
    lo = 0.0
    hi = stats["max_deg"]
    counts = [0] * BINS
    span = hi - lo if hi > lo else 1.0
    for v in vals:
        b = int((v - lo) * BINS / span)
        if b >= BINS:
            b = BINS - 1
        elif b < 0:
            b = 0
        counts[b] += 1
    stats["histogram"] = {
        "bins": BINS,
        "lo_deg": lo,
        "hi_deg": hi,
        "counts": counts,
    }
    return rows, stats


def ruggedness_raster(a, n):
    """Terrain ruggedness (standard deviation of elevation in block) at n x n.
    Returns (rows, stats) where rows is list of rows of float-or-None (meters std dev).
    """
    k = SIDE // n
    rows = []
    vals = []
    for bi in range(n):
        row = []
        i0 = bi * k
        for bj in range(n):
            j0 = bj * k
            # collect valid elevations in block
            vals_block = []
            for ii in range(i0, i0 + k):
                base = ii * SIDE + j0
                for jj in range(k):
                    v = a[base + jj]
                    if v != VOID:
                        vals_block.append(float(v))
            if not vals_block:
                row.append(None)
                continue
            m = sum(vals_block) / len(vals_block)
            var = sum((v - m) ** 2 for v in vals_block) / len(vals_block)
            std = math.sqrt(var)
            row.append(round(std, 2))
            vals.append(std)
        rows.append(row)
    if not vals:
        return rows, {"cells": 0}
    sv = sorted(vals)
    mean = sum(vals) / len(vals)
    var = sum((v - mean) ** 2 for v in vals) / len(vals)
    def pct(p):
        idx = int(round(p / 100.0 * (len(sv) - 1)))
        return sv[idx]
    stats = {
        "cells": len(vals),
        "min_m": round(min(vals), 3),
        "max_m": round(max(vals), 3),
        "mean_m": round(mean, 3),
        "median_m": round(pct(50), 3),
        "p95_m": round(pct(95), 3),
        "std_m": round(math.sqrt(var), 3),
    }
    # ruggedness histogram (64 bins from 0 to max)
    BINS = 64
    lo = 0.0
    hi = stats["max_m"] if stats["max_m"] > 0 else 1.0
    counts = [0] * BINS
    span = hi - lo if hi > lo else 1.0
    for v in vals:
        b = int((v - lo) * BINS / span)
        if b >= BINS:
            b = BINS - 1
        elif b < 0:
            b = 0
        counts[b] += 1
    stats["histogram"] = {
        "bins": BINS,
        "lo_m": lo,
        "hi_m": hi,
        "counts": counts,
    }
    return rows, stats

def tpi_raster(a, n):
    """Topographic Position Index (TPI) at n x n.
    TPI = cell elevation - mean elevation of 8-neighbourhood (block-averaged).
    Returns (rows, stats) where rows is list of rows of float-or-None (meters).
    """
    k = SIDE // n
    # pre-compute block-averaged elevations for fast neighbourhood access
    grid = downsample(a, n)
    rows = []
    vals = []
    for bi in range(n):
        row = []
        for bj in range(n):
            v = grid[bi][bj]
            if v is None:
                row.append(None)
                continue
            # collect 8-neighbourhood
            neigh = []
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    if di == 0 and dj == 0:
                        continue
                    ni = bi + di
                    nj = bj + dj
                    if 0 <= ni < n and 0 <= nj < n:
                        nv = grid[ni][nj]
                        if nv is not None:
                            neigh.append(nv)
            if not neigh:
                row.append(0.0)
                vals.append(0.0)
                continue
            mean_n = sum(neigh) / len(neigh)
            tpi = float(v - mean_n)
            row.append(round(tpi, 2))
            vals.append(tpi)
        rows.append(row)
    if not vals:
        return rows, {"cells": 0}
    sv = sorted(vals)
    mean = sum(vals) / len(vals)
    var = sum((v - mean) ** 2 for v in vals) / len(vals)
    def pct(p):
        idx = int(round(p / 100.0 * (len(sv) - 1)))
        return sv[idx]
    stats = {
        "cells": len(vals),
        "min_m": round(min(vals), 3),
        "max_m": round(max(vals), 3),
        "mean_m": round(mean, 3),
        "median_m": round(pct(50), 3),
        "p95_m": round(pct(95), 3),
        "p05_m": round(pct(5), 3),
        "std_m": round(math.sqrt(var), 3),
    }
    # TPI histogram (64 bins)
    BINS = 64
    lo = stats["min_m"]
    hi = stats["max_m"]
    counts = [0] * BINS
    span = hi - lo if hi > lo else 1.0
    for v in vals:
        b = int((v - lo) * BINS / span)
        if b >= BINS:
            b = BINS - 1
        elif b < 0:
            b = 0
        counts[b] += 1
    stats["histogram"] = {
        "bins": BINS,
        "lo_m": lo,
        "hi_m": hi,
        "counts": counts,
    }
    return rows, stats

def aspect_raster(a, n):
    """Aspect in degrees (0-360) at n x n using central differences.
    Returns (rows, stats); rows is list of rows of float-or-None.
    Flat cells (<0.5°) are set to None for visual clarity.
    """
    k = SIDE // n
    rows = []
    vals = []
    for bi in range(n):
        row = []
        i0 = bi * k
        lat = NORTH - i0 / (SIDE - 1)
        coslat = math.cos(math.radians(lat))
        dx_m = k * METERS_PER_ARCSEC_LAT * coslat
        dy_m = k * METERS_PER_ARCSEC_LAT
        for bj in range(n):
            j0 = bj * k

            def g(di, dj):
                ii = max(0, min(SIDE - 1, i0 + di))
                jj = max(0, min(SIDE - 1, j0 + dj))
                v = a[ii * SIDE + jj]
                return None if v == VOID else float(v)

            hw = g(0, -k)
            he = g(0, k)
            hn = g(-k, 0)
            hs = g(k, 0)
            if hw is None or he is None or hn is None or hs is None:
                row.append(None)
                continue
            dzdx = (he - hw) / (2 * dx_m)
            dzdy = (hs - hn) / (2 * dy_m)
            slope = math.hypot(dzdx, dzdy)
            if slope < 1e-6:
                row.append(None)
                continue
            # aspect: direction of steepest descent, 0 = north, clockwise
            asp_rad = math.atan2(dzdx, dzdy)
            asp_deg = (math.degrees(asp_rad) + 360) % 360
            row.append(round(asp_deg, 2))
            vals.append(asp_deg)
        rows.append(row)

    if not vals:
        return rows, {"cells": 0}
    sv = sorted(vals)
    mean = sum(vals) / len(vals)
    var = sum((v - mean) ** 2 for v in vals) / len(vals)

    def pct(p):
        idx = int(round(p / 100.0 * (len(sv) - 1)))
        return sv[idx]

    stats = {
        "cells": len(vals),
        "min_deg": round(min(vals), 3),
        "max_deg": round(max(vals), 3),
        "mean_deg": round(mean, 3),
        "median_deg": round(pct(50), 3),
        "p95_deg": round(pct(95), 3),
        "std_deg": round(math.sqrt(var), 3),
    }
    # aspect histogram (64 bins 0-360°)
    BINS = 64
    lo = 0.0
    hi = 360.0
    counts = [0] * BINS
    span = hi - lo
    for v in vals:
        b = int((v - lo) * BINS / span)
        if b >= BINS:
            b = BINS - 1
        elif b < 0:
            b = 0
        counts[b] += 1
    stats["histogram"] = {
        "bins": BINS,
        "lo_deg": lo,
        "hi_deg": hi,
        "counts": counts,
    }
    return rows, stats


def _slope_color(deg, max_deg=45.0):
    """Flat->steep colormap: green -> yellow -> orange -> red -> white."""
    t = min(1.0, max(0.0, deg / max_deg if max_deg > 0 else 0.0))
    stops = [
        (0.00, (34, 74, 34)), (0.25, (120, 160, 60)), (0.50, (220, 200, 60)),
        (0.70, (230, 140, 50)), (0.85, (200, 60, 40)), (1.00, (255, 255, 255)),
    ]
    for s in range(len(stops) - 1):
        t0, c0 = stops[s]
        t1, c1 = stops[s + 1]
        if t0 <= t <= t1:
            f = (t - t0) / (t1 - t0)
            return tuple(int(round(c0[i] + (c1[i] - c0[i]) * f)) for i in range(3))
    return stops[-1][1]


def _hsv_to_rgb(h, s, v):
    """Convert HSV (h in 0-1, s,v in 0-1) to RGB tuple 0-255."""
    h_i = int(h * 6)
    f = h * 6 - h_i
    p = v * (1 - s)
    q = v * (1 - f * s)
    t = v * (1 - (1 - f) * s)
    i = h_i % 6
    if i == 0:
        r, g, b = v, t, p
    elif i == 1:
        r, g, b = q, v, p
    elif i == 2:
        r, g, b = p, v, t
    elif i == 3:
        r, g, b = p, q, v
    elif i == 4:
        r, g, b = t, p, v
    else:
        r, g, b = v, p, q
    return (int(round(r * 255)), int(round(g * 255)), int(round(b * 255)))


def _aspect_color(deg):
    """Aspect colormap: hue wheel 0-360° -> rainbow (flat = dark)."""
    # Map aspect to hue (0=red north, clockwise). Flat cells handled upstream.
    h = (deg % 360) / 360.0
    # Slightly desaturate for visual comfort
    r, g, b = _hsv_to_rgb(h, 0.85, 0.9)
    return (r, g, b)


# --------------------------------------------------------------------------
# Rover route: least-cost path over the downsampled terrain grid (Dijkstra)
# --------------------------------------------------------------------------
ROVER_GRID_N = 1080          # planning grid (higher resolution, matches mesh for visual richness)
ROVER_MAX_SLOPE_DEG = 30.0  # traversability limit (steepness barrier)
ROVER_CLIMB_WEIGHT = 6.0    # cost weight on ascent (rover energy proxy)


def _route_index(lat, lon, n):
    """Nearest planning-grid cell index for a geographic coordinate."""
    i = int(round((NORTH - lat) / (NORTH - SOUTH) * (n - 1)))
    j = int(round((lon - WEST) / (EAST - WEST) * (n - 1)))
    return (max(0, min(n - 1, i)), max(0, min(n - 1, j)))


def _cell_latlon(i, j, n):
    """Geographic coordinate of the center of planning-grid cell (i, j)."""
    return (NORTH - i / (n - 1) * (NORTH - SOUTH),
            WEST + j / (n - 1) * (EAST - WEST))


def rover_route(a, n=ROVER_GRID_N, start_latlon=None, goal_latlon=None,
                max_slope_deg=ROVER_MAX_SLOPE_DEG,
                climb_weight=ROVER_CLIMB_WEIGHT):
    """Plan a rover traverse between two points on the tile.

    Dijkstra least-cost path over the n x n block-averaged grid using
    8-connected moves. Cost of a move = horizontal distance (meters)
    + climb_weight * ascent (meters); a rover-energy proxy that prefers
    gentle, low-climb corridors. Cells with block-average elevation < 0 m
    (water) are impassable, as are moves steeper than max_slope_deg
    (grade computed from the block-averaged heights and true geographic
    cell spacing). Returns (waypoints, stats); waypoints start-to-goal,
    each {lat, lon, elev_m, dist_m, slope_deg}.
    """
    if start_latlon is None:
        start_latlon = (37.7749, -122.4194)    # SF downtown
    if goal_latlon is None:
        goal_latlon = (37.6888, -122.4424)     # San Bruno Mountain (Radio Peak)

    grid = downsample(a, n)
    start = _route_index(*start_latlon, n)
    goal = _route_index(*goal_latlon, n)

    def elev(i, j):
        return grid[i][j]

    if elev(*start) is None or elev(*start) < 0:
        raise ValueError(f"start cell {start} is water/void")
    if elev(*goal) is None or elev(*goal) < 0:
        raise ValueError(f"goal cell {goal} is water/void")

    max_grade = math.tan(math.radians(max_slope_deg))
    # Geographic cell spacing (meters) per grid row; varies with latitude.
    cell_dy = (NORTH - SOUTH) / (n - 1) * METERS_PER_DEG_LAT
    lat0 = (NORTH + SOUTH) / 2.0
    cell_dx_mid = (EAST - WEST) / (n - 1) * METERS_PER_DEG_LAT * \
        math.cos(math.radians(lat0))

    def move_cost(i, j, ni, nj):
        """Cost of moving between adjacent traversable cells, else None."""
        e0, e1 = grid[i][j], grid[ni][nj]
        if e0 is None or e1 is None or e0 < 0 or e1 < 0:
            return None                      # water or void
        di, dj = ni - i, nj - j
        lat = NORTH - (i + di / 2.0) / (n - 1) * (NORTH - SOUTH)
        dx = abs(dj) * cell_dx_mid * math.cos(math.radians(lat)) / \
            math.cos(math.radians(lat0))
        dy = abs(di) * cell_dy
        dist = math.hypot(dx, dy)
        if dist <= 0:
            return None
        dh = e1 - e0
        if abs(dh) / dist > max_grade:       # too steep for the rover
            return None
        cost = dist + climb_weight * max(0.0, dh)
        return cost, dist, dh

    INF = float("inf")
    start_key = start
    dist_to = {start_key: 0.0}
    prev = {}
    visited = set()
    pq = [(0.0, start_key)]
    found = False
    while pq:
        d, u = heapq.heappop(pq)
        if u in visited:
            continue
        visited.add(u)
        if u == goal:
            found = True
            break
        ui, uj = u
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                if di == 0 and dj == 0:
                    continue
                v = (ui + di, uj + dj)
                if v[0] < 0 or v[0] >= n or v[1] < 0 or v[1] >= n:
                    continue
                mc = move_cost(ui, uj, v[0], v[1])
                if mc is None:
                    continue
                step, _, _ = mc
                nd = d + step
                if nd < dist_to.get(v, INF):
                    dist_to[v] = nd
                    prev[v] = u
                    heapq.heappush(pq, (nd, v))
    if not found:
        raise ValueError("no traversable route between start and goal")

    # Reconstruct path (goal -> start), then reverse
    path = [goal]
    while path[-1] != start:
        path.append(prev[path[-1]])
    path.reverse()

    # Build waypoints with cumulative distance, slope, and elevation
    waypoints = []
    cum = 0.0
    for idx, (i, j) in enumerate(path):
        lat, lon = _cell_latlon(i, j, n)
        e_grid = grid[i][j]
        # refine elevation to exact source sample for accuracy (reported elevation)
        i_src, j_src = latlon_to_index(lat, lon)
        if 0 <= i_src < SIDE and 0 <= j_src < SIDE:
            e_exact = a[i_src * SIDE + j_src]
            if e_exact != VOID:
                e = float(e_exact)
            else:
                e = float(e_grid) if e_grid is not None else 0.0
        else:
            e = float(e_grid) if e_grid is not None else 0.0
        # slope must be computed from the grid elevations used for planning to stay consistent with the 30° impassable barrier
        e_plan = float(e_grid) if e_grid is not None else 0.0
        if idx == 0:
            slope_deg = 0.0
        else:
            pi, pj = path[idx - 1]
            pe = grid[pi][pj]
            pe_plan = float(pe) if pe is not None else 0.0
            lat_m = NORTH - (i + pi) / 2.0 / (n - 1) * (NORTH - SOUTH)
            dx = abs(j - pj) * cell_dx_mid * math.cos(math.radians(lat_m)) / \
                math.cos(math.radians(lat0))
            dy = abs(i - pi) * cell_dy
            seg = math.hypot(dx, dy)
            slope_deg = math.degrees(math.atan(abs(e_plan - pe_plan) / seg)) if seg > 0 else 0.0
            cum += seg
        waypoints.append({
            "lat": round(lat, 5),
            "lon": round(lon, 5),
            "elev_m": round(e, 2),
            "dist_m": round(cum, 1),
            "slope_deg": round(slope_deg, 2),
        })

    # Route statistics (measured from the planned path)
    total_dist = waypoints[-1]["dist_m"]
    ascent = 0.0
    descent = 0.0
    max_slope = 0.0
    for k in range(1, len(waypoints)):
        dh = waypoints[k]["elev_m"] - waypoints[k - 1]["elev_m"]
        if dh > 0:
            ascent += dh
        else:
            descent += -dh
        max_slope = max(max_slope, waypoints[k]["slope_deg"])
    # helper for exact elevation
    def _exact_elev(lat, lon):
        i, j = latlon_to_index(lat, lon)
        if 0 <= i < SIDE and 0 <= j < SIDE:
            v = a[i * SIDE + j]
            return float(v) if v != VOID else None
        return None

    stats = {
        "algorithm": "Dijkstra least-cost path, 8-connected, "
                     f"{n}x{n} block-averaged SRTM grid",
        "cost_model": f"cost = horizontal distance (m) + {climb_weight} "
                      f"x ascent (m); water (block elev < 0 m) impassable; "
                      f"moves steeper than {max_slope_deg} deg impassable",
        "start": {"name": "San Francisco (downtown)",
                  "lat": start_latlon[0], "lon": start_latlon[1],
                  "elev_m": _exact_elev(start_latlon[0], start_latlon[1])},
        "goal": {"name": "San Bruno Mountain (Radio Peak area)",
                 "lat": goal_latlon[0], "lon": goal_latlon[1],
                 "elev_m": _exact_elev(goal_latlon[0], goal_latlon[1])},
        "waypoints": len(waypoints),
        "distance_m": round(total_dist, 1),
        "distance_km": round(total_dist / 1000.0, 3),
        "total_ascent_m": round(ascent, 1),
        "total_descent_m": round(descent, 1),
        "max_slope_deg": round(max_slope, 2),
        "max_elev_m": max(w["elev_m"] for w in waypoints),
        "min_elev_m": min(w["elev_m"] for w in waypoints),
        "visited_cells": len(visited),
        "note": "Illustrative traverse planning demonstration on real "
                "measured SRTM elevations; not a certified rover route.",
    }
    return waypoints, stats



def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    a = read_hgt()

    stats = compute_stats(a)
    stats["land_percent"] = round(100.0 * stats["land_samples"] / stats["valid_samples"], 3)
    stats["water_percent"] = round(100.0 * stats["water_samples"] / stats["valid_samples"], 3)
    stats["source"] = "SRTM HGT tile N37W123 (1 arc-second), supplied input"
    stats["units"] = "meters"
    stats["void_sentinel"] = VOID

    # Elevation histogram (equal-width bins over the full measured range)
    HIST_BINS = 64
    hist_counts = compute_histogram(a, HIST_BINS, stats["min_m"], stats["max_m"])
    stats["histogram"] = {
        "bins": HIST_BINS,
        "lo_m": stats["min_m"],
        "hi_m": stats["max_m"],
        "counts": hist_counts,
    }

    # Hypsometric curve: cumulative fraction of valid samples at or below each
    # bin's upper edge (derived directly from the histogram).
    cum = 0
    cum_counts = []
    n_valid = stats["valid_samples"]
    for c in hist_counts:
        cum += c
        cum_counts.append(round(cum / n_valid, 6) if n_valid else 0.0)
    stats["hypsometric"] = {
        "bins": HIST_BINS,
        "lo_m": stats["min_m"],
        "hi_m": stats["max_m"],
        "cum_frac": cum_counts,
    }

    # Spot elevations at known landmarks (nearest grid sample, measured).
    def spot(name, lat, lon):
        i, j = latlon_to_index(lat, lon)
        if not (0 <= i < SIDE and 0 <= j < SIDE):
            return {"name": name, "lat": lat, "lon": lon, "elev_m": None,
                    "in_tile": False}
        return {"name": name, "lat": lat, "lon": lon,
                "elev_m": a[i * SIDE + j], "in_tile": True}

    stats["spot_elevations"] = [
        spot("San Francisco (downtown)", 37.7749, -122.4194),
        spot("Oakland (downtown)", 37.8044, -122.2712),
        spot("Half Moon Bay", 37.4636, -122.4286),
        spot("San Bruno Mountain (Radio Peak)", 37.6888, -122.4424),
        spot("Mount Tamalpais (East Peak)", 37.9275, -122.5914),
        spot("Point Reyes (lighthouse)", 37.9957, -123.0232),
    ]

    # Downsampled mesh (1080x1080) for the 3D preview - higher resolution for 1920x1080 visual richness
    MESH_N = 1080
    grid = downsample(a, MESH_N)
    flat = [cell for row in grid for cell in row]
    mesh = {
        "tile": TILE,
        "north": NORTH, "south": SOUTH, "west": WEST, "east": EAST,
        "grid_n": MESH_N,
        "block_size": SIDE // MESH_N,
        "units": "meters",
        "void_sentinel": VOID,
        "min_m": min(v for v in flat if v is not None),
        "max_m": max(v for v in flat if v is not None),
        "heights": flat,
    }
    # Downsample error map (RMS std dev within block) for visual quality assessment
    k_err = SIDE // MESH_N
    err_rows = []
    err_vals = []
    for bi in range(MESH_N):
        row = []
        i0 = bi * k_err
        for bj in range(MESH_N):
            j0 = bj * k_err
            vals = []
            for ii in range(i0, i0 + k_err):
                base = ii * SIDE + j0
                for jj in range(k_err):
                    v = a[base + jj]
                    if v != VOID:
                        vals.append(float(v))
            if vals:
                m = sum(vals) / len(vals)
                var = sum((v - m) ** 2 for v in vals) / len(vals)
                std = math.sqrt(var)
            else:
                std = 0.0
            row.append(std)
            err_vals.append(std)
        err_rows.append(row)
    max_err = max(err_vals) if err_vals else 1.0
    err_png_rows = []
    for row in err_rows:
        png_row = [int(round(255 * min(1.0, v / max_err))) for v in row]
        err_png_rows.append(png_row)
    write_png_gray(os.path.join(OUT_DIR, "downsample_error.png"), MESH_N, MESH_N, err_png_rows)

    # Higher-resolution sampling grid (1080x1080) for interactive click-to-sample
    SAMPLE_N = 1080
    sgrid = downsample(a, SAMPLE_N)
    sample_grid = {
        "tile": TILE,
        "north": NORTH, "south": SOUTH, "west": WEST, "east": EAST,
        "grid_n": SAMPLE_N,
        "block_size": SIDE // SAMPLE_N,
        "units": "meters",
        "heights": [cell for row in sgrid for cell in row],
    }

    # Profiles
    prof_ew = profile_row(a, int(round((NORTH - 37.75) * (SIDE - 1))))
    prof_ns = profile_col(a, int(round((-122.5 - WEST) * (SIDE - 1))))
    prof_diag = profile_diagonal(a, step=20)

    # Raster art
    hs_n = 1920
    hs = hillshade(a, hs_n)
    write_png_gray(os.path.join(OUT_DIR, "hillshade.png"), hs_n, hs_n, hs)
    cr_n = 1920
    cr = color_relief(a, cr_n, stats["min_m"], stats["max_m"])
    write_png_rgb(os.path.join(OUT_DIR, "color_relief.png"), cr_n, cr_n, cr)
    # Shaded relief (hillshade x hypsometric color) + land/water mask
    sr = combine_shaded(hs, cr)
    write_png_rgb(os.path.join(OUT_DIR, "shaded_relief.png"), hs_n, hs_n, sr)
    lm = landmask(a, hs_n)
    write_png_gray(os.path.join(OUT_DIR, "landmask.png"), hs_n, hs_n, lm)

    # Slope raster (derived from measured elevations) + statistics
    slope_n = 1920
    slope_rows, slope_stats = slope_raster(a, slope_n)
    max_slope = slope_stats.get("max_deg", 45.0) or 45.0
    slope_rgb = [[_slope_color(v, max_slope) if v is not None else (0, 0, 0)
                  for v in row] for row in slope_rows]
    write_png_rgb(os.path.join(OUT_DIR, "slope.png"), slope_n, slope_n, slope_rgb)
    stats["slope"] = slope_stats

    # Aspect raster (derived from measured elevations)
    aspect_rows, aspect_stats = aspect_raster(a, slope_n)
    aspect_rgb = [[_aspect_color(v) if v is not None else (0, 0, 0)
                   for v in row] for row in aspect_rows]
    write_png_rgb(os.path.join(OUT_DIR, "aspect.png"), slope_n, slope_n, aspect_rgb)
    stats["aspect"] = aspect_stats

    # Ruggedness raster (standard deviation of elevation within block)
    rugged_n = 1080
    rugged_rows, rugged_stats = ruggedness_raster(a, rugged_n)
    max_rug = rugged_stats.get("max_m", 1.0) or 1.0
    def _rugged_color(std, max_std):
        t = min(1.0, max(0.0, std / max_std if max_std > 0 else 0.0))
        # grayscale to red ramp
        if t < 0.5:
            v = int(round(255 * (1 - t*2)))
            return (v, v, 255 - v)
        else:
            v = int(round(255 * (t - 0.5) * 2))
            return (255, int(round(255 * (1 - t))), int(round(255 * (1 - t))))
    rugged_rgb = [[_rugged_color(v, max_rug) if v is not None else (0,0,0)
                   for v in row] for row in rugged_rows]
    write_png_rgb(os.path.join(OUT_DIR, "ruggedness.png"), rugged_n, rugged_n, rugged_rgb)
    stats["ruggedness"] = rugged_stats

    # Topographic Position Index (TPI) raster
    tpi_n = 900
    tpi_rows, tpi_stats = tpi_raster(a, tpi_n)
    # color mapping: negative (valley) blue, zero grey, positive (ridge) red
    tpi_min = tpi_stats.get("min_m", -1.0)
    tpi_max = tpi_stats.get("max_m", 1.0)
    def _tpi_color(v):
        if v is None:
            return (0,0,0)
        if tpi_max == tpi_min:
            t = 0.5
        else:
            t = (v - tpi_min) / (tpi_max - tpi_min)
        t = max(0.0, min(1.0, t))
        # blue -> white -> red
        if t < 0.5:
            f = t / 0.5
            r = int(round(255 * f))
            g = int(round(255 * f))
            b = 255
        else:
            f = (t - 0.5) / 0.5
            r = 255
            g = int(round(255 * (1 - f)))
            b = int(round(255 * (1 - f)))
        return (r, g, b)
    tpi_rgb = [[_tpi_color(v) if v is not None else (0,0,0) for v in row] for row in tpi_rows]
    write_png_rgb(os.path.join(OUT_DIR, "tpi.png"), tpi_n, tpi_n, tpi_rgb)
    stats["tpi"] = tpi_stats
    tpi_grid = {
        "tile": TILE,
        "north": NORTH, "south": SOUTH, "west": WEST, "east": EAST,
        "grid_n": tpi_n,
        "units": "meters",
        "heights": [v for row in tpi_rows for v in row],
    }
    with open(os.path.join(OUT_DIR, "tpi_grid.json"), "w") as f:
        json.dump(tpi_grid, f)

    # Slope sampling grid for interactive click-to-sample
    slope_grid = {
        "tile": TILE,
        "north": NORTH, "south": SOUTH, "west": WEST, "east": EAST,
        "grid_n": slope_n,
        "units": "degrees",
        "heights": [v for row in slope_rows for v in row],
    }

    # Aspect sampling grid for interactive click-to-sample
    aspect_grid = {
        "tile": TILE,
        "north": NORTH, "south": SOUTH, "west": WEST, "east": EAST,
        "grid_n": slope_n,
        "units": "degrees",
        "heights": [v for row in aspect_rows for v in row],
    }

    # Rover traverse: least-cost path SF downtown -> Mount Tamalpais,
    # planned on the block-averaged grid with water and steepness barriers.
    route_wps, route_stats = rover_route(a)
    stats["rover_route"] = route_stats

    # Write outputs
    with open(os.path.join(OUT_DIR, "results.json"), "w") as f:
        json.dump(stats, f, indent=2)

    with open(os.path.join(OUT_DIR, "rover_route.json"), "w") as f:
        json.dump({"tile": TILE, "stats": route_stats,
                   "waypoints": route_wps}, f)

    with open(os.path.join(OUT_DIR, "mesh.json"), "w") as f:
        json.dump(mesh, f)

    with open(os.path.join(OUT_DIR, "sample_grid.json"), "w") as f:
        json.dump(sample_grid, f)

    with open(os.path.join(OUT_DIR, "slope_grid.json"), "w") as f:
        json.dump(slope_grid, f)

    with open(os.path.join(OUT_DIR, "aspect_grid.json"), "w") as f:
        json.dump(aspect_grid, f)

    def write_profile_csv(path, pts):
        with open(path, "w") as f:
            f.write("lat,lon,elev_m\n")
            for p in pts:
                f.write(f"{p['lat']},{p['lon']},{p['elev_m']}\n")

    write_profile_csv(os.path.join(OUT_DIR, "profile_ew.csv"), prof_ew)
    write_profile_csv(os.path.join(OUT_DIR, "profile_ns.csv"), prof_ns)
    write_profile_csv(os.path.join(OUT_DIR, "profile_diag.csv"), prof_diag)

    # Downsampled grid as CSV (data.csv)
    with open(os.path.join(OUT_DIR, "data.csv"), "w") as f:
        f.write("row,col,elev_m\n")
        for i, row in enumerate(grid):
            for j, v in enumerate(row):
                f.write(f"{i},{j},{'' if v is None else v}\n")

    print(json.dumps(stats, indent=2))
    print(f"mesh.json: {MESH_N}x{MESH_N} = {len(flat)} cells")
    print(f"sample_grid.json: {SAMPLE_N}x{SAMPLE_N} = {len(sample_grid['heights'])} cells")
    print("wrote results.json, mesh.json, sample_grid.json, slope_grid.json, aspect_grid.json, data.csv, profiles, "
          "hillshade.png, color_relief.png, shaded_relief.png, landmask.png, slope.png, aspect.png")


if __name__ == "__main__":
    main()