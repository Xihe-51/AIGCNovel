"""Render one loop of the native sequencer as H.264. No desktop capture."""
from __future__ import annotations
import argparse
import hashlib
from pathlib import Path
import re
import shutil
import struct
import subprocess
import time

from survey import PROJECT, HIGH, run
from tour import SECONDS, FPS

WIN = PROJECT/'Builds/Town/Windows'
SHOTS = WIN/'HarbourStudy/Saved/Screenshots/Windows'
OUT = PROJECT/'Builds/Gallery'
COUNT = SECONDS*FPS
SIZE = (1600, 1000)
NAME = 'HarbourTour.mp4'


def images():
    return sorted(p for p in SHOTS.glob('MovieFrame*.png') if re.fullmatch(r'MovieFrame\d+\.png',p.name))


def record():
    if images():
        raise RuntimeError(f'Move earlier MovieFrame files out of {SHOTS} before recording')
    if shutil.disk_usage(PROJECT).free < 17_000_000_000:
        raise RuntimeError('Need 17 GB free for uncompressed intermediate frames')
    warm = 4*FPS
    commands = HIGH+',r.Streaming.FullyLoadUsedTextures 1,'+'DEFER '*warm+f'r.DumpingMovie {COUNT}'
    started = time.time()
    log = run(WIN,'TourDusk','PromenadeCapture',commands,*SIZE,SECONDS+6,FPS)
    if f'r.DumpingMovie = "{COUNT}"' not in log:
        raise RuntimeError('Frame export did not start')
    shots = images()
    if any(p.stat().st_mtime < started-2 for p in shots):
        raise RuntimeError('Unexpected stale frames in capture')
    print('Captured',len(shots),'images',flush=True)


def encode():
    import imageio_ffmpeg
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    shots = images()
    if len(shots) != COUNT:
        raise RuntimeError(f'Expected {COUNT} frames, received {len(shots)}')
    signatures=set()
    for i,img in enumerate(shots):
        if img.name != f'MovieFrame{i:05d}.png':
            raise RuntimeError(f'Discontinuous frame numbering at {img.name}')
        with img.open('rb') as src:
            header=src.read(24)
            if header[:8] != b'\x89PNG\r\n\x1a\n' or struct.unpack_from('>II',header,16) != SIZE:
                raise RuntimeError(f'Size error at {img.name}')
            if i % FPS == 0:
                signatures.add(hashlib.sha256(src.read()).hexdigest())
    if len(signatures) != SECONDS:
        raise RuntimeError('Unexpected static frames in the tour')
    OUT.mkdir(exist_ok=True,parents=True)
    path = OUT/NAME
    temp = OUT/'Tour.next.mp4'
    subprocess.run([ffmpeg, '-y', '-hide_banner', '-loglevel', 'error', '-stats', '-framerate',str(FPS),
                    '-i',str(SHOTS/'MovieFrame%05d.png'), '-an', '-c:v','libx264','-threads','6',
                    '-preset','medium','-crf','16','-g',str(FPS*2),'-vf','scale=out_color_matrix=bt709',
                    '-pix_fmt','yuv420p','-colorspace','bt709','-color_trc','bt709',
                    '-color_primaries','bt709','-movflags','+faststart',str(temp)],check=True)
    verify = subprocess.run([ffmpeg,'-hide_banner','-v','error','-xerror','-nostats','-progress','pipe:1',
                             '-i',str(temp),'-map','0:v:0','-f','null','-'],check=True,
                            capture_output=True,text=True)
    frame_counts = re.findall(r'^frame=(\d+)$',verify.stdout,re.MULTILINE)
    if not frame_counts or int(frame_counts[-1]) != COUNT:
        raise RuntimeError('Video decode failed or frame count mismatch')
    temp.replace(path)
    print('Validated', COUNT, 'frames,', path.stat().st_size, 'bytes in', path)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--encode-only',action='store_true')
    args=cli.parse_args()
    if not args.encode_only:
        record()
    encode()
