"""Convert our local Blender export to indexed UE Geometry Script buffers.

Run with ordinary Python and NumPy, before entering the editor. No external
content is downloaded. The GLB and the original data textures stay read-only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import mmap
from pathlib import Path
import re
import struct

import numpy as np

PROJECT = Path(__file__).resolve().parents[1]
SOURCE = PROJECT.parents[1] / 'front/src/world/local'
STAGE = PROJECT / 'Stage'
# glTF metres (right, up, back) -> Unreal centimetres (forward, right, up).
BASIS = np.array(((0., 0., -1.), (1., 0., 0.), (0., 1., 0.)))
WINDOW_NAMES = ('write', 'studio', 'market', 'public', 'profile')
SURFACES = {
    'Pavement': 'Roa_01A', 'Walkway': 'Roa_05A', 'Shell stone': 'Roa_04B',
    'Lime ashlar': 'Roa_03A', 'Tide mosaic': 'Roa_51A', 'Quay': 'Roa_10A',
    'Terrace masonry': 'Roa_10A', 'Lime render': 'Con_03A', 'Oak': 'Woo_50A',
}
# Work with the existing urban centre and the bays visible down its streets.
# Test overlap with *world bounds*. Several bridges have their origin at (0,0).
REGIONS = ((-33, -30, 34, 40), (-26, -85, 27, -22))


def local_matrix(node):
    mat = np.eye(4)
    if 'matrix' in node:
        return np.array(node['matrix']).reshape(4, 4).T
    x, y, z, w = node.get('rotation', [0., 0., 0., 1.])
    mat[:3, :3] = np.array([
        [1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
        [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
        [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)],
    ]) * node.get('scale', [1., 1., 1.])
    mat[:3, 3] = node.get('translation', [0., 0., 0.])
    return mat


def transform(mat):
    xyz = BASIS @ mat[:3, 3] * 100.
    axes = BASIS @ mat[:3, :3] @ BASIS.T
    scale = np.linalg.norm(axes, axis=0)
    if np.linalg.det(axes) <= 0:
        raise ValueError('Unexpected reflected instance')
    rot = axes / scale
    if not np.allclose(rot.T @ rot, np.eye(3), atol=.0001):
        raise ValueError('Cannot express a sheared transform as a UE transform')
    return dict(location=xyz.round(4).tolist(), scale=scale.round(8).tolist(),
                forward=rot[:, 0].round(9).tolist(), right=rot[:, 1].round(9).tolist())


def code(s):
    return re.sub('[^A-Za-z0-9]+', '_', s).strip('_')[:44]


def put(path, blob):
    if not path.is_file() or path.read_bytes() != blob:
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(blob)


class District:
    def __init__(self, raw):
        self.raw = raw
        magic, ver, size, header, kind = struct.unpack_from('<4sIII4s', raw)
        if (magic, ver, size, kind) != (b'glTF', 2, len(raw), b'JSON'):
            raise ValueError('A GLB 2 export of this district is required')
        self.src = json.loads(raw[20:20+header])
        self.base = 28 + header
        self.plan = json.loads(next(n['extras']['plan'] for n in self.src['nodes']
                                    if 'plan' in n.get('extras', {})))
        self.boxes = [self.bounds(m) for m in self.src['meshes']]

    def read(self, index):
        a = self.src['accessors'][index]
        v = self.src['bufferViews'][a['bufferView']]
        dtype = np.dtype({5126: '<f4', 5125: '<u4', 5123: '<u2', 5121: 'u1'}[a['componentType']])
        width = {'VEC3': 3, 'VEC2': 2, 'SCALAR': 1}[a['type']]
        offset = self.base + v.get('byteOffset', 0) + a.get('byteOffset', 0)
        return np.ndarray((a['count'], width), dtype, buffer=self.raw, offset=offset,
                          strides=(v.get('byteStride', width*dtype.itemsize), dtype.itemsize))

    def nodes(self):
        def visit(index, parent):
            o = self.src['nodes'][index]
            m = parent @ local_matrix(o)
            if 'mesh' in o:
                yield o, m
            for child in o.get('children', []):
                yield from visit(child, m)
        for root in self.src['scenes'][self.src.get('scene', 0)]['nodes']:
            yield from visit(root, np.eye(4))

    def bounds(self, mesh):
        aa = [self.src['accessors'][p['attributes']['POSITION']] for p in mesh['primitives']]
        lo = np.min([a['min'] for a in aa], axis=0)
        hi = np.max([a['max'] for a in aa], axis=0)
        return (lo+hi)/2, (hi-lo)/2

    def region(self, node, m):
        centre, size = self.boxes[node['mesh']]
        world = m[:3, :3] @ centre + m[:3, 3]
        half = abs(m[:3, :3]) @ size
        left, bottom, back = world-half
        right, top, front = world+half
        if top < -2.2:
            return None
        for i, (x0, z0, x1, z1) in enumerate(REGIONS):
            if x0 < right and x1 > left and z0 < front and z1 > back:
                return ('Arcades', 'Starwheel')[i]
        # Keep the distant skyline and its supporting silhouettes.
        if (top > 7 or max(half) > 9) and abs(world[0]) < 120 and abs(world[2]) < 140:
            return 'Skyline'
        return None

    def mesh(self, mid):
        mesh = self.src['meshes'][mid]
        buf = bytearray()
        parts = []
        for p in mesh['primitives']:
            a = p['attributes']
            pos = self.read(a['POSITION'])
            nor = self.read(a['NORMAL'])
            f = self.read(p['indices']).reshape(-1, 3)
            if p.get('mode', 4) != 4 or f.max() >= len(pos):
                raise ValueError('Only indexed triangles are expected')
            if 'TEXCOORD_0' in a:
                uv = self.read(a['TEXCOORD_0'])
            else:
                # Painted signs, cornices and the ceramic seals use plain colour.
                # Give each face a valid local UV frame for UE's MikkTSpace pass.
                # Split only at projection seams to retain the authored normals.
                tri = pos[f]
                n = np.cross(tri[:, 1]-tri[:, 0], tri[:, 2]-tri[:, 0])
                projection = np.argmax(abs(n), axis=1)
                pairs = f.astype(np.int64)*3 + projection[:, None]
                ids, remap = np.unique(pairs.flatten(), return_inverse=True)
                pos, nor = pos[ids//3], nor[ids//3]
                uv = np.column_stack([pos[np.arange(len(ids)), (ids+axis) % 3] for axis in (1, 2)])
                f = remap.reshape(-1, 3)
            # Geometry Script expects clockwise front faces. Reflecting the basis
            # already reverses the handedness. glTF and UE both use top-left UVs.
            verts = np.column_stack((pos @ BASIS.T*100., nor @ BASIS.T, uv)).astype('<f4')
            if not np.isfinite(verts).all():
                raise ValueError(mesh['name'])
            parts.append([p['material'], len(pos), len(f)])
            buf.extend(verts.tobytes())
            buf.extend(f.astype('<u4').tobytes())
        digest = hashlib.sha256(buf + json.dumps(parts).encode()).hexdigest()[:10]
        name = f"SM_{mid:04}_{code(mesh['name'])}_{digest}"
        put(STAGE / 'Geometry' / (name+'.bin'), buf)
        return dict(name=name, parts=parts)

    def image(self, index):
        image = self.src['images'][self.src['textures'][index]['source']]
        view = self.src['bufferViews'][image['bufferView']]
        at = self.base + view.get('byteOffset', 0)
        blob = self.raw[at:at+view['byteLength']]
        if image['mimeType'] != 'image/png' or not blob.startswith(b'\x89PNG'):
            raise ValueError(image['name'])
        return Path(image['name']).stem, blob

def build(source=SOURCE, whole=False, effects=Path('D:/wuwa_extract/out/honami_effects')):
    textures, actors, meshes, materials, lamps = {}, [], {}, {}, []

    def texture(stem, kind, blob):
        key = 'T_' + kind + '_' + code(stem) + '_' + hashlib.sha256(blob).hexdigest()[:10]
        if key not in textures:
            put(STAGE / 'Textures' / (key + '.png'), blob)
            textures[key] = kind
        return key

    def material(idx):
        mat = district.src['materials'][idx]
        name = mat['name']
        pbr = mat['pbrMetallicRoughness']
        item = dict(name=f'MI_{idx:03}_{code(name)}', label=name,
                    colour=pbr.get('baseColorFactor', [1., 1., 1., 1.]),
                    roughness=pbr.get('roughnessFactor', .65),
                    mask=mat.get('alphaMode', 'OPAQUE') != 'OPAQUE')
        if 'baseColorTexture' in pbr:
            stem, blob = district.image(pbr['baseColorTexture']['index'])
            item['albedo'] = texture(stem, 'D', blob)
            base = re.sub('_(DB|D)$', '', stem)
            if name in SURFACES:
                base = 'T4_Old_' + SURFACES[name]
            normal, masks = (source/'surfaces'/(base + ch + '.png') for ch in ('_N', '_M'))
            if name == 'Sea slate':
                # The coastal rocks use a separately supplied rock relief.
                normal = source/'surfaces/T4_Com_Roc_02A_N.png'
            if normal.is_file() and masks.is_file() and not item['mask']:
                item['normal'] = texture(normal.stem.removesuffix('_N'), 'N', normal.read_bytes())
                item['masks'] = texture(base, 'M', masks.read_bytes())
        return item

    with (source / 'district.glb').open('rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as raw:
        district = District(raw)
        for node, matrix in district.nodes():
            region = district.region(node, matrix)
            if not region and not whole:
                continue
            if whole and region in (None, 'Skyline'):
                # Only distant scenery may drop collision and shadows. Trees,
                # stairways and buildings around the outside paths are reachable.
                centre = matrix[:3, :3] @ district.boxes[node['mesh']][0] + matrix[:3, 3]
                x, _, z = centre
                if node['name'].startswith(('Opposite shore', 'Distant cedar grove', 'Wooded islet')):
                    region = 'Skyline'
                elif z < -45:
                    region = 'Island'
                elif x > 32:
                    region = 'Gardens'
                elif x < -32:
                    region = 'Waterfront'
                else:
                    region = 'OuterHarbour'
            mid = node['mesh']
            if mid not in meshes:
                meshes[mid] = district.mesh(mid)
                for index, _, _ in meshes[mid]['parts']:
                    if index not in materials:
                        materials[index] = material(index)
            extra = node.get('extras', {})
            obj = dict(name=node['name'], mesh=str(mid), region=region or 'OuterHarbour',
                       source=extra.get('asset', ''), **transform(matrix))
            if 'lamp' in extra:
                lamps.append(obj['location'])
            actors.append(obj)

    def cm(x, z, y):
        return [-100*z, 100*x, 100*y]

    shops = {}
    for name in WINDOW_NAMES:
        x, z, dx, dz, h, face = district.plan['portals'][name]
        shops[name] = dict(position=cm(x, z, h), door=cm(dx, dz, 0), face=face,
                           view=texture(name, 'D', (source/'windows'/(name+'.png')).read_bytes()))
    # Reuse the folded source petal and its original atlas in the UE material.
    petal = json.loads((source/'cherry-petal.json').read_text(encoding='utf8'))
    petal.pop('rgba')
    atlas = next((effects/'petals/source').rglob(petal['atlas']), None)
    if atlas is None:
        raise FileNotFoundError(f"Missing {petal['atlas']} in {effects}/petals/source")
    raw_atlas = atlas.read_bytes()
    if struct.unpack_from('>II', raw_atlas, 16) != (1024,1024):
        raise ValueError('Unexpected cherry atlas dimensions')
    petal['texture'] = texture('CherryAtlas', 'D', raw_atlas)
    # Keep counts so the importer can report and catch incomplete exports.
    counts = dict(actors=len(actors), meshes=len(meshes), materials=len(materials),
                  textures=len(textures), finishes=sum('normal' in m for m in materials.values()),
                  lamps=len(lamps), shops=len(shops),
                  triangles=sum(p[2] for mesh in meshes.values() for p in mesh['parts']),
                  submitted_triangles=sum(p[2] for a in actors for p in meshes[int(a['mesh'])]['parts']))
    manifest = dict(version=2, whole=whole, counts=counts, meshes=meshes, materials=materials,
                    textures=textures, actors=actors, lamps=lamps, shops=shops, petal=petal)
    if not counts['finishes'] or not lamps or not all(shops):
        raise ValueError('Incomplete district export')
    put(STAGE/'scene.json', (json.dumps(manifest, ensure_ascii=False, indent=1)+'\n').encode())
    print(json.dumps(counts))
    return manifest


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--source', type=Path, default=SOURCE)
    cli.add_argument('--whole', action='store_true', help='Also import the distant coastal trails')
    cli.add_argument('--effects', type=Path, default=Path('D:/wuwa_extract/out/honami_effects'))
    args = cli.parse_args()
    build(args.source, args.whole, args.effects)
