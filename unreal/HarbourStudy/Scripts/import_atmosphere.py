"""Build a drifting sky and reuse the supplied folded cherry petals."""
from pathlib import Path
import random
import sys

import unreal as ue

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
from import_materials import Graph, SCENE, M, LIB, DIR, get_asset, connect, output, save, texture


class Atmosphere(Graph):
    def __init__(self, key, sky):
        m = self.mat = get_asset(key, ue.Material, ue.MaterialFactoryNew)
        M.delete_all_material_expressions(m)
        m.set_editor_property('shading_model', ue.MaterialShadingModel.MSM_UNLIT)
        m.set_editor_property('two_sided', True)
        m.set_editor_property('is_sky', sky)
        tick = self.node('Time', -938, 210)
        if sky:
            glow = self.hlsl('Harbour sky', 'FLOAT3', -395, 0, {
                'ViewDir': self.node('CameraVectorWS', -937, -39),
                'T': tick,
                'Dusk': self.scalar('Dusk', 1. if key.endswith('Dusk') else 0., -937, 455)
            }, (SCRIPTS/'Sky.hlsl').read_text(encoding='utf8'))
            output(glow, 'EMISSIVE_COLOR')
        else:
            m.set_editor_property('blend_mode', ue.BlendMode.BLEND_MASKED)
            m.set_editor_property('opacity_mask_clip_value', .36)
            m.set_editor_property('max_world_position_offset_displacement', 400.)
            image = self.node('TextureSample', -800, -380, texture=texture(SCENE['petal']['texture']))
            output(image, 'OPACITY_MASK', 'A')
            fill = self.node('Multiply', -321, -333, const_b=1.42)
            connect(image, fill, 'A')
            output(fill, 'EMISSIVE_COLOR')
            wind = self.hlsl('Falling blossom', 'FLOAT3', -350, 137, {
                'T': tick,
                'Meta': self.node('TextureCoordinate', -980, 410, coordinate_index=1),
                'Corner': self.node('TextureCoordinate', -980, 654, coordinate_index=2)
            }, (SCRIPTS/'Petals.hlsl').read_text(encoding='utf8'))
            output(wind, 'WORLD_POSITION_OFFSET')
        M.recompile_material(m)
        save(m)


class Spray(Graph):
    def __init__(self):
        m = self.mat = get_asset('M_Spray', ue.Material, ue.MaterialFactoryNew)
        M.delete_all_material_expressions(m)
        m.set_editor_property('blend_mode', ue.BlendMode.BLEND_TRANSLUCENT)
        m.set_editor_property('shading_model', ue.MaterialShadingModel.MSM_UNLIT)
        m.set_editor_property('two_sided', True)
        m.set_editor_property('max_world_position_offset_displacement', 200.)
        colour = self.node('Constant3Vector', -320, -330,
                           constant=ue.LinearColor(.642, .851, .925, 1.))
        output(colour, 'EMISSIVE_COLOR')
        channel = self.node('TextureCoordinate', -875, 300, coordinate_index=1)
        uv = self.node('TextureCoordinate', -875, 60)
        tick = self.node('Time', -875, -104)
        rise = self.hlsl('Mist rising from impact', 'FLOAT3', -405, 617, {
            'T':tick, 'Seed':channel, 'UV':uv,
        }, """
            float p=frac(T*(.32+.34*Seed.y)+Seed.x);
            float theta=6.28318*Seed.y+.71*p;
            float3 plume=float3(cos(theta)*(21.+54.*p),sin(theta)*(17.+41.*p),
                                36.+p*81.+16.*Seed.x);
            return plume*float3(p,p,p)+float3(8.*p,17.*p,(UV.y-.5)*22.*p);
        """)
        output(rise, 'WORLD_POSITION_OFFSET')
        fade = self.hlsl('Fine droplets', 'FLOAT1', -456, 30, {
            'T':tick, 'Seed':channel, 'UV':uv,
        }, """
            float p=frac(T*(.32+.34*Seed.y)+Seed.x);
            float2 q=2.*UV-1.;
            float noise=.09*sin(7.*q.x+T+Seed.y*23.)+.064*cos(11.*q.y+q.x*6.+Seed.x*36.);
            float edge=1.-smoothstep(.01,.98,length(q)*(.99+noise));
            float fade=smoothstep(0.,.21,p)*(1.-smoothstep(.27,1.,p));
            return .23*fade*edge;
        """)
        soft = self.node('DepthFade', -139, 109, fade_distance_default=51.)
        connect(fade, soft, '')
        output(soft, 'OPACITY')
        M.recompile_material(m)
        save(m)


def sky_shell():
    # A visual-only shell. Engine/BasicShapes/Sphere includes a solid physics
    # sphere, so at this scale an accidental overlap would eject a moving pawn
    # by more than a kilometre. Do not inherit any simple collision for the sky.
    import math
    path = '/Game/Harbour/Meshes/SM_OpenSky'
    if LIB.does_asset_exist(path):
        return
    data = ue.GeometryScriptSimpleMeshBuffers()
    vertices, normals, faces, uv = [], [], [], []
    rings, segments = 24, 48
    for i in range(rings+1):
        for j in range(segments+1):
            u, v = j/segments, i/rings
            p, a = math.pi*(v-.5), math.tau*u
            n = (math.cos(p)*math.cos(a), math.cos(p)*math.sin(a), math.sin(p))
            vertices.append(ue.Vector(*(50.*d for d in n)))
            normals.append(ue.Vector(*(-d for d in n)))
            uv.append(ue.Vector2D(u,v))
            if not i or not j:
                continue
            d = len(vertices)-1
            c, b, a0 = d-1, d-segments-1, d-segments-2
            if i > 1:
                faces.append(ue.IntVector(a0,b,d))
            if i < rings:
                faces.append(ue.IntVector(a0,d,c))
    data.vertices, data.normals, data.uv0, data.triangles = vertices, normals, uv, faces
    dm = ue.DynamicMesh()
    dm.append_buffers_to_mesh(data)
    opts = ue.GeometryScriptCreateNewStaticMeshAssetOptions()
    opts.enable_collision = False
    opts.collision_mode = ue.CollisionTraceFlag.CTF_USE_SIMPLE_AS_COMPLEX
    opts.enable_recompute_tangents = True
    obj,_ = ue.GeometryScript_NewAssetUtils.create_new_static_mesh_asset_from_mesh(dm, path, opts)
    if not obj or obj.get_num_triangles(0) != len(faces):
        raise RuntimeError('Incomplete visual sky sphere')
    obj.set_material(0, LIB.load_asset(DIR+'/M_SkyDay'))
    save(obj)


def spray_mesh():
    path = '/Game/Harbour/Meshes/SM_SpringMist'
    if LIB.does_asset_exist(path):
        return
    import math
    rng = random.Random(1761)
    points, uv, params, faces, normals = [], [], [], [], []
    for i in range(37):
        x, y, z = rng.uniform(-31, 31), rng.uniform(-84, 84), rng.uniform(-9, 26)
        angle = math.pi*rng.random()
        size = rng.uniform(42, 92)
        a, b = math.sin(angle), math.cos(angle)
        seed = ue.Vector2D(rng.random(), rng.random())
        start = len(points)
        for u,v in [(0.,0.),(1.,0.),(1.,1.),(0.,1.)]:
            dx=(u-.5)*2.*size
            points.append(ue.Vector(x+dx*a, y+dx*b, z+(v-.5)*1.64*size))
            uv.append(ue.Vector2D(u,v))
            normals.append(ue.Vector(b,-a,0.))
            params.append(seed)
        faces.extend([ue.IntVector(start,start+1,start+2),ue.IntVector(start,start+2,start+3)])
    data = ue.GeometryScriptSimpleMeshBuffers()
    data.vertices, data.normals, data.uv0, data.uv1, data.triangles = points, normals, uv, params, faces
    mesh=ue.DynamicMesh()
    mesh.append_buffers_to_mesh(data)
    opt=ue.GeometryScriptCreateNewStaticMeshAssetOptions()
    opt.enable_collision = False
    opt.enable_recompute_tangents = True
    static,_ = ue.GeometryScript_NewAssetUtils.create_new_static_mesh_asset_from_mesh(mesh, path, opt)
    if not static or static.get_num_triangles(0) != len(faces):
        raise RuntimeError('Incomplete spray mesh')
    static.set_material(0, LIB.load_asset(DIR+'/M_Spray'))
    save(static)


def folded_petals():
    path = '/Game/Harbour/Meshes/SM_Blossoms'
    if LIB.does_asset_exist(path):
        return
    orig = SCENE['petal']
    r = random.Random(431)
    points, uv, motion, corners, faces = [], [], [], [], []
    # Each instance is a 10 x 10 m patch in the air, not a camera overlay.
    for i in range(79):
        offset = len(points)
        x, y = r.uniform(-508,508), r.uniform(-508,508)
        scale = r.uniform(3.8, 8.3)
        seed = ue.Vector2D(r.random(),r.random())
        for j in range(6):
            u,v,w = (q*scale for q in orig['position'][3*j:3*j+3])
            points.append(ue.Vector(x+u, y+w, v))
            s,t = orig['uv'][2*j:2*j+2]
            uv.append(ue.Vector2D((320.+s*128.)/1024., 1.-(32.+t*192.)/1024.))
            motion.append(seed)
            corners.append(ue.Vector2D(u,v))
        for j in range(0,len(orig['index']),3):
            faces.append(ue.IntVector(*(offset+n for n in orig['index'][j:j+3])))
    b = ue.GeometryScriptSimpleMeshBuffers()
    b.vertices, b.triangles, b.uv0, b.uv1, b.uv2 = points, faces, uv, motion, corners
    b.normals = [ue.Vector(0.,1.,0.)] * len(points)
    dm = ue.DynamicMesh()
    dm.append_buffers_to_mesh(b)
    opt = ue.GeometryScriptCreateNewStaticMeshAssetOptions()
    opt.enable_collision = False
    opt.enable_recompute_tangents = True
    mesh, result = ue.GeometryScript_NewAssetUtils.create_new_static_mesh_asset_from_mesh(dm, path, opt)
    if not mesh or mesh.get_num_triangles(0) != len(faces):
        raise RuntimeError('Incomplete cherry mesh')
    mesh.set_material(0, LIB.load_asset(DIR+'/M_Petals'))
    save(mesh)


def main():
    Atmosphere('M_SkyDay', True)
    Atmosphere('M_SkyDusk', True)
    Atmosphere('M_Petals', False)
    Spray()
    sky_shell()
    spray_mesh()
    folded_petals()
    print('STUDY OK sky and petal assets')


main()
