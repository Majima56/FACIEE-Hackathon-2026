"""Experimental 2D temporal fall rule adapted from test cadere/a_cazut_bunica.py.

No camera, logging, CSV persistence or model imports. Nearby hip matching is a
small association heuristic, not person identification; crossings/occlusion can
reset history. Thresholds require calibration with the installed camera.
"""

from collections import deque
from dataclasses import dataclass, field
import math


@dataclass(frozen=True)
class PoseFeatures:
    hip_x: float
    hip_y: float
    angle: float


def extract_features(landmarks):
    if len(landmarks) < 25:
        return None
    points = [landmarks[i] for i in (11, 12, 23, 24)]
    for point in points:
        if any(type(v) not in (int, float) or not math.isfinite(v)
               for v in (point.x, point.y, point.visibility)):
            return None
        if point.visibility < .45:
            return None
    sx, sy = ((points[0].x + points[1].x) / 2, (points[0].y + points[1].y) / 2)
    hx, hy = ((points[2].x + points[3].x) / 2, (points[2].y + points[3].y) / 2)
    return PoseFeatures(hx, hy, math.degrees(math.atan2(abs(sx - hx), abs(sy - hy) + 1e-6)))


class FallRule:
    def __init__(self):
        self.history = deque(maxlen=32)
        self.candidate_until = None
        self.horizontal_since = None
        self.upright_since = None
        self.alert_latched = False
        self.last_at = None
        self.ready = False

    def update(self, now, features):
        # Missing intervals cannot count as continuously horizontal/upright.
        if self.last_at is not None and now - self.last_at > 1:
            self.history.clear()
            self.candidate_until = self.horizontal_since = self.upright_since = None
        self.last_at = now
        self.history.append((now, features.hip_y))
        while self.history and now - self.history[0][0] > 2:
            self.history.popleft()
        older = next((y for at, y in self.history if .5 <= now - at <= .9), None)
        self.ready = older is not None
        horizontal, upright = features.angle >= 55, features.angle <= 30
        if older is not None and features.hip_y - older >= .10 and horizontal:
            self.candidate_until = now + 3
        candidate = self.candidate_until is not None and now <= self.candidate_until
        if candidate and horizontal:
            if self.horizontal_since is None:
                self.horizontal_since = now
            elif now - self.horizontal_since >= 1.5:
                self.alert_latched = True
        else:
            self.horizontal_since = None
        if self.alert_latched and upright:
            if self.upright_since is None:
                self.upright_since = now
            elif now - self.upright_since >= 2:
                self.alert_latched = False
                self.candidate_until = self.horizontal_since = self.upright_since = None
        else:
            self.upright_since = None
        return self.alert_latched


@dataclass
class Track:
    features: PoseFeatures
    at: float
    rule: FallRule = field(default_factory=FallRule)


class FallTracker:
    def __init__(self, max_people=4):
        self.tracks = []
        self.max_people = max_people
        # Per pose of the last update: True/False latched fall state, None if unusable.
        self.pose_flags = []

    def update(self, now, poses):
        features_by_pose = [extract_features(pose) for pose in poses]
        valid = [f for f in features_by_pose if f is not None]
        remaining = [track for track in self.tracks if now - track.at <= 2]
        active = []
        self.pose_flags = []
        for features in features_by_pose:
            if features is None:
                self.pose_flags.append(None)
                continue
            candidates = [track for track in remaining if now - track.at <= 1 and
                          math.hypot(features.hip_x - track.features.hip_x,
                                     features.hip_y - track.features.hip_y) < .25]
            # Ambiguous matches start a new history rather than transfer a fall.
            track = candidates[0] if len(candidates) == 1 else Track(features, now)
            if track in remaining:
                remaining.remove(track)
            track.rule.update(now, features)
            track.features, track.at = features, now
            active.append(track)
            # Like the frame result: without enough history the state is unknown, not 'no fall'.
            self.pose_flags.append(True if track.rule.alert_latched else False if track.rule.ready else None)
        self.tracks = (active + remaining)[:self.max_people * 2]
        if any(track.rule.alert_latched for track in self.tracks):
            return True
        # No person or incomplete landmarks means unknown, not "no fall".
        return False if (valid and len(valid) == len(poses)
                         and all(track.rule.ready for track in active)) else None
