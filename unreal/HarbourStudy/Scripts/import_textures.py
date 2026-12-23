"""Create UE textures straight from the exported PNG payloads, one at a time."""
import json
from pathlib import Path

import unreal as ue

STAGE = Path(__file__).resolve().parents[1] / 'Stage'
CONTENT = '/Game/Harbour/Textures'
LIB = ue.EditorAssetLibrary
TOOLS = ue.AssetToolsHelpers.get_asset_tools()
COMPRESSION = {
    'D': ue.TextureCompressionSettings.TC_DEFAULT,
    'N': ue.TextureCompressionSettings.TC_NORMALMAP,
    'M': ue.TextureCompressionSettings.TC_MASKS,
}


def create(name, kind):
    factory = ue.TextureFactory()
    factory.set_editor_property('create_material', False)
    factory.set_editor_property('compression_settings', COMPRESSION[kind])
    task = ue.AssetImportTask()
    task.set_editor_properties(dict(filename=str(STAGE/'Textures'/(name+'.png')),
                                    destination_path=CONTENT, destination_name=name,
                                    automated=True, replace_existing=False, save=False,
                                    factory=factory))
    TOOLS.import_asset_tasks([task])
    objects = task.get_objects()
    if len(objects) != 1 or not isinstance(objects[0], ue.Texture2D):
        raise RuntimeError(f'Failed to import {name}')
    tex = objects[0]
    tex.set_editor_property('compression_settings', COMPRESSION[kind])
    # The exported data is already DirectX tangent space, M = metal/roughness/AO.
    tex.set_editor_property('srgb', kind == 'D')
    tex.set_editor_property('max_texture_size', 2048)
    if tex.get_name() != name or not LIB.save_loaded_asset(tex, False):
        raise RuntimeError(f'Unexpected asset path or save failure for {name}')


def main():
    scene = json.loads((STAGE / 'scene.json').read_text(encoding='utf8'))
    LIB.make_directory(CONTENT)
    count = 0
    for i, (name, kind) in enumerate(scene['textures'].items()):
        if not LIB.does_asset_exist(CONTENT + '/' + name):
            if count % 8 == 0:
                print('STUDY importing texture', i+1, name)
                if hasattr(ue, 'collect_garbage'):
                    ue.collect_garbage()
            create(name, kind)
            count += 1
    print('STUDY OK textures', count, 'new,', len(scene['textures']), 'total')


main()
