"""Local two-pass box association for one continuous camera shot.

The motion model is private to matching. Only measured boxes leave update().
Identifiers are local to this tracker, never roster IDs or evidence of a pass.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import hypot, isfinite, log
from numbers import Real


def _finite(value):
    return isinstance(value, Real) and not isinstance(value, bool) and isfinite(value)


def _histogram(values):
    """Optional torso colours. An invalid descriptor must not discard the box."""
    if not isinstance(values, (list, tuple)) or not 1 <= len(values) <= 64:
        return None
    if not all(isinstance(v, Real) and not isinstance(v, bool) and 0 <= v <= 1 for v in values):
        return None
    total = sum(values)
    if abs(total - 1) > .01:
        return None
    return tuple(float(v / total) for v in values)


@dataclass(frozen=True)
class _Detection:
    box: tuple[float, float, float, float]
    score: float
    appearance: tuple[float, ...] | None = None

    @classmethod
    def parse(cls, item, *, player=True):
        if not isinstance(item, dict) or not _finite(item.get("score")):
            return None
        box = item.get("box")
        if not isinstance(box, (tuple, list)) or len(box) != 4 or not all(map(_finite, box)):
            return None
        left, top, right, bottom = box
        if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1 and 0 <= item["score"] <= 1):
            return None
        colors = _histogram(item.get("appearance")) if player else None
        return cls(tuple(map(float, box)), float(item["score"]), colors)

    @property
    def center(self):
        x1, y1, x2, y2 = self.box
        return (x1 + x2) / 2, (y1 + y2) / 2

    @property
    def size(self):
        x1, y1, x2, y2 = self.box
        return x2 - x1, y2 - y1


@dataclass
class _Track:
    identity: str
    detection: _Detection
    seen: float
    last_strong: float
    velocity: tuple[float, float] | None = None
    appearance: tuple[float, ...] | None = None
    stable_steps: int = 0

    def check_player(self, detection, now, trusted):
        """Only build re-identification history from clear, consecutive strong matches."""
        if not trusted:
            self.stable_steps = 0
            return
        difference = _color_distance(self, detection)
        if (difference is None or difference > .20
                or min(self.detection.score, detection.score) < .55):
            self.stable_steps = 0
        else:
            x, y = self.detection.center
            sx, sy = detection.center
            vx, vy = self.velocity or (0., 0.)
            dt = now - self.seen
            error = hypot(sx - x - vx * dt, sy - y - vy * dt)
            self.stable_steps = self.stable_steps + 1 if error < .15 * self.detection.size[1] else 1
        # A ball or another player can cover the shirt for several frames.
        # Don't absorb a sudden large patch of a different colour, even if
        # the box itself is unambiguous.
        if self.appearance is None:
            self.appearance = detection.appearance
        elif difference is not None and difference <= .65:
            bins = list(zip(self.appearance, detection.appearance))
            if all(new - old <= .35 for old, new in bins):
                self.appearance = tuple(.8 * old + .2 * new for old, new in bins)

    def observe(self, detection, now, strong):
        # Filter only the predicted velocity. Emitted measurements and their
        # timestamps must remain exact, including sudden changes in direction.
        dt = max(now - self.seen, .03)
        x, y = self.detection.center
        sx, sy = detection.center
        vx, vy = (sx - x) / dt, (sy - y) / dt
        if self.velocity is not None:
            weight = .65 if strong else .25
            vx = weight * vx + (1 - weight) * self.velocity[0]
            vy = weight * vy + (1 - weight) * self.velocity[1]
        self.velocity = vx, vy
        self.detection = detection
        self.seen = now
        if strong:
            self.last_strong = now


def _color_distance(track, detection):
    left, right = track.appearance, detection.appearance
    if left and right and len(left) == len(right):
        # Total variation of two L1-normalized histograms.
        return .5 * sum(abs(a-b) for a, b in zip(left, right))
    return None


def _sprint_candidate(track, detection, difference):
    w, h = track.detection.size
    nw, nh = detection.size
    return (track.velocity is None and difference is not None and difference <= .15
            and min(track.detection.score, detection.score) >= .55
            and abs(nh - h) <= .15 * h and abs(nw - w) <= .35 * w)


def _reappears(track, detection, now):
    """Strict, one-second recovery gate after ordinary association expires."""
    if detection.score < .60:
        return False
    difference = _color_distance(track, detection)
    if difference is None or difference > .12:
        return False
    w, h = track.detection.size
    nw, nh = detection.size
    if abs(w - nw) > .30 * w or abs(h - nh) > .15 * h:
        return False
    x, y = track.detection.center
    sx, sy = detection.center
    vx, vy = track.velocity
    dt = now - track.seen
    return (hypot(vx, vy) <= 4.2 * h
            and hypot(sx - x - vx * dt, sy - y - vy * dt) < .30 * h)


def _merged_box(detection, tracks, now):
    """Find a widened box spanning two recently converging player tracks."""
    x, y = detection.center
    w, h = detection.size
    left, right = [], []
    for r in tracks:
        dt = now - r.seen
        if not r.velocity or dt > .35 or r.last_strong != r.seen or r.detection.score < .55:
            continue
        width, height = r.detection.size
        if w < 1.35 * width or abs(h - height) > .20 * height:
            continue
        px, py = r.detection.center
        vx, vy = r.velocity
        dx = px + vx * dt - x
        if (abs(py + vy * dt - y) > .18 * height
                or abs(dx) + .25 * width > w/2 or abs(dx) < .10 * w):
            continue
        (left if dx < 0 else right).append((r, px, dx))
    # A wide stance or two people moving alongside each other is insufficient.
    # Require two distinct centres at the same previous sample, now converging.
    for a, lx, ldx in left:
        for b, rx, rdx in right:
            if a.seen == b.seen and abs(rx - lx) > rdx - ldx + .12 * w:
                return a, b
    return None


def _indistinguishable(a, b):
    # After a head-on overlap, turning back and crossing can yield exactly
    # the same image. No such ambiguity is inferred from proximity alone.
    if a.velocity[0] * b.velocity[0] >= 0:
        return False
    if any(abs(x - y) > .10 * min(x, y) for x, y in zip(a.detection.size, b.detection.size)):
        return False
    difference = _color_distance(a, b)
    return difference is None or difference < .12


def _cost(track, detection, now, ball, *, returning=False):
    """Prediction error scaled by body size, elapsed time, overlap and shape."""
    dt = now - track.seen
    w, h = track.detection.size
    nw, nh = detection.size
    if max(w, nw) > 2.5 * min(w, nw) or max(h, nh) > 1.85 * min(h, nh):
        return 2.
    x, y = track.detection.center
    sx, sy = detection.center
    vx, vy = track.velocity or (0., 0.)
    horizon = min(dt, .35)
    dx = abs(sx - x - vx * horizon)
    # A jump or a change in pose shifts a person's box centre vertically.
    # Dampen only the association prediction, never the measured foot point.
    dy = abs(sy - y - vy * horizon * (1. if ball else .7))
    if ball:
        rx, ry = w + .7 * dt, h + .9 * dt
    else:
        rx, ry = .45 * w + 3 * h * dt, .28 * h + 1.65 * h * dt
        # Even a close colour match must fit a plausible displacement from
        # the last measured box. A bad velocity alone cannot justify a jump.
        if abs(sx - x) > .6*w + 4.5*h*dt or abs(sy - y) > .4*h + 2.5*h*dt:
            return 2.
    penalty = 0.
    difference = None if ball else _color_distance(track, detection)
    if difference is not None:
        if difference > .82 or (dt > .35 and difference > .66):
            return 2.
        # After an actual gap the nearest person need not be the one who
        # disappeared. Don't transfer a stable ID to a dominant new colour.
        if (returning and track.stable_steps >= 2 and difference > .50
                and any(new - old > .40 for old, new in zip(track.appearance, detection.appearance))):
            return 2.
        # On wide shots the torso spans few pixels. Compression, a sleeve
        # or another player can dominate it. Let motion carry more weight
        # in those views, while retaining the hard mismatch gate above.
        height = min(h, nh)
        color_weight = .30 if height < .07 else .55 if height < .15 else 1.
        penalty = color_weight * max(0., difference - .12)
        # At the start of a sprint the box of a side-on runner can be
        # narrower than the distance covered in one sample. Allow a limited
        # lateral start when colour, scale and both detections agree.
        if dt <= .35 and _sprint_candidate(track, detection, difference):
            rx = max(rx, 4.2 * height * dt)
        # With consistent colours, allow a stop or turn near the *last*
        # measurement instead of forcing the player to continue straight.
        if difference < .25 and track.velocity:
            near_x, near_y = abs(sx - x), abs(sy - y)
            if hypot(near_x / rx, near_y / ry) + .20 < hypot(dx / rx, dy / ry):
                dx, dy = near_x, near_y
                penalty += .10
    residual = hypot(dx / rx, dy / ry)
    if residual > 1:
        return 2.
    overlap_x = max(0., min(w, nw, (w + nw) / 2 - dx))
    overlap_y = max(0., min(h, nh, (h + nh) / 2 - dy))
    overlap = overlap_x * overlap_y
    iou = overlap / (w * h + nw * nh - overlap)
    shape = abs(log(w / nw)) + abs(log(h / nh))
    return .52 * residual + .34 * (1 - iou) + .14 * shape + penalty


def _assign(costs, skip):
    """Rectangular minimum-cost matching via shortest augmenting paths.

    An extra column per row with cost 'skip' lets each track remain unmatched.
    The returned pairs exclude those columns. No external assignment library.
    """
    if not costs or not costs[0]:
        return []
    rows, real = len(costs), len(costs[0])
    cols = real + rows
    infinity = float("inf")
    u, v = [0.] * (rows + 1), [0.] * (cols + 1)
    owner = [0] * (cols + 1)
    for start in range(1, rows + 1):
        owner[0] = start
        parent = [0] * (cols + 1)
        slack = [float("inf")] * (cols + 1)
        visited = set()
        j = 0
        while owner[j]:
            visited.add(j)
            row = owner[j]
            next_col = 0
            for k in range(1, cols + 1):
                if k in visited:
                    continue
                # Give each row its own unmatched slot. Avoid reassigning a
                # crowd of unrelated tracks among identical dummy columns.
                cost = costs[row - 1][k - 1] if k <= real else (skip if k == real + row else infinity)
                reduced = cost - u[row] - v[k]
                if reduced < slack[k]:
                    slack[k], parent[k] = reduced, j
                if slack[k] < slack[next_col]:
                    next_col = k
            step = slack[next_col]
            for k in visited:
                u[owner[k]] += step
                v[k] -= step
            for k in range(1, cols + 1):
                if k not in visited:
                    slack[k] -= step
            j = next_col
        while j:
            owner[j] = owner[parent[j]]
            j = parent[j]
    return [(owner[j] - 1, j - 1) for j in range(1, real + 1)
            if owner[j] and costs[owner[j] - 1][j - 1] < skip]


class Tracker:
    """Associate normalized xyxy observations, processing high scores first.

    Instantiate a fresh tracker per camera shot and class. The clock is in
    seconds; submit an empty list for a sampled frame with no detections.
    A player may include an optional 'appearance' histogram of up to 64
    L1-normalized bins. It is only used to associate observed boxes.
    """
    def __init__(self, kind="player", *, high=None, low=None):
        if kind not in ("player", "ball"):
            raise ValueError("追踪类型必须是 player 或 ball。")
        self.ball = kind == "ball"
        self.high = high if high is not None else (.55 if self.ball else .35)
        self.low = low if low is not None else (.30 if self.ball else .15)
        if not (_finite(self.high) and _finite(self.low) and 0 <= self.low < self.high <= 1):
            raise ValueError("追踪置信度阈值无效。")
        self._tracks = []
        self._shared = {}
        self._next = 1
        self._previous = None

    def update(self, t, detections):
        if not _finite(t) or t < 0 or (self._previous is not None and t <= self._previous):
            raise ValueError("追踪时间必须为非负、严格递增的秒数。")
        t = float(t)
        strong, weak = [], []
        for item in detections:
            d = _Detection.parse(item, player=not self.ball)
            if d is not None and d.score >= self.low:
                (strong if d.score >= self.high else weak).append(d)
        max_gap = .40 if self.ball else .75
        self._tracks = [r for r in self._tracks if t - r.last_strong <= max_gap or
                        (not self.ball and r.stable_steps >= 2 and t - r.last_strong <= 1.)]
        if self.ball and (len(strong) > 1 or (not strong and len(weak) > 1)):
            # One ball per court. Competing credible sightings are not a path.
            self._previous = t
            return []
        # Never let a combined box seed an extra ID, refresh one player's
        # expiry time, or steer either player's post-occlusion motion.
        shared = {}
        if not self.ball and len(self._tracks) >= 2:
            separate = []
            for d in strong:
                pair = _merged_box(d, self._tracks, t)
                if pair is None:
                    separate.append(d)
                elif _indistinguishable(*pair):
                    key = frozenset(r.identity for r in pair)
                    shared[key] = self._shared.get(key, 0) + 1
            strong = separate
            weak = [d for d in weak if not _merged_box(d, self._tracks, t)]
            # Two consecutive composite-only samples from the same pair:
            # on separation, prefer new temporary IDs over an arbitrary swap.
            split = {identity for pair, count in self._shared.items()
                     if count >= 2 and pair not in shared for identity in pair}
            if split:
                self._tracks = [r for r in self._tracks if r.identity not in split]
        observed = {}

        def record(r, d, uncertain):
            observed[r.identity] = dict(id=r.identity, box=list(d.box), score=d.score,
                                        uncertain=uncertain)

        for group, primary in ((strong, True), (weak, False)):
            if not group:
                continue
            # Weak detections may bridge flicker only for recently seen IDs.
            tracks = [r for r in self._tracks if t - r.last_strong <= max_gap and r.identity not in observed and
                      (primary or r.seen == self._previous)]
            costs = [[_cost(r, d, t, self.ball, returning=r.seen != self._previous)
                      for d in group] for r in tracks]
            used = set()
            skip = .89 if primary else .65
            for i, j in _assign(costs, skip):
                r, d = tracks[i], group[j]
                used.add(j)
                # Near ties in either direction signal an identity ambiguity.
                # Preserve pre-crossing velocity until reliable evidence returns.
                limit = costs[i][j] + .08
                ambiguous = any(c <= limit for k, c in enumerate(costs[i]) if k != j)
                ambiguous |= any(row[j] <= limit for k, row in enumerate(costs) if k != i)
                uncertain = not primary or ambiguous or r.seen != self._previous or costs[i][j] > .75
                record(r, d, uncertain)
                # An isolated marginal detection or fast first step needs
                # BOTH neighbours and plausible court speed offline. It
                # remains uncertain here and never updates shirt colours.
                if (uncertain and not self.ball and not ambiguous and r.last_strong == self._previous
                        and t - r.seen <= .21):
                    difference = _color_distance(r, d)
                    weak_match = (not primary and d.score >= .35 and costs[i][j] < .40
                                  and difference is not None and difference <= .20)
                    if weak_match or (primary and _sprint_candidate(r, d, difference)):
                        observed[r.identity]["checkNeighbors"] = True
                if not self.ball:
                    r.check_player(d, t, not uncertain)
                if not ambiguous:
                    r.observe(d, t, primary)
            if primary:
                # Never let a stale ID compete with a live one. Recovery
                # requires a unique match in BOTH directions. Its first box
                # stays uncertain and no points are generated for the gap.
                lost = [r for r in self._tracks if t - r.last_strong > max_gap]
                choices = [{j for j, d in enumerate(group) if _reappears(r, d, t)} for r in lost]
                for r, matches in zip(lost, choices):
                    if len(matches) != 1:
                        continue
                    j, = matches
                    if (j in used or any(row[j] < skip for row in costs)
                            or sum(j in options for options in choices) > 1):
                        continue
                    used.add(j)
                    record(r, group[j], True)
                    r.stable_steps = 0
                    r.observe(group[j], t, True)
                for j, d in enumerate(group):
                    if j in used or (self.ball and self._tracks):
                        continue
                    identity = ("B" if self.ball else "V") + str(self._next)
                    self._next += 1
                    r = _Track(identity, d, t, t, appearance=d.appearance)
                    self._tracks.append(r)
                    record(r, d, False)
        self._shared = {pair: count for pair, count in shared.items() if pair.isdisjoint(observed)}
        self._previous = t
        return [observed[r.identity] for r in self._tracks if r.identity in observed]
