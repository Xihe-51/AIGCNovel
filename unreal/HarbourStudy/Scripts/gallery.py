"""Pair the Unity WorldSurvey frames with the standalone UE captures."""
from pathlib import Path
from argparse import ArgumentParser
import hashlib
import json
import os
import shutil
import struct

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT/'Builds/Town/Windows'
UE = ROOT/'Saved/Survey'
OUT = ROOT/'Builds/Gallery'
PAIRS = [
    ('樱花街口','CrossingDay','3','午后','central-crossing',
     '对照路牌落在石板上的影子、花瓣的透光和小海豹的釉面。两边沿用同一套小镇模型。'),
    ('灯笼小巷','LaneDusk','4','黄昏','lantern-evening',
     '看檐下的灯笼、橱窗和地面的过渡。两边的太阳位置和调色不同，UE 里加入了局部动态光。'),
    ('星轮广场','WheelDay','5','午后','wheel-track',
     '轮架投影越过广场，远处是海湾和对岸的楼群。摩天轮持续转动，两张图的座舱相位不同。'),
    ('东岸瀑布','FallsDay','8','午后','cascade',
     '看瀑布落水处的薄雾与浪花。UE 的岩壁从三个方向投射纹理，顶面逐渐过渡到青苔。'),
    ('岛上桥头','IslandDay','9','午后','island-landing',
     '看桥头向广场延伸的砖面、栏杆、灯柱与远处的林荫，也可以用这些固定参照物核对视角。'),
    ('空中花园','GardenDay','G','午后','garden-door',
     '从木廊阴影中看向露天步道，留意梁柱的木纹、金属边饰和檐下的亮度。'),
]
SERIES = ['High1600','Light1600','High2560','Light1280','Tour']


def copy_png(src, dest):
    data = src.read_bytes()
    if data[:8] != b'\x89PNG\r\n\x1a\n' or struct.unpack_from('>II',data,16) != (1600,1000):
        raise ValueError(src)
    shutil.copyfile(src,dest)
    if hashlib.sha256(dest.read_bytes()).digest() != hashlib.sha256(data).digest():
        raise RuntimeError(dest)


def publish(atlas):
    OUT.mkdir(parents=True,exist_ok=True)
    views=[]
    for name,level,key,hour,source,note in PAIRS:
        copy_png(atlas/(source+'.png'), OUT/('Unity-'+level+'.png'))
        copy_png(UE/('Town'+level+'.png'), OUT/('UE-'+level+'.png'))
        views.append([name,level,key,hour,note])
    for level in ('StreetDusk','HarbourDusk','HarbourDay'):
        copy_png(UE/('Town'+level+'.png'),OUT/('UE-'+level+'.png'))
    rows=[]
    for series in SERIES:
        records=json.loads((UE/('Town'+series+'.json')).read_text(encoding='utf8'))
        for s in records:
            title = {'HarbourDay':'白天入口','HarbourDusk':'黄昏入口','TourDusk':'黄昏游览'}[s['map']]
            quality = {'high':'高画质','light':'轻量'}[s['mode']]
            rows.append(f"<tr><td>{title} · {quality}</td><td>{s['width']} × {s['height']}</td>"
                        f"<td>{s['fps']:.1f} fps</td><td>{s['p95_ms']:.2f} ms</td>"
                        f"<td>{s['gpu_ms']:.2f} ms</td><td>{s['frames']:,}</td></tr>")
    if not (OUT/'HarbourTour.mp4').is_file():
        raise FileNotFoundError('Run film.py before publishing')
    size = sum(f.stat().st_size for f in BUILD.rglob('*') if f.is_file()
               and 'Saved' not in f.relative_to(BUILD).parts)
    if not 0 < size <= 2_000_000_000:
        raise RuntimeError('Missing or oversized build')
    page = (ROOT/'Scripts/gallery.html').read_text(encoding='utf8')
    page = page.replace('@@GB@@', f'{size/1e9:.2f}').replace('@@PERF@@','\n'.join(rows))
    page = page.replace('@@VIEWS@@',json.dumps(views,ensure_ascii=False))
    (OUT/'index.html').write_text(page,encoding='utf8')
    print(len(PAIRS),'view pairs and',len(rows),'runs in',OUT/'index.html')


if __name__ == '__main__':
    cli=ArgumentParser(description=__doc__)
    cli.add_argument('--atlas',type=Path,default=Path(os.environ['TEMP'])/
                     'aigc-world-preview/unity/world-rework/atlas/harbour16')
    publish(cli.parse_args().atlas)
