"""Pure geometry and held-drag recognition from the original 04 cfc_layout.py."""
import math
import cv2
import numpy as np

def area(r):
    return max(0, r[2] - r[0]) * max(0, r[3] - r[1])

def is_overview(rgb, cfg):
    """Require long dark separators near all configured sheet boundaries."""
    gray = np.min(rgb, axis=2)
    h, w = gray.shape
    tolerance = cfg.get('overview_line_tolerance', 4)
    threshold = cfg.get('overview_line_coverage', .80)
    for r in cfg['cells'].values():
        x1, y1, x2, y2 = r
        if not (0 <= x1 < x2 <= w and 0 <= y1 < y2 <= h):
            return False
        for y in (y1, y2):
            strip = gray[max(0, y-tolerance):min(h, y+tolerance+1), x1:x2]
            if not strip.size or np.max(np.mean(strip < 100, axis=1)) < threshold:
                return False
        for x in (x1, x2):
            strip = gray[y1:y2, max(0, x-tolerance):min(w, x+tolerance+1)]
            if not strip.size or np.max(np.mean(strip < 100, axis=0)) < threshold:
                return False
    return True

def locate_grid(rgb, cfg):
    """Recover a translated overview only when all six cells move together."""
    if is_overview(rgb, cfg):
        return cfg['cells']
    dark = np.max(rgb, axis=2) < 100
    h, w = dark.shape
    a = cfg['cells']['1']
    # Sample the middle half of each edge so translation along it is harmless.
    def offsets(axis):
        lo, hi = (a[1], a[3]) if axis == 0 else (a[0], a[2])
        start, end = lo+(hi-lo)//4, hi-(hi-lo)//4
        plane = dark.T if axis == 0 else dark
        return sorted((d for d in range(-64, 65) if 0 <= a[axis]+d < len(plane)
                       and plane[a[axis]+d, start:end].mean() >= .85), key=abs)
    for dy in offsets(1):
        for dx in offsets(0):
            cells = {k: [l+dx,t+dy,r+dx,b+dy] for k,(l,t,r,b) in cfg['cells'].items()}
            if is_overview(rgb, dict(cfg, cells=cells)):
                return cells
    # A newly opened chart can use a different overview zoom. Find four
    # equally spaced horizontal rules, then the two wide drawing columns.
    def lines(mask):
        indices = np.flatnonzero(mask)
        return [int(group[len(group)//2]) for group in np.split(indices, np.flatnonzero(np.diff(indices)>1)+1) if group.size]

    mid = (a[0]+a[2])//2
    span = max(8, (a[2]-a[0])//4)
    rows = lines(dark[:, max(0, mid-span):min(w, mid+span)].mean(axis=1) >= .9)
    expected_height = a[3]-a[1]
    grids = []
    for i, top in enumerate(rows):
        for second in rows[i+1:]:
            step = second-top
            if not .6*expected_height <= step <= 1.5*expected_height:
                continue
            last = [min(rows, key=lambda y: abs(y-(top+n*step))) for n in (2, 3)]
            if any(abs(v-(top+n*step)) > 4 for n,v in zip((2,3),last)):
                continue
            edges = [top,second,*last]
            xs = lines(dark[top+2:last[-1]-1].mean(axis=0) >= .9)
            scale = step/expected_height
            width = (a[2]-a[0])*scale
            columns = [(l,r) for l,r in zip(xs,xs[1:]) if abs((r-l)-width) < width*.12]
            if len(columns) != 2:
                continue
            delta = (cfg['cells']['4'][0]-a[0])*scale
            if abs(columns[1][0]-columns[0][0]-delta) > .1*delta:
                continue
            cells = {str(j*3+k+1): [l+1,edges[k]+1,r,edges[k+1]]
                     for j,(l,r) in enumerate(columns) for k in range(3)}
            if is_overview(rgb, dict(cfg,cells=cells)):
                grids.append(cells)
    return grids[0] if len(grids)==1 else None

def intersection(a, b):
    return area([max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])])

def detect(rgb, cfg):
    h, w = rgb.shape[:2]
    cells = cfg['cells']
    for r in cells.values():
        if not (0 <= r[0] < r[2] <= w and 0 <= r[1] < r[3] <= h):
            raise ValueError('格子坐标超出图像；请校准 config.json')
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    blue = cv2.inRange(hsv, np.array(cfg['blue_hsv_lower']), np.array(cfg['blue_hsv_upper']))
    # Solid pastel/gray block bodies survive opening; one-pixel wires do not.
    body = (((hsv[:, :, 2] >= 100) & (hsv[:, :, 2] < 250)) | (blue > 0)).astype('uint8') * 255
    allowed = np.zeros((h, w), np.uint8)
    # Preserve vertical crossings between adjacent sheets for boundary detection.
    for r in cells.values():
        allowed[r[1]:r[3], r[0]:r[2]] = 255
    allowed = cv2.morphologyEx(allowed, cv2.MORPH_CLOSE, np.ones((3, 1), np.uint8))
    body &= allowed
    blue_body = cv2.morphologyEx(blue & allowed, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    blue_body = cv2.morphologyEx(blue_body, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    # Keep blue objects separate from touching normal blocks. Text-colored blue
    # pixels have already been removed by opening before this subtraction.
    body[cv2.dilate(blue_body, np.ones((3, 3), np.uint8)) > 0] = 0
    body = cv2.morphologyEx(body, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    body = cv2.morphologyEx(body, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    stats = np.concatenate([cv2.connectedComponentsWithStats(mask)[2][1:] for mask in (body, blue_body)])
    blocks = []
    for x, y, bw, bh, pixels in stats:
        if not (cfg['min_block'][0] <= bw <= cfg['max_block'][0] and
                cfg['min_block'][1] <= bh <= cfg['max_block'][1]):
            continue
        box = [int(x), int(y), int(x + bw), int(y + bh)]
        # Prefer the sheet containing the header, not the body's center.
        owner = next((k for k, r in cells.items() if r[0] <= x < r[2] and r[1] <= y < r[3]), None)
        if owner is None:
            continue
        fraction = float(np.count_nonzero(blue[y:y+bh, x:x+bw])) / (bw * bh)
        reasons = []
        if fraction > cfg.get('blue_fraction',.35):
            reasons.append('blue_candidate')
        if intersection(box, cells[owner]) < area(box):
            cell_h = max(1, cells[owner][3] - cells[owner][1])
            tall_ratio = float(cfg.get('ignore_outside_tall_ratio', 0.72))
            ignore_all_outside = bool(cfg.get('ignore_outside_only', False))
            is_tall_no_overlap = (not reasons) and (
                ignore_all_outside or (tall_ratio > 0 and bh >= cell_h * tall_ratio)
            )
            if not is_tall_no_overlap:
                reasons.append('outside_sheet')
        blocks.append({'box': box, 'sheet': owner, 'reasons': reasons,
                       'blue_fraction': round(fraction, 3)})
    return sorted(blocks, key=lambda b: (b['box'][1], b['box'][0]))

def pick_header_point(rgb, block, cfg, mode='header_center'):
    """Pick the mouse grab point used to drag a block.

    CFC moves a block only when it is dragged by its header (name/type row).
    Pressing inside the body lands on an I/O row, which selects the block but
    starts an interconnection drag instead of a move, so the block stays put.

    - header_center: horizontal center of the header row (default)
    - header_left:   the calibrated header_offset (legacy behaviour)
    - body_center:   center of the in-sheet body (last resort)
    """
    x, y, right, bottom = block['box']
    reasons = block.get('reasons', [])
    is_blue = 'blue_candidate' in reasons
    ox, oy = cfg['header_offset']
    hsv = cv2.cvtColor(rgb[y:bottom, x:right], cv2.COLOR_RGB2HSV)
    if is_blue:
        mask = cv2.inRange(hsv, np.array(cfg['blue_hsv_lower']), np.array(cfg['blue_hsv_upper'])) > 0
    else:
        mask = (hsv[:, :, 2] >= 100) & (hsv[:, :, 2] < 250)
    h, w = mask.shape

    if mode == 'body_center':
        gy1, gy2 = y, bottom
        if 'outside_sheet' in reasons and block.get('sheet') in cfg.get('cells', {}):
            cell = cfg['cells'][block['sheet']]
            cy1, cy2 = max(y, cell[1] + 2), min(bottom, cell[3] - 2)
            if cy2 - cy1 >= 10:
                gy1, gy2 = cy1, cy2
        tx, ty = (x + right) // 2, (gy1 + gy2) // 2
        band = (0, h)
    else:
        ty = y + min(max(1, oy), max(1, h - 2))
        tx = min(right - 1, x + ox) if mode == 'header_left' else (x + right) // 2
        # The header row is roughly the top 2..(2*oy) pixels of the block.
        band = (1, max(2, min(h, 2 * oy + 1)))

    if 0 <= ty - y < h and 0 <= tx - x < w and mask[ty - y, tx - x]:
        return int(tx), int(ty)
    sub = mask[band[0]:band[1]]
    ys, xs = np.nonzero(sub)
    if ys.size:
        ys = ys + band[0]
    else:
        # Merged blobs: the union box top may be white; search the whole blob,
        # preferring the top-most solid row (that is the visible header).
        ys, xs = np.nonzero(mask)
        if not ys.size:
            return int(tx), int(ty)
        top = ys.min()
        keep = ys <= top + max(2, oy)
        ys, xs = ys[keep], xs[keep]
        if mode != 'header_left':
            # Center horizontally on the solid run of that header row.
            tx = x + int((xs.min() + xs.max()) // 2)
    idx = int(np.argmin((xs - (tx - x)) ** 2 + (ys - (ty - y)) ** 2))
    return x + int(xs[idx]), y + int(ys[idx])

def locate_dropped_selection(rgb, size, target, origin, cfg):
    """Find the still-selected (dark-blue) block right after the mouse is released.

    Returns (status, box): 'landed' near target, 'not_moved' at origin,
    'moved' elsewhere, or 'unknown' when no matching selection is visible.
    """
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    mask = cv2.inRange(hsv, np.array(cfg.get('selection_hsv_lower', [110, 200, 140])),
                       np.array(cfg.get('selection_hsv_upper', [130, 255, 180])))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    bw, bh = size
    best = None
    for cx, cy, cw, ch, pixels in cv2.connectedComponentsWithStats(mask)[2][1:]:
        if cw < cfg['min_block'][0] or ch < cfg['min_block'][1]:
            continue
        if not (.7 * bw <= cw <= 1.3 * bw + 2 and .2 * bh <= ch <= 1.3 * bh + 2):
            continue
        if pixels < .5 * cw * ch:
            continue
        d = min(math.hypot(cx - target[0], cy - target[1]), math.hypot(cx - origin[0], cy - origin[1]))
        if best is None or d < best[0]:
            best = (d, [int(cx), int(cy), int(cx + cw), int(cy + ch)])
    if best is None:
        return 'unknown', None
    box = best[1]
    tol = max(5, int(cfg.get('landing_tolerance', 12)))
    if abs(box[0] - target[0]) <= tol and abs(box[1] - target[1]) <= tol:
        return 'landed', box
    if abs(box[0] - origin[0]) <= 3 and abs(box[1] - origin[1]) <= 3:
        return 'not_moved', box
    return 'moved', box

def has_selection_highlight(rgb, cfg):
    """Return True if any block-sized dark-blue selection highlight remains in cells."""
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    mask = cv2.inRange(hsv, np.array(cfg.get('selection_hsv_lower', [110, 200, 140])),
                       np.array(cfg.get('selection_hsv_upper', [130, 255, 180])))
    h, w = mask.shape
    allowed = np.zeros((h, w), np.uint8)
    for r in cfg['cells'].values():
        allowed[max(0, r[1]):min(h, r[3]), max(0, r[0]):min(w, r[2])] = 255
    mask &= allowed
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    min_w, min_h = cfg['min_block']
    for _, _, bw, bh, pixels in cv2.connectedComponentsWithStats(mask)[2][1:]:
        if bw >= min_w and bh >= min_h and pixels >= 0.5 * bw * bh:
            return True
    return False

def find_blank_point_in_cells(rgb, cfg):
    """Find a pure-white click point well away from any objects inside the sheets."""
    h, w = rgb.shape[:2]
    occupied = (np.min(rgb, axis=2) < 245).astype(np.uint8)
    integral = cv2.integral(occupied)
    margin = 12
    for key in sorted(cfg['cells'].keys(), key=lambda k: (0, int(k)) if str(k).isdigit() else (1, str(k))):
        x1, y1, x2, y2 = cfg['cells'][key]
        for ty in range(max(margin, y1 + margin), min(h - margin, y2 - margin), 16):
            for tx in range(max(margin, x1 + margin), min(w - margin, x2 - margin), 16):
                t, b, l, r = ty - margin, ty + margin, tx - margin, tx + margin
                if integral[b, r] - integral[t, r] - integral[b, l] + integral[t, l] == 0:
                    return tx, ty
    return None

def detect_partition_tabs(rgb, rect):
    """Detect visible partition tab click centers and right-scroll arrow state from tab-bar pixels.

    Works for any number of visible tabs (A..Z) regardless of splitter width by locating the
    trapezoid slanted black borders above/below the letter band.
    """
    r_left, r_top, r_right, r_bottom = rect
    h, w = rgb.shape[:2]
    r_left = max(0, int(r_left))
    r_top = max(0, int(r_top))
    r_right = min(w, int(r_right))
    r_bottom = min(h, int(r_bottom))
    mid_y = (r_top + r_bottom) // 2
    x_start = r_left + 36
    if r_right - x_start < 16 or r_bottom - r_top < 10:
        return [], False, [r_left + 26, mid_y]

    # Right scroll arrow button sits around r_left + 26. Dark pixels (<120) mean enabled.
    ax = r_left + 26
    right_icon = rgb[max(0, r_top + 3):min(h, r_bottom - 3), max(0, ax - 4):min(w, ax + 5)]
    right_enabled = bool(right_icon.size and right_icon.min() < 120)

    # Letters A..Z occupy the middle rows; slanted trapezoid tab walls span top+1..top+4
    # and bottom-4..bottom-1, cleanly separating each visible tab.
    top_band = np.max(rgb[r_top + 1:min(r_bottom, r_top + 4), x_start:r_right], axis=2) < 100
    bot_band = np.max(rgb[max(r_top, r_bottom - 4):max(r_top + 1, r_bottom - 1), x_start:r_right], axis=2) < 100
    col_wall = top_band.any(axis=0) | bot_band.any(axis=0)
    bridged = cv2.morphologyEx(
        col_wall.astype(np.uint8).reshape(1, -1), cv2.MORPH_CLOSE, np.ones((1, 7), np.uint8)
    )[0] > 0
    idxs = np.flatnonzero(bridged)
    walls = []
    if idxs.size:
        for grp in np.split(idxs, np.flatnonzero(np.diff(idxs) > 1) + 1):
            if grp.size <= 14:
                walls.append(x_start + int((grp[0] + grp[-1]) // 2))
    centers = []
    for a, b in zip(walls, walls[1:]):
        if 15 <= (b - a) <= 32:
            centers.append([(a + b) // 2, mid_y])
    return centers, right_enabled, [ax, mid_y]

def measure_dashed_box(before, selected, blue_box, cfg, sheet=None):
    """Detect the dashed selection rectangle surrounding a selected dark-blue block.

    Uses newly-appeared non-white pixels (before -> selected) bridged with a 5px
    morphological close so dashed lines become solid segments, then enforces
    rectangle consistency around blue_box to reject neighboring blocks and
    previously-selected disappearing dashed boxes. Returns (box, found_dashed).
    """
    bx1, by1, bx2, by2 = blue_box
    bw, bh = bx2 - bx1, by2 - by1
    h, w = selected.shape[:2]
    pad_x = int(cfg.get('dashed_search_x', max(90, bw * 2 + 20)))
    pad_y = int(cfg.get('dashed_search_y', 32))
    sx1, sy1 = max(0, bx1 - pad_x), max(0, by1 - pad_y)
    sx2, sy2 = min(w, bx2 + pad_x), min(h, by2 + pad_y)
    if sheet is not None and sheet in cfg.get('cells', {}):
        cell = cfg['cells'][sheet]
        sx1 = max(sx1, cell[0] - 6)
        sx2 = min(sx2, cell[2] + 6)

    b_sub = before[sy1:sy2, sx1:sx2].astype(np.int16)
    s_sub = selected[sy1:sy2, sx1:sx2].astype(np.int16)
    abs_diff = (np.max(np.abs(s_sub - b_sub), axis=2) >= 14).astype(np.uint8)
    # Newly appearing dashed dots are dark/black (<140) in selected; ignore newly-appeared
    # light-gray RGB(192,192,192) normal block footprints and hollow frames!
    appeared = (abs_diff.astype(bool) & (np.max(s_sub, axis=2) < 140)).astype(np.uint8)
    # Static fallback matches dark/black dashed dots (<140), ignoring light-gray (192) neighbor pin shading.
    nonwhite = (np.max(selected[sy1:sy2, sx1:sx2], axis=2) < 140).astype(np.uint8)

    def extract_rect(src, min_h_trans, min_v_trans):
        work = src.copy()
        ibx1, iby1 = max(0, bx1 - sx1 + 1), max(0, by1 - sy1 + 1)
        ibx2, iby2 = min(work.shape[1], bx2 - sx1 - 1), min(work.shape[0], by2 - sy1 - 1)
        if ibx2 > ibx1 and iby2 > iby1:
            work[iby1:iby2, ibx1:ibx2] = 0

        h_bridged = cv2.morphologyEx(work, cv2.MORPH_CLOSE, np.ones((1, 7), np.uint8)) > 0
        v_bridged = cv2.morphologyEx(work, cv2.MORPH_CLOSE, np.ones((7, 1), np.uint8)) > 0

        def find_h_cands(y_lo, y_hi):
            cands = []
            for ay in range(y_lo, y_hi):
                ry = ay - sy1
                idxs = np.flatnonzero(h_bridged[ry])
                if idxs.size < max(8, bw):
                    continue
                for grp in np.split(idxs, np.flatnonzero(np.diff(idxs) > 1) + 1):
                    rx1, rx2 = int(grp[0]), int(grp[-1]) + 1
                    ax1, ax2 = sx1 + rx1, sx1 + rx2
                    if ax1 > bx1 + 2 or ax2 < bx2 - 2 or (ax2 - ax1) < max(8, bw):
                        continue
                    seg = work[ry, rx1:rx2]
                    trans = int(np.sum(seg[1:] != seg[:-1]))
                    dens = float(seg.mean())
                    if trans >= min_h_trans and 0.12 <= dens <= 0.90:
                        cands.append((ay, ax1, ax2, trans))
            return cands

        def find_v_cands(x_lo, x_hi):
            cands = []
            for ax in range(x_lo, x_hi):
                rx = ax - sx1
                idxs = np.flatnonzero(v_bridged[:, rx])
                if idxs.size < max(10, bh):
                    continue
                for grp in np.split(idxs, np.flatnonzero(np.diff(idxs) > 1) + 1):
                    ry1, ry2 = int(grp[0]), int(grp[-1]) + 1
                    ay1, ay2 = sy1 + ry1, sy1 + ry2
                    if ay1 > by1 + 2 or ay2 < by2 - 2 or (ay2 - ay1) < max(10, bh):
                        continue
                    seg = work[ry1:ry2, rx]
                    trans = int(np.sum(seg[1:] != seg[:-1]))
                    dens = float(seg.mean())
                    if trans >= min_v_trans and 0.12 <= dens <= 0.90:
                        cands.append((ax, ay1, ay2, trans))
            return cands

        tops = find_h_cands(sy1, by1)
        bots = find_h_cands(by2, sy2)
        lefts = find_v_cands(sx1, bx1)
        rights = find_v_cands(bx2, sx2)

        tops.sort(key=lambda c: (abs(by1 - c[0]), -c[3]))
        bots.sort(key=lambda c: (abs(c[0] - by2), -c[3]))
        lefts.sort(key=lambda c: (abs(bx1 - c[0]), -c[3]))
        rights.sort(key=lambda c: (abs(c[0] - bx2), -c[3]))

        best_t = tops[0] if tops else None
        best_b = bots[0] if bots else None
        if tops and bots:
            aligned_tb = [(t, b) for t in tops for b in bots
                          if abs(t[1] - b[1]) <= 4 and abs(t[2] - b[2]) <= 4]
            if aligned_tb:
                best_t, best_b = min(
                    aligned_tb,
                    key=lambda p: (-(p[0][3] + p[1][3]), (by1 - p[0][0]) + (p[1][0] - by2)),
                )

        fy1 = best_t[0] if best_t else by1
        fy2 = (best_b[0] + 1) if best_b else by2

        best_l = None
        if lefts:
            aligned_l = [l for l in lefts
                         if (best_t is None or abs(l[0] - best_t[1]) <= 4)
                         and (best_b is None or abs(l[0] - best_b[1]) <= 4)]
            best_l = aligned_l[0] if aligned_l else lefts[0]
        elif best_t and best_b and abs(best_t[1] - best_b[1]) <= 4:
            best_l = (min(best_t[1], best_b[1]), fy1, fy2, 0)

        best_r = None
        if rights:
            aligned_r = [r for r in rights
                         if (best_t is None or abs(r[0] - (best_t[2] - 1)) <= 4)
                         and (best_b is None or abs(r[0] - (best_b[2] - 1)) <= 4)]
            best_r = aligned_r[0] if aligned_r else rights[0]
        elif best_t and best_b and abs(best_t[2] - best_b[2]) <= 4:
            best_r = (max(best_t[2], best_b[2]) - 1, fy1, fy2, 0)

        fx1 = min(bx1, best_l[0]) if best_l else bx1
        fx2 = max(bx2, best_r[0] + 1) if best_r else bx2
        found = any(v is not None for v in (best_t, best_b, best_l, best_r))
        return [int(fx1), int(fy1), int(fx2), int(fy2)], found

    box, found = extract_rect(appeared, 4, 6)
    if found:
        return box, True
    if np.any(abs_diff):
        box, found = extract_rect(abs_diff, 6, 8)
        if found:
            return box, True
    else:
        return extract_rect(nonwhite, 8, 10)
    return list(blue_box), False

def find_inner_body_in_gray(rgb, footprint, min_block=(18, 14), exclude_boxes=None):
    """Locate the 1px black-outlined clickable block body inside a solid gray footprint."""
    fx1, fy1, fx2, fy2 = footprint
    sub = rgb[fy1:fy2, fx1:fx2]
    if sub.size == 0:
        return list(footprint)
    black = (np.max(sub, axis=2) < 80).astype(np.uint8)
    # Mask out overlapping light-blue block bodies so their black borders don't widen this body.
    if exclude_boxes:
        for ex1, ey1, ex2, ey2 in exclude_boxes:
            lx1, ly1 = max(0, ex1 - fx1 - 1), max(0, ey1 - fy1 - 1)
            lx2, ly2 = min(black.shape[1], ex2 - fx1 + 1), min(black.shape[0], ey2 - fy1 + 1)
            if lx2 > lx1 and ly2 > ly1:
                black[ly1:ly2, lx1:lx2] = 0
    h, w = black.shape
    min_w, min_h = min_block
    v_cols = []
    for x in range(1, w - 1):
        col = black[:, x]
        bridged = cv2.morphologyEx(col.reshape(-1, 1), cv2.MORPH_CLOSE, np.ones((3, 1), np.uint8))[:, 0]
        idxs = np.flatnonzero(bridged)
        if idxs.size >= min_h:
            for grp in np.split(idxs, np.flatnonzero(np.diff(idxs) > 1) + 1):
                if grp.size >= min_h:
                    v_cols.append(x)
                    break
    h_rows = []
    for y in range(1, h - 1):
        row = black[y, :]
        bridged = cv2.morphologyEx(row.reshape(1, -1), cv2.MORPH_CLOSE, np.ones((1, 3), np.uint8))[0]
        idxs = np.flatnonzero(bridged)
        if idxs.size >= min_w:
            for grp in np.split(idxs, np.flatnonzero(np.diff(idxs) > 1) + 1):
                if grp.size >= min_w:
                    h_rows.append(y)
                    break
    if len(v_cols) >= 2 and len(h_rows) >= 2:
        bx1 = fx1 + v_cols[0]
        bx2 = fx1 + v_cols[-1] + 1
        by1 = fy1 + h_rows[0]
        by2 = fy1 + h_rows[-1] + 1
        if (bx2 - bx1) >= min_w and (by2 - by1) >= min_h:
            return [int(bx1), int(by1), int(bx2), int(by2)]
    return list(footprint)

def measure_hollow_gray_frame(rgb, body, cell, gray192, white255):
    """Measure the 4px hollow gray [192,192,192] frame surrounding an overlapping light-blue block.

    Scans multiple rows/columns and crosses red/blue/black connecting wires so wires
    never truncate the measured pin-label footprint.
    """
    x1, y1, x2, y2 = cell
    bx1, by1, bx2, by2 = body
    bw, bh = bx2 - bx1, by2 - by1
    bar_max = 5
    max_left, max_right, max_vert = 64, 44, 24

    def is_interior_pixel(y, x):
        if gray192[y, x]:
            return False
        if white255[y, x]:
            return True
        p = rgb[y, x]
        r, g, b = int(p[0]), int(p[1]), int(p[2])
        if max(r, g, b) < 95:
            return True
        # Red/maroon or blue CFC connecting wire
        if (r > 80 and g < 70 and b < 70) or (b > 110 and r < 60 and g < 80):
            return True
        return False

    ys = sorted({max(y1 + 1, min(y2 - 2, by1 + int(bh * f))) for f in (0.15, 0.32, 0.5, 0.68, 0.85)})
    left_hits = []
    for sy in ys:
        lx = bx1 - 2
        limit = max(x1, bx1 - max_left)
        while lx > limit and is_interior_pixel(sy, lx):
            lx -= 1
        if lx >= limit and gray192[sy, lx] and lx < bx1 - 3:
            fl_row = lx
            steps = 0
            while fl_row > x1 and gray192[sy, fl_row - 1] and steps < bar_max - 1:
                fl_row -= 1
                steps += 1
            left_hits.append(fl_row)
    fl = int(np.median(left_hits)) if left_hits else bx1

    right_hits = []
    for sy in ys:
        rx = bx2 + 1
        limit = min(x2 - 1, bx2 + max_right)
        while rx < limit and is_interior_pixel(sy, rx):
            rx += 1
        if rx <= limit and gray192[sy, rx] and rx > bx2 + 2:
            fr_row = rx + 1
            steps = 0
            while fr_row < x2 and gray192[sy, fr_row] and steps < bar_max - 1:
                fr_row += 1
                steps += 1
            right_hits.append(fr_row)
    fr = int(np.median(right_hits)) if right_hits else None

    scan_xs = []
    if left_hits and fl + bar_max + 2 < bx1 - 2:
        wx = (fl + bar_max + bx1) // 2
        scan_xs.extend([max(x1 + 1, wx - 2), wx, min(x2 - 2, wx + 2)])
    scan_xs.extend([bx1 + bw // 4, (bx1 + bx2) // 2, bx2 - bw // 4])
    scan_xs = sorted({max(x1 + 1, min(x2 - 2, sx)) for sx in scan_xs})

    top_hits = []
    bot_hits = []
    for sx in scan_xs:
        ty = by1 - 1
        tlim = max(y1, by1 - max_vert)
        while ty > tlim and not gray192[ty, sx]:
            ty -= 1
        if ty >= tlim and gray192[ty, sx]:
            ft_col = ty
            steps = 0
            while ft_col > y1 and gray192[ft_col - 1, sx] and steps < bar_max - 1:
                ft_col -= 1
                steps += 1
            top_hits.append(ft_col)

        by = by2
        blim = min(y2 - 1, by2 + max_vert)
        while by < blim and not gray192[by, sx]:
            by += 1
        if by <= blim and gray192[by, sx]:
            fb_col = by + 1
            steps = 0
            while fb_col < y2 and gray192[fb_col, sx] and steps < bar_max - 1:
                fb_col += 1
                steps += 1
            bot_hits.append(fb_col)

    ft = int(np.median(top_hits)) if top_hits else by1
    fb = int(np.median(bot_hits)) if bot_hits else by2

    if fr is None:
        if ft < by1 - 2 and fb > by2 + 2:
            for probe_y in (by1 - 1, by2):
                if y1 <= probe_y < y2 and bx2 + 1 < x2 and white255[probe_y, bx2 + 1]:
                    px = bx2 + 1
                    limit = min(x2 - 1, bx2 + max_right)
                    while px < limit and white255[probe_y, px]:
                        px += 1
                    if gray192[probe_y, px]:
                        fr = min(x2, px + bar_max - 1)
                        break
        if fr is None:
            fr = min(x2, bx2 + 16)

    return [int(min(bx1, fl)), int(min(by1, ft)), int(max(bx2, fr)), int(max(by2, fb))]

def parse_drag_view(rgb, cell, cfg, pre_rgb=None, sheet=None):
    """Parse all 3 block types and their true footprints from a single drag-held CFC screenshot.

    1. selected: dark-blue body + black dashed bounding box
    2. overlap:  light-blue/teal body + 4px hollow gray [192,192,192] frame
    3. normal:   solid gray [192,192,192] footprint + inner 1px black-outlined clickable body
    """
    x1, y1, x2, y2 = cell
    h, w = rgb.shape[:2]
    x1, y1 = max(0, int(x1)), max(0, int(y1))
    x2, y2 = min(w, int(x2)), min(h, int(y2))
    sub = rgb[y1:y2, x1:x2]
    if sub.size == 0:
        return []

    min_w, min_h = cfg.get('min_block', [18, 14])
    max_w, max_h = cfg.get('max_block', [260, 400])
    gray192_full = (
        (np.abs(rgb[:, :, 0].astype(np.int16) - 192) <= 5)
        & (np.abs(rgb[:, :, 1].astype(np.int16) - 192) <= 5)
        & (np.abs(rgb[:, :, 2].astype(np.int16) - 192) <= 5)
    ).astype(np.uint8)
    white255_full = (np.min(rgb, axis=2) >= 245).astype(np.uint8)
    blocks = []

    # 1. Selected block (dark blue + black dashed box).
    hsv = cv2.cvtColor(sub, cv2.COLOR_RGB2HSV)
    sel_mask = cv2.inRange(
        hsv,
        np.array(cfg.get('selection_hsv_lower', [110, 200, 140])),
        np.array(cfg.get('selection_hsv_upper', [130, 255, 180])),
    )
    sel_mask = cv2.morphologyEx(sel_mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    ref_before = pre_rgb if pre_rgb is not None else rgb
    for bx, by, bw, bh, _ in cv2.connectedComponentsWithStats(sel_mask)[2][1:]:
        if not (min_w <= bw <= max_w and min_h <= bh <= max_h):
            continue
        body = [x1 + int(bx), y1 + int(by), x1 + int(bx + bw), y1 + int(by + bh)]
        dbox, ok = measure_dashed_box(ref_before, rgb, body, cfg, sheet=sheet)
        if not ok and pre_rgb is not None:
            dbox, ok = measure_dashed_box(rgb, rgb, body, cfg, sheet=sheet)
        blocks.append({
            'kind': 'selected',
            'body': body,
            'footprint': dbox if ok else body,
            'has_dashed': bool(ok),
            'sheet': sheet,
        })

    # 2. Other overlapping blocks (light blue [175,215,255] or teal overlap [128,192,192] + hollow gray frame).
    r_ch, g_ch, b_ch = sub[:, :, 0].astype(np.int16), sub[:, :, 1].astype(np.int16), sub[:, :, 2].astype(np.int16)
    light_blue = (np.abs(r_ch - 175) <= 22) & (np.abs(g_ch - 215) <= 22) & (np.abs(b_ch - 255) <= 22)
    teal_blend = (np.abs(r_ch - 128) <= 22) & (np.abs(g_ch - 192) <= 22) & (np.abs(b_ch - 192) <= 22)
    hsv_blue = cv2.inRange(
        hsv,
        np.array(cfg.get('blue_hsv_lower', [90, 45, 100])),
        np.array(cfg.get('blue_hsv_upper', [135, 255, 255])),
    ) > 0
    ov_mask = ((light_blue | teal_blend | (hsv_blue & (sel_mask == 0))) & (sel_mask == 0)).astype(np.uint8) * 255
    ov_mask = cv2.morphologyEx(ov_mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    ov_mask = cv2.morphologyEx(ov_mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    ov_bodies = []
    for bx, by, bw, bh, _ in cv2.connectedComponentsWithStats(ov_mask)[2][1:]:
        if not (min_w <= bw <= max_w and min_h <= bh <= max_h):
            continue
        body = [x1 + int(bx), y1 + int(by), x1 + int(bx + bw), y1 + int(by + bh)]
        ov_bodies.append(body)
        fbox = measure_hollow_gray_frame(rgb, body, (x1, y1, x2, y2), gray192_full, white255_full)
        blocks.append({
            'kind': 'overlap',
            'body': body,
            'footprint': fbox,
            'sheet': sheet,
        })

    # 3. Normal blocks (solid gray [192,192,192] footprints; 11x11 open removes 4px hollow frames cleanly).
    g_sub = gray192_full[y1:y2, x1:x2]
    w_sub = white255_full[y1:y2, x1:x2]
    dark_sub = (np.max(sub, axis=2) < 120)
    wire_sub = (((r_ch > 80) & (g_ch < 70) & (b_ch < 70)) | ((b_ch > 110) & (r_ch < 60) & (g_ch < 80)))
    wire_sub = wire_sub & (sel_mask == 0) & (ov_mask == 0)
    near_g = cv2.dilate(g_sub, np.ones((3, 3), np.uint8)) > 0
    nonwhite_g = ((g_sub > 0) | ((dark_sub | wire_sub) & near_g)).astype(np.uint8)
    closed = cv2.morphologyEx(nonwhite_g, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)) & (1 - w_sub)
    solid = cv2.morphologyEx(closed, cv2.MORPH_OPEN, np.ones((11, 11), np.uint8))
    for gx, gy, gw, gh, _ in cv2.connectedComponentsWithStats(solid)[2][1:]:
        if not (min_w <= gw <= max_w + 160 and min_h <= gh <= max_h + 80):
            continue
        fbox = [x1 + int(gx), y1 + int(gy), x1 + int(gx + gw), y1 + int(gy + gh)]
        body = find_inner_body_in_gray(rgb, fbox, min_block=(min_w, min_h), exclude_boxes=ov_bodies)
        blocks.append({
            'kind': 'normal',
            'body': body,
            'footprint': fbox,
            'sheet': sheet,
        })

    return blocks

def _find_free_local_pos(occ, bw, bh, cell_w, cell_h, gap, score_fn, step=2, wall_gap=None):
    """Vectorized free-position search on local occupancy grid of shape (cell_h, cell_w).

    `gap` is the minimum clearance from other occupied blocks; `wall_gap` (int or `(wx, wy)`,
    defaults to `gap`) is the minimum clearance from the sheet boundary lines.
    """
    if wall_gap is None:
        wx = wy = gap
    elif isinstance(wall_gap, (tuple, list)):
        wx, wy = int(wall_gap[0]), int(wall_gap[1])
    else:
        wx = wy = int(wall_gap)
    integral = cv2.integral(occ)
    # If an oversized tall/wide block leaves no room for wall_gap on that axis, relax that axis's
    # wall margin (even down to y=0 for blocks taller than the sheet) so it can still slide on the other axis!
    eff_wx = wx if (cell_w - bw) >= 2 * wx else max(0, (cell_w - bw) // 2)
    eff_wy = wy if (cell_h - bh) >= 2 * wy else max(0, (cell_h - bh) // 2)
    eff_bw = min(bw, cell_w)
    eff_bh = min(bh, cell_h)
    x_max = cell_w - eff_bw - eff_wx
    y_max = cell_h - eff_bh - eff_wy
    if x_max < eff_wx or y_max < eff_wy:
        return None
    xs = np.arange(eff_wx, x_max + 1, step, dtype=np.int32)
    ys = np.arange(eff_wy, y_max + 1, step, dtype=np.int32)
    if xs[-1] != x_max:
        xs = np.append(xs, x_max)
    if ys[-1] != y_max:
        ys = np.append(ys, y_max)
    t = np.maximum(0, ys - gap)
    b = np.minimum(cell_h, ys + eff_bh + gap)
    l = np.maximum(0, xs - gap)
    r = np.minimum(cell_w, xs + eff_bw + gap)
    sums = (integral[b[:, None], r[None, :]]
            - integral[t[:, None], r[None, :]]
            - integral[b[:, None], l[None, :]]
            + integral[t[:, None], l[None, :]])
    iy, ix = np.nonzero(sums == 0)
    if iy.size == 0:
        return None
    cx, cy = xs[ix], ys[iy]
    scores = score_fn(cx, cy)
    bi = int(np.argmin(scores))
    tx, ty = int(cx[bi]), int(cy[bi])
    return [tx, ty, tx + bw, ty + bh]

def _box_edge_distance(a, b):
    """Euclidean distance between two axis-aligned boxes (0 if touching or overlapping)."""
    dx = max(0, max(a[0] - b[2], b[0] - a[2]))
    dy = max(0, max(a[1] - b[3], b[1] - a[3]))
    return float(np.hypot(dx, dy))

def _box_proximity(a, b):
    """Edge distance with tiny center-distance tie-breaker for ordering nearest blocks."""
    cdx = (a[0] + a[2] - b[0] - b[2]) * 0.5
    cdy = (a[1] + a[3] - b[1] - b[3]) * 0.5
    return float(_box_edge_distance(a, b) + 0.05 * np.hypot(cdx, cdy))

def detect_below_sheet_tail_obstacles(drag_view, sheet, sheet_blocks, cells, cfg):
    """When a tall anomaly block extends past the bottom border of `sheet` into the sheet below,
    detect solid gray/blue obstacles in the top strip of the sheet below and project them as
    bottom-edge obstacle boxes in `sheet` so the tall block shifts horizontally clear of them.
    """
    below_map = {'1': '2', '2': '3', '4': '5', '5': '6'}
    below_key = below_map.get(str(sheet))
    if not below_key or below_key not in cells:
        return []
    cell = cells[sheet]
    bcell = cells[below_key]
    # Only needed if at least one anomaly block reaches within 6px of the bottom border of `sheet`.
    has_tail = any(
        b['kind'] != 'normal' and b['footprint'][3] >= cell[3] - 6
        for b in sheet_blocks
    )
    if not has_tail:
        return []
    # Check top 80px strip of the sheet directly below for solid gray192 or blue blocks.
    scan_h = min(85, bcell[3] - bcell[1])
    if scan_h < 10:
        return []
    bx1, by1, bx2 = bcell[0], bcell[1], bcell[2]
    by2 = by1 + scan_h
    sub = drag_view[by1:by2, bx1:bx2]
    if sub.size == 0:
        return []
    gray192 = (
        (np.abs(sub[:, :, 0].astype(np.int16) - 192) <= 5)
        & (np.abs(sub[:, :, 1].astype(np.int16) - 192) <= 5)
        & (np.abs(sub[:, :, 2].astype(np.int16) - 192) <= 5)
    ).astype(np.uint8)
    w_sub = (np.min(sub, axis=2) >= 245).astype(np.uint8)
    r_ch, g_ch, b_ch = sub[:, :, 0].astype(np.int16), sub[:, :, 1].astype(np.int16), sub[:, :, 2].astype(np.int16)
    dark_sub = (np.max(sub, axis=2) < 120)
    wire_sub = ((r_ch > 80) & (g_ch < 70) & (b_ch < 70)) | ((b_ch > 110) & (r_ch < 60) & (g_ch < 80))
    near_g = cv2.dilate(gray192, np.ones((3, 3), np.uint8)) > 0
    nonwhite_g = ((gray192 > 0) | ((dark_sub | wire_sub) & near_g)).astype(np.uint8)
    closed = cv2.morphologyEx(nonwhite_g, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)) & (1 - w_sub)
    solid = cv2.morphologyEx(closed, cv2.MORPH_OPEN, np.ones((11, 11), np.uint8))
    obstacles = []
    for gx, gy, gw, gh, _ in cv2.connectedComponentsWithStats(solid)[2][1:]:
        if gw < 18 or gh < 12:
            continue
        # Project X span onto the bottom 20px strip of `sheet` so only tail-crossing blocks avoid it.
        ox1 = bx1 + int(gx)
        ox2 = bx1 + int(gx + gw)
        obstacles.append([ox1, cell[3] - 20, ox2, cell[3]])
    return obstacles

def plan_sheet_global_layout(blocks, cell, cfg, must_move_indices=None, round_num=1, extra_obstacles=None):
    """Plan a collision-free global 2D layout using exact block footprints.

    Minimal-disturbance-first progressive strategy within safe anomaly clearance:
    - Level 0 (`level0_direct`): leave all normal blocks untouched, place anomalies with safe clearance.
    - Level 1 (`level1_nearest_compact`): when space is insufficient, incrementally compact ONLY the
      normal blocks NEAREST to the overlapping blocks straight toward their nearest wall (top/bottom/left/right).
    - Level 2 (`level2_full_perimeter`): compact all normal blocks tightly against all 4 walls/corners.
    - Level 3 (`level3_dense_pack`): dense largest-first 2D packing across the whole sheet.
    Retry rounds (round_num >= 2) automatically escalate `anomaly_gap` by `retry_gap_step_px` per round.
    Returns (target_map, level_name, used_anomaly_gap) or (None, 'no_solution', None).
    """
    cx1, cy1, cx2, cy2 = cell
    cw, ch = cx2 - cx1, cy2 - cy1
    step = max(1, int(cfg.get('global_plan_step', 2)))
    norm_gap = max(0, int(cfg.get('layout_gap', 4)))
    retry_step = max(0, int(cfg.get('retry_gap_step_px', 8)))
    base_anom_gap = max(norm_gap, int(cfg.get('anomaly_gap', 8)))
    eff_anom_gap = base_anom_gap + max(0, int(round_num) - 1) * retry_step
    wall_pad_x = max(0, int(cfg.get('wall_gap', 8)))
    wall_pad_y = max(0, int(cfg.get('wall_gap_y', wall_pad_x)))
    wall_pad_anom_x = max(wall_pad_x, int(cfg.get('anomaly_wall_gap', wall_pad_x)))
    wall_pad_norm = (wall_pad_x, wall_pad_y)
    wall_pad_anom = (wall_pad_anom_x, wall_pad_y)

    must_move = set(must_move_indices or ())
    normals = [i for i, b in enumerate(blocks) if b['kind'] == 'normal']
    anomalies = [i for i, b in enumerate(blocks) if b['kind'] != 'normal']
    anomalies.sort(key=lambda i: -((blocks[i]['footprint'][2] - blocks[i]['footprint'][0])
                                   * (blocks[i]['footprint'][3] - blocks[i]['footprint'][1])))

    def to_local(box):
        return [box[0] - cx1, box[1] - cy1, box[2] - cx1, box[3] - cy1]

    def to_global(box):
        return [box[0] + cx1, box[1] + cy1, box[2] + cx1, box[3] + cy1]

    def wall_dist_orig(idx):
        lb = to_local(blocks[idx]['footprint'])
        return min(max(0, lb[0]), max(0, cw - lb[2]), max(0, lb[1]), max(0, ch - lb[3]))

    def anom_dist_orig(idx):
        if not anomalies:
            return wall_dist_orig(idx)
        fb = blocks[idx]['footprint']
        return min(_box_proximity(fb, blocks[a]['footprint']) for a in anomalies)

    normals_by_anom = sorted(normals, key=lambda i: (anom_dist_orig(i), wall_dist_orig(i)))

    def blocks_between_and_wall(idx):
        lb = to_local(blocks[idx]['footprint'])
        d_left, d_right, d_top, d_bot = lb[0], cw - lb[2], lb[1], ch - lb[3]
        m = min(d_left, d_right, d_top, d_bot)
        if m == d_left:
            corridor = [0, lb[1], lb[0], lb[3]]
        elif m == d_right:
            corridor = [lb[2], lb[1], cw, lb[3]]
        elif m == d_top:
            corridor = [lb[0], 0, lb[2], lb[1]]
        else:
            corridor = [lb[0], lb[3], lb[2], ch]
        extra = set()
        for j in normals:
            if j == idx:
                continue
            jb = to_local(blocks[j]['footprint'])
            if intersection(corridor, jb) > 0:
                extra.add(j)
        return extra

    def try_place_anomalies(occ_in, targets_in, agap, soft_must_move=False):
        occ = occ_in.copy()
        if extra_obstacles:
            for ob in extra_obstacles:
                lob = to_local(ob)
                lx1, ly1 = max(0, lob[0]), max(0, lob[1])
                lx2, ly2 = min(cw, lob[2]), min(ch, lob[3])
                if lx2 > lx1 and ly2 > ly1:
                    occ[ly1:ly2, lx1:lx2] = 1
        targets = dict(targets_in)
        wgap = wall_pad_anom
        pad_m = min(8, max(0, (int(round_num) - 1) * 4))
        for idx in anomalies:
            fb = to_local(blocks[idx]['footprint'])
            bw, bh = fb[2] - fb[0], fb[3] - fb[1]
            ox, oy = fb[0], fb[1]
            search_occ = occ
            if idx in must_move and not soft_must_move:
                search_occ = occ.copy()
                bb = to_local(blocks[idx]['body'])
                lx1, ly1 = max(0, bb[0] - pad_m), max(0, bb[1] - pad_m)
                lx2, ly2 = min(cw, bb[2] + pad_m), min(ch, bb[3] + pad_m)
                if lx2 > lx1 and ly2 > ly1:
                    search_occ[ly1:ly2, lx1:lx2] = 1
            dist_map = cv2.distanceTransform((search_occ == 0).astype(np.uint8), cv2.DIST_L2, 3)
            ebw, ebh = min(bw, cw), min(bh, ch)

            def anom_score(x, y, ebw=ebw, ebh=ebh, ox=ox, oy=oy, dm=dist_map,
                           force_shift=(idx in must_move and soft_must_move)):
                x2i = np.minimum(cw - 1, x + ebw - 1)
                y2i = np.minimum(ch - 1, y + ebh - 1)
                xmi = np.minimum(cw - 1, x + ebw // 2)
                ymi = np.minimum(ch - 1, y + ebh // 2)
                c_min = np.minimum.reduce([
                    dm[y, x], dm[y, x2i],
                    dm[y2i, x], dm[y2i, x2i],
                    dm[y, xmi], dm[y2i, xmi],
                    dm[ymi, x], dm[ymi, x2i],
                ])
                disp = np.hypot(x - ox, y - oy)
                # Gentle breathing-room tie-breaker (max -4.2px): steps cleanly off neighbor edge
                # without pulling blocks across the sheet.
                score = disp - np.minimum(c_min, 12.0) * 0.35
                if force_shift:
                    # When full old-body jump doesn't fit (e.g. tall block sliding right into remaining space),
                    # strongly prefer shifting at least >= 24px away from its failed spot!
                    score = np.where(disp < 24.0, score + 10000.0 - disp * 10.0, score)
                return score

            pos = _find_free_local_pos(search_occ, bw, bh, cw, ch, agap, anom_score,
                                       step=step, wall_gap=wgap)
            if pos is None:
                return None
            occ[max(0, pos[1]):min(ch, pos[3]), max(0, pos[0]):min(cw, pos[2])] = 1
            targets[idx] = to_global(pos)
        return targets

    def run_level0(agaps):
        occ = np.zeros((ch, cw), dtype=np.uint8)
        targets = {}
        for idx in normals:
            lb = to_local(blocks[idx]['footprint'])
            if lb[0] < 0 or lb[1] < 0 or lb[2] > cw or lb[3] > ch:
                return None, None
            if np.sum(occ[lb[1]:lb[3], lb[0]:lb[2]]) > 0:
                return None, None
            occ[lb[1]:lb[3], lb[0]:lb[2]] = 1
            targets[idx] = list(blocks[idx]['footprint'])
        for agap in agaps:
            res = try_place_anomalies(occ, targets, agap)
            if res is not None:
                return res, agap
        return None, None

    def run_level1(agaps, ngap):
        if not normals:
            return None, None
        nwgap = wall_pad_norm
        tried_sets = set()
        for k in range(1, len(normals_by_anom) + 1):
            move_set = set(normals_by_anom[:k])
            for m in list(move_set):
                move_set |= blocks_between_and_wall(m)
            key = frozenset(move_set)
            if key in tried_sets:
                continue
            tried_sets.add(key)
            occ = np.zeros((ch, cw), dtype=np.uint8)
            targets = {}
            pin_ok = True
            for idx in normals:
                if idx in move_set:
                    continue
                lb = to_local(blocks[idx]['footprint'])
                if lb[0] < 0 or lb[1] < 0 or lb[2] > cw or lb[3] > ch:
                    move_set.add(idx)
                    continue
                if np.sum(occ[lb[1]:lb[3], lb[0]:lb[2]]) > 0:
                    pin_ok = False
                    break
                occ[lb[1]:lb[3], lb[0]:lb[2]] = 1
                targets[idx] = list(blocks[idx]['footprint'])
            if not pin_ok:
                continue
            l1_ok = True
            for idx in sorted(move_set, key=wall_dist_orig):
                lb = to_local(blocks[idx]['footprint'])
                bw, bh = lb[2] - lb[0], lb[3] - lb[1]
                ox, oy = lb[0], lb[1]

                def near_wall_score(x, y, bw=bw, bh=bh, ox=ox, oy=oy):
                    wd = np.minimum(np.minimum(x, cw - (x + bw)), np.minimum(y, ch - (y + bh)))
                    cd = np.minimum(x, cw - (x + bw)) + np.minimum(y, ch - (y + bh))
                    return wd * 12.0 + np.hypot(x - ox, y - oy) * 1.0 + cd * 0.2

                pos = _find_free_local_pos(occ, bw, bh, cw, ch, ngap, near_wall_score,
                                           step=step, wall_gap=nwgap)
                if pos is None:
                    l1_ok = False
                    break
                occ[pos[1]:pos[3], pos[0]:pos[2]] = 1
                targets[idx] = to_global(pos)
            if l1_ok:
                for agap in agaps:
                    res = try_place_anomalies(occ, targets, agap)
                    if res is not None:
                        return res, agap
        return None, None

    def run_level2(agaps, ngap):
        nwgap = wall_pad_norm
        occ = np.zeros((ch, cw), dtype=np.uint8)
        targets = {}
        for idx in sorted(normals, key=wall_dist_orig):
            lb = to_local(blocks[idx]['footprint'])
            bw, bh = lb[2] - lb[0], lb[3] - lb[1]
            ox, oy = lb[0], lb[1]

            def perim_score2(x, y, bw=bw, bh=bh, ox=ox, oy=oy):
                wd = np.minimum(np.minimum(x, cw - (x + bw)), np.minimum(y, ch - (y + bh)))
                cd = np.minimum(x, cw - (x + bw)) + np.minimum(y, ch - (y + bh))
                return wd * 12.0 + cd * 1.5 + np.hypot(x - ox, y - oy) * 0.5

            pos = _find_free_local_pos(occ, bw, bh, cw, ch, ngap, perim_score2,
                                       step=step, wall_gap=nwgap)
            if pos is None:
                return None, None
            occ[pos[1]:pos[3], pos[0]:pos[2]] = 1
            targets[idx] = to_global(pos)
        for agap in agaps:
            res = try_place_anomalies(occ, targets, agap)
            if res is not None:
                return res, agap
        return None, None

    # Build primary safe gap tiers and fallback tiers.
    # On retry rounds (round_num >= 2), raise the primary floor so we compact nearby normal blocks
    # to earn genuinely wider clearance before falling back to tight gaps.
    safe_floor = 6 if int(round_num) <= 1 else min(eff_anom_gap, base_anom_gap + 4)
    safe_agaps = []
    g = eff_anom_gap
    while g >= safe_floor:
        if g not in safe_agaps:
            safe_agaps.append(g)
        g -= max(4, retry_step // 2) if g > base_anom_gap else 2
    if safe_floor not in safe_agaps and eff_anom_gap >= safe_floor:
        safe_agaps.append(safe_floor)
    fallback_agaps = [x for x in (base_anom_gap, 6, 4, 2, 0) if x <= eff_anom_gap and x not in safe_agaps]

    # Phase A (minimal disturbance first within safe_agaps): Level 0 -> Level 1 -> Level 2.
    if safe_agaps:
        res, used = run_level0(safe_agaps)
        if res is not None:
            return res, 'level0_direct', used
        res, used = run_level1(safe_agaps, norm_gap)
        if res is not None:
            return res, 'level1_nearest_compact', used
        for ngap in ([norm_gap, 2] if norm_gap > 2 else [norm_gap]):
            res, used = run_level2(safe_agaps, ngap)
            if res is not None:
                return res, 'level2_full_perimeter', used

    # Phase B (tighter fallback): Level 0 -> Level 1 -> Level 2.
    if fallback_agaps:
        res, used = run_level0(fallback_agaps)
        if res is not None:
            return res, 'level0_direct', used
        res, used = run_level1(fallback_agaps, min(norm_gap, 2))
        if res is not None:
            return res, 'level1_nearest_compact', used
        for ngap in ([min(norm_gap, 2), 0] if min(norm_gap, 2) > 0 else [0]):
            res, used = run_level2(fallback_agaps, ngap)
            if res is not None:
                return res, 'level2_full_perimeter', used

    # Soft must-move fallback: if reserving the entire old body left no room (e.g. tall block with
    # 70px of open space on the right, narrower than its own 92px width), allow sliding >= 24px into open space!
    if must_move:
        occ0 = np.zeros((ch, cw), dtype=np.uint8)
        t0 = {}
        ok0 = True
        for idx in normals:
            lb = to_local(blocks[idx]['footprint'])
            if lb[0] < 0 or lb[1] < 0 or lb[2] > cw or lb[3] > ch or np.sum(occ0[lb[1]:lb[3], lb[0]:lb[2]]) > 0:
                ok0 = False
                break
            occ0[lb[1]:lb[3], lb[0]:lb[2]] = 1
            t0[idx] = list(blocks[idx]['footprint'])
        if ok0:
            for agap in (safe_agaps + fallback_agaps):
                res = try_place_anomalies(occ0, t0, agap, soft_must_move=True)
                if res is not None:
                    return res, 'level0_soft_shift', agap

    # Level 3: dense largest-first 2D packing across the whole sheet.
    for gap in [x for x in (norm_gap, 2, 0) if x <= norm_gap]:
        occ = np.zeros((ch, cw), dtype=np.uint8)
        targets = {}
        all_idxs = sorted(range(len(blocks)),
                          key=lambda i: -((blocks[i]['footprint'][2] - blocks[i]['footprint'][0])
                                          * (blocks[i]['footprint'][3] - blocks[i]['footprint'][1])))
        l3_ok = True
        for idx in all_idxs:
            lb = to_local(blocks[idx]['footprint'])
            bw, bh = lb[2] - lb[0], lb[3] - lb[1]
            ox, oy = lb[0], lb[1]
            pos = _find_free_local_pos(occ, bw, bh, cw, ch, gap,
                                       lambda x, y, ox=ox, oy=oy: y * 2.0 + x * 1.5 + np.hypot(x - ox, y - oy) * 0.2,
                                       step=step, wall_gap=wall_pad_norm)
            if pos is None:
                l3_ok = False
                break
            occ[pos[1]:pos[3], pos[0]:pos[2]] = 1
            targets[idx] = to_global(pos)
        if l3_ok:
            return targets, 'level3_dense_pack', gap
    return None, 'no_solution', None

def schedule_safe_moves(blocks, target_map, cell, step=4):
    """Order block moves topologically so each block drops into currently free space.

    Skips redundant <4px micro-nudges on normal blocks when keeping their current spot
    remains collision-free against all final targets, and breaks swap cycles safely.
    """
    cx1, cy1, cx2, cy2 = cell
    cw, ch = cx2 - cx1, cy2 - cy1
    cur = {i: list(b['footprint']) for i, b in enumerate(blocks)}
    eff_target = {i: list(target_map[i]) for i in range(len(blocks))}
    for i in range(len(blocks)):
        if blocks[i]['kind'] != 'normal':
            continue
        dx = abs(eff_target[i][0] - cur[i][0])
        dy = abs(eff_target[i][1] - cur[i][1])
        if 0 < max(dx, dy) < 4:
            if all(intersection(cur[i], eff_target[j]) == 0 for j in range(len(blocks)) if j != i):
                eff_target[i] = list(cur[i])

    pending = [i for i in range(len(blocks))
               if abs(eff_target[i][0] - cur[i][0]) >= 2 or abs(eff_target[i][1] - cur[i][1]) >= 2]
    moves = []
    temp_used = set()
    guard = 0
    while pending and guard < len(blocks) * 4 + 10:
        guard += 1
        ready = [i for i in pending
                 if all(intersection(eff_target[i], cur[j]) == 0 for j in cur if j != i)]
        if ready:
            ready.sort(key=lambda i: (0 if blocks[i]['kind'] == 'normal' else 1,
                                      -((cur[i][2] - cur[i][0]) * (cur[i][3] - cur[i][1]))))
            i = ready[0]
            moves.append({'index': i, 'from': list(cur[i]), 'to': list(eff_target[i]), 'temp': False})
            cur[i] = list(eff_target[i])
            pending.remove(i)
            continue
        cands = sorted([i for i in pending if i not in temp_used],
                       key=lambda i: (cur[i][2] - cur[i][0]) * (cur[i][3] - cur[i][1]))
        parked = False
        for i in cands:
            occ = np.zeros((ch, cw), dtype=np.uint8)
            for j, box in cur.items():
                if j == i:
                    continue
                lx1, ly1 = max(0, box[0] - cx1), max(0, box[1] - cy1)
                lx2, ly2 = min(cw, box[2] - cx1), min(ch, box[3] - cy1)
                if lx2 > lx1 and ly2 > ly1:
                    occ[ly1:ly2, lx1:lx2] = 1
            occ_strict = occ.copy()
            for j in pending:
                if j == i:
                    continue
                tbox = eff_target[j]
                lx1, ly1 = max(0, tbox[0] - cx1), max(0, tbox[1] - cy1)
                lx2, ly2 = min(cw, tbox[2] - cx1), min(ch, tbox[3] - cy1)
                if lx2 > lx1 and ly2 > ly1:
                    occ_strict[ly1:ly2, lx1:lx2] = 1
            bw, bh = cur[i][2] - cur[i][0], cur[i][3] - cur[i][1]
            pos = _find_free_local_pos(occ_strict, bw, bh, cw, ch, 1, lambda x, y: x + y, step=step, wall_gap=(6, 4))
            if pos is None:
                pos = _find_free_local_pos(occ, bw, bh, cw, ch, 1, lambda x, y: x + y, step=step, wall_gap=(6, 4))
            if pos is not None:
                tmp_box = [pos[0] + cx1, pos[1] + cy1, pos[2] + cx1, pos[3] + cy1]
                moves.append({'index': i, 'from': list(cur[i]), 'to': tmp_box, 'temp': True})
                cur[i] = tmp_box
                temp_used.add(i)
                parked = True
                break
        if not parked:
            pending.sort(key=lambda i: (0 if blocks[i]['kind'] == 'normal' else 1))
            i = pending.pop(0)
            moves.append({'index': i, 'from': list(cur[i]), 'to': list(eff_target[i]), 'temp': False})
            cur[i] = list(eff_target[i])
    return moves
