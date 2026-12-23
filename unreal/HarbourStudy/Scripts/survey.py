"""Exercise the local Development package. Never sends captures off the machine."""
from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
import re
import statistics
import struct
import subprocess
import time

PROJECT = Path(__file__).resolve().parents[1]
SURVEY = PROJECT/'Saved/Survey'
LOGS = PROJECT/'Saved/Logs'
MAPS = re.findall(r'\+MapsToCook=\(FilePath="/Game/Harbour/Maps/(\w+)"\)',
                  (PROJECT/'Config/DefaultGame.ini').read_text(encoding='utf-8'))
LIGHT = 'r.DynamicGlobalIlluminationMethod 0,r.ReflectionMethod 2,r.ScreenPercentage 80'
HIGH = 'r.ScreenPercentage 100'


def run(root, name, label, commands, w, h, seconds, fps=60):
    if name not in MAPS:
        raise ValueError(name)
    exe = root/'HarbourStudy.exe'
    log = LOGS/(label+'.log')
    LOGS.mkdir(exist_ok=True, parents=True)
    SURVEY.mkdir(exist_ok=True, parents=True)
    args = [str(exe), '/Game/Harbour/Maps/'+name, '-D3D12', '-NoSound', '-ForceRes',
            '-RenderOffscreen', '-windowed', f'-ResX={w}', f'-ResY={h}', '-NoVSync',
            '-NoCrashDialog', '-unattended', '-nop4', '-NoSplash', '-NoSendAnalytics',
            '-NoScreenMessages', '-NoLogWindow', '-abslog='+str(log), '-benchmark',
            f'-fps={fps}', f'-seconds={seconds}', f'-benchmarkseconds={seconds}',
            '-ExecCmds='+commands]
    started = time.time()
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = subprocess.SW_HIDE
    subprocess.run(args, cwd=root, check=True, startupinfo=startup, timeout=max(360,seconds*18))
    data = log.read_text(encoding='utf-8', errors='replace')
    if log.stat().st_mtime < started-1 or f'Bringing World /Game/Harbour/Maps/{name}.' not in data:
        raise RuntimeError(f'Failed to enter {name}. See {log}')
    if 'LogExit: Exiting.' not in data or re.search(r'Fatal error|: Error: |Failed to compile Material', data):
        raise RuntimeError(f'Unclean session. See {log}')
    for dim, val in [('x',w),('y',h)]:
        resolutions = re.findall(r'systemresolution.res'+dim+r'="(\d+)"', data)
        if not resolutions or int(resolutions[-1]) != val:
            raise RuntimeError(f'Resolution mismatch, {dim}={resolutions}')
    return data


def summarise(source, count=480):
    # Ignore the duplicate header and the last row of engine metadata. Publish
    # numeric aggregates only. FrameTime is elapsed time, not -fps simulation dt.
    with source.open(encoding='utf-8-sig') as f:
        rows = [r for r in csv.DictReader(f)
                if re.fullmatch(r'\d+(?:\.\d+)?', r.get('FrameTime') or '')
                and float(r['FrameTime']) > 0]
    if len(rows) < max(710, count):
        raise RuntimeError(f'Too few frames in {source}')
    frames = rows[-count:]
    def sample(key):
        return sorted(float(row[key]) for row in frames)
    ms = sample('FrameTime')
    q95 = ms[math.ceil(.95*len(ms))-1]
    return dict(frames=len(ms), fps=round(1000/statistics.mean(ms), 1),
                mean_ms=round(statistics.mean(ms), 2), p50_ms=round(statistics.median(ms), 2),
                p95_ms=round(q95, 2), gpu_ms=round(statistics.mean(sample('GPUTime')), 2),
                draws=round(statistics.mean(sample('RHI/DrawCalls'))),
                free_mb=math.floor(min(sample('MemoryFreeMB'))))


def measure(root, name, light, w, h, label):
    settings = LIGHT if light else HIGH
    # Start the CSV profiler only after the RHI is up. Keep profile and image
    # runs separate so HighResShot and forced texture residency don't skew timing.
    data = run(root, name, label, settings+',csvprofile frames=720', w, h, 14)
    if light and not all(cmd.replace(' ', ' = "')+'"' in data for cmd in LIGHT.split(',')):
        raise RuntimeError('Light mode commands were ignored')
    info = re.search(r'Writing CSV to file : .*/(Profile\S+\.csv)', data)
    if not info:
        raise RuntimeError(f'Missing CSV marker for {label}')
    source = root/'HarbourStudy/Saved/Profiling/CSV'/info[1]
    return dict(map=name, width=w, height=h, mode='light' if light else 'high',
                **summarise(source))


def tour_profile(root, label):
    # One entire warm loop, followed by one measured loop at a fixed time
    # step. The CSV FrameTime column measures elapsed rendering time.
    from tour import SECONDS
    frames = SECONDS*60
    data = run(root, 'TourDusk', label, HIGH+f',csvprofile frames={2*frames}',
               1600, 1000, 2*SECONDS+3)
    match = re.search(r'Writing CSV to file : .*/(Profile\S+\.csv)', data)
    if not match:
        raise RuntimeError('Tour profile missing')
    path = root/'HarbourStudy/Saved/Profiling/CSV'/match[1]
    return dict(map='TourDusk',width=1600,height=1000,mode='high',**summarise(path,frames))


def capture(root, name, label):
    shot = SURVEY/(label+'.png')
    started = time.time()
    commands = HIGH+',r.HighResScreenshotDelay 20,r.Streaming.FullyLoadUsedTextures 1,'
    commands += 'DEFER '*135+'HighResShot 1 filename='+shot.as_posix()
    data = run(root, name, label, commands, 1600, 1000, 4)
    if ('High resolution screenshot saved' not in data or not shot.exists()
            or shot.stat().st_mtime < started-1):
        raise RuntimeError(f'No new screenshot for {label}')
    with shot.open('rb') as src:
        header = src.read(24)
    if header[:8] != b'\x89PNG\r\n\x1a\n' or struct.unpack_from('>II',header,16) != (1600, 1000):
        raise RuntimeError(f'Unexpected size {shot}')
    return shot


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('task', choices=['capture', 'measure', 'tour'])
    cli.add_argument('--build', choices=['Trial','Town'], default='Town')
    cli.add_argument('--tag', type=str, default='Town')
    cli.add_argument('--maps', nargs='+', choices=MAPS)
    cli.add_argument('--size', choices=['1600','2560','1280'], default='1600')
    cli.add_argument('--light', action='store_true')
    args = cli.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_-]+',args.tag):
        cli.error('Tag must be a filename fragment')
    root = PROJECT/'Builds'/args.build/'Windows'
    if args.task == 'tour':
        if args.light or args.size != '1600' or args.maps:
            cli.error('The moving test uses TourDusk at 1600x1000, high')
        stats = tour_profile(root,args.tag+'TourProfile')
        print(json.dumps(stats),flush=True)
        (SURVEY/(args.tag+'Tour.json')).write_text(json.dumps([stats],indent=2)+'\n',encoding='utf-8')
    elif args.task == 'capture':
        if args.light or args.size != '1600':
            cli.error('Lens comparison requires 1600x1000 at full resolution')
        for name in (args.maps or MAPS):
            print(capture(root, name, args.tag+name), flush=True)
    else:
        w = int(args.size)
        h = w*5//8
        prefix = args.tag+('Light' if args.light else 'High')+str(w)
        samples = []
        for name in (args.maps or ('HarbourDay','HarbourDusk')):
            metric = measure(root,name,args.light,w,h,prefix+name)
            print(json.dumps(metric), flush=True)
            samples.append(metric)
        (SURVEY/(prefix+'.json')).write_text(json.dumps(samples, indent=2)+'\n',encoding='utf-8')


if __name__ == '__main__':
    main()
