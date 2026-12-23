"""Build a small native UE material library plus editable instances for each slot."""
import json
from pathlib import Path

import unreal as ue

ROOT = Path(__file__).resolve().parents[1]
SCENE = json.loads((ROOT/'Stage/scene.json').read_text(encoding='utf8'))
LIB = ue.EditorAssetLibrary
M = ue.MaterialEditingLibrary
TOOLS = ue.AssetToolsHelpers.get_asset_tools()
DIR = '/Game/Harbour/Materials'
TEX = '/Game/Harbour/Textures/'
TEXTURES = {}
PARENTS = {}


def texture(name):
    if name not in TEXTURES:
        value = LIB.load_asset(TEX + name)
        if not value:
            raise RuntimeError('Missing texture ' + name)
        TEXTURES[name] = value
    return TEXTURES[name]


def get_asset(name, cls, factory):
    path = DIR + '/' + name
    if LIB.does_asset_exist(path):
        return LIB.load_asset(path)
    a = TOOLS.create_asset(name, DIR, cls, factory())
    if not a:
        raise RuntimeError('Cannot create ' + path)
    return a


def save(asset):
    if not LIB.save_loaded_asset(asset, False):
        raise RuntimeError('Cannot save ' + asset.get_path_name())


def connect(src, dst, pin, out=''):
    if not M.connect_material_expressions(src, out, dst, pin):
        raise RuntimeError(f'Failed to connect {src} pin {out} to {dst} {pin}')


def output(src, slot, out=''):
    if not M.connect_material_property(src, out, getattr(ue.MaterialProperty, 'MP_' + slot)):
        raise RuntimeError('Cannot connect ' + slot)


class Graph:
    def __init__(self, kind):
        print('STUDY graph', kind)
        self.mat = get_asset('M_' + kind, ue.Material, ue.MaterialFactoryNew)
        mat = self.mat
        M.delete_all_material_expressions(mat)
        mat.set_editor_property('two_sided', True)
        cutout = kind in ('Foliage', 'Canopy', 'Cutout')
        if cutout:
            mat.set_editor_property('blend_mode', ue.BlendMode.BLEND_MASKED)
            mat.set_editor_property('opacity_mask_clip_value', .36)

        tint = self.vector('Tint', -880, -200)
        coloured = kind not in ('Enamel', 'Water', 'Falls', 'Sea', 'Cliff', 'CoastGrass')
        albedo = tint
        if coloured:
            tex = self.sampler('Paint', 'D', -875, 40)
            if kind == 'Window':
                # The five source views were rendered in Blender. Project them into
                # the bays at constant physical size, with a small gaze parallax.
                coord = self.hlsl('Window projection', 'FLOAT2', -1300, 20, {
                    'P': self.node('WorldPosition', -1770, -50),
                    'V': self.node('CameraVectorWS', -1770, 240),
                    'N': self.node('PixelNormalWS', -1770, 390),
                    'Door': self.vector('Door', -1770, 580),
                }, """
                    float3 T = abs(N.x) > abs(N.y) ? float3(0,-sign(N.x),0) : float3(sign(N.y),0,0);
                    float depth = .53 / max(.45, abs(dot(V,N)));
                    float s = dot((P-Door.xyz)*.01 - V*depth, T);
                    float t = (P.z-40.)*.01 - V.z*depth;
                    return float2(frac(s/5.4+.50), clamp(1.-t/3.4,.025,.975));
                """)
                connect(coord, tex, 'UVs')
            if kind == 'Canopy':
                # These two foliage atlases encode leaf age in RGB, not base colour.
                img = self.hlsl('Leaf colours', 'FLOAT3', -545, 15, {'Weights': tex},
                                'return lerp(float3(.031,.108,.065),float3(.30,.46,.18),'
                                'saturate(dot(Weights,float3(.24,.35,.58))));')
            else:
                img = tex
            albedo = self.mul(img, tint, -315, -45)
            if cutout:
                output(tex, 'OPACITY_MASK', 'A')
            if kind in ('Foliage', 'Canopy'):
                mat.set_editor_property('shading_model', ue.MaterialShadingModel.MSM_TWO_SIDED_FOLIAGE)
                scattering = self.node('Multiply', -190, 610, const_b=.58)
                connect(albedo, scattering, 'A')
                output(scattering, 'SUBSURFACE_COLOR')
                # Distant cards keep the same phase as the waterfront petals.
                sway = self.hlsl('Coastal breeze', 'FLOAT3', -350, 1270, {
                    'P': self.node('WorldPosition', -910, 1190),
                    'T': self.node('Time', -910, 1390),
                }, """
                    float2 p=P.xy*.01;
                    float gust=sin(dot(p,float2(.48,.83))-T*1.28);
                    float rustle=sin(dot(p,float2(2.68,-3.2))+P.z*.023-T*2.5);
                    float amp=.26+.74*smoothstep(40.,380.,P.z);
                    return float3(1.48,1.12,.37)*(gust+.23*rustle)*amp;
                """)
                output(sway, 'WORLD_POSITION_OFFSET')
                mat.set_editor_property('max_world_position_offset_displacement', 3.)
        if kind in ('Cliff', 'CoastGrass'):
            terrain = self.terrain(kind == 'Cliff')
            albedo = self.mul(terrain, tint, -240, -100)
        if kind == 'Sea':
            albedo = self.hlsl('Tidal edge', 'FLOAT3', -450, -140, {
                'P': self.node('WorldPosition', -965, -645),
                'T': self.node('Time', -965, -800),
                'ShoreCm': self.node('DistanceToNearestSurface', -965, -970),
                'TintIn': tint
            }, (ROOT/'Scripts/Sea.hlsl').read_text(encoding='utf8'))
        if kind == 'Falls':
            stream = self.hlsl('Running water', 'FLOAT3', -520, 85, {
                'UV': self.node('TextureCoordinate', -925, 24),
                'T': self.node('Time', -925, 250)
            }, (ROOT/'Scripts/Falls.hlsl').read_text(encoding='utf8'))
            albedo = self.mul(stream, tint, -245, -60)

        output(albedo, 'BASE_COLOR')
        glow = self.scalar('Glow', .0, -535, -427)
        output(self.mul(albedo, glow, -170, -345), 'EMISSIVE_COLOR')
        if kind == 'Relief':
            normal = self.sampler('NormalMap', 'N', -910, 815)
            orm = self.sampler('Finish', 'M', -910, 452)
            output(normal, 'NORMAL')
            output(orm, 'METALLIC', 'R')
            # Preserve highlights on stone, avoiding chalky white clipped surfaces.
            rough = self.node('Multiply', -514, 457, const_b=.75)
            connect(orm, rough, 'A', 'G')
            bias = self.node('Add', -258, 452, const_b=.13)
            connect(rough, bias, 'A')
            output(bias, 'ROUGHNESS')
            ao = self.node('Multiply', -510, 733, const_b=.62)
            connect(orm, ao, 'A', 'B')
            lift = self.node('Add', -240, 751, const_b=.38)
            connect(ao, lift, 'A')
            output(lift, 'AMBIENT_OCCLUSION')
        else:
            output(self.scalar('Metal', .0, -432, 260), 'METALLIC')
            output(self.scalar('Rough', .65, -435, 442), 'ROUGHNESS')
        if kind in ('Water', 'Sea'):
            waves = self.hlsl('Crossing ripples', 'FLOAT3', -380, 850, {
                'P': self.node('WorldPosition', -885, 730),
                'T': self.node('Time', -885, 950)
            }, (ROOT/'Scripts/Waves.hlsl').read_text(encoding='utf8'))
            output(waves, 'NORMAL')
        M.recompile_material(mat)
        save(mat)

    def terrain(self, cliff):
        # Several cliffs have plan-view UVs, collapsing almost to a line on
        # steep faces. Sample independent projections in world metres instead.
        position = self.node('WorldPosition', -1420, -120)
        camera = self.node('CameraVectorWS', -1420, 170)
        def layer(key, kind, y, mode):
            sample = next(k for k, v in SCENE['textures'].items() if v == kind)
            typ = {'D':'COLOR', 'N':'NORMAL', 'M':'MASKS'}[kind]
            obj = self.node('TextureObjectParameter', -1070, y, parameter_name=key,
                            texture=texture(sample),
                            sampler_type=getattr(ue.MaterialSamplerType, 'SAMPLERTYPE_' + typ))
            code = (ROOT/'Scripts/Cliff.hlsl').read_text(encoding='utf8')
            code = code.replace('LAYER_KIND', str(mode))
            return self.hlsl(key+' world projection', 'FLOAT3', -600, y, {
                'P':position, 'ViewDir':camera, 'LayerTex':obj
            }, code)
        if cliff:
            self.mat.set_editor_property('tangent_space_normal', False)
            output(layer('NormalMap', 'N', 680, 1), 'NORMAL')
            finish = layer('Finish', 'M', 920, 2)
            occlusion = self.node('ComponentMask', -198, 940, r=False, g=False, b=True)
            connect(finish, occlusion, '')
            output(occlusion, 'AMBIENT_OCCLUSION')
        return layer('Paint', 'D', 115, 0 if cliff else 3)

    def node(self, kind, x, y, **values):
        item = M.create_material_expression(self.mat, getattr(ue, 'MaterialExpression'+kind), x, y)
        if not item:
            raise RuntimeError(kind)
        if values:
            item.set_editor_properties(values)
        return item

    def hlsl(self, label, result, x, y, params, code):
        pins = []
        for key in params:
            pin = ue.CustomInput()
            pin.set_editor_property('input_name', key)
            pins.append(pin)
        custom = self.node('Custom', x, y, code=code, description=label,
                           output_type=getattr(ue.CustomMaterialOutputType, 'CMOT_' + result),
                           inputs=pins)
        for key, value in params.items():
            connect(value, custom, key)
        return custom

    def mul(self, a, b, x, y):
        node = self.node('Multiply', x, y)
        connect(a, node, 'A')
        connect(b, node, 'B')
        return node

    def vector(self, name, x, y):
        return self.node('VectorParameter', x, y, parameter_name=name,
                         default_value=ue.LinearColor(1., 1., 1., 1.))

    def scalar(self, name, default, x, y):
        return self.node('ScalarParameter', x, y, parameter_name=name, default_value=default)

    def sampler(self, name, kind, x, y):
        sample = next(k for k, v in SCENE['textures'].items() if v == kind)
        typ = {'D': 'COLOR', 'N': 'NORMAL', 'M': 'MASKS'}[kind]
        return self.node('TextureSampleParameter2D', x, y, parameter_name=name,
                         texture=texture(sample), sampler_type=getattr(ue.MaterialSamplerType, 'SAMPLERTYPE_' + typ))


def instance(name, kind, tint, roughness, metallic, glow, images=None, door=None):
    if kind not in PARENTS:
        PARENTS[kind] = Graph(kind).mat
    mat = get_asset(name, ue.MaterialInstanceConstant, ue.MaterialInstanceConstantFactoryNew)
    M.set_material_instance_parent(mat, PARENTS[kind])
    M.clear_all_material_instance_parameters(mat)
    ok = M.set_material_instance_vector_parameter_value(mat, 'Tint', ue.LinearColor(*tint))
    ok &= M.set_material_instance_scalar_parameter_value(mat, 'Glow', glow)
    if kind != 'Relief':
        ok &= M.set_material_instance_scalar_parameter_value(mat, 'Rough', roughness)
        ok &= M.set_material_instance_scalar_parameter_value(mat, 'Metal', metallic)
    for key, tex in (images or {}).items():
        ok &= M.set_material_instance_texture_parameter_value(mat, key, texture(tex))
    if door is not None:
        ok &= M.set_material_instance_vector_parameter_value(mat, 'Door', ue.LinearColor(*door, 1.))
    M.update_material_instance(mat)
    # Some engine builds return False when an assignment matches a parent default.
    # Read back all values rather than treating a no-op as an import failure.
    if not ok:
        actual = M.get_material_instance_vector_parameter_value(mat, 'Tint')
        if max(abs(a-b) for a,b in zip((actual.r,actual.g,actual.b), tint)) > .001:
            raise RuntimeError(f'Tint on {name} is {actual}, expected {tint}, keys {M.get_vector_parameter_names(PARENTS[kind])}')
        checks = {'Glow': glow}
        if kind != 'Relief':
            checks.update(Rough=roughness, Metal=metallic)
        for k, v in checks.items():
            value = M.get_material_instance_scalar_parameter_value(mat, k)
            if abs(value - v) > .001:
                raise RuntimeError(f'{name} {k} expected {v}, got {value}')
        for k, tex in (images or {}).items():
            value = M.get_material_instance_texture_parameter_value(mat, k)
            if not value or value.get_name() != tex:
                raise RuntimeError(f'{name} {k} expected {tex}, got {value}, keys {M.get_texture_parameter_names(PARENTS[kind])}')
    save(mat)


def build(item):
    name = item['label']
    tag = name.lower()
    tint, rough = item['colour'], item['roughness']
    kind, metal, emission = 'Enamel', 0., (.042, .042)
    images = {}
    if 'albedo' in item:
        images['Paint'] = item['albedo']
        kind = 'Paint'
        if 'normal' in item:
            kind = 'Relief'
            images.update(NormalMap=item['normal'], Finish=item['masks'])
        if item['mask']:
            kind = 'Cutout'
            if name.startswith('Leaves_'):
                kind = 'Canopy' if name.endswith('_M') else 'Foliage'
                rough = .84
                # The whole tree is made of overlapping alpha-tested cards.
                # Reserve a small amount of transmitted colour under the canopy.
                emission = (.215, .102)
                if name == 'Leaves_T_Old_Fol_03A_D':
                    tint, emission = [1.22, .97, 1.09, 1.], (.48, .25)
                elif name == 'Leaves_T_Old_Fol_05A_D':
                    tint, emission = [1.11, .97, 1.04, 1.], (.273, .139)
    if any(key in tag for key in ('brass', 'copper', 'gilt trim', '_met_')):
        metal, rough = .72, .31
        emission = (.025, .025)
    if 'seal ' in tag or 'enamel' in tag or 'porcelain' in tag:
        rough = .29
    if name.endswith('Glass'):
        metal, rough = .46, .20
        tint = [.10, .21, .31, 1.]
        emission = (.038, .13)
    if name in ('Pavement', 'Walkway', 'Shell stone', 'Quay', 'Lime ashlar'):
        tint = [.745, .789, .87, 1.]
    if name == 'Sea slate':
        kind, rough = 'Cliff', .81
        tint = [.796, .867, .958, 1.]
    elif name == 'Wild turf':
        kind, rough = 'CoastGrass', .88
        tint = [.752, .879, .886, 1.]
    if name in ('Silk waterfall', 'Fern cascade'):
        kind, metal, rough = 'Falls', .095, .275
        tint = [.82, .915, 1., 1.]
        emission = (.245, .175)
    if name in ('Pool', 'Spring'):
        kind, metal, rough = 'Water', .36, .135
        tint = [.026, .188, .228, 1.]
    if name in ('Blossom paper', 'Paint_T_Old_Lig_01B_D'):
        emission = (.19, 1.55)
    elif name in ('Opal light', 'Pearl light', 'Window light', 'Illumination roof'):
        emission = (.38, 2.2)
    elif name in ('Porcelain letters', 'Book ivory', 'Backlit brass'):
        emission = (.21, .84)
    elif name.startswith('Spoke /'):
        emission = (.018, .175)
    elif name.startswith(('Wheel /', 'Bridge /')):
        emission = (.018, .345)
    instance(item['name'], kind, tint, rough, metal, emission[0], images)
    if emission[1] != emission[0]:
        instance(item['name']+'_Evening', kind, tint, rough, metal, emission[1], images)


def main():
    LIB.make_directory(DIR)
    for item in SCENE['materials'].values():
        build(item)
    for shop, data in SCENE['shops'].items():
        for suffix, glow in (('', .27), ('_Evening', .72)):
            instance('MI_Bay_'+shop+suffix, 'Window', [1., .92, .85, 1.], .166, .15,
                     glow, {'Paint': data['view']}, data['door'])
            instance('MI_Gallery_'+shop+suffix, 'Window', [.68, .72, .79, 1.], .19, .36,
                     glow*.71, {'Paint': data['view']}, data['door'])
    instance('MI_Channel', 'Sea', [.033, .201, .285, 1.], .216, .325, .035)
    print('STUDY OK materials', len(SCENE['materials']), 'slots', len(PARENTS), 'masters')


if __name__ == '__main__':
    main()
