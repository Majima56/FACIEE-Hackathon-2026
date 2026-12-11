"""Caretaker alerts from camera features, motion sensors and the daily routine.

Every rule is an experimental aid with uncalibrated thresholds, not a medical
device or diagnosis. Each alert fires once per episode and re-arms when its
condition clears. Pure logic: callers pass monotonic `now` and local wall time.

Abandoned on purpose (see docs/Design-decisions.md D50): psychotic-episode
detection (no observable signal a camera/PIR can measure reliably) and the FAST
speech criterion (no microphone in the hardware).
"""
from collections import deque
from datetime import datetime, time as wall_time, timedelta
import re
from statistics import median

from core.contracts import ActionIntent

CARE_DEFAULTS = {
    'fall_enabled': True,
    'late_wake_enabled': False, 'wake_time': '08:00', 'wake_grace_minutes': 60, 'bed_time': '22:00',
    'bathroom_enabled': False, 'bathroom_source': 'pir', 'bathroom_minutes': 30,
    'catatonia_enabled': False, 'catatonia_minutes': 15,
    'unconscious_enabled': False, 'unconscious_seconds': 60,
    'seizure_enabled': False, 'seizure_seconds': 15,
    'stroke_enabled': False, 'stroke_seconds': 60,
    'agitation_enabled': False, 'agitation_minutes': 30,
}
BATHROOM_SOURCES = ('pir', 'camera')
LIMITS = {'agitation_minutes': (10, 180), 'wake_grace_minutes': (0, 240), 'bathroom_minutes': (5, 240), 'catatonia_minutes': (2, 120),
          'unconscious_seconds': (20, 600), 'seizure_seconds': (10, 120), 'stroke_seconds': (20, 600)}
LIMIT_ERRORS = {'agitation_minutes': 'The night restlessness window must be 10–180 minutes',
                'wake_grace_minutes': 'The wake-up delay must be 0–240 minutes',
                'bathroom_minutes': 'The bathroom limit must be 5–240 minutes',
                'catatonia_minutes': 'The motionless standing limit must be 2–120 minutes',
                'unconscious_seconds': 'The lying motionless limit must be 20–600 seconds',
                'seizure_seconds': 'The rhythmic movement limit must be 10–120 seconds',
                'stroke_seconds': 'The facial asymmetry limit must be 20–600 seconds'}
STILL = .15                 # torso lengths per second; pose jitter of a still person is below this
FACE_DELTA = .08            # inter-ocular units away from the person's own baseline
FACE_BASELINE_MIN = 60
RHYTHM_RATIO, RHYTHM_ENERGY = .5, 3.0
BATH_EMPTY = 120            # camera in the bathroom: nobody seen this long ends the stay
FALL_CONTEXT = 600          # a lying, still person this soon after a fall counts at any hour
ARM_DROP, ARM_KEEP = .35, .15
ARM_MESSAGES = {side: f'Possible stroke sign (FAST): during the raised-arms test the {side} arm drifted down while the other stayed up. Call emergency services if this is new.'
                for side in ('left', 'right')}
DETECTORS = ('fall', 'late_wake', 'bathroom', 'catatonia', 'unconscious', 'seizure', 'stroke', 'agitation')
ACTIVE = .5                 # torso lengths per second: walking or agitated movement, not fidgeting
AGITATION_SHARE, AGITATION_CALM = .7, .3   # share of active minutes that alerts / re-arms


def _clock(value):
    if not isinstance(value, str) or not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', value):
        raise ValueError('Times use the 24-hour HH:MM format')
    return value


def care_settings(values=None, form=False):
    values = values if isinstance(values, dict) else {}
    result = dict(CARE_DEFAULTS)
    for key, default in CARE_DEFAULTS.items():
        if type(default) is bool:
            result[key] = values.get(key) in (True, 'on', 'true', '1') if form else bool(values.get(key, default))
        elif key in values:
            result[key] = values[key]
    for key in ('wake_time', 'bed_time'):
        result[key] = _clock(str(result[key]).strip())
    if result['bathroom_source'] not in BATHROOM_SOURCES:
        raise ValueError('Choose the motion sensor or the camera for the bathroom')
    for key, (low, high) in LIMITS.items():
        try:
            result[key] = int(result[key])
        except (TypeError, ValueError):
            raise ValueError('Durations must be whole numbers') from None
        if not low <= result[key] <= high:
            raise ValueError(LIMIT_ERRORS[key])
    return result


def _parse(value):
    hours, minutes = map(int, value.split(':'))
    return wall_time(hours, minutes)


def sleeping(settings, wall):
    """True between bed time and wake time (wrapping past midnight)."""
    start, end, current = _parse(settings['bed_time']), _parse(settings['wake_time']), wall.time()
    return (start <= current or current < end) if start > end else start <= current < end


class Episode:
    """Condition held continuously since `since`; alerts once until it clears."""

    def __init__(self):
        self.since, self.alerted = None, False

    def update(self, holding, now, duration):
        if not holding:
            self.since, self.alerted = None, False
            return False
        if self.since is None:
            self.since = now
        if not self.alerted and now - self.since >= duration:
            self.alerted = True
            return True
        return False


class CarePolicy:
    def __init__(self):
        self.catatonia, self.unconscious, self.seizure, self.face = Episode(), Episode(), Episode(), Episode()
        self._lying = deque(maxlen=900)          # (now, someone lying) per processed frame
        self._baseline = deque(maxlen=900)
        self._faces = deque(maxlen=300)
        self._arm_test = None
        self._fall_at = None
        self._last_motion = None                 # monotonic time of any PIR motion
        self._pir_watch = None                   # since when PIR input has been continuously fresh
        self._wake_checked = None                # date already evaluated
        self._bath_entered = None
        self._bath_alerted = False
        self._bath_empty = None
        self._last_vision = None
        self._active = deque(maxlen=240)          # minute numbers with PIR motion or a moving person
        self._agitation_alerted = False
        self.alerts = {}                          # detector -> monotonic time of last alert

    # Inputs ------------------------------------------------------------
    def fall(self, now):
        self._fall_at = now

    def presence(self, source, now, settings):
        """Motion/presence evidence from 'pir', 'camera' or 'card' (the entrance reader)."""
        if source == 'pir':
            self._last_motion = now
            self.activity(now)
        if not settings['bathroom_enabled']:
            self._bath_entered = None
            return
        if source == settings['bathroom_source']:
            if self._bath_entered is None:
                self._bath_entered, self._bath_alerted, self._bath_empty = now, False, None
        else:
            self._bath_entered = None

    def vision(self, signals, rhythm, now, settings, wall):
        intents = []
        self._last_vision = now
        people = signals.people
        if any(p.motion is not None and p.motion >= ACTIVE for p in people):
            self.activity(now)
        if settings['bathroom_enabled'] and settings['bathroom_source'] == 'camera' and self._bath_entered is not None:
            if people:
                self._bath_empty = None
            elif self._bath_empty is None:
                self._bath_empty = now
            elif now - self._bath_empty >= BATH_EMPTY:
                self._bath_entered = self._bath_empty = None
        self._lying.append((now, any(p.posture == 'lying' for p in people)))
        if settings['catatonia_enabled'] and self.catatonia.update(
                any(p.posture == 'standing' and p.motion is not None and p.motion < STILL for p in people),
                now, settings['catatonia_minutes'] * 60):
            intents.append(self._alert('catatonia', now, 'A person has stood almost motionless for {minutes} minutes. Check on them.',
                                       minutes=settings['catatonia_minutes']))
        lying_still = any(p.posture == 'lying' and p.motion is not None and p.motion < STILL for p in people)
        context = (self._fall_at is not None and now - self._fall_at <= FALL_CONTEXT) or not sleeping(settings, wall)
        if settings['unconscious_enabled'] and self.unconscious.update(
                lying_still and context, now, settings['unconscious_seconds']):
            intents.append(self._alert('unconscious', now, 'A person has been lying motionless for {seconds} seconds outside sleeping hours or after a fall. Possible loss of consciousness: check immediately.',
                                       seconds=settings['unconscious_seconds']))
        convulsive = (rhythm is not None and rhythm['ratio'] >= RHYTHM_RATIO and rhythm['energy'] >= RHYTHM_ENERGY
                      and any(p.posture != 'standing' for p in people))
        if settings['seizure_enabled'] and self.seizure.update(convulsive, now, settings['seizure_seconds']):
            intents.append(self._alert('seizure', now, 'Rhythmic jerking movement (about {hz} Hz) for {seconds} seconds. Possible seizure: check immediately.',
                                       hz=rhythm['hz'], seconds=settings['seizure_seconds']))
        if settings['stroke_enabled']:
            intents += self._stroke(signals, now, settings)
        return intents

    def activity(self, now):
        """Movement seen this minute (PIR held high, PIR edge or a moving person)."""
        minute = int(now // 60)
        if not self._active or self._active[-1] != minute:
            self._active.append(minute)

    def _agitation(self, now, wall, settings, alarm_state):
        """Night restlessness: a behavioural change indicator, not detection of psychosis."""
        if not settings['agitation_enabled'] or alarm_state != 'disarmed' or not sleeping(settings, wall):
            self._agitation_alerted = False
            return []
        window = settings['agitation_minutes']
        current = int(now // 60)
        share = sum(1 for m in self._active if current - window < m <= current) / window
        if self._agitation_alerted:
            self._agitation_alerted = share > AGITATION_CALM
            return []
        if share >= AGITATION_SHARE:
            self._agitation_alerted = True
            return [self._alert('agitation', now, 'Restless activity during sleeping hours in {percent}% of the last {minutes} minutes. Check on the resident; this is a change in behaviour, not a diagnosis.',
                                percent=round(share * 100), minutes=window)]
        return []

    def _stroke(self, signals, now, settings):
        intents = []
        value = signals.face_asymmetry
        if value is not None:
            self._faces.append((now, value))
        window = settings['stroke_seconds']
        recent = [v for t, v in self._faces if now - t <= window]
        drooping = False
        if len(self._baseline) >= FACE_BASELINE_MIN and len(recent) >= 10:
            drooping = abs(median(recent) - median(self._baseline)) >= FACE_DELTA
        if value is not None and not drooping:
            self._baseline.append(value)      # the person's usual face, excluding suspect periods
        if self.face.update(drooping, now, window):
            intents.append(self._alert('stroke', now, 'Possible stroke sign (FAST): the face looks asymmetric compared with usual for {seconds} seconds. Call emergency services if the person also has arm weakness or unclear speech.',
                                       seconds=window, sign='face'))
        arms = next((p.arms for p in signals.people if p.arms is not None), None)
        raised = arms is not None and min(arms) >= -.2
        if raised:
            if self._arm_test is None:
                self._arm_test = {'start': now, 'initial': list(arms), 'samples': [arms], 'done': False}
            test = self._arm_test
            if now - test['start'] <= 1.0:
                test['samples'].append(arms)
                test['initial'] = [median(s[i] for s in test['samples']) for i in (0, 1)]
            elif not test['done'] and now - test['start'] >= 3:
                drops = [test['initial'][i] - arms[i] for i in (0, 1)]
                if max(drops) >= ARM_DROP and min(drops) < ARM_KEEP:
                    test['done'] = True
                    side = 'left' if drops[0] > drops[1] else 'right'
                    intents.append(self._alert('stroke', now, ARM_MESSAGES[side], side=side, sign='arm'))
        elif arms is not None:
            self._arm_test = None              # arms lowered: next raise is a new test
        return intents

    def evaluate(self, now, wall, settings, occupancy, alarm_state, camera_live, pir_fresh):
        """Routine rules on the acquisition tick."""
        intents = self._agitation(now, wall, settings, alarm_state)
        self._pir_watch = (self._pir_watch or now) if pir_fresh else None
        if alarm_state in ('arming', 'armed', 'alarm'):
            self._bath_entered = None
            return intents
        if (settings['bathroom_enabled'] and self._bath_entered is not None and not self._bath_alerted
                and now - self._bath_entered >= settings['bathroom_minutes'] * 60):
            self._bath_alerted = True
            intents.append(self._alert('bathroom', now, 'The resident has been in the bathroom for more than {minutes} minutes. Check on them.',
                                       minutes=settings['bathroom_minutes']))
        if settings['late_wake_enabled']:
            deadline = datetime.combine(wall.date(), _parse(settings['wake_time'])) + timedelta(minutes=settings['wake_grace_minutes'])
            if wall >= deadline and self._wake_checked != wall.date() and wall - deadline < timedelta(hours=2):
                self._wake_checked = wall.date()
                since_wake = (wall - deadline).total_seconds() + settings['wake_grace_minutes'] * 60
                frames = [lying for t, lying in self._lying if now - t <= 600]
                in_bed = camera_live and len(frames) >= 10 and sum(frames) / len(frames) >= .6
                # "No motion since wake time" needs PIR input watched for that whole interval.
                still = (pir_fresh and occupancy != 'empty' and now - self._pir_watch >= since_wake and
                         (self._last_motion is None or now - self._last_motion >= since_wake))
                if in_bed or still:
                    intents.append(self._alert('late_wake', now, 'The resident is still in bed or has not moved {grace} minutes after the usual wake time ({wake}).',
                                               grace=settings['wake_grace_minutes'], wake=settings['wake_time'],
                                               evidence='camera' if in_bed else 'motion'))
        return intents

    def _alert(self, detector, now, reason, **values):
        self.alerts[detector] = now
        kind = {'bathroom': 'bathroom_overstay', 'stroke': 'stroke_signs'}.get(detector, detector)
        return ActionIntent(kind, reason, values)

    # Status for the caretaker page --------------------------------------
    def status(self, settings, now, *, camera_live, face_model, rhythm, pir_fresh):
        needs = {'fall': camera_live, 'catatonia': camera_live, 'unconscious': camera_live,
                 'seizure': camera_live and rhythm, 'stroke': camera_live and face_model,
                 'late_wake': camera_live or pir_fresh, 'agitation': camera_live or pir_fresh,
                 'bathroom': camera_live if settings['bathroom_source'] == 'camera' else pir_fresh}
        result = {}
        for detector in DETECTORS:
            if not settings[f'{detector}_enabled']:
                state = 'off'
            elif not needs[detector]:
                state = 'unavailable'
            elif detector in self.alerts and now - self.alerts[detector] <= 600:
                state = 'alert'
            else:
                state = 'monitoring'
            result[detector] = state
        return result
