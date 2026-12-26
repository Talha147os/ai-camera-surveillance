"""Per-camera advisory events. Optional metadata sink after cooldown."""
from time import monotonic

VEHICLES = ("car", "motorcycle", "bicycle", "truck")
ANIMALS = ("bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe")
FILTERS = ("person", "vehicle", "animal", "any") + VEHICLES + ANIMALS
EVENTS = {"area": ("entry", "exit", "loiter"), "line": ("cross +", "cross -", "cross either")}
DWELL = (5, 10, 15, 30, 60, 120, 300, 600)
COOLDOWN = (0, 5, 10, 15, 30, 60, 120, 300)


def validate_rules(shape):
    rules = shape.get("rules", [])
    if not isinstance(rules, list) or len(rules) > 6:
        raise ValueError
    for i, rule in enumerate(rules):
        if not isinstance(rule, dict) or set(rule) != {"event", "target", "seconds", "cooldown"}:
            raise ValueError
        if (rule["event"] not in EVENTS.get(shape["kind"], ())
                or rule["target"] not in FILTERS
                or type(rule["seconds"]) is not int or rule["seconds"] not in DWELL
                or type(rule["cooldown"]) is not int or rule["cooldown"] not in COOLDOWN
                or rule in rules[:i]):
            raise ValueError


def matches(target, label):
    return (target in ("any", label) or (target == "vehicle" and label in VEHICLES)
            or (target == "animal" and label in ANIMALS))


class RuleEngine:
    def __init__(self):
        self.history = None
        self.media = None
        self.source = None
        self.tracks = {}
        self.last = {}
        self.alerts = {}

    def reset(self, channel, edited=False):
        self.tracks.pop(channel, None)
        self.alerts.pop(channel, None)
        if edited:
            self.last.pop(channel, None)

    def update(self, channel, shapes, observations, stamp):
        # Each observation carries the already-filtered area and finite-line results.
        previous = self.tracks.get(channel, {})
        current = {}
        last = self.last.setdefault(channel, {})
        notices = []
        media_key = None
        for shape in shapes:
            name = shape["name"]
            for index, rule in enumerate(shape.get("rules", [])):
                event = rule["event"]
                key = (name, index)
                for (label, identity), (inside, crossings) in observations.items():
                    if not matches(rule["target"], label):
                        continue
                    track = (key, label, identity)
                    if shape["kind"] == "line":
                        direction = crossings.get(name)
                        if not direction or event not in ("cross either", direction):
                            continue
                        action = direction
                    else:
                        present = name in inside
                        was, since, fired = previous.get(track, (present, stamp, False))
                        if not present or not was:
                            since, fired = stamp, False
                        due = present and not fired and stamp - since >= rule["seconds"]
                        current[track] = (present, since, fired or due)
                        if not ((event == "entry" and present and not was)
                                or (event == "exit" and was and not present)
                                or (event == "loiter" and due)):
                            continue
                        action = event if event != "loiter" else f"loiter {rule['seconds']}s"
                    if stamp - last.get(key, -float("inf")) >= rule["cooldown"]:
                        last[key] = stamp
                        notices.append(f"{name} | {label} {action}")
                        if self.history is not None:
                            kind = action.replace(" ", "") if shape["kind"] == "line" else event
                            seconds = rule["seconds"] if event == "loiter" else 0
                            if (self.media and self.source is not None and len(notices) == 1
                                    and not self.history.failed and not self.history.queue.full()):
                                media_key = self.media.trigger(channel, stamp, self.source)
                            self.history.record(channel, name, kind, label, seconds, media_key)
        self.tracks[channel] = current
        if notices:
            self.alerts[channel] = (monotonic() + 4, notices)
        return notices

    def banner(self, channel):
        expires, notices = self.alerts.get(channel, (0, []))
        if monotonic() >= expires:
            return ""
        extra = f"  (+{len(notices)-1} more)" if len(notices) > 1 else ""
        return notices[0] + extra


def describe(rule):
    duration = f" {rule['seconds']}s" if rule["event"] == "loiter" else ""
    return f"{rule['target']}  {rule['event']}{duration}   cooldown {rule['cooldown']}s"


class RuleEditor:
    """Edit a private draft. Commit only when the owner presses Enter."""
    def __init__(self, shapes):
        self.shapes = shapes
        self.indices = [i for i, s in enumerate(shapes) if s["kind"] in EVENTS]
        self.pos = 0
        self.remove = False
        self.message = ""
        self.reset()

    def reset(self):
        self.draft = dict(target="person", event=self.events[0], seconds=30, cooldown=10)

    @property
    def shape(self):
        return self.shapes[self.indices[self.pos]]

    @property
    def events(self):
        return EVENTS[self.shape["kind"]]

    def lines(self):
        rules = self.shape.get("rules", [])
        rows = [f"Rules   /   {self.shape['name']}   ({self.pos+1} of {len(self.indices)})"]
        rows += [f"{i+1}. {describe(rule)}" for i, rule in enumerate(rules)]
        if self.remove:
            return rows + ["Remove last rule?  Enter confirm    Esc cancel"]
        return rows + ["New   " + describe(self.draft),
                       "N next zone    E event    T target    S loiter time    C cooldown",
                       "Enter add    D remove last    Esc close", self.message]

    def key(self, key, save):
        self.message = ""
        if key == 27:
            return True
        rules = self.shape.get("rules", [])
        if key in (10, 13):
            draft = dict(self.draft)
            if draft["event"] != "loiter":
                draft["seconds"] = 30
            if not self.remove and (len(rules) >= 6 or draft in rules):
                self.message = "Duplicate rule or six-rule limit."
                return False
            updated = self.shapes.copy()
            updated[self.indices[self.pos]] = dict(
                self.shape, rules=rules[:-1] if self.remove else rules + [draft])
            try:
                save(updated)
            except (OSError, ValueError):
                self.message = "Save failed. Esc to cancel."
                self.remove = False
                return False
            return True
        if self.remove:
            return False
        char = chr(key).lower()
        if char == "n":
            self.pos = (self.pos + 1) % len(self.indices)
            self.reset()
        elif char == "d" and rules:
            self.remove = True
        options = {"e": ("event", self.events), "t": ("target", FILTERS),
                   "c": ("cooldown", COOLDOWN)}
        if self.draft["event"] == "loiter":
            options["s"] = ("seconds", DWELL)
        if char in options:
            field, values = options[char]
            self.draft[field] = values[(values.index(self.draft[field]) + 1) % len(values)]
        return False
