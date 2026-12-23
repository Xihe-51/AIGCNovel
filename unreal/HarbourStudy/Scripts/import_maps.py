"""Assemble native UE maps and fixed cameras in UnrealEditor-Cmd."""
import json
import math
import os
from pathlib import Path

import unreal as ue

ROOT = Path(__file__).resolve().parents[1]
SCENE = json.loads((ROOT/'Stage/scene.json').read_text(encoding='utf8'))
CONTENT = '/Game/Harbour'
LIB = ue.EditorAssetLibrary
EDITOR = ue.get_editor_subsystem(ue.EditorActorSubsystem)
LEVEL = ue.EditorLoadingAndSavingUtils
V, R = ue.Vector, ue.Rotator
MOVABLE = ue.ComponentMobility.MOVABLE
ASSETS = {}
# Coordinates and vertical FOV in metres from WorldSurvey.cs. UE's perspective
# camera uses a horizontal FOV, so match Unity's 1600 x 1000 target explicitly.
VIEWS = {
    'Crossing': ((1.18, 1.8, -2.7), (-15., 1.65, -8.1), 53.),
    'East': ((-.2, 1.96, -6.41), (17., 1.63, -7.9), 53.),
    'Lane': ((-7., 1.73, -31.36), (18., 1.46, -31.1), 53.),
    'Wheel': ((9.05, 2.21, 56.), (7.2, 2.47, 69.), 60.),
    'Arcade': ((2.32, 1.52, -10.1), (-.31, 1.89, -.5), 59.),
    'Shop': ((-9.02, 1.668, -4.625), (-10.30, 1.59, -.886), 53.),
    'Studio': ((9.658, 1.58, -3.845), (8.806, 1.409, .92), 50.),
    'Pier': ((2.088, 1.083, 14.37), (2.71, 1.523, 20.07), 56.),
    'Street': ((-1.14, 2.12, -11.85), (-4.67, 1.17, -3.66), 60.),
    'Tour': ((-.62, 2.12, -11.85), (-4.67, 1.17, -3.66), 59.),
    'Falls': ((69.13, 2.08, 34.41), (52, 2.31, 27.45), 49.),
    'Cascade': ((51.6, 1.41, 39.8), (52.49, 2.16, 26.6), 47.),
    'Garden': ((44.18, 6.46, 10.64), (58., 6., 10.24), 53.),
    'Island': ((20., 3.8, 47.), (19., 1.47, 59.), 61.),
    'Grove': ((-55., 2.03, 71.08), (-28., 1.98, 71.), 53.),
    'Vista': ((-28., 16.35, -32.5), (3., 7.25, 36.), 50.),
    'Coast': ((88.4, 4.35, 34.31), (87.75, 1.3, 25.72), 60.),
}


def place(v):
    x, y, z = v
    return V(z*100, x*100, y*100)


def asset(key):
    if key not in ASSETS:
        value = LIB.load_asset(key)
        if not value:
            raise RuntimeError('Missing ' + key)
        ASSETS[key] = value
    return ASSETS[key]


def actor(cls, loc, label, group, rot=None):
    # The asset-drag path is editor-viewport dependent. Spawn by class, then
    # assign the mesh on its component so this works in the headless commandlet.
    a = EDITOR.spawn_actor_from_class(cls, loc, rot if rot is not None else R())
    if not a:
        raise RuntimeError(f'Cannot create {label}')
    a.set_actor_label(label, False)
    a.set_folder_path('Tidal Avenue/' + group)
    return a


def rig(evening):
    print('STUDY building lights')
    actor(ue.SkyAtmosphere, V(0,0,-200), 'Marine sky', 'Lighting')
    sun = actor(ue.DirectionalLight, V(0,0,5500), 'West sunlight', 'Lighting',
                R(pitch=-8.6 if evening else -42.7, yaw=38. if evening else -156., roll=0.))
    light = sun.get_component_by_class(ue.DirectionalLightComponent)
    light.set_mobility(MOVABLE)
    light.set_atmosphere_sun_light(True)
    light.set_intensity(2.3 if evening else 4.86)
    light.set_light_source_angle(2.3 if evening else 1.65)
    light.set_use_temperature(True)
    light.set_temperature(4080. if evening else 5630.)
    light.set_dynamic_shadow_cascades(4)
    light.set_dynamic_shadow_distance_movable_light(9000.)
    light.set_editor_property('contact_shadow_length', .035)
    light.set_shadow_bias(.37)

    # A cool bounce card keeps the street legible under the densely layered
    # blossom cards. It never contributes a second sun disk or shadow.
    bounce_actor = actor(ue.DirectionalLight, V(0,0,4900), 'Blue sky bounce', 'Lighting',
                         R(pitch=-59., yaw=-106., roll=0.))
    bounce = bounce_actor.get_component_by_class(ue.DirectionalLightComponent)
    bounce.set_mobility(MOVABLE)
    bounce.set_atmosphere_sun_light(False)
    bounce.set_cast_shadows(False)
    bounce.set_light_color(ue.LinearColor(.56,.59,1.,1.) if evening
                           else ue.LinearColor(.69,.83,1.,1.))
    bounce.set_intensity(.52 if evening else .98)
    bounce.set_indirect_lighting_intensity(.36)
    bounce.set_editor_property('specular_scale', .24)
    skylight = actor(ue.SkyLight, V(0,0,3200), 'Harbour skylight', 'Lighting')
    sky = skylight.get_component_by_class(ue.SkyLightComponent)
    sky.set_mobility(MOVABLE)
    sky.set_real_time_capture(True)
    sky.set_intensity(2.83 if evening else 2.18)
    sky.set_editor_property('lower_hemisphere_is_black', True)
    sky.set_lower_hemisphere_color(ue.LinearColor(.115,.144,.23,1.) if evening
                                   else ue.LinearColor(.237,.268,.385,1.))
    haze = actor(ue.ExponentialHeightFog, V(0,0,-120), 'Harbour haze', 'Lighting')
    fog = haze.get_component_by_class(ue.ExponentialHeightFogComponent)
    fog.set_fog_density(.045 if evening else .0305)
    fog.set_fog_height_falloff(.15)
    fog.set_fog_max_opacity(.77)
    fog.set_start_distance(540.)
    fog.set_fog_inscattering_color(ue.LinearColor(.32,.27,.45,1.) if evening
                                    else ue.LinearColor(.56,.72,.89,1.))
    fog.set_editor_property('enable_volumetric_fog', evening)
    pp = actor(ue.PostProcessVolume, V(), 'Grade', 'Lighting')
    pp.set_editor_property('unbound', True)
    settings = pp.get_editor_property('settings')
    grade = dict(auto_exposure_method=ue.AutoExposureMethod.AEM_MANUAL,
                 auto_exposure_apply_physical_camera_exposure=False,
                 auto_exposure_bias=.31 if evening else -.055,
                 bloom_intensity=.43 if evening else .27,
                 vignette_intensity=.135, lens_flare_intensity=0., motion_blur_amount=0.,
                 color_saturation=ue.Vector4(1.,1.,1.,.99 if evening else 1.085),
                 color_contrast=ue.Vector4(1.,1.,1.,.97 if evening else .99),
                 color_offset_shadows=ue.Vector4(.006,.006,.014,0.),
                 film_toe=.49, film_shoulder=.31)
    for name, value in grade.items():
        settings.set_editor_property('override_' + name, True)
        settings.set_editor_property(name, value)
    pp.set_editor_property('settings', settings)


def lamps():
    # Use the actual hanging lamp pivots rather than the bases of the poles.
    points = [(x,y,z-29, 570., 5.35) for x,y,z in SCENE['lamps']]
    for shop in SCENE['shops'].values():
        x,y,z = shop['position']
        points.append((x,y,z-50., 412., 5.6))
    for index, (x,y,z,radius,intensity) in enumerate(points):
        a = actor(ue.PointLight, V(x,y,z), f'Lantern {index+1:02}', 'Lighting/Lanterns')
        c = a.get_component_by_class(ue.PointLightComponent)
        c.set_mobility(MOVABLE)
        c.set_editor_property('intensity_units', ue.LightUnits.CANDELAS)
        c.set_intensity(intensity)
        c.set_light_color(ue.LinearColor(1.,.46,.179,1.))
        c.set_attenuation_radius(radius)
        c.set_source_radius(15.)
        c.set_cast_shadows(False)
        c.set_editor_property('max_draw_distance', 3500.)
        c.set_editor_property('max_distance_fade_range', 600.)
        # Keep the warm fill inside the paper, cast a downward pool of light
        # from below the tassel on the two lamps either side of the crossing.
        if index < len(SCENE['lamps']) and -520 < x < -300 and abs(y) < 1020:
            spot = actor(ue.SpotLight, V(x,y,z-52.), 'Crossing shadows ' + str(index),
                         'Lighting/Lanterns', R(pitch=-90.,yaw=0.,roll=0.))
            beam = spot.get_component_by_class(ue.SpotLightComponent)
            beam.set_mobility(MOVABLE)
            beam.set_editor_property('intensity_units', ue.LightUnits.CANDELAS)
            beam.set_intensity(8.4)
            beam.set_light_color(ue.LinearColor(1.,.565,.28,1.))
            beam.set_attenuation_radius(534.)
            beam.set_source_radius(12.)
            beam.set_inner_cone_angle(22.)
            beam.set_outer_cone_angle(58.)
            beam.set_cast_shadows(True)
            beam.set_editor_property('max_draw_distance', 1950.)
            beam.set_editor_property('max_distance_fade_range', 380.)


def guided_tour(cam):
    """Animate the active in-level camera. No pawn or input focus is replaced."""
    import hashlib
    import sys
    scripts = ROOT/'Scripts'
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    import tour
    root = CONTENT+'/Sequences'
    LIB.make_directory(root)
    # Keep edits to the route independent of already saved maps.
    key = 'LS_Promenade_'+hashlib.sha256((scripts/'tour.py').read_bytes()).hexdigest()[:10]
    path = root+'/'+key
    frames = list(tour.keyframes())
    cam.get_editor_property('root_component').set_mobility(MOVABLE)
    if LIB.does_asset_exist(path):
        seq = LIB.load_asset(path)
        binding, = seq.get_bindings()
    else:
        seq = ue.AssetToolsHelpers.get_asset_tools().create_asset(
            key, root, ue.LevelSequence, ue.LevelSequenceFactoryNew())
        duration = tour.FPS*tour.SECONDS
        seq.set_display_rate(ue.FrameRate(tour.FPS, 1))
        seq.set_playback_start(0)
        seq.set_playback_end(duration)
        binding = seq.add_possessable(cam)
        track = binding.add_track(ue.MovieScene3DTransformTrack)
        section = track.add_section()
        section.set_range(0, duration)
        channels = section.get_channels_by_type(ue.MovieSceneScriptingDoubleChannel)
        if len(channels) != 9:
            raise RuntimeError(f'Unexpected transform channels {len(channels)}')
        for index, channel in enumerate(channels):
            channel.set_default(frames[0][1][index])
            if index in (0, 1, 2, 4, 5):
                for f, values in frames:
                    channel.add_key(ue.FrameNumber(f), values[index],
                                    interpolation=ue.MovieSceneKeyInterpolation.LINEAR)
        if not LIB.save_loaded_asset(seq, False):
            raise RuntimeError('Unable to save promenade')
    player = actor(ue.LevelSequenceActor, V(), 'Twilight promenade', 'Views')
    player.set_sequence(seq)
    player.set_binding(seq.get_binding_id(binding), [cam], False)
    opts = player.get_editor_property('playback_settings')
    loop = ue.MovieSceneSequenceLoopCount()
    loop.set_editor_property('value', -1)
    opts.set_editor_property('loop_count', loop)
    opts.set_editor_property('auto_play', True)
    player.set_editor_property('playback_settings', opts)
    print('STUDY tour', tour.SECONDS, 's', len(frames), 'samples', key)


def camera(view, fixed):
    eye, target, vfov = VIEWS[view]
    loc = place(eye)
    rot = ue.MathLibrary.find_look_at_rotation(loc, place(target))
    start = actor(ue.PlayerStart, loc if not fixed else V(-1070,0,170),
                  'Walk start', 'Views', rot)
    if fixed:
        cam = actor(ue.CameraActor, loc, 'Camera ' + view, 'Views', rot)
        cam.set_editor_property('auto_activate_for_player', ue.AutoReceiveInput.PLAYER0)
        comp = cam.get_component_by_class(ue.CameraComponent)
        comp.set_constraint_aspect_ratio(False)
        comp.set_aspect_ratio(1.6)
        comp.set_field_of_view(math.degrees(2*math.atan(1.6*math.tan(math.radians(vfov)*.5))))
        if view == 'Tour':
            guided_tour(cam)
    return start


def materials(evening):
    table = {}
    for index, item in SCENE['materials'].items():
        path = CONTENT + '/Materials/' + item['name']
        if evening and LIB.does_asset_exist(path + '_Evening'):
            path += '_Evening'
        table[index] = asset(path)
    return table


def wheel_motion(rim, children):
    if len(children) != 38 or not rim:
        raise RuntimeError(f'Incomplete Ferris wheel, {len(children)} moving parts')
    rim.static_mesh_component.set_mobility(MOVABLE)
    keep = ue.AttachmentRule.KEEP_WORLD
    for child, cabin in children:
        c = child.static_mesh_component
        c.set_mobility(MOVABLE)
        if not child.attach_to_actor(rim, '', keep, keep, keep, False):
            raise RuntimeError(child.get_actor_label())
        if cabin:
            # The hanger orbits in the rim's local space. Its yaw remains in
            # world space, so each gondola stays upright for the entire turn.
            yaw = child.get_actor_rotation()
            c.set_absolute(False, True, False)
            child.set_actor_rotation(yaw, False)

    root = CONTENT + '/Sequences'
    path = root + '/LS_Starwheel'
    if LIB.does_asset_exist(path):
        seq = LIB.load_asset(path)
        binding, = seq.get_bindings()
    else:
        LIB.make_directory(root)
        seq = ue.AssetToolsHelpers.get_asset_tools().create_asset(
            'LS_Starwheel', root, ue.LevelSequence, ue.LevelSequenceFactoryNew())
        duration = round(30 * math.tau / .043)
        seq.set_display_rate(ue.FrameRate(30, 1))
        seq.set_playback_start(0)
        seq.set_playback_end(duration)
        binding = seq.add_possessable(rim)
        track = binding.add_track(ue.MovieScene3DTransformTrack)
        section = track.add_section()
        section.set_range(0, duration)
        channels = section.get_channels_by_type(ue.MovieSceneScriptingDoubleChannel)
        pivot, rotation = rim.get_actor_location(), rim.get_actor_rotation()
        for channel, value in zip(channels, (pivot.x, pivot.y, pivot.z, 0., 0., rotation.yaw, 1., 1., 1.)):
            channel.set_default(value)
        for f, angle in ((0, 0.), (duration, -360.)):
            channels[3].add_key(ue.FrameNumber(f), angle, interpolation=ue.MovieSceneKeyInterpolation.LINEAR)
        if not LIB.save_loaded_asset(seq, False):
            raise RuntimeError('Cannot save wheel sequence')

    player = actor(ue.LevelSequenceActor, V(), 'Observation wheel', 'Starwheel')
    player.set_sequence(seq)
    player.set_binding(seq.get_binding_id(binding), [rim], False)
    opts = player.get_editor_property('playback_settings')
    loop = ue.MovieSceneSequenceLoopCount()
    loop.set_editor_property('value', -1)
    opts.set_editor_property('loop_count', loop)
    opts.set_editor_property('auto_play', True)
    player.set_editor_property('playback_settings', opts)
    print('STUDY wheel', len(children), 'parts at 0.043 radians/s')


def visual_only(a):
    # Profiles survive re-registration and map load. Changing only
    # BodyInstance.collision_enabled can revert to the mesh profile in play.
    c = a.static_mesh_component
    c.set_collision_profile_name('NoCollision',False)
    c.set_collision_enabled(ue.CollisionEnabled.NO_COLLISION)
    c.set_generate_overlap_events(False)
    a.set_actor_enable_collision(False)
    if a.get_actor_enable_collision() or str(c.get_collision_profile_name()) != 'NoCollision':
        raise RuntimeError('Visual actor has collision ' + a.get_actor_label())


def populate(evening):
    table = materials(evening)
    windows = set()
    rim, moving = None, []
    for i, item in enumerate(SCENE['actors']):
        if i % 250 == 0:
            print('STUDY placing', i+1, item['name'])
        mesh = SCENE['meshes'][item['mesh']]
        static = asset(CONTENT+'/Meshes/'+mesh['name'])
        pos = item['location']
        rot = ue.MathLibrary.make_rot_from_xy(V(*item['forward']), V(*item['right']))
        a = actor(ue.StaticMeshActor, V(*pos), item['name'], item['region'], rot)
        a.set_actor_scale3d(V(*item['scale']))
        c = a.static_mesh_component
        c.set_static_mesh(static)
        if item['name'] == 'Turning constellation':
            rim = a
        if item['name'].startswith('Gondola') or item['name'] in ('Tow_02AH spokes', 'Tow_02BH spokes'):
            moving.append((a, item['name'].startswith('Gondola')))
        slots = []
        for index, _, _ in mesh['parts']:
            mat = table[str(index)]
            slot = SCENE['materials'][str(index)]['label']
            if slot in ('ShopGlass', 'AtriumGlass', 'ArcadeGlass'):
                shop = min(SCENE['shops'], key=lambda key: math.dist(
                    SCENE['shops'][key]['door'][:2], pos[:2]))
                if slot == 'ShopGlass' and math.dist(SCENE['shops'][shop]['door'][:2], pos[:2]) < 488.:
                    mat = asset(CONTENT+'/Materials/MI_Bay_'+shop+('_Evening' if evening else ''))
                    windows.add(shop)
                else:
                    # The side galleries have no portal of their own. Use subdued
                    # room views there and keep the five entrance bays distinct.
                    gallery = ('market', 'public', 'profile', 'studio', 'write')
                    n = int((abs(pos[0])*.0031 + abs(pos[1])*.0063) + index)
                    bay = gallery[n % len(gallery)]
                    mat = asset(CONTENT+'/Materials/MI_Gallery_'+bay+('_Evening' if evening else ''))
            slots.append(mat)
        c.set_editor_property('override_materials', slots)
        leaf = item['source'].startswith(('Veg_', 'Fol_', 'Vin_', 'Shr_'))
        water = item['name'].startswith(('Spring veil', 'Spring basin', 'Iris pond', 'Fern pool'))
        if leaf or water or item['region'] == 'Skyline':
            visual_only(a)
            c.set_affect_distance_field_lighting(False)
            if not leaf or item['region'] == 'Skyline':
                c.set_cast_shadow(False)
    wheel_motion(rim, moving)
    if windows != set(SCENE['shops']):
        raise RuntimeError('Missing shop projections ' + str(set(SCENE['shops']) - windows))
    sea = actor(ue.StaticMeshActor, V(0,0,-55.), 'Tidal channel', 'Water')
    sea.set_actor_scale3d(V(520.,520.,1.))
    plane = sea.static_mesh_component
    plane.set_static_mesh(asset('/Engine/BasicShapes/Plane'))
    plane.set_material(0, asset(CONTENT+'/Materials/MI_Channel'))
    visual_only(sea)
    plane.set_cast_shadow(False)
    plane.set_affect_distance_field_lighting(False)
    print('STUDY windows', sorted(windows))


def spray():
    if not SCENE.get('whole'):
        return
    # The wide falls end on three shelves before reaching the sea. Smaller
    # basins are stepped by 80 cm and need a much lighter drift of spray.
    pockets = [(2841,5080,32,.87), (2822,5190,22,1.04), (2798,5322,8,1.24),
               (2714,5440,-4,.78), (2650,5510,-6,.58)]
    pockets.extend((x,2922+200*i,9+80*i,.32)
                   for i,x in enumerate((-100,-117,-70,-134,-71,-116)))
    for n,(x,y,z,size) in enumerate(pockets):
        mist = actor(ue.StaticMeshActor,V(x,y,z),f'Spray {n+1:02}', 'Water/Spray',
                     R(pitch=0.,yaw=-(8.*n) if n<5 else 90.,roll=0.))
        mist.set_actor_scale3d(V(size,size,size))
        c = mist.static_mesh_component
        c.set_static_mesh(asset(CONTENT+'/Meshes/SM_SpringMist'))
        visual_only(mist)
        c.set_cast_shadow(False)
        c.set_affect_distance_field_lighting(False)
        c.set_bounds_scale(2.3)
        c.set_editor_property('use_as_occluder', False)
        c.set_editor_property('ld_max_draw_distance', 6500.)


def breeze(evening):
    sky = actor(ue.StaticMeshActor, V(), 'Passing clouds', 'Atmosphere')
    sky.set_actor_scale3d(V(2120.,2120.,2120.))
    dome = sky.static_mesh_component
    dome.set_static_mesh(asset(CONTENT+'/Meshes/SM_OpenSky'))
    dome.set_material(0, asset(CONTENT + '/Materials/M_Sky' + ('Dusk' if evening else 'Day')))
    dome.set_cast_shadow(False)
    dome.set_affect_distance_field_lighting(False)
    dome.set_editor_property('visible_in_real_time_sky_captures', False)
    dome.set_editor_property('visible_in_reflection_captures', False)
    dome.set_editor_property('use_as_occluder', False)
    visual_only(sky)
    patches = [(0,-8), (-8,-6), (9,-7), (0,3), (-12,1), (3,-17), (9,-27),
               (-8,-29), (1,-32), (16,-30), (20,5), (-23,-18), (10,57), (-9,68)]
    if SCENE.get('whole'):
        patches.extend([(41,10), (54,12), (62,33), (48,58), (36,62), (27,53),
                        (-27,68), (-47,75), (-36,-12), (-44,9), (-15,-24)])
    for n, (x,z) in enumerate(patches):
        petals = actor(ue.StaticMeshActor, place((x,3.22,z)), f'Blossom drift {n+1:02}',
                       'Atmosphere/Blossoms', R(pitch=0.,yaw=(n*83.)%360.,roll=0.))
        c = petals.static_mesh_component
        c.set_static_mesh(asset(CONTENT + '/Meshes/SM_Blossoms'))
        visual_only(petals)
        c.set_cast_shadow(False)
        c.set_affect_distance_field_lighting(False)
        c.set_bounds_scale(1.9)
        c.set_editor_property('use_as_occluder', False)


def build(name):
    evening = name.endswith('Dusk')
    if not evening and not name.endswith('Day'):
        raise ValueError('Expected a Day or Dusk map')
    prefix = name[:-4] if evening else name[:-3]
    view = 'Arcade' if prefix == 'Harbour' else prefix
    if view not in VIEWS:
        raise ValueError(view)
    world = LEVEL.new_blank_map(False)
    camera(view, prefix != 'Harbour')
    rig(evening)
    if evening:
        lamps()
    populate(evening)
    spray()
    breeze(evening)
    EDITOR.set_selected_level_actors([])
    target = CONTENT + '/Maps/' + name
    count = len(EDITOR.get_all_level_actors())
    if not LEVEL.save_map(world, target):
        raise RuntimeError('Failed to save ' + target)
    print('STUDY saved', target, count, 'actors')


def main():
    LIB.make_directory(CONTENT + '/Maps')
    for key in os.environ.get('HARBOUR_MAPS', 'HarbourDay,HarbourDusk').split(','):
        build(key.strip())
    print('STUDY OK maps')


main()
