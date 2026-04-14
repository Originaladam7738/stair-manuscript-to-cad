#!/usr/bin/env python3
"""Generate DXF from stair section data. Usage: python3 stair_export.py input.json output.dxf"""
import sys, json, math
import ezdxf

def add_hdim(msp, p1, p2, offset, layer='0_DIM'):
    """Manual horizontal dimension: extension lines + dim line + arrows + text"""
    x1, y1 = p1
    x2, y2 = p2
    dy = offset
    # Extension lines
    msp.add_line((x1, y1), (x1, y1 + dy), dxfattribs={'layer': layer})
    msp.add_line((x2, y2), (x2, y2 + dy), dxfattribs={'layer': layer})
    # Dimension line
    yy = y1 + dy
    msp.add_line((x1, yy), (x2, yy), dxfattribs={'layer': layer})
    # Text
    val = abs(x2 - x1)
    msp.add_text(f'{val:.0f}', dxfattribs={
        'layer': layer, 'insert': ((x1+x2)/2, yy + 15), 'height': 30})

def add_vdim(msp, p1, p2, offset, layer='0_DIM'):
    """Manual vertical dimension"""
    x1, y1 = p1
    x2, y2 = p2
    dx = offset
    msp.add_line((x1, y1), (x1 + dx, y1), dxfattribs={'layer': layer})
    msp.add_line((x2, y2), (x2 + dx, y2), dxfattribs={'layer': layer})
    xx = x1 + dx
    msp.add_line((xx, y1), (xx, y2), dxfattribs={'layer': layer})
    val = abs(y2 - y1)
    msp.add_text(f'{val:.0f}', dxfattribs={
        'layer': layer, 'insert': (xx + 10, (y1+y2)/2), 'height': 30})

def main():
    with open(sys.argv[1]) as f:
        sections = json.load(f)

    # Optional template (3rd argument)
    tmpl = None
    if len(sys.argv) > 3 and sys.argv[3] != 'null':
        try:
            with open(sys.argv[3]) as f:
                tmpl = json.load(f)
            print(f'Using template: {tmpl.get("name", "?")}')
        except: pass

    doc = ezdxf.new('R2000')
    msp = doc.modelspace()

    doc.layers.add('0_DIM丈量', color=1)
    doc.layers.add('0_Steel', color=9)
    doc.layers.add('SUS-S', color=4)
    doc.layers.add('0_繫件', color=30)
    doc.layers.add('0_DIM', color=3)
    doc.layers.add('0_Hardware', color=2)

    cols = min(len(sections), 4)
    gap = 300

    # Calculate actual size of each section for dynamic layout
    def sec_size(sec):
        tl = sec.get('length') or 2745
        ag = sec.get('angle') or 32
        fh = sec.get('first_step') or 0
        tp = sec.get('top') or 0
        bp = sec.get('bottom') or 0
        rad = math.radians(ag)
        hr = tl * math.cos(rad)
        total_rise = fh + tl * math.sin(rad)
        w = bp + hr + tp + 250
        h = total_rise + 900 + 400
        return w, h

    sizes = [sec_size(s) for s in sections]
    rows = math.ceil(len(sections) / cols)
    col_widths = [0] * cols
    row_heights = [0] * rows
    for i, (w, h) in enumerate(sizes):
        col_widths[i % cols] = max(col_widths[i % cols], w + gap)
        row_heights[i // cols] = max(row_heights[i // cols], h + gap)

    col_x = [0]
    for i in range(1, cols):
        col_x.append(col_x[-1] + col_widths[i-1])
    row_y = [0]
    for i in range(1, rows):
        row_y.append(row_y[-1] + row_heights[i-1])

    for idx, sec in enumerate(sections):
        ox = col_x[idx % cols]
        oy = -row_y[idx // cols]
        nm = sec.get('name', f'S{idx+1}')
        tp = sec.get('top') or 0
        tl = sec.get('length') or 2745
        sc = int(sec.get('steps') or 9)
        ag = sec.get('angle') or 32
        fh = sec.get('first_step') or 0
        bp = sec.get('bottom') or 0

        rad = math.radians(ag)
        hr = tl * math.cos(rad)
        rem_rise = tl * math.sin(rad)
        tw = hr / sc
        oh = rem_rise / sc

        x, y = ox, oy
        nos = []

        # Bottom platform (only if > 0)
        if bp > 0:
            msp.add_line((x - bp, y), (x, y), dxfattribs={'layer': '0'})

        # First riser (only if > 0)
        if fh > 0:
            msp.add_line((x, y), (x, y + fh), dxfattribs={'layer': '0_DIM丈量'})
            y += fh
        Ax, Ay = x, y

        for i in range(sc):
            msp.add_line((x, y), (x + tw, y), dxfattribs={'layer': '0_DIM丈量'})
            nos.append((x, y))
            x += tw
            msp.add_line((x, y), (x, y + oh), dxfattribs={'layer': '0_DIM丈量'})
            y += oh

        Bx, By = x, y

        # Top platform (only if > 0)
        if tp > 0:
            msp.add_line((x, y), (x + tp, y), dxfattribs={'layer': '0'})

        msp.add_line((Ax, Ay), (Bx, By), dxfattribs={'layer': '0_DIM'})

        # Handrail — use template if available, otherwise default A/B pattern
        pR, pOff = 19, tw * 0.5
        posts = []  # (px, py, type)
        has_plat = bp > 0
        if has_plat:
            posts.append((ox - bp * 0.5, oy, 'A'))  # platform = ABB pos 0
        # Step posts: continue ABB from platform
        n = len(nos)
        offset = 1 if has_plat else 0  # platform already took pos 0
        pat = ['A' if (i + offset) % 3 == 0 else 'B' for i in range(n)]
        if n >= 2: pat[-1] = 'A'
        if n >= 3 and pat[-2] == 'A': pat[-2] = 'B'
        for i in range(1, n - 1):
            if pat[i-1] == 'B' and pat[i] == 'B' and pat[i+1] == 'B':
                pat[i] = 'A'
        for ni, (nx, ny) in enumerate(nos):
            posts.append((nx + pOff, ny, pat[ni]))

        for px, py, ptype in posts:
            if ptype == 'A':
                # A柱: base plate(5) + steel post(750) + hardware bracket(82)
                msp.add_lwpolyline([(px-50,py-5),(px+50,py-5),(px+50,py),(px-50,py)],close=True,dxfattribs={'layer':'0_Steel'})
                msp.add_lwpolyline([(px-10,py),(px+10,py),(px+10,py+750),(px-10,py+750)],close=True,dxfattribs={'layer':'0_Steel'})
                # 0_繫件
                for side in [-47, 47]:
                    fx = px + side
                    for dx2 in [-11,-5,5,11]:
                        msp.add_line((fx+dx2,py+8),(fx+dx2,py+1.5),dxfattribs={'layer':'0_繫件'})
                    msp.add_line((fx-8,py+9),(fx+8,py+9),dxfattribs={'layer':'0_繫件'})
                    msp.add_line((fx-15,py+1.5),(fx+15,py+1.5),dxfattribs={'layer':'0_繫件'})
                    msp.add_line((fx-15,py),(fx+15,py),dxfattribs={'layer':'0_繫件'})
                    msp.add_line((fx-15,py+1.5),(fx-15,py),dxfattribs={'layer':'0_繫件'})
                    msp.add_line((fx+15,py+1.5),(fx+15,py),dxfattribs={'layer':'0_繫件'})
                # 0_Hardware bracket on top of steel post: at py+755 to py+837
                hwBot = py + 755
                msp.add_lwpolyline([(px-4.5,hwBot),(px+4.5,hwBot),(px+4.5,hwBot+82),(px-4.5,hwBot+82)],close=True,dxfattribs={'layer':'0_Hardware'})
            else:
                # B柱: double vertical lines + SUS-S pipe
                pb = py + 20
                msp.add_line((px+9,pb),(px+9,pb+820),dxfattribs={'layer':'0_DIM'})
                msp.add_line((px-9,pb),(px-9,pb+809),dxfattribs={'layer':'0_DIM'})
                msp.add_arc((px-6.8,py-0.5),20.3,99.3,180,dxfattribs={'layer':'SUS-S'})
                msp.add_arc((px+6.7,py-0.5),20.3,0,80.7,dxfattribs={'layer':'SUS-S'})
                msp.add_line((px-27,py-0.5),(px+27,py-0.5),dxfattribs={'layer':'SUS-S'})
                msp.add_line((px-27,py+4.5),(px+26.5,py+4.5),dxfattribs={'layer':'SUS-S'})
                msp.add_line((px-10,py+20),(px+10,py+20),dxfattribs={'layer':'SUS-S'})

        # ── Handrail ──
        # Slope covers all posts. P2 = bottom platform left edge. P3 = last step corner.
        railH = 837
        topHLen = tp if tp > 0 else 200
        botHLen = 183.7
        if len(posts) >= 2:
            fp_x, fp_y = posts[0][0], posts[0][1] + railH
            lp_x, lp_y = posts[-1][0], posts[-1][1] + railH
            rs = (lp_y - fp_y) / (lp_x - fp_x) if lp_x != fp_x else 0

            P2x = (ox - bp) if bp > 0 else fp_x
            P2y = fp_y + rs * (P2x - fp_x)
            P1x, P1y = P2x - (botHLen if bp > 0 else 0), P2y
            P3x = Bx
            P3y = fp_y + rs * (P3x - fp_x)
            P4x, P4y = P3x + topHLen, P3y

            # Bottom horizontal
            if bp > 0:
                msp.add_line((P1x, P1y), (P2x, P2y), dxfattribs={'layer':'0'})
                msp.add_line((P1x-10, P1y-11), (P2x, P2y-11), dxfattribs={'layer':'0'})
                msp.add_line((P1x, P1y), (P1x-10, P1y-11), dxfattribs={'layer':'0'})
            # Slope P2 → P3
            msp.add_line((P2x, P2y), (P3x, P3y), dxfattribs={'layer':'0'})
            msp.add_line((P2x, P2y-11), (P3x, P3y-11), dxfattribs={'layer':'0'})
            # Top horizontal P3 → P4
            msp.add_line((P3x, P3y), (P4x, P4y), dxfattribs={'layer':'0'})
            msp.add_line((P3x, P3y-11), (P4x, P4y-11), dxfattribs={'layer':'0'})
            # Top cap
            msp.add_arc((P4x, P4y - 5.5), 5.5, 270, 90, dxfattribs={'layer':'0'})

        # ── Dimensions ──
        off = 80
        if len(posts) >= 2:
            add_vdim(msp, (P1x, oy), (P1x, P1y), -off)
            if bp > 0:
                add_hdim(msp, (P1x, oy), (P2x, oy), -off*0.5)
            slope_len = math.sqrt((P3x-P2x)**2 + (P3y-P2y)**2)
            mid_sx, mid_sy = (P2x+P3x)/2, (P2y+P3y)/2
            msp.add_text(f'{slope_len:.1f}', dxfattribs={'layer':'0_DIM','insert':(mid_sx, mid_sy+40),'height':30})
            add_hdim(msp, (P3x, P3y), (P4x, P4y), off*0.8)
            add_vdim(msp, (P4x, By), (P4x, P3y), off)
            # Inner angle: 180 - stair angle (measured below rail at P3)
            inner_ang = 180 - ag
            msp.add_text(f'{inner_ang}\u00b0', dxfattribs={'layer':'0_DIM','insert':(P3x+30, P3y-40),'height':30})
        msp.add_text(f'{ag} deg', dxfattribs={'layer':'0_DIM','insert':(Ax+80, Ay-30),'height':50})
        msp.add_text(nm, dxfattribs={'layer':'0_DIM','insert':(ox+hr*0.4, By+900),'height':80})

    doc.saveas(sys.argv[2])
    print(f'OK: {len(sections)} sections')

if __name__ == '__main__':
    main()
