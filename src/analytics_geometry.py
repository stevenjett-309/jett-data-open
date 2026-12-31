"""Sport-specific ground-plane projection and a fail-closed fixed-camera gate.

OpenCV is optional outside the local vision worker. Frame coordinates refer to
the decoded image itself, excluding letterboxing or any player controls.
"""
from __future__ import annotations

import itertools
import math

# Metres along the stored X and Y axes. Unlike the basketball shot map,
# football and volleyball use fractions of a full playing surface on both axes.
SPORT_DIMENSIONS = {"basketball": (15., 28.), "football": (105., 68.), "volleyball": (9., 18.)}


def _limits(sport):
    if not isinstance(sport, str) or sport not in SPORT_DIMENSIONS:
        raise ValueError("当前运动不支持场地校准。")
    return (100., 200.) if sport == "basketball" else (1., 1.)


def _football_lines(width, height):
    """Only pitch markings touch the ground. Do not project the goal frame."""
    mid = height / 2
    yield [(width / 2, 0), (width / 2, height)]
    yield [(width / 2 + 9.15 * math.cos(i * math.pi / 32), mid + 9.15 * math.sin(i * math.pi / 32))
           for i in range(65)]
    for end, direction in ((0, 1), (width, -1)):
        for depth in (16.5, 5.5):
            edge = depth + 3.66
            x = end + direction * depth
            yield [(end, mid - edge), (x, mid - edge), (x, mid + edge), (end, mid + edge)]
        angle = math.acos((16.5 - 11) / 9.15)
        yield [(end + direction * (11 + 9.15 * math.cos(i * angle / 16)),
                mid + 9.15 * math.sin(i * angle / 16)) for i in range(-16, 17)]
        for y, sign in ((0, 1), (height, -1)):
            yield [(end + direction * math.cos(i * math.pi / 24), y + sign * math.sin(i * math.pi / 24))
                   for i in range(13)]


def _court_lines(sport):
    """The same floor dimensions as assets/analytics-scene.js, here in metres."""
    width, height = SPORT_DIMENSIONS[sport]
    yield [(0, 0), (width, 0), (width, height), (0, height), (0, 0)]
    if sport == "football":
        yield from _football_lines(width, height)
        return
    if sport == "volleyball":
        # The centre line is on the floor, unlike the top of the net.
        for y in (height / 2 - 3, height / 2, height / 2 + 3):
            yield [(0, y), (width, y)]
        return
    yield [(0, 14), (15, 14)]
    yield [(7.5 + 1.8 * math.sin(i * math.pi / 32), 14 + 1.8 * math.cos(i * math.pi / 32))
           for i in range(65)]
    for end, direction in ((0, 1), (28, -1)):
        def local(offset, depth):
            return 7.5 + offset, end + direction * depth

        def arc(depth, radius, angle):
            return [local(radius * math.sin(angle * i / 24), depth + radius * math.cos(angle * i / 24))
                    for i in range(-24, 25)]

        yield [local(-2.45, 0), local(-2.45, 5.8), local(2.45, 5.8), local(2.45, 0)]
        yield arc(5.8, 1.8, math.pi / 2)
        yield [local(-6.6, 0), *arc(1.575, 6.75, math.asin(6.6 / 6.75)), local(6.6, 0)]
        yield [local(-1.3, 1.2), *arc(1.575, 1.3, math.pi / 2), local(1.3, 1.2)]


def _clip(a, b):
    # Clip homogeneous endpoints before division. The unobserved half of
    # a court may project beyond the image or even behind the camera.
    start, end = 0., 1.

    def planes(u, v, w):
        return w - 1e-8, u, v, w - u, w - v

    for p, q in zip(planes(*a), planes(*b)):
        if p < 0 and q < 0:
            return None
        if p < 0:
            start = max(start, p / (p - q))
        elif q < 0:
            end = min(end, p / (p - q))
        if start >= end:
            return None

    def endpoint(t):
        u, v, w = a + t * (b - a)
        return {"u": float(min(1., max(0., u / w))), "v": float(min(1., max(0., v / w)))}
    return endpoint(start), endpoint(end)


def _preview(inverse, sport, metres_per_unit):
    import numpy as np
    dx, dy = metres_per_unit
    for line in _court_lines(sport):
        projected = np.asarray([(x / dx, y / dy, 1) for x, y in line]) @ inverse.T
        points = []
        for a, b in zip(projected, projected[1:]):
            segment = _clip(a, b)
            if not segment:
                if points:
                    yield points
                    points = []
                continue
            first, last = segment
            if not points or math.hypot(*(points[-1][k] - first[k] for k in ('u', 'v'))) > 1e-8:
                if points:
                    yield points
                points = [first]
            points.append(last)
        if points:
            yield points


def _landmarks(pairs, sport="basketball"):
    xmax, ymax = _limits(sport)
    if not isinstance(pairs, list) or not 4 <= len(pairs) <= 24:
        raise ValueError("请选取 4 至 24 个分散的球场地标。")
    values = []
    for item in pairs:
        if not isinstance(item, dict):
            raise ValueError("地标需要原片位置与场地坐标。")
        point = {}
        for key, limit in (("u", 1), ("v", 1), ("x", xmax), ("y", ymax)):
            n = item.get(key)
            if type(n) not in (int, float) or not 0 <= n <= limit:
                raise ValueError("地标坐标超出原片或场地范围。")
            point[key] = float(n)
        values.append(point)
    return values


def _check_distribution(image, court):
    # A valid homography needs at least one corresponding set of four with
    # no three on a line. Extra points along the same line are then allowed.
    indices = range(len(image))
    for a, b in itertools.combinations(indices, 2):
        if math.dist(image[a], image[b]) < .002 or math.dist(court[a], court[b]) < .002:
            raise ValueError("地标位置重复或过近，请拉开间距。")

    def area(points, a, b, c):
        x, y = points[b] - points[a]
        u, v = points[c] - points[a]
        return abs(x * v - y * u)
    valid = {group for group in itertools.combinations(indices, 3)
             if min(area(image, *group), area(court, *group)) > .0004}
    if not any(all(triple in valid for triple in itertools.combinations(group, 3))
               for group in itertools.combinations(indices, 4)):
        raise ValueError("地标共线或过于集中，请重新选择分散的四个地标。")


def calibrate(pairs, sport="basketball"):
    """Fit all submitted correspondences. Never silently discard a user's click."""
    pairs = _landmarks(pairs, sport)
    import cv2
    import numpy as np

    image = np.array([(p["u"], p["v"]) for p in pairs], dtype=np.float64)
    court = np.array([(p["x"], p["y"]) for p in pairs], dtype=np.float64)
    limits = _limits(sport)
    metres_per_unit = np.asarray(SPORT_DIMENSIONS[sport]) / limits
    _check_distribution(image, court / limits)
    try:
        if len(pairs) == 4:
            matrix = cv2.getPerspectiveTransform(image.astype(np.float32), court.astype(np.float32))
        else:
            matrix, _ = cv2.findHomography(image, court, method=0)
        if matrix is None or not np.isfinite(matrix).all() or np.linalg.cond(matrix) > 1e7:
            raise ValueError("无法稳定校准，请扩大地标间距。")
        depth = image @ matrix[2, :2] + matrix[2, 2]
        if depth[0] < 0:
            matrix = -matrix
            depth = -depth
        if depth.min() <= depth.max() * .01:
            raise ValueError("地标对应顺序或透视关系不一致，请检查地标。")
        inverse = np.linalg.inv(matrix)
        if (court @ inverse[2, :2] + inverse[2, 2]).min() <= 0:
            raise ValueError("地标透视方向不一致，请核对对应关系。")
        fit = cv2.perspectiveTransform(image[None], matrix)[0]
        residual = np.linalg.norm((fit - court) * metres_per_unit, axis=1)
        back = cv2.perspectiveTransform(court[None], inverse)[0]
        offset = np.linalg.norm(back - image, axis=1)
        if (not np.isfinite(residual).all() or not np.isfinite(offset).all()
                or residual.mean() > .45 or residual.max() > 1.0 or offset.max() > .06):
            raise ValueError("地标拟合误差过大，请检查点位和对应的球场地标。")
    except (cv2.error, np.linalg.LinAlgError) as exc:
        raise ValueError("无法解算球场投影，请检查地标。") from exc
    # A four-point residual is normally zero. It is not independent accuracy.
    return {"pairs": pairs, "matrix": matrix.tolist(), "lines": list(_preview(inverse, sport, metres_per_unit)),
            "errorM": float(residual.mean())}


def project(matrix, u, v, sport="basketball"):
    """Return an in-court ground point, or None. Do not clip outside detections to a sideline."""
    xmax, ymax = _limits(sport)
    if u is None or v is None or not (0 <= u <= 1 and 0 <= v <= 1):
        return None
    a, b, c = matrix
    w = c[0] * u + c[1] * v + c[2]
    if not math.isfinite(w) or w <= 1e-8:
        return None
    x = (a[0] * u + a[1] * v + a[2]) / w
    y = (b[0] * u + b[1] * v + b[2]) / w
    # Allow floating-point noise at an exactly calibrated corner only.
    epsilon = 1e-4 if sport == "basketball" else 1e-6
    if not (-epsilon <= x <= xmax + epsilon and -epsilon <= y <= ymax + epsilon):
        return None
    return float(min(xmax, max(0., x))), float(min(ymax, max(0., y)))


class CameraGuard:
    """Stop permanently on a scene change or distributed camera motion.

    Compare both the first view and the previous view. A single moving athlete
    is poor evidence of camera motion, so require support across the image.
    """
    def __init__(self):
        self.first = self.previous = self.shape = self.reason = None

    @staticmethod
    def _features(gray):
        import cv2
        return cv2.goodFeaturesToTrack(gray, maxCorners=240, qualityLevel=.01,
                                       minDistance=max(5, min(gray.shape) / 32), blockSize=5)

    @staticmethod
    def _lost_texture(old, gray, corners):
        """Catch cuts to similar-coloured scenes for which no global motion fits."""
        import cv2
        import numpy as np
        h, w = gray.shape
        sparse = len(corners) < 8
        if sparse:
            # A lone moving player can account for a small cluster of corners.
            # Require a court-sized spread before acting on so few features.
            spread = np.ptp(corners[:, 0], axis=0) / [w, h]
            if min(spread) < .18 or max(spread) < .45:
                return False
        regions = {}
        for x, y in np.rint(corners[:, 0]).astype(int):
            if not (6 <= y < h - 6 and 6 <= x < w - 6):
                continue
            votes = regions.setdefault((4 * x // w, 3 * y // h), [])
            if len(votes) >= 5:
                continue
            match = cv2.matchTemplate(gray[y-6:y+7, x-6:x+7], old[y-4:y+5, x-4:x+5],
                                      cv2.TM_CCOEFF_NORMED)
            # A straight edge left at an old pitch corner can still correlate
            # with one of its arms. Require a stronger match on sparse frames.
            votes.append(match.max() < (.75 if sparse else .58))
        return (len(regions) >= (4 if sparse else 6)
                and sum(np.mean(v) >= .6 for v in regions.values()) >= .70 * len(regions))

    @staticmethod
    def _change(reference, gray, color):
        import cv2
        import numpy as np
        old, colors, corners = reference
        # The colour test also covers cuts between visually flat shots when
        # there are no usable features, including cuts to black or white.
        diff = cv2.absdiff(colors, color).max(axis=2)
        if np.mean(diff > 35) > .60:
            return "检测到画面切换，请从新镜头重新校准。"
        if np.array_equal(old, gray):
            return None
        lost = "原镜头地标已丢失，请检查切镜并重新校准。"
        if corners is None or len(corners) < 4:
            return lost if np.mean(cv2.absdiff(gray, old) > 18) > .35 else None
        # Four widely separated intersections can be all that is visible on a
        # plain pitch. A translated white line changes very little of the frame.
        minimum = 4 if len(corners) < 8 else 6
        h, w = gray.shape
        new, status, error = cv2.calcOpticalFlowPyrLK(old, gray, corners, None, winSize=(19, 19), maxLevel=3)
        keep = (status[:, 0] == 1) & (error[:, 0] < 16)
        src, dst = corners[keep, 0], new[keep, 0]
        if len(src) < max(minimum, .17 * len(corners)):
            if np.mean(diff > 15) > .30 or CameraGuard._lost_texture(old, gray, corners):
                return lost
            return None
        # Stationary features anywhere across the court vote against a pan.
        moved = np.linalg.norm(dst - src, axis=1)
        stationary = src[moved < 1.25]
        if len(stationary) > .5 * len(src):
            return None
        if len(stationary) >= max(12, .12 * len(src)):
            occupied = {(int(4*x/w), int(3*y/h)) for x, y in stationary}
            if len(occupied) >= 6 and min(np.ptp(stationary, axis=0) / [w, h]) > .6:
                return None
        model, mask = cv2.estimateAffinePartial2D(src, dst, ransacReprojThreshold=1.4, maxIters=300)
        inliers = src[mask[:, 0] != 0] if model is not None else []
        if len(inliers) < max(minimum, .45 * len(src)):
            return lost if CameraGuard._lost_texture(old, gray, corners) else None
        spread = np.ptp(inliers, axis=0) / [w, h]
        if max(spread) < .45 or min(spread) < .18:
            return None
        probes = np.array([[0, 0], [w, 0], [0, h], [w, h], [w/2, h/2]])
        delta = probes @ model[:, :2].T + model[:, 2] - probes
        if np.median(np.linalg.norm(delta, axis=1)) > max(1.7, .006 * max(w, h)):
            return "检测到机位移动或变焦，请重新校准。"
        return None

    def update(self, frame):
        import cv2
        import numpy as np
        if self.reason:
            return self.reason
        if (not isinstance(frame, np.ndarray) or frame.ndim != 3 or frame.shape[2] != 3
                or frame.dtype != np.uint8 or min(frame.shape[:2]) < 16):
            self.reason = "录像帧不可用，已停止跟踪。"
        elif self.shape is not None and self.shape != frame.shape:
            self.reason = "画面尺寸已变更，请重新校准。"
        if self.reason:
            return self.reason
        self.shape = frame.shape
        h, w = frame.shape[:2]
        ratio = min(1., 448 / max(h, w))
        small = cv2.resize(frame, (round(w * ratio), round(h * ratio)), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        color = cv2.resize(small, (64, 36), interpolation=cv2.INTER_AREA)
        if self.first is not None:
            self.reason = self._change(self.first, gray, color)
            if not self.reason and self.previous is not self.first:
                self.reason = self._change(self.previous, gray, color)
            if self.reason:
                return self.reason
        self.previous = (gray, color, self._features(gray))
        if self.first is None:
            self.first = self.previous
        return None
