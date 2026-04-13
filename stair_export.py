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

    doc = ezdxf.new('R2000')
    msp = doc.modelspace()

    doc.layers.add('0_DIM丈量', color=1)
    doc.layers.add('0_Steel', color=9)
    doc.layers.add('SUS-S', color=4)
    doc.layers.add('0_繫件', color=30)
    doc.layers.add('0_DIM', color=3)

    cols = min(len(sections), 4)
    col_w, row_h = 4500, 3500

    for idx, sec in enumerate(sections):
        ox = (idx % cols) * col_w
        oy = -math.floor(idx / cols) * row_h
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

        # Handrail
        rH, pW, pR = 900, 20, 19
        pOff = tw * 0.5
        posts = []
        if bp > 0:
            posts.append((ox - bp * 0.5, oy))
        for nx, ny in nos:
            posts.append((nx + pOff, ny))

        for px, py in posts:
            msp.add_lwpolyline([(px-pW/2,py),(px+pW/2,py),(px+pW/2,py+rH),(px-pW/2,py+rH)],
                               close=True, dxfattribs={'layer':'0_Steel'})
            msp.add_lwpolyline([(px-30,py-5),(px+30,py-5),(px+30,py+5),(px-30,py+5)],
                               close=True, dxfattribs={'layer':'0_Steel'})
            pY = py + rH
            msp.add_arc((px-6,pY), pR, 90, 270, dxfattribs={'layer':'SUS-S'})
            msp.add_arc((px+6,pY), pR, 270, 90, dxfattribs={'layer':'SUS-S'})
            msp.add_line((px-6,pY+pR),(px+6,pY+pR), dxfattribs={'layer':'SUS-S'})
            msp.add_line((px-6,pY-pR),(px+6,pY-pR), dxfattribs={'layer':'SUS-S'})
            msp.add_line((px-pR-6,pY),(px+pR+6,pY), dxfattribs={'layer':'SUS-S'})
            for bx2,by2 in [(-20,-3),(-20,3),(20,-3),(20,3)]:
                msp.add_circle((px+bx2,py+by2), 3, dxfattribs={'layer':'0_繫件'})
            msp.add_line((px-25,py-5),(px+25,py-5), dxfattribs={'layer':'0_繫件'})
            msp.add_line((px-25,py+5),(px+25,py+5), dxfattribs={'layer':'0_繫件'})
            msp.add_line((px-25,py-5),(px-25,py+5), dxfattribs={'layer':'0_繫件'})
            msp.add_line((px+25,py-5),(px+25,py+5), dxfattribs={'layer':'0_繫件'})
            msp.add_line((px-pW/2,py),(px-pW/2,py+30), dxfattribs={'layer':'0_繫件'})
            msp.add_line((px+pW/2,py),(px+pW/2,py+30), dxfattribs={'layer':'0_繫件'})

        topEdgeX = Bx + tp if tp > 0 else Bx
        if len(posts) >= 2:
            for i in range(len(posts)-1):
                x1,y1 = posts[i][0], posts[i][1]+rH
                x2,y2 = posts[i+1][0], posts[i+1][1]+rH
                msp.add_line((x1,y1+pR),(x2,y2+pR), dxfattribs={'layer':'SUS-S'})
                msp.add_line((x1,y1-pR),(x2,y2-pR), dxfattribs={'layer':'SUS-S'})
                msp.add_line((x1,posts[i][1]+450),(x2,posts[i+1][1]+450), dxfattribs={'layer':'SUS-S'})
            lp = posts[-1]
            msp.add_line((lp[0],lp[1]+rH+pR),(topEdgeX,By+rH+pR), dxfattribs={'layer':'SUS-S'})
            msp.add_line((lp[0],lp[1]+rH-pR),(topEdgeX,By+rH-pR), dxfattribs={'layer':'SUS-S'})
            msp.add_line((lp[0],lp[1]+450),(topEdgeX,By+450), dxfattribs={'layer':'SUS-S'})
            if bp > 0:
                msp.add_line((ox-bp,posts[0][1]+rH),(posts[0][0],posts[0][1]+rH), dxfattribs={'layer':'0'})

        # Dimensions
        off = 120
        leftEdge = ox - bp if bp > 0 else ox
        add_hdim(msp, (leftEdge, oy), (topEdgeX, oy), -off)
        add_vdim(msp, (topEdgeX, oy), (topEdgeX, By), off)
        if fh > 0:
            add_vdim(msp, (ox, oy), (ox, Ay), -off*0.6)
        add_hdim(msp, (Ax, Ay), (Ax+tw, Ay), off*0.5)
        if tp > 0:
            add_hdim(msp, (Bx, By), (Bx+tp, By), off*0.6)
        if bp > 0:
            add_hdim(msp, (ox-bp, oy), (ox, oy), -off*0.4)

        mid_x, mid_y = (Ax+Bx)/2, (Ay+By)/2
        msp.add_text(f'L={tl:.0f}', dxfattribs={'layer':'0_DIM','insert':(mid_x, mid_y+80),'height':50})
        msp.add_text(f'{ag} deg', dxfattribs={'layer':'0_DIM','insert':(Ax+80, Ay-30),'height':50})
        msp.add_text(nm, dxfattribs={'layer':'0_DIM','insert':(ox+hr*0.4, By+rH+250),'height':80})

    doc.saveas(sys.argv[2])
    print(f'OK: {len(sections)} sections')

if __name__ == '__main__':
    main()
