"""Quick offline consistency checks, with no editor or network required."""
from pathlib import Path
import hashlib
import json
import math
import re
import struct

ROOT = Path(__file__).resolve().parents[1]
STAGE = ROOT / 'Stage'
DATA = ROOT / 'Content/Harbour'
CONFIG = ROOT / 'Config'


def asset(path, ext='.uasset'):
    file = DATA / (path+ext)
    if not file.is_file() or file.stat().st_size < 128:
        raise RuntimeError(f'Unbuilt asset {file}')
    with file.open('rb') as src:
        if src.read(4) != bytes.fromhex('c1832a9e'):
            raise RuntimeError(f'Invalid package header in {file}')


def check():
    scene = json.loads((STAGE/'scene.json').read_text(encoding='utf8'))
    counts = scene['counts']
    assert scene['whole'], 'The tour and east shore require the complete district'
    assert {'Island','Gardens','Waterfront','Arcades','Starwheel'} <= {a['region'] for a in scene['actors']}
    for category in ('meshes', 'actors', 'textures', 'materials', 'lamps', 'shops'):
        assert len(scene[category]) == counts[category] > 0, category
    assert set(scene['shops']) == {'market','studio','profile','write','public'}
    assert len([a for a in scene['actors'] if a['name'].startswith('Gondola')]) == 36
    assert len([a for a in scene['actors'] if a['name'] == 'Turning constellation']) == 1
    assert all(a['mesh'] in scene['meshes'] for a in scene['actors'])
    for a in scene['actors']:
        f, r = a['forward'], a['right']
        assert abs(sum(x*y for x,y in zip(f,r))) < 1e-4 and min(a['scale']) > 0
        assert abs(math.hypot(*f)-1) < 1e-4 and abs(math.hypot(*r)-1) < 1e-4
    assert sum(part[2] for mesh in scene['meshes'].values()
               for part in mesh['parts']) == counts['triangles']
    for mesh in scene['meshes'].values():
        file = STAGE/'Geometry'/(mesh['name']+'.bin')
        parts = mesh['parts']
        assert all(str(k) in scene['materials'] and n > 0 and t > 0 for k,n,t in parts)
        assert file.stat().st_size == sum(n*32+t*12 for _,n,t in parts)
        signature = hashlib.sha256(file.read_bytes()+json.dumps(parts).encode()).hexdigest()
        assert mesh['name'].endswith(signature[:10]), file
        asset('Meshes/'+mesh['name'])
    for name, kind in scene['textures'].items():
        file = STAGE / 'Textures' / (name+'.png')
        blob = file.read_bytes()
        assert blob.startswith(b'\x89PNG') and kind in ('D','M','N')
        assert max(struct.unpack_from('>II', blob, 16)) <= 4096
        assert name.endswith(hashlib.sha256(blob).hexdigest()[:10]), file
        asset('Textures/'+name)
    for mat in scene['materials'].values():
        asset('Materials/'+mat['name'])
        for k in ('albedo','normal','masks'):
            if k in mat:
                assert mat[k] in scene['textures']
    for key in scene['shops']:
        for prefix in ('MI_Bay_','MI_Gallery_'):
            for suffix in ('','_Evening'):
                asset('Materials/'+prefix+key+suffix)
    for name in ('M_SkyDusk','M_SkyDay','M_Petals','MI_Channel'):
        asset('Materials/'+name)
    asset('Meshes/SM_Blossoms')
    asset('Sequences/LS_Starwheel')
    import tour
    path = ROOT/'Scripts/tour.py'
    asset('Sequences/LS_Promenade_'+hashlib.sha256(path.read_bytes()).hexdigest()[:10])
    keys = list(tour.keyframes())
    assert keys[0][1] == keys[-1][1] and keys[-1][0] == tour.SECONDS*tour.FPS
    assert all(0 < v[2] < 3000 and all(map(math.isfinite, v)) for _,v in keys)
    for (f, v), (nf, nv) in zip(keys,keys[1:]):
        assert nf-f == tour.KEY_INTERVAL
        assert math.dist(v[:3], nv[:3])*tour.FPS/(nf-f) < 550
        assert max(abs(v[i]-nv[i]) for i in (4,5))*tour.FPS/(nf-f) < 12
    for name in ('M_Sea','M_Falls','M_CoastGrass','M_Cliff'):
        asset('Materials/'+name)
    cooked = re.findall(r'\+MapsToCook=\(FilePath="/Game/Harbour/Maps/(\w+)"\)',
                        (CONFIG/'DefaultGame.ini').read_text(encoding='utf8'))
    bindings = re.findall(r'Command="Open /Game/Harbour/Maps/(\w+)"',
                          (CONFIG/'DefaultInput.ini').read_text(encoding='utf8'))
    assert len(cooked) == len(set(cooked)) == 11 and cooked == bindings
    for name in cooked:
        asset('Maps/'+name, '.umap')
    windows = ROOT/'Builds/Town/Windows'
    if windows.is_dir():
        assert (windows/'HarbourStudy.exe').stat().st_size > 0
        assert any(windows.rglob('*.ucas')) and any(windows.rglob('*.pak'))
        size = sum(f.stat().st_size for f in windows.rglob('*')
                   if f.is_file() and 'Saved' not in f.relative_to(windows).parts)
        assert 0 < size <= 2_000_000_000
        print('Windows archive bytes', size)
    print('OK', len(cooked), 'maps', counts)


if __name__ == '__main__':
    check()
