#!/usr/bin/env python3
"""
Extract handrail template from a DWG/DXF reference file.
Outputs JSON template that can be used to generate new stair CAD files.

Usage: python3 extract_template.py input.dxf output.json
       python3 extract_template.py input.dwg output.json  (requires docker libredwg)
"""
import sys, json, math, os, subprocess, tempfile, shutil
import ezdxf

def extract(dxf_path):
    doc = ezdxf.readfile(dxf_path)
    msp = doc.modelspace()

    # 1. Find step risers
    steps = []
    for e in msp.query('LINE'):
        if e.dxf.layer != '0_DIM丈量': continue
        dx = abs(e.dxf.end.x - e.dxf.start.x)
        dy = abs(e.dxf.end.y - e.dxf.start.y)
        if dx < 5 and 80 < dy < 300:
            steps.append({
                'x': round(min(e.dxf.start.x, e.dxf.end.x), 1),
                'y': round(min(e.dxf.start.y, e.dxf.end.y), 1),
                'h': round(dy, 1)
            })
    steps.sort(key=lambda s: s['y'])
    if not steps:
        return {'error': 'No stair steps found'}

    # 2. Find SUS-S pipe Y positions (B柱 indicator)
    sus_ys = set()
    for e in msp.query('ARC'):
        if e.dxf.layer == 'SUS-S':
            sus_ys.add(round(e.dxf.center.y, 0))

    # 3. Determine A/B pattern
    pattern = []
    step_tops = []
    for s in steps:
        top_y = s['y'] + s['h']
        step_tops.append(top_y)
        has_b = any(abs(top_y - sy) < 15 for sy in sus_ys)
        pattern.append('B' if has_b else 'A')

    # 4. Extract B柱 template (from first B-type step)
    b_idx = pattern.index('B') if 'B' in pattern else -1
    b_template = {'lines': [], 'arcs': []}

    if b_idx >= 0:
        b_tread_y = step_tops[b_idx]
        # Find SUS-S center X
        b_arcs = [e for e in msp.query('ARC')
                  if e.dxf.layer == 'SUS-S' and abs(e.dxf.center.y - b_tread_y) < 10]
        b_cx = sum(a.dxf.center.x for a in b_arcs) / len(b_arcs) if b_arcs else steps[b_idx]['x'] + 130

        # SUS-S arcs
        for e in msp.query('ARC'):
            if e.dxf.layer != 'SUS-S': continue
            if abs(e.dxf.center.y - b_tread_y) < 10:
                b_template['arcs'].append({
                    'cx': round(e.dxf.center.x - b_cx, 1),
                    'cy': round(e.dxf.center.y - b_tread_y, 1),
                    'r': round(e.dxf.radius, 1),
                    'sa': round(e.dxf.start_angle, 1),
                    'ea': round(e.dxf.end_angle, 1)
                })

        # SUS-S lines
        for e in msp.query('LINE'):
            if e.dxf.layer != 'SUS-S': continue
            mx = (e.dxf.start.x + e.dxf.end.x) / 2
            my = (e.dxf.start.y + e.dxf.end.y) / 2
            if abs(my - b_tread_y) < 30 and abs(mx - b_cx) < 60:
                b_template['lines'].append({
                    'x1': round(e.dxf.start.x - b_cx, 1), 'y1': round(e.dxf.start.y - b_tread_y, 1),
                    'x2': round(e.dxf.end.x - b_cx, 1), 'y2': round(e.dxf.end.y - b_tread_y, 1),
                    'layer': 'SUS-S'
                })

        # 0_DIM vertical post lines
        for e in msp.query('LINE'):
            if e.dxf.layer != '0_DIM': continue
            dx = abs(e.dxf.end.x - e.dxf.start.x)
            dy = abs(e.dxf.end.y - e.dxf.start.y)
            if dx < 5 and dy > 600:
                base_y = min(e.dxf.start.y, e.dxf.end.y)
                if abs(base_y - (b_tread_y + 20)) < 15:
                    b_template['lines'].append({
                        'x1': round(e.dxf.start.x - b_cx, 1), 'y1': round(min(e.dxf.start.y, e.dxf.end.y) - b_tread_y, 1),
                        'x2': round(e.dxf.end.x - b_cx, 1), 'y2': round(max(e.dxf.start.y, e.dxf.end.y) - b_tread_y, 1),
                        'layer': '0_DIM'
                    })

    # 5. Extract A柱 template from A02 block
    a_post = {'steel_post': {'w': 20, 'h': 750}, 'base_plate': {'w': 100, 'h': 5}, 'hardware_bracket': {'w': 9, 'h': 82}}
    a_fastener = []

    if 'A02' in doc.blocks:
        block = doc.blocks['A02']
        for e in block:
            if e.dxftype() == 'LWPOLYLINE':
                pts = list(e.get_points(format='xy'))
                w = round(max(p[0] for p in pts) - min(p[0] for p in pts), 1)
                h = round(max(p[1] for p in pts) - min(p[1] for p in pts), 1)
                if h > 500:
                    a_post['steel_post'] = {'w': w, 'h': h}
                elif w > 50:
                    a_post['base_plate'] = {'w': w, 'h': h}

    # Hardware bracket size
    for e in msp.query('LWPOLYLINE'):
        if e.dxf.layer == '0_Hardware':
            pts = list(e.get_points(format='xy'))
            w = round(max(p[0] for p in pts) - min(p[0] for p in pts), 1)
            h = round(max(p[1] for p in pts) - min(p[1] for p in pts), 1)
            a_post['hardware_bracket'] = {'w': w, 'h': h}
            break

    # 6. Handrail rail lines (layer 0, long lines)
    rail_spacing = 11
    rail_lines = []
    for e in msp.query('LINE'):
        if e.dxf.layer != '0': continue
        L = math.sqrt((e.dxf.end.x - e.dxf.start.x)**2 + (e.dxf.end.y - e.dxf.start.y)**2)
        if L > 1500:
            rail_lines.append(L)
    if len(rail_lines) >= 2:
        rail_lines.sort(reverse=True)
        # The gap between the two longest parallel lines ≈ spacing
        # (approximate from the DWG data)

    # 7. Find extensions
    top_ext, bot_ext = 200, 184
    for e in msp.query('LINE'):
        if e.dxf.layer != '0': continue
        dx = abs(e.dxf.end.x - e.dxf.start.x)
        dy = abs(e.dxf.end.y - e.dxf.start.y)
        if dy < 5 and 100 < dx < 300:
            # Horizontal short line = extension
            if e.dxf.start.y > (steps[-1]['y'] + 500):
                top_ext = round(dx, 0)
            elif e.dxf.start.y < (steps[0]['y'] + 500):
                bot_ext = round(dx, 0)

    template = {
        'name': os.path.basename(dxf_path).replace('.dxf', ''),
        'pattern': ''.join(pattern),
        'B_post': b_template,
        'A_post': a_post,
        'handrail': {
            'line_spacing': rail_spacing,
            'top_extension': top_ext,
            'bottom_extension': bot_ext,
        },
    }
    return template


def main():
    input_file = sys.argv[1]
    output_file = sys.argv[2]

    # If DWG, convert to DXF first
    if input_file.lower().endswith('.dwg'):
        dxf_path = input_file.replace('.dwg', '.dxf').replace('.DWG', '.dxf')
        if not os.path.exists(dxf_path):
            # Try docker conversion
            dir_path = os.path.dirname(os.path.abspath(input_file))
            fname = os.path.basename(input_file)
            if shutil.which('dwg2dxf'):
                subprocess.run(['dwg2dxf', fname], cwd=dir_path, timeout=30, capture_output=True)
            else:
                subprocess.run([
                    'docker', 'run', '--rm', '-v', f'{dir_path}:/data',
                    'kuzoncby/libredwg', 'sh', '-c', f'cd /data && dwg2dxf "{fname}"'
                ], timeout=30, capture_output=True)
            dxf_path = os.path.join(dir_path, fname.replace('.dwg', '.dxf').replace('.DWG', '.dxf'))
        if not os.path.exists(dxf_path):
            print(json.dumps({'error': 'Failed to convert DWG to DXF'}))
            sys.exit(1)
    else:
        dxf_path = input_file

    template = extract(dxf_path)
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(template, f, ensure_ascii=False, indent=2)
    print(f'OK: {output_file}')


if __name__ == '__main__':
    main()
