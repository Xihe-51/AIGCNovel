"""Run in UE 5.7's Python commandlet. Build reusable UStaticMesh assets without FBX."""
from pathlib import Path
import json
import struct

import unreal as ue

ROOT = Path(__file__).resolve().parents[1]
STAGE = ROOT / 'Stage'
CONTENT = '/Game/Harbour/Meshes'
LIB = ue.EditorAssetLibrary
VERTEX = struct.Struct('<8f')
FACE = struct.Struct('<3I')


def make_dynamic(raw, parts, split):
    mesh = ue.DynamicMesh()
    start = 0
    for slot, (_, nv, nt) in enumerate(parts):
        end = start + VERTEX.size*nv
        vertices = list(VERTEX.iter_unpack(raw[start:end]))
        start = end + FACE.size*nt
        faces = list(FACE.iter_unpack(raw[end:start]))
        if split:
            # Some source ornaments are non-manifold. Give each corner its own
            # normal and UV rather than losing faces rejected as duplicate edges.
            vertices = [vertices[i] for tri in faces for i in tri]
            faces = [(i, i+1, i+2) for i in range(0, 3*nt, 3)]
        b = ue.GeometryScriptSimpleMeshBuffers()
        b.vertices = [ue.Vector(x, y, z) for x, y, z, *_ in vertices]
        b.normals = [ue.Vector(*v[3:6]) for v in vertices]
        b.uv0 = [ue.Vector2D(*v[6:]) for v in vertices]
        b.triangles = [ue.IntVector(*f) for f in faces]
        mesh.append_buffers_to_mesh(b, slot)
    if start != len(raw):
        raise ValueError('Staging buffer size mismatch')
    return mesh


def create(item, path):
    parts = item['parts']
    raw = memoryview((STAGE / 'Geometry' / (item['name']+'.bin')).read_bytes())
    expected = sum(p[2] for p in parts)
    mesh = make_dynamic(raw, parts, False)
    if mesh.get_triangle_count() != expected:
        mesh = make_dynamic(raw, parts, True)
    if mesh.get_triangle_count() != expected:
        raise RuntimeError(f'Lost triangles on {path}')
    opt = ue.GeometryScriptCreateNewStaticMeshAssetOptions()
    opt.enable_recompute_normals = False
    opt.enable_recompute_tangents = True
    opt.enable_collision = True
    opt.collision_mode = ue.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE
    opt.enable_nanite = False
    static, result = ue.GeometryScript_NewAssetUtils.create_new_static_mesh_asset_from_mesh(mesh, path, opt)
    if not static or result != ue.GeometryScriptOutcomePins.SUCCESS:
        raise RuntimeError(f'Failed to build {path} ({result})')
    if len(static.static_materials) != len(parts) or not static.get_num_triangles(0):
        raise RuntimeError(f'Unexpected geometry or slots in {path}')
    if not LIB.save_loaded_asset(static, False):
        raise RuntimeError(f'Could not save {path}')


def main():
    scene = json.loads((STAGE/'scene.json').read_text(encoding='utf8'))
    LIB.make_directory(CONTENT)
    imported = 0
    for i, m in enumerate(scene['meshes'].values()):
        path = CONTENT + '/' + m['name']
        if LIB.does_asset_exist(path):
            continue
        if imported % 25 == 0:
            print('STUDY building mesh', i+1, path)
        create(m, path)
        imported += 1
    print('STUDY OK geometry', imported, 'new,', len(scene['meshes']), 'total')


main()
