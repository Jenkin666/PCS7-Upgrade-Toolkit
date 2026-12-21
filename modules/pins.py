"""Offline detection adapted from 01_pcs7_cfc_block_change/pcs7_cfc_change.py. No desktop actions."""
from dataclasses import dataclass
import cv2
import numpy as np

PIN_CELL_RGB    = (234, 234, 234)
PIN_CELL_MIN_W  = 20
PIN_CELL_MIN_H  = 6
PIN_CELL_MAX_H  = 30
PIN_SIDE_TOL    = 8
WIRE_START_SEARCH  = 4
WIRE_DARK_MAX      = 90
WIRE_COLOR_MAX     = 210
WIRE_COLOR_MIN_SAT = 70
FRAME_MAX_W     = 4
FRAME_DARK_MAX  = 60
PIN_GRAB_DX_IN  = 0
PIN_GRAB_DX_OUT = 0
CONST_HALF_H  = 6
CONST_INK_MAX = 200
CONST_MAX_GAP = 6


@dataclass
class Pin:
    side: str                 # "in" (left) / "out" (right)
    index: int                # 0-based, top → bottom on that side
    cell: tuple               # (x, y, w, h) image coords
    wire_y: int               # row of the wire / stub (image coords)
    wire_len: int             # length of the line leaving the block
    bend: bool                # line turns vertical at its end
    connected: bool
    grab: tuple               # drag start point (SCREEN coords)
    name: str = "?"
    score: float = 0.0
    margin: float = 0.0        # template match score
    end_x: int = -1           # outer end of the wire / stub (image x)
    value: str = ""


def _line_mask(rgb):
    r,g,b=cv2.split(rgb)
    mx,mn=cv2.max(cv2.max(r,g),b),cv2.min(cv2.min(r,g),b)
    return (mx < WIRE_DARK_MAX) | ((mx <= WIRE_COLOR_MAX) & ((mx-mn)>=WIRE_COLOR_MIN_SAT))


def _run_length(row, max_gap):
    """Length of the line starting near index 0 (gaps ≤ WIRE_GAP_TOL)."""
    n = len(row)
    start = next((i for i in range(min(WIRE_START_SEARCH + 1, n)) if row[i]),
                 None)
    if start is None:
        return 0, 0
    end, gap = start, 0
    for i in range(start, n):
        if row[i]:
            end, gap = i, 0
        else:
            gap += 1
            if gap > max_gap:
                break
    return end - start + 1, end


def _find_pin_cells(rgb, bx, by, bw, bh, tolerance):
    sub = rgb[by:by + bh, bx:bx + bw].astype(np.int16)
    ref = np.array(PIN_CELL_RGB, dtype=np.int16)
    mask = (np.abs(sub - ref) <= tolerance).all(axis=2).astype(np.uint8)
    contours, _ = cv2.findContours(mask * 255, cv2.RETR_EXTERNAL,
                                   cv2.CHAIN_APPROX_SIMPLE)
    cells = {"in": [], "out": []}
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        if w < PIN_CELL_MIN_W or not (PIN_CELL_MIN_H <= h <= PIN_CELL_MAX_H):
            continue
        if x <= PIN_SIDE_TOL:
            cells["in"].append((bx + x, by + y, w, h))
        elif bw - (x + w) <= PIN_SIDE_TOL:
            cells["out"].append((bx + x, by + y, w, h))
    for side in cells:
        cells[side].sort(key=lambda r: r[1])
    return cells


def _measure_wire(line, side, cell, bx, bw, opts):
    length=opts["wireScan"]
    ih, iw = line.shape
    cx, cy, cw, ch = cell
    if side == "in":
        xs = np.arange(bx - 1, max(-1, bx - 1 - length), -1)
    else:
        xs = np.arange(bx + bw, min(iw, bx + bw + length))
    best_len, best_y, best_end = 0, cy + ch // 2, None
    if len(xs):
        for y in range(max(0, cy), min(ih, cy + ch)):
            length, end = _run_length(line[y, xs],opts["wireGap"])
            if length > best_len:
                best_len, best_y, best_end = length, y, end
    bend = False
    if best_len > FRAME_MAX_W:
        ex = xs[best_end]
        col = line[:, max(0, ex - 1):ex + 2].any(axis=1)
        up = down = 0
        while best_y - up - 1 >= 0 and col[best_y - up - 1]:
            up += 1
        while best_y + down + 1 < ih and col[best_y + down + 1]:
            down += 1
        bend = max(up, down) >= opts["bendMin"]
    end_x = int(xs[best_end]) if best_len > 0 else (bx - 1 if side == "in"
                                                    else bx + bw)
    return best_y, best_len, bend, end_x


def _cell_crop(gray, cell, pad=0):
    x, y, w, h = cell
    ih, iw = gray.shape
    return gray[max(0, y - pad):min(ih, y + h + pad),
                max(0, x - pad):min(iw, x + w + pad)]


def _match_name(gray, cell, templates):
    """→ (name, best_score, second_score)"""
    search = _cell_crop(gray, cell, pad=3)
    scores = {}
    for name, t in templates.items():
        tt = t[2:-2, 2:-2] if min(t.shape) > 6 else t
        if tt.shape[0] > search.shape[0] or tt.shape[1] > search.shape[1]:
            continue
        r = cv2.matchTemplate(search, tt, cv2.TM_CCOEFF_NORMED)
        key=name.split('@')[0]
        scores[key]=max(scores.get(key,0),cv2.minMaxLoc(r)[1])
    if not scores:
        return None, 0.0, 0.0
    scores=sorted(((v,k) for k,v in scores.items()),reverse=True)
    return scores[0][1], scores[0][0], scores[1][0] if len(scores) > 1 else 0.0


def _is_frame_px(px):
    r, g, b = (int(v) for v in px[:3])
    black = max(r, g, b) < FRAME_DARK_MAX
    blue = b >= 120 and r < 60 and g < 60
    return black or blue


def _frame_edge(rgb, side, cell, wy):
    """x of the outermost block-frame pixel on row wy next to the cell
    (= where the wire meets the blue block frame)."""
    cx, cy, cw, ch = cell
    iw = rgb.shape[1]
    step = -1 if side == "in" else 1
    x = cx - 1 if side == "in" else cx + cw          # first px outside cell
    edge = x
    for _ in range(FRAME_MAX_W):
        if not (0 <= x < iw) or not _is_frame_px(rgb[wy, x]):
            break
        edge = x
        x += step
    return edge


def _classify_digit(glyph):
    """glyph: bool mask of ONE character → "0" / "1" / "?".
    0 = hollow: middle rows have 2 ink runs (left + right side);
    1 = single stroke: middle rows have 1 ink run."""
    h = glyph.shape[0]
    if h < 4:
        return "?"
    runs = []
    for row in glyph[1:h - 1]:
        r = row.astype(np.int8)
        runs.append(int(np.sum(np.diff(np.concatenate(([0], r))) == 1)))
    if not runs:
        return "?"
    two = sum(1 for n in runs if n == 2)
    one = sum(1 for n in runs if n == 1)
    if two >= len(runs) * 0.6:
        return "0"
    if one >= len(runs) * 0.8:
        return "1"
    return "?"


def read_constant(rgb, wy, end_x, width):
    """Read the single-digit constant written left of an input stub.
    → "0" / "1" / "?" (text found but not a single 0/1) / "" (no text)"""
    ih, iw = rgb.shape[:2]
    x1 = end_x - 1                          # exclusive, left of the stub
    x0 = max(0, x1 - width)
    y0, y1 = max(0, wy - CONST_HALF_H), min(ih, wy + CONST_HALF_H + 1)
    if x1 <= x0:
        return ""
    ink = rgb[y0:y1, x0:x1].min(axis=2) < CONST_INK_MAX
    cols = ink.any(axis=0)
    if not cols.any():
        return ""
    # characters = column groups, scanned from the stub leftwards
    chars, x = [], len(cols) - 1
    while x >= 0 and not cols[x]:
        x -= 1
    if (len(cols) - 1 - x) > CONST_MAX_GAP:
        return ""                           # text too far from the stub
    while x >= 0:
        end = x
        while x >= 0 and cols[x]:
            x -= 1
        chars.append((x + 1, end))
        gap = 0
        while x >= 0 and not cols[x]:
            x -= 1
            gap += 1
        if gap > 3:                         # end of the word
            break
    if len(chars) != 1:
        return "?"                          # e.g. "16#0", "TRUE"
    a, b = chars[0]
    glyph = ink[:, a:b + 1]
    rows = np.where(glyph.any(axis=1))[0]
    return _classify_digit(glyph[rows[0]:rows[-1] + 1])


def planned_connection(rgb,box,row,templates,opts):
    # The selected block exposes separate grey cells. When CFC deselects it,
    # their background merges with the body but text and wire stubs stay put.
    from .operations import require
    bx,by,bw,bh=box
    cx,cy,cw,ch=row['cell']
    gx,gy=row['sourcePoint']
    side=row['side']
    edge=bx-1 if side=='in' else bx+bw
    require(bx<=cx<cx+cw<=bx+bw and by<=cy<=gy<cy+ch<=by+bh and
            abs(edge-gx)<=FRAME_MAX_W and
            (cx-bx if side=='in' else bx+bw-cx-cw)<=PIN_SIDE_TOL,
            '暂存旧块管脚坐标与初次识别不符 · '+row['name'])
    patch=rgb[cy-3:cy+ch+3,cx-3:cx+cw+3]
    gray=cv2.cvtColor(patch,cv2.COLOR_RGB2GRAY)
    name,score,second=_match_name(gray,(3,3,cw,ch),templates[side])
    require(name==row['name'] and score>=opts['minScore'] and score-second>=opts['margin'],
            '暂存旧块管脚名称或位置变化 · '+row['name'])
    top=max(0,gy-12)
    line=_line_mask(rgb[top:gy+13])
    _,length,bend,_=_measure_wire(line,side,(cx,gy-top-1,cw,3),bx,bw,opts)
    require(length>3,'未确认旧块管脚短线 · '+row['name'])
    return bool(length>=opts['wireMin'] or bend)


def detect_pins(rgb, block_rect, templates, opts):
    """All pins of a block: position, wire length, connected, name."""
    bx, by, bw, bh = block_rect
    # Limit the wire mask to the two strips beside this block.
    line = np.zeros(rgb.shape[:2],dtype=bool)
    y0,y1=max(0,by-12),by+bh+12
    x0,x1=max(0,bx-opts["wireScan"]-3),bx+bw+opts["wireScan"]+3
    line[y0:y1,x0:x1]=_line_mask(rgb[y0:y1,x0:x1])
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    cells = _find_pin_cells(rgb, bx, by, bw, bh, opts["pinTolerance"])
    pins = []
    for side in ("in", "out"):
        for i, cell in enumerate(cells[side]):
            wy, length, bend, end_x = _measure_wire(line, side, cell, bx, bw, opts)
            gx = _frame_edge(rgb, side, cell, wy) + (
                PIN_GRAB_DX_IN if side == "in" else PIN_GRAB_DX_OUT)
            p = Pin(side, i, cell, wy, length, bend,
                    connected=(length >= opts["wireMin"] or bend),
                    grab=(gx, wy), end_x=end_x)
            if side == "in" and not p.connected:
                p.value = read_constant(rgb, wy, end_x, opts["constWidth"])
            name, s1, s2 = _match_name(gray, cell, templates.get(side, {}))
            p.score = s1
            p.margin = s1 - s2
            if name and s1 >= opts["minScore"] and p.margin >= opts["margin"]:
                p.name = name
            else:
                p.name = f"?{side}{i}"
            pins.append(p)
    return pins
