"""Per-frame care features from MediaPipe landmarks. No camera or model imports.

Experimental heuristics, uncalibrated for the installed camera; they feed the
care policies (policies/care.py), never a diagnosis:

* posture per person: 'standing', 'sitting', 'upright' (legs not visible),
  'lying' or 'unknown', from torso tilt and knee angles;
* motion per person: mean movement of visible body landmarks since that person's
  previous frame, in torso lengths per second (None for a new track);
* face asymmetry: vertical mouth-corner offset relative to the eye line, in
  inter-ocular distances, only for a near-frontal face (FAST "face");
* arm heights: each wrist's height above its shoulder in torso lengths, for the
  FAST "arm" drift test.

Coordinates are MediaPipe normalised image coordinates (y grows downwards).
"""
from dataclasses import dataclass
import math

MIN_VISIBILITY = .5
BODY = (0, 11, 12, 13, 14, 15, 16, 23, 24, 25, 26, 27, 28)
LYING_ANGLE, UPRIGHT_ANGLE = 60, 35
TRACK_DISTANCE = .2


@dataclass(frozen=True)
class PersonState:
    posture: str
    motion: float | None
    center: tuple
    box: tuple
    arms: tuple | None    # (left, right) wrist height above shoulder / torso length


@dataclass(frozen=True)
class CareSignals:
    at: float
    people: tuple
    face_asymmetry: float | None = None


def _xy(landmarks, index, visibility=True):
    try:
        point = landmarks[index]
        x, y = float(point.x), float(point.y)
        seen = float(getattr(point, 'visibility', 1.0)) if visibility else 1.0
    except (IndexError, AttributeError, TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in (x, y, seen)) or seen < MIN_VISIBILITY:
        return None
    return x, y


def _mid(a, b):
    return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)


def _angle(a, b, c):
    """Angle ABC in degrees."""
    v1, v2 = (a[0] - b[0], a[1] - b[1]), (c[0] - b[0], c[1] - b[1])
    n1, n2 = math.hypot(*v1), math.hypot(*v2)
    if n1 < 1e-6 or n2 < 1e-6:
        return None
    cos = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))
    return math.degrees(math.acos(cos))


def posture(landmarks):
    """Returns (posture, torso_length, shoulder_mid, hip_mid)."""
    ls, rs, lh, rh = (_xy(landmarks, i) for i in (11, 12, 23, 24))
    if None in (ls, rs, lh, rh):
        return 'unknown', None, None, None
    shoulders, hips = _mid(ls, rs), _mid(lh, rh)
    torso = math.hypot(shoulders[0] - hips[0], shoulders[1] - hips[1])
    if torso < .03:
        return 'unknown', None, shoulders, hips
    tilt = math.degrees(math.atan2(abs(shoulders[0] - hips[0]), abs(shoulders[1] - hips[1]) + 1e-6))
    if tilt >= LYING_ANGLE:
        return 'lying', torso, shoulders, hips
    if tilt > UPRIGHT_ANGLE:
        return 'unknown', torso, shoulders, hips
    knees = []
    for hip, knee, ankle in ((23, 25, 27), (24, 26, 28)):
        h, k, a = (_xy(landmarks, i) for i in (hip, knee, ankle))
        if None not in (h, k, a):
            knees.append((_angle(h, k, a), a[1] - h[1]))
    if not knees or any(angle is None for angle, _ in knees):
        return 'upright', torso, shoulders, hips
    angle = sum(a for a, _ in knees) / len(knees)
    drop = sum(d for _, d in knees) / len(knees)
    if angle >= 155 and drop >= .8 * torso:
        return 'standing', torso, shoulders, hips
    if angle < 130 or drop < .5 * torso:
        return 'sitting', torso, shoulders, hips
    return 'upright', torso, shoulders, hips


def arm_heights(landmarks, torso):
    if not torso:
        return None
    heights = []
    for shoulder, wrist in ((11, 15), (12, 16)):
        s, w = _xy(landmarks, shoulder), _xy(landmarks, wrist)
        if s is None or w is None:
            return None
        heights.append(round((s[1] - w[1]) / torso, 3))
    return tuple(heights)


def face_asymmetry(face):
    """Mouth-corner offset across the eye line in inter-ocular units; None unless frontal."""
    points = {}
    for index in (1, 33, 263, 61, 291):
        point = _xy(face, index, visibility=False)
        if point is None:
            return None
        points[index] = point
    eye_r, eye_l = points[33], points[263]
    ex, ey = eye_l[0] - eye_r[0], eye_l[1] - eye_r[1]
    distance = math.hypot(ex, ey)
    if distance < .06:          # face too small for millimetre-scale geometry
        return None
    ux, uy = ex / distance, ey / distance
    middle = _mid(eye_r, eye_l)
    yaw = ((points[1][0] - middle[0]) * ux + (points[1][1] - middle[1]) * uy) / distance
    if abs(yaw) > .12:          # head turned: perspective would fake an asymmetry
        return None

    def below(point):           # distance below the eye line, perpendicular to it
        return ((point[0] - eye_r[0]) * -uy + (point[1] - eye_r[1]) * ux)
    return round((below(points[291]) - below(points[61])) / distance, 4)


class BehaviourAnalyzer:
    """Matches people to the previous frame by hip position to measure motion."""

    def __init__(self):
        self._previous = []        # (hips, points, torso, at)

    def update(self, at, poses, face=None):
        current, people = [], []
        for landmarks in poses:
            state, torso, shoulders, hips = posture(landmarks)
            points = {i: p for i in BODY if (p := _xy(landmarks, i)) is not None}
            if not points:
                continue
            xs, ys = [p[0] for p in points.values()], [p[1] for p in points.values()]
            box = (min(xs), min(ys), max(xs), max(ys))
            center = hips or ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
            scale = torso or max(box[3] - box[1], .05) / 3
            motion = None
            matches = [prev for prev in self._previous
                       if math.hypot(center[0] - prev[0][0], center[1] - prev[0][1]) < TRACK_DISTANCE]
            if len(matches) == 1 and at > matches[0][3]:
                prev = matches[0]
                shared = [i for i in points if i in prev[1]]
                if len(shared) >= 4:
                    moved = sum(math.hypot(points[i][0] - prev[1][i][0], points[i][1] - prev[1][i][1])
                                for i in shared) / len(shared)
                    motion = round(moved / scale / (at - prev[3]), 4)
            current.append((center, points, torso, at))
            people.append(PersonState(state, motion, tuple(round(v, 4) for v in center),
                                      tuple(round(v, 4) for v in box), arm_heights(landmarks, torso)))
        self._previous = current
        return CareSignals(at, tuple(people), face_asymmetry(face) if face is not None else None)
