#!/usr/bin/env python3
"""Parse DXF file to JSON for web viewer. Usage: python3 parse_dxf.py input.dxf output.json"""
import sys, json, math, os, subprocess, shutil
import ezdxf

DXF_COLORS = {
    1:'#FF0000',2:'#FFFF00',3:'#00FF00',4:'#00FFFF',5:'#0000FF',6:'#FF00FF',7:'#FFFFFF',
    8:'#808080',9:'#C0C0C0',10:'#FF3333',30:'#FF9800',40:'#FFCC00',50:'#99FF00',
    60:'#33FF66',70:'#33FFCC',80:'#3399FF',90:'#6633FF',140:'#FF33CC',
    250:'#333333',251:'#555555',252:'#777777',253:'#999999',254:'#BBBBBB',255:'#DDDDDD',
}

def color_hex(c):
    return DXF_COLORS.get(c, '#CCCCCC')

def explode_insert(msp, doc, insert, depth=0):
    """Recursively explode INSERT (block references) into base entities."""
    if depth > 5:
        return []
    block_name = insert.dxf.name
    if block_name not in doc.blocks:
        return []
    block = doc.blocks[block_name]
    ix, iy = insert.dxf.insert.x, insert.dxf.insert.y
    sx = insert.dxf.xscale if insert.dxf.hasattr('xscale') else 1
    sy = insert.dxf.yscale if insert.dxf.hasattr('yscale') else 1
    rot = math.radians(insert.dxf.rotation) if insert.dxf.hasattr('rotation') else 0
    cos_r, sin_r = math.cos(rot), math.sin(rot)

    results = []
    for e in block:
        if e.dxftype() == 'INSERT':
            results.extend(explode_insert(msp, doc, e, depth+1))
            continue
        # Transform point
        def tx(x, y):
            x2, y2 = x * sx, y * sy
            rx = x2 * cos_r - y2 * sin_r + ix
            ry = x2 * sin_r + y2 * cos_r + iy
            return round(rx, 2), round(ry, 2)

        layer = e.dxf.layer if e.dxf.hasattr('layer') else insert.dxf.layer
        ent = None

        if e.dxftype() == 'LINE':
            p1 = tx(e.dxf.start.x, e.dxf.start.y)
            p2 = tx(e.dxf.end.x, e.dxf.end.y)
            ent = {'t':'L','l':layer,'d':[p1[0],p1[1],p2[0],p2[1]]}
        elif e.dxftype() == 'ARC':
            cx, cy = tx(e.dxf.center.x, e.dxf.center.y)
            r = round(e.dxf.radius * abs(sx), 2)
            sa = round(e.dxf.start_angle + math.degrees(rot), 2)
            ea = round(e.dxf.end_angle + math.degrees(rot), 2)
            ent = {'t':'A','l':layer,'d':[cx,cy,r,sa,ea]}
        elif e.dxftype() == 'CIRCLE':
            cx, cy = tx(e.dxf.center.x, e.dxf.center.y)
            r = round(e.dxf.radius * abs(sx), 2)
            ent = {'t':'C','l':layer,'d':[cx,cy,r]}
        elif e.dxftype() == 'LWPOLYLINE':
            pts = []
            for p in e.get_points(format='xyb'):
                px, py = tx(p[0], p[1])
                pts.append([px, py, round(p[2], 4)])
            ent = {'t':'P','l':layer,'d':pts}
            if e.closed:
                ent['c'] = True
        elif e.dxftype() in ('TEXT', 'MTEXT'):
            px, py = tx(e.dxf.insert.x if e.dxf.hasattr('insert') else 0,
                       e.dxf.insert.y if e.dxf.hasattr('insert') else 0)
            h = round((e.dxf.height if e.dxf.hasattr('height') else 2.5) * abs(sy), 2)
            text = e.dxf.text if e.dxf.hasattr('text') else str(e.text) if hasattr(e, 'text') else ''
            ent = {'t':'T','l':layer,'d':[px,py,text,h]}

        if ent:
            results.append(ent)
    return results


def parse(dxf_path):
    doc = ezdxf.readfile(dxf_path)
    msp = doc.modelspace()

    # Layers
    layers = {}
    for layer in doc.layers:
        c = layer.color
        layers[layer.dxf.name] = {'color': color_hex(c), 'visible': True}
    # Ensure layer '0' exists
    if '0' not in layers:
        layers['0'] = {'color': '#FFFFFF', 'visible': True}

    entities = []
    minX = minY = float('inf')
    maxX = maxY = float('-inf')

    def update_bounds(x, y):
        nonlocal minX, minY, maxX, maxY
        if x < minX: minX = x
        if x > maxX: maxX = x
        if y < minY: minY = y
        if y > maxY: maxY = y

    for e in msp:
        layer = e.dxf.layer if e.dxf.hasattr('layer') else '0'
        if layer not in layers:
            layers[layer] = {'color': '#CCCCCC', 'visible': True}
        ent = None

        if e.dxftype() == 'LINE':
            d = [round(e.dxf.start.x,2), round(e.dxf.start.y,2),
                 round(e.dxf.end.x,2), round(e.dxf.end.y,2)]
            ent = {'t':'L','l':layer,'d':d}
            update_bounds(d[0],d[1]); update_bounds(d[2],d[3])

        elif e.dxftype() == 'ARC':
            cx, cy = round(e.dxf.center.x,2), round(e.dxf.center.y,2)
            r = round(e.dxf.radius,2)
            ent = {'t':'A','l':layer,'d':[cx,cy,r,round(e.dxf.start_angle,2),round(e.dxf.end_angle,2)]}
            update_bounds(cx-r,cy-r); update_bounds(cx+r,cy+r)

        elif e.dxftype() == 'CIRCLE':
            cx, cy = round(e.dxf.center.x,2), round(e.dxf.center.y,2)
            r = round(e.dxf.radius,2)
            ent = {'t':'C','l':layer,'d':[cx,cy,r]}
            update_bounds(cx-r,cy-r); update_bounds(cx+r,cy+r)

        elif e.dxftype() == 'LWPOLYLINE':
            pts = []
            for p in e.get_points(format='xyb'):
                px, py, b = round(p[0],2), round(p[1],2), round(p[2],4)
                pts.append([px, py, b])
                update_bounds(px, py)
            ent = {'t':'P','l':layer,'d':pts}
            if e.closed:
                ent['c'] = True

        elif e.dxftype() in ('TEXT', 'MTEXT'):
            try:
                ix = e.dxf.insert.x if e.dxf.hasattr('insert') else 0
                iy = e.dxf.insert.y if e.dxf.hasattr('insert') else 0
                h = e.dxf.height if e.dxf.hasattr('height') else 2.5
                text = e.dxf.text if e.dxf.hasattr('text') else (str(e.text) if hasattr(e,'text') else '')
                ent = {'t':'T','l':layer,'d':[round(ix,2),round(iy,2),text,round(h,2)]}
                update_bounds(ix, iy)
            except:
                pass

        elif e.dxftype() == 'DIMENSION':
            try:
                dp = e.dxf.defpoint
                d3 = e.dxf.defpoint2 if e.dxf.hasattr('defpoint2') else dp
                d4 = e.dxf.defpoint3 if e.dxf.hasattr('defpoint3') else dp
                m = e.dxf.actual_measurement if e.dxf.hasattr('actual_measurement') else 0
                ent = {'t':'D','l':layer,
                       'd':[round(dp.x,2),round(dp.y,2),round(d3.x,2),round(d3.y,2),round(d4.x,2),round(d4.y,2)],
                       'm':round(m,1)}
                update_bounds(dp.x,dp.y); update_bounds(d3.x,d3.y); update_bounds(d4.x,d4.y)
            except:
                pass

        elif e.dxftype() == 'POINT':
            px, py = round(e.dxf.location.x,2), round(e.dxf.location.y,2)
            ent = {'t':'PT','l':layer,'d':[px,py]}
            update_bounds(px, py)

        elif e.dxftype() == 'INSERT':
            # Explode block
            sub = explode_insert(msp, doc, e)
            for s in sub:
                if s['l'] not in layers:
                    layers[s['l']] = {'color':'#CCCCCC','visible':True}
                entities.append(s)
                if s['t'] == 'L':
                    update_bounds(s['d'][0],s['d'][1]); update_bounds(s['d'][2],s['d'][3])
                elif s['t'] in ('A','C'):
                    r = s['d'][2]
                    update_bounds(s['d'][0]-r,s['d'][1]-r); update_bounds(s['d'][0]+r,s['d'][1]+r)
                elif s['t'] == 'P':
                    for p in s['d']: update_bounds(p[0],p[1])
            continue

        elif e.dxftype() == 'POLYLINE':
            pts = []
            for v in e.vertices:
                px, py = round(v.dxf.location.x,2), round(v.dxf.location.y,2)
                b = round(v.dxf.bulge,4) if v.dxf.hasattr('bulge') else 0
                pts.append([px,py,b])
                update_bounds(px,py)
            if pts:
                ent = {'t':'P','l':layer,'d':pts}
                if e.is_closed:
                    ent['c'] = True

        if ent:
            entities.append(ent)

    if minX == float('inf'):
        minX = minY = 0; maxX = maxY = 1000

    return {
        'filename': os.path.basename(dxf_path),
        'layers': layers,
        'entities': entities,
        'bounds': {'minX':round(minX,2),'minY':round(minY,2),'maxX':round(maxX,2),'maxY':round(maxY,2)}
    }


def main():
    input_file = sys.argv[1]
    output_file = sys.argv[2]

    dxf_path = input_file
    if input_file.lower().endswith('.dwg'):
        dxf_path = input_file.rsplit('.',1)[0] + '.dxf'
        if not os.path.exists(dxf_path):
            dir_path = os.path.dirname(os.path.abspath(input_file))
            fname = os.path.basename(input_file)
            if shutil.which('dwg2dxf'):
                subprocess.run(['dwg2dxf', fname], cwd=dir_path, timeout=30, capture_output=True)
            else:
                subprocess.run([
                    'docker','run','--rm','-v',f'{dir_path}:/data',
                    'kuzoncby/libredwg','sh','-c',f'cd /data && dwg2dxf "{fname}"'
                ], timeout=30, capture_output=True)
            dxf_path = os.path.join(dir_path, fname.rsplit('.',1)[0] + '.dxf')
        if not os.path.exists(dxf_path):
            json.dump({'error':'DWG→DXF conversion failed'}, open(output_file,'w'))
            sys.exit(1)

    data = parse(dxf_path)
    with open(output_file, 'w') as f:
        json.dump(data, f)
    print(f'OK: {len(data["entities"])} entities, {len(data["layers"])} layers')


if __name__ == '__main__':
    main()
