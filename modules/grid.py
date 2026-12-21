"""Offline detection adapted from 04_cfc_layout/cfc_layout/cfc_layout.py. No desktop actions."""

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
        if fraction > cfg.get('blue_fraction', .35):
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
