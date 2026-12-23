"""A continuous, closed camera path in WorldSurvey's x, height, north convention."""
from __future__ import annotations
from math import copysign

# Seconds, east, elevation, north, heading (clockwise from north), pitch.
# Climb on the harbour side before returning above the shop canopies.
STOPS = (
    ( 0,  -.62, 2.12,-11.85, -26.3,  -6.08),
    ( 6,   .95, 1.74, -7.50, -27.0,   1.8),
    (11,  1.27, 1.86, -1.12, -10.3,   4.3),
    (17,   .91, 1.98, 10.20,   3.3,   6.7),
    (22,  1.65, 2.65, 20.20,   7.2,   8.8),
    (28,  6.91, 3.47, 33.61,   1.1,  11.4),
    (35, 13.31, 4.80, 48.70, -13.2,  15.5),
    (40, 11.12, 5.71, 54.57, -11.8,  18.9),
    (46,  3.20,11.63, 54.60,  16.2,   9.8),
    (54, -7.06,19.43, 45.32,  28.6, -13.4),
    (63, -7.72,22.74, 23.38,  18.0, -24.7),
    (72,   .44,15.55,  5.70,   1.2, -24.5),
    (78,  1.30, 7.35, -2.15,  -5.9, -16.1),
    (84,   .41, 2.70, -9.01, -14.4,  -6.7),
    (89,  -.62, 2.12,-11.85, -26.3,  -6.08),
)
SECONDS = STOPS[-1][0]
FPS = 30
KEY_INTERVAL = 5


def slope(index, column):
    if index == 0 or index == len(STOPS)-1:
        return 0.
    a,b,c = STOPS[index-1:index+2]
    left = (b[column]-a[column])/(b[0]-a[0])
    right = (c[column]-b[column])/(c[0]-b[0])
    # Clamp each axis at a turn. In particular, don't extrapolate into the
    # wheel foundation or dip through the surface at the street entrance.
    if left*right <= 0:
        return 0.
    return copysign(min(abs((left+right)*.5),2.*abs(left),2.*abs(right)),left)


def pose(t):
    if not 0. <= t <= SECONDS:
        raise ValueError(t)
    i = next(i for i in range(len(STOPS)-1) if STOPS[i+1][0] >= t)
    a,b = STOPS[i:i+2]
    dt = b[0]-a[0]
    u = (t-a[0])/dt
    q = u*u*(3.-2.*u)
    return tuple(a[col]*(1.-q) + b[col]*q + dt*u*(1.-u)*(
        (1.-u)*slope(i,col)-u*slope(i+1,col)) for col in range(1,6))


def keyframes():
    assert (FPS*SECONDS) % KEY_INTERVAL == 0 and STOPS[0][1:] == STOPS[-1][1:]
    for f in range(0,FPS*SECONDS+1,KEY_INTERVAL):
        east,up,north,yaw,pitch = pose(f/FPS)
        yield f, (100.*north,100.*east,100.*up,0.,pitch,yaw,1.,1.,1.)
