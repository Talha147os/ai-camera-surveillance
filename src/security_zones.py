"""Local camera geometry and session-only counters for the combined viewer."""
from collections import Counter
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

import cv2
import numpy as np

from security_rules import RuleEditor, RuleEngine, validate_rules

CONFIG = Path.home() / "Library/Application Support/AI Camera Surveillance/zones.json"
COLORS = {"area": (100, 235, 145), "exclude": (80, 95, 255), "line": (255, 210, 80)}


def side(a, b, p):
    return (b[0]-a[0]) * (p[1]-a[1]) - (b[1]-a[1]) * (p[0]-a[0])


def intersects(a, b, c, d):
    return (all(max(a[i], b[i]) >= min(c[i], d[i]) and
                max(c[i], d[i]) >= min(a[i], b[i]) for i in (0, 1))
            and side(a, b, c) * side(a, b, d) <= 0
            and side(c, d, a) * side(c, d, b) <= 0)


def validate(data):
    if not isinstance(data, dict) or set(data) - {"1", "2", "3"}:
        raise ValueError
    for shapes in data.values():
        if not isinstance(shapes, list) or len(shapes) > 16:
            raise ValueError
        names = set()
        for shape in shapes:
            if not isinstance(shape, dict) or set(shape) - {"rules"} != {"name", "kind", "points"}:
                raise ValueError
            name, kind, pts = shape["name"], shape["kind"], shape["points"]
            if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9 _-]{0,17}", name)
                    or name.lower() in names or kind not in tuple(COLORS)):
                raise ValueError
            validate_rules(shape)
            names.add(name.lower())
            if not isinstance(pts, list) or len(pts) not in ([2] if kind == "line" else range(3, 33)):
                raise ValueError
            for p in pts:
                if not isinstance(p, list) or len(p) != 2 or any(
                        type(v) not in (float, int) or not 0 <= v <= 1 for v in p):
                    raise ValueError
            if len(set(map(tuple, pts))) != len(pts):
                raise ValueError
            if kind == "line":
                continue
            edges = list(zip(pts, pts[1:] + pts[:1]))
            for i, (a, b) in enumerate(edges):
                if abs(side(pts[i-1], a, b)) < 1e-8:
                    raise ValueError
                for j in range(i + 2, len(edges)):
                    if (i, j) != (0, len(edges)-1) and intersects(a, b, *edges[j]):
                        raise ValueError


class Zones:
    def __init__(self, path=CONFIG, *, rules=False):
        self.engine = RuleEngine() if rules else None
        self.editor = None
        self.path = path
        try:
            with path.open("rb") as stream:
                raw = stream.read(131073)
            if len(raw) > 131072:
                raise ValueError
            self.data = json.loads(raw.decode("utf-8"))
            validate(self.data)
        except FileNotFoundError:
            self.data = {}
        except (ValueError, RecursionError, OverflowError) as exc:
            raise ValueError("Invalid zone settings") from exc
        self.previous = {}
        self.counts = Counter()
        self.occupancy = {}
        self.kind = None
        self.message = ""
        self.viewport = None

    def save(self, channel, shapes):
        data = {**self.data, str(channel): shapes}
        validate(data)
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=self.path.parent, delete=False) as temp:
            tmp = Path(temp.name)
        try:
            tmp.write_text(json.dumps(data), encoding="utf-8")
            tmp.replace(self.path)
        finally:
            tmp.unlink(missing_ok=True)
        self.data = data
        self.reset(channel, edited=True)
        for key in list(self.counts):
            if key[0] == channel and not any(s["name"] == key[1] for s in shapes):
                del self.counts[key]

    def reset(self, channel, edited=False):
        if self.engine:
            self.engine.reset(channel, edited)
        self.previous.pop(channel, None)
        self.occupancy.pop(channel, None)

    def update(self, channel, boxes, shape, stamp):
        shapes = self.data.get(str(channel), [])
        if stamp is None:
            self.reset(channel)
            return []
        if not shapes:
            return boxes
        last, old, visible = self.previous.get(channel, (None, {}, []))
        if stamp == last:
            return visible
        if last is None or not 0 < stamp - last < 2:
            old = {}
            if self.engine:
                self.engine.reset(channel)
        observations = {}
        polygons = [(s, np.asarray(s["points"], np.float32)) for s in shapes if s["kind"] != "line"]
        lines = [s for s in shapes if s["kind"] == "line"]
        current, visible, totals = {}, [], Counter()
        h, w = shape[:2]
        for box in boxes:
            left, _, right, bottom = box[2]
            p = (max(0., min(1., float(left + right)/(2*w))), max(0., min(1., float(bottom)/h)))
            hits = [s for s, contour in polygons if cv2.pointPolygonTest(contour, p, False) >= 0]
            if any(s["kind"] == "exclude" for s in hits):
                continue
            visible.append(box)
            totals.update(s["name"] for s in hits)
            if len(box) < 4 or box[3] is None:
                continue
            crossings = {}
            if self.engine:
                observations[box[0], box[3]] = ({s["name"] for s in hits}, crossings)
            for line in lines:
                name = line["name"]
                key = (name, box[0], box[3])
                a, b = line["points"]
                previous = old.get(key)
                sign = side(a, b, p)
                if abs(sign) < 1e-7:
                    if previous is not None:
                        current[key] = previous
                    continue
                if previous and sign * side(a, b, previous) < 0 and intersects(a, b, previous, p):
                    self.counts[channel, name, sign > 0] += 1
                    crossings[name] = "cross +" if sign > 0 else "cross -"
                current[key] = p
        self.previous[channel] = stamp, current, visible
        self.occupancy[channel] = totals
        if self.engine:
            self.engine.update(channel, shapes, observations, stamp)
        return visible

    def click(self, channel, x, y):
        if self.editor:
            return True
        if not self.kind:
            return False
        if self.viewport and self.name is None and self.kind != "delete":
            ch, left, top, w, h = self.viewport
            if ch == channel and left <= x < left+w and top <= y < top+h:
                if len(self.points) < (2 if self.kind == "line" else 32):
                    self.points.append([(x-left)/(w-1), (y-top)/(h-1)])
                    self.message = ""
        return True

    def key(self, channel, key):
        if not channel or key == 255:
            return False
        shapes = self.data.get(str(channel), [])
        if self.editor:
            if self.editor.key(key, lambda updated: self.save(channel, updated)):
                self.editor = None
            return True
        if not self.kind:
            self.message = ""
            if self.engine and key in (ord("r"), ord("R")):
                if any(s["kind"] != "exclude" for s in shapes):
                    self.editor = RuleEditor(shapes)
                else:
                    self.message = "Save an area or line first. "
                return True
            self.kind = {112: "area", 120: "exclude", 108: "line", 100: "delete"}.get(key)
            if self.kind == "delete" and not shapes:
                self.kind = None
            self.points, self.name = [], None
            return bool(self.kind)
        self.message = ""
        if key == 27:
            self.kind = None
        elif key in (8, 127):
            if self.name is not None:
                self.name = self.name[:-1]
            elif self.points:
                self.points.pop()
        elif key in (10, 13):
            if self.kind == "delete":
                updated = shapes[:-1]
            elif self.name is None:
                try:
                    validate({str(channel): [dict(name="draft", kind=self.kind, points=self.points)]})
                except ValueError:
                    self.message = "Invalid points. "
                    return True
                self.name = ""
                return True
            else:
                updated = shapes + [dict(name=self.name.strip(), kind=self.kind, points=self.points)]
            try:
                self.save(channel, updated)
            except ValueError:
                self.message = "Use a unique name (16 shapes max). "
            except OSError:
                self.message = "Save failed. "
            else:
                self.kind = None
                self.message = "Saved. "
        elif self.name is not None and len(self.name) < 18 and re.fullmatch(r"[A-Za-z0-9 _-]", chr(key)):
            self.name += chr(key)
        return True

    def hint(self, channel):
        if self.editor:
            return "Rule editor    Esc close"
        if not self.kind:
            prefix = "R Rules    " if self.engine else ""
            return self.message + prefix + "P Area    X Exclude    L Line    D Delete last    0 Grid    Q Quit"
        if self.kind == "delete":
            return "Delete " + self.data[str(channel)][-1]["name"] + " and its rules?   Enter confirm   Esc cancel"
        if self.name is not None:
            return self.message + f"Name: {self.name}_    Enter save    Esc cancel"
        return self.message + f"{self.kind}: click points    Backspace undo    Enter name    Esc cancel"

    def draw(self, image, channel, focused, live, origin):
        h, w = image.shape[:2]
        shapes = self.data.get(str(channel), [])
        if focused:
            self.viewport = (channel, *origin, w, h) if live and min(w, h) > 1 else None
            if self.kind in COLORS and self.points:
                shapes = shapes + [dict(kind=self.kind, points=self.points, name="")]
        for s in shapes:
            kind, name = s["kind"], s["name"]
            pts = np.rint(np.array(s["points"]) * [w-1, h-1]).astype(np.int32)
            color = COLORS[kind]
            if kind == "line" and len(pts) == 2:
                cv2.arrowedLine(image, tuple(pts[0]), tuple(pts[1]), color, 2, tipLength=0.08)
                if name:
                    name += f" +{self.counts[channel, name, True]} -{self.counts[channel, name, False]}"
            else:
                cv2.polylines(image, [pts], bool(name), color, 2)
                if name and kind == "area":
                    count = self.occupancy.get(channel)
                    name += f" {count[name] if count is not None else '--'}"
                elif name:
                    name = "X " + name
            cv2.circle(image, tuple(pts[0]), 4, color, -1)
            x, y = pts[0]
            pos = (max(0, min(int(x), w-10*len(name))), max(16, min(int(y)-6, h-30)))
            for ink, thickness in [((0, 0, 0), 3), (color, 1)]:
                cv2.putText(image, name, pos, cv2.FONT_HERSHEY_SIMPLEX, 0.45, ink, thickness, cv2.LINE_AA)
