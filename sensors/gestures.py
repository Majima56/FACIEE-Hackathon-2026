"""Temporal hand-gesture observations from processed camera frames.

Input is the label/confidence list already produced by the vision worker; no
frames or landmarks are stored. A detection is an experimental observation, not
proof of distress or identity. Decisions about alerts belong to the home engine.
"""

GESTURE_LABELS = ('Closed Fist', 'Open Palm', 'Pointing Up', 'Thumb Down',
                  'Thumb Up', 'Victory', 'ILoveYou')
SIGNAL_FOR_HELP = 'signal_for_help'
EMERGENCY_CHOICES = (SIGNAL_FOR_HELP,) + GESTURE_LABELS
MIN_CONFIDENCE = .6
HELP_WINDOW = 4.0         # seconds from an open palm to the closed fist
HOLD_FRAMES = {'lights_off': 2, 'emergency': 3}
COOLDOWN = {'lights_off': 5.0, 'emergency': 60.0}
MAX_FRAME_GAP = 1.5       # a longer gap breaks a "held" gesture


def _normalize(label):
    return ' '.join(str(label).replace('_', ' ').split()).casefold()


def gestures_used(emergency):
    """Labels consumed by the emergency choice (both stages of the help signal)."""
    if emergency == SIGNAL_FOR_HELP:
        return {_normalize('Open Palm'), _normalize('Closed Fist')}
    return {_normalize(emergency)}


class GestureSensor:
    """Detect configured gestures held over consecutive processed frames.

    ``signal_for_help`` follows the widely taught hand signal: an open palm
    followed by fingers folded into a fist. Single gestures must be held for a
    few consecutive frames so one misclassified frame does not trigger an alert.
    A held gesture fires once; it must be released before it can fire again.
    """

    def __init__(self, *, emergency=SIGNAL_FOR_HELP, lights_off='Thumb Down'):
        self.configure(emergency=emergency, lights_off=lights_off)

    def configure(self, *, emergency, lights_off):
        if emergency not in EMERGENCY_CHOICES:
            raise ValueError('Unknown emergency gesture')
        if lights_off not in GESTURE_LABELS + ('',):
            raise ValueError('Unknown lights-off gesture')
        if lights_off and _normalize(lights_off) in gestures_used(emergency):
            raise ValueError('The lights-off gesture must differ from the emergency gesture')
        self.emergency, self.lights_off = emergency, lights_off
        self.reset()

    def reset(self):
        self._streak = {}
        self._last_frame = None
        self._palm_at = None
        self._fired = {}

    def consume(self, hand_signals, at):
        """Return a tuple of detected events ('emergency', 'lights_off')."""
        if hand_signals is None:
            # Hands were not evaluated: do not count this as an interruption either.
            return ()
        if self._last_frame is not None and at - self._last_frame > MAX_FRAME_GAP:
            self._streak = {}
        self._last_frame = at
        seen = {_normalize(s.label if hasattr(s, 'label') else s['label'])
                for s in hand_signals
                if (s.confidence if hasattr(s, 'confidence') else s['confidence']) >= MIN_CONFIDENCE}
        self._streak = {label: self._streak.get(label, 0) + 1 for label in seen}
        palm, fist = _normalize('Open Palm'), _normalize('Closed Fist')
        events = []
        if self.emergency == SIGNAL_FOR_HELP:
            if palm in seen:
                self._palm_at = at
            ready = (self._palm_at is not None and at - self._palm_at <= HELP_WINDOW
                     and self._streak.get(fist, 0) == HOLD_FRAMES['lights_off'])
            if ready and self._fire('emergency', at):
                events.append('emergency')
                self._palm_at = None
        elif self._streak.get(_normalize(self.emergency), 0) == HOLD_FRAMES['emergency']:
            if self._fire('emergency', at):
                events.append('emergency')
        if self.lights_off and self._streak.get(_normalize(self.lights_off), 0) == HOLD_FRAMES['lights_off']:
            if self._fire('lights_off', at):
                events.append('lights_off')
        return tuple(events)

    def _fire(self, event, at):
        previous = self._fired.get(event)
        if previous is not None and at - previous < COOLDOWN[event]:
            return False
        self._fired[event] = at
        return True
