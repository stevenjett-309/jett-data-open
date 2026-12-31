"""Local detector adapter for OpenCV Zoo's NanoDet-m-plus-1.5x_416 (2022nov).

Model and tensor conventions:
https://huggingface.co/opencv/object_detection_nanodet
https://github.com/opencv/opencv_zoo/tree/main/models/object_detection_nanodet

The caller supplies a verified model file. No downloads, environment changes,
or optional imports on the normal recording path. "player" means a candidate
person, not an identified participant. A ball detection has no implied height.
"""
from __future__ import annotations

import platform
import sys
from pathlib import Path

_SIZE = 416
_CPU = "CPUExecutionProvider"
_CORE_ML = "CoreMLExecutionProvider"
_DML = "DmlExecutionProvider"
_CV = "OpenCV CPU"
# COCO indices and minimum scores passed to the association stage.
_OBJECTS = {0: ("player", .15), 32: ("ball", .30)}
# Input maps have 52, 26 and 13 cells per side. Some exports include a fourth head.
_STRIDES = {52**2: 8, 26**2: 16, 13**2: 32, 7**2: 64, 6**2: 64}


def _tiles(width, height, preset, sport="basketball"):
    """Tile only on integer pixel boundaries. Overlap protects feet at seams."""
    def halves(n):
        margin = round(n * .62)
        return ((0, margin), (n - margin, n))

    def field_tiles(long_side, short_side):
        # Near-square crops use the detector's square input efficiently. Keep
        # enough overlap on both axes to see whole bodies at crop boundaries.
        count, ratio = (4, .33) if sport == "football" else (3, .40)
        span = max(1, round(long_side * ratio))
        depth = min(short_side, max(span, round(short_side * .58)))
        starts = (round(i * (long_side - span) / (count-1)) for i in range(count))
        across = [(i, i + span) for i in dict.fromkeys(starts)]
        down = [(0, depth)]
        if depth < short_side:
            down.append((short_side-depth, short_side))
        return across, down

    if preset in ("low", "high"):
        yield 0, 0, width, height
    if preset == "low":
        return
    xs = halves(width) if preset == "high" or width >= height else ((0, width),)
    ys = halves(height) if preset == "high" or width < height else ((0, height),)
    if sport in ("football", "volleyball") and preset == "high":
        if width >= height:
            xs, ys = field_tiles(width, height)
        else:
            ys, xs = field_tiles(height, width)
    for a, b in xs:
        for c, d in ys:
            yield a, c, b, d


def _input(crop, cv2):
    """Fit without stretching. Return exact scales including rounding and pads."""
    import numpy as np

    h, w = crop.shape[:2]
    scale = _SIZE / max(h, w)
    fit_w, fit_h = max(1, round(w * scale)), max(1, round(h * scale))
    dx, dy = (_SIZE - fit_w) // 2, (_SIZE - fit_h) // 2
    pixels = cv2.resize(crop, (fit_w, fit_h), interpolation=cv2.INTER_AREA)
    # The OpenCV Zoo Python demo converts the BGR frame to RGB before normalization.
    image = np.zeros((_SIZE, _SIZE, 3), dtype=np.float32)
    image[dy:dy + fit_h, dx:dx + fit_w] = pixels[:, :, ::-1]
    image -= np.array([103.53, 116.28, 123.675], dtype=np.float32)
    image /= np.array([57.375, 57.12, 58.395], dtype=np.float32)
    return np.ascontiguousarray(image.transpose(2, 0, 1)[None]), (dx, dy, fit_w, fit_h)


def _heads(outputs):
    """Pair boxes and scores by shape; DNN and ORT can order outputs differently."""
    heads = {}
    for array in outputs:
        if array.ndim == 3 and array.shape[0] == 1:
            array = array[0]
        if array.ndim != 2 or array.shape[0] not in _STRIDES or array.shape[1] not in (80, 32):
            raise ValueError("模型输出与 NanoDet 416 不匹配。")
        stride = _STRIDES[array.shape[0]]
        pair = heads.setdefault(stride, {})
        if array.shape[1] in pair:
            raise ValueError("检测模型的输出层重复。")
        pair[array.shape[1]] = array
    if not {8, 16, 32} <= heads.keys() or any(len(pair) != 2 for pair in heads.values()):
        raise ValueError("检测模型缺少分类或定位输出。")
    return heads


def _decode(outputs, fitted, tile, size, *, ball_minimum=.30):
    """Decode distance distributions only at person / ball candidate cells."""
    import numpy as np

    dx, dy, fit_w, fit_h = fitted
    x0, y0, x1, y1 = tile
    width, height = size
    for stride, pair in _heads(outputs).items():
        scores = pair[80]
        rows = np.flatnonzero((scores[:, 0] >= _OBJECTS[0][1]) | (scores[:, 32] >= ball_minimum))
        if not rows.size:
            continue
        labels = scores[rows].argmax(axis=1)
        probs = scores[rows, labels]
        logits = pair[32][rows].astype(np.float32).reshape(-1, 4, 8)
        if not np.isfinite(logits).all() or not np.isfinite(probs).all():
            raise ValueError("检测模型出现无效数值。")
        weights = np.exp(logits - logits.max(axis=2, keepdims=True))
        distances = stride * (weights @ np.arange(8, dtype=np.float32)) / weights.sum(axis=2)
        side = round(len(scores) ** .5)
        cy, cx = np.divmod(rows, side)
        centers = np.column_stack((cx, cy, cx, cy)) * stride + (stride - 1) * .5
        corners = centers + distances * [-1, -1, 1, 1]
        corners[:, ::2] = x0 + (corners[:, ::2] - dx) * ((x1 - x0) / fit_w)
        corners[:, 1::2] = y0 + (corners[:, 1::2] - dy) * ((y1 - y0) / fit_h)
        for label, probability, (l, t, r, b) in zip(labels, probs, corners):
            if label not in _OBJECTS:
                continue
            kind, minimum = _OBJECTS[label]
            if kind == "ball":
                minimum = ball_minimum
            if not minimum <= probability <= 1:
                continue
            # A crop boundary is not a person's foot. Prefer the overlapping view.
            if ((x0 and l <= x0 + 1) or (x1 < width and r >= x1 - 1)
                    or (y0 and t <= y0 + 1) or (y1 < height and b >= y1 - 1)):
                continue
            l, t, r, b = max(0, l), max(0, t), min(width, r), min(height, b)
            w, h = r - l, b - t
            if w < 2 or h < 2:
                continue
            if kind == "player" and (b >= height - 1 or h < 7 or w > 1.8 * h):
                continue
            if kind == "ball" and (max(w, h) > .12 * min(size) or not .5 <= w / h <= 2):
                continue
            box = [float(l / width), float(t / height), float(r / width), float(b / height)]
            yield kind, {"box": box, "score": float(probability)}


def _suppress(candidates, threshold, limit):
    """Greedy per-class suppression across all feature scales and overlapping tiles."""
    import numpy as np

    if not candidates:
        return []
    boxes = np.asarray([c["box"] for c in candidates])
    area = np.prod(boxes[:, 2:] - boxes[:, :2], axis=1)
    order = np.argsort([-c["score"] for c in candidates], kind="stable")
    kept = []
    while order.size and len(kept) < limit:
        first, rest = order[0], order[1:]
        kept.append(candidates[first])
        start = np.maximum(boxes[rest, :2], boxes[first, :2])
        end = np.minimum(boxes[rest, 2:], boxes[first, 2:])
        overlap = np.maximum(0, end - start).prod(axis=1)
        order = rest[overlap <= threshold * (area[rest] + area[first] - overlap)]
    return kept


def _distinct_players(people, height):
    """Resolve two crop artefacts left by ordinary IoU suppression.

    A cropped torso may end just above the internal image boundary. Prefer
    the complete view of the same body. A smaller nested view can also have
    low IoU despite agreeing in colour, foot height and horizontal centre.
    Never infer a new box or use this to join identities across frames.
    """
    def clipped(p):
        crop = p["tile"]
        a,t,b,f = p["box"]
        if crop[3] >= height or crop[3]-f*height > .01*(crop[3]-crop[1]):
            return False
        for q in people:
            if q["tile"][3] <= crop[3] or q["score"] < .36:
                continue
            l,top,r,bottom = q["box"]
            if (bottom-f > .12*(f-t) and abs(top-t) < .30*(f-t)
                    and abs(l+r-a-b) < .8*(b-a)):
                return True
        return False

    def nested(p,q):
        if q["score"] < .44:
            return False
        a,t,b,f = p["box"]
        l,top,r,bottom = q["box"]
        # In a single view two distant people often share most of a few
        # pixels. Require well-resolved bodies and stronger containment.
        same_view = p["tile"] == q["tile"]
        if same_view and min(f-t,bottom-top) < .12:
            return False
        if (abs(f-bottom) > .12*max(f-t,bottom-top)
                or abs(l+r-a-b) > .8*max(b-a,r-l)):
            return False
        overlap = max(0,min(b,r)-max(a,l))*max(0,min(f,bottom)-max(t,top))
        if overlap < (.85 if same_view else .75)*min((b-a)*(f-t),(r-l)*(bottom-top)):
            return False
        if "appearance" not in p or "appearance" not in q:
            return False
        return .5*sum(abs(x-y) for x,y in zip(p["appearance"],q["appearance"])) <= .45

    kept = []
    for p in people:  # _suppress already sorted by descending model score.
        if not clipped(p) and not any(nested(p,q) for q in kept):
            kept.append(p)
    for p in kept:
        del p["tile"]
    return kept


def _ball_colors(frame, balls):
    """A small central swatch for this shot only, never an image or a crop."""
    import numpy as np

    h, w = frame.shape[:2]
    for p in balls:
        l, t, r, b = p["box"]
        x, y = round((l+r)*.5*w), round((t+b)*.5*h)
        radius = max(1,round(min((r-l)*w,(b-t)*h)*.20))
        patch = frame[max(0,y-radius):y+radius, max(0,x-radius):x+radius]
        if patch.size:
            p["tone"] = np.median(patch, axis=(0,1)).astype(int).tolist()


def _jerseys(frame, people, cv2, balls=()):
    """Use a coarse, non-identifying colour distribution from the central shirt.

    Leave tiny or cropped torsos unlabelled. Neutral colours need a separate
    brightness axis so white and black jerseys don't share the same hue bin.
    """
    import numpy as np

    h, w = frame.shape[:2]
    exclude = [(int(l*w),int(t*h),int(r*w)+1,int(b*h)+1)
               for obj in balls if obj["score"] >= .30 for l,t,r,b in [obj["box"]]]
    for p in people:
        l, t, r, b = p["box"]
        if t <= .001 or (r-l)*w < 7 or (b-t)*h < 15:
            continue
        x0, x1 = round((l+.24*(r-l))*w), round((r-.24*(r-l))*w)
        y0, y1 = round((t+.22*(b-t))*h), round((t+.51*(b-t))*h)
        patch = frame[y0:y1, x0:x1]
        if patch.size < 48:
            continue
        hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
        hue, sat, value = cv2.split(hsv)
        # Twelve hue bins (red wraps around zero) + four neutral levels.
        index = np.where((sat < 53) | (value < 43), 12 + value//64, ((hue+7)//15) % 12)
        # Do not learn the colour of a ball held against the shirt.
        if exclude:
            keep = np.ones(index.shape, dtype=bool)
            for left,top,right,bottom in exclude:
                if left < x1 and right > x0 and top < y1 and bottom > y0:
                    keep[max(0,top-y0):bottom-y0,max(0,left-x0):right-x0] = False
            index = index[keep]
            if index.size < max(16,keep.size*.5):
                continue
        hist = np.bincount(index.ravel(), minlength=16)
        p["appearance"] = (hist/hist.sum()).round(4).tolist()


def _backends(ort, device):
    if ort is not None:
        try:
            available = ort.get_available_providers()
        except Exception:
            available = ()
        if device == "auto":
            if sys.platform == "darwin" and platform.machine() == "arm64" and _CORE_ML in available:
                yield _CORE_ML
            if sys.platform == "win32" and _DML in available:
                yield _DML
        if _CPU in available:
            yield _CPU
    yield _CV


class Detector:
    """One detector per worker. `provider` denotes the configured primary EP.

    Accelerator sessions can also execute unsupported nodes on CPU. They are
    rebuilt on CPU if initialization or a frame fails, then retried via OpenCV.
    """

    def __init__(self, path, preset="medium", device="auto", sport="basketball"):
        if preset not in ("low", "medium", "high") or device not in ("auto", "cpu"):
            raise ValueError("不支持的本地检测设置。")
        try:
            import cv2
        except (ImportError, OSError) as exc:
            raise ValueError("本地检测需要 OpenCV。") from exc
        try:
            import onnxruntime as ort
        except (ImportError, OSError, RuntimeError):
            ort = None
        self.preset = preset
        self.sport = sport
        self._cv2, self._ort = cv2, ort
        self._model = Path(path).read_bytes()
        self._choices = _backends(ort, device)
        self._start()

    def _start(self, error=None):
        for provider in self._choices:
            try:
                if provider == _CV:
                    import numpy as np
                    net = self._cv2.dnn.readNetFromONNX(np.frombuffer(self._model, np.uint8))
                    net.setPreferableBackend(self._cv2.dnn.DNN_BACKEND_OPENCV)
                    net.setPreferableTarget(self._cv2.dnn.DNN_TARGET_CPU)
                    self._engine = net
                    self.provider = _CV
                else:
                    ort = self._ort
                    options = ort.SessionOptions()
                    options.intra_op_num_threads = 2
                    options.inter_op_num_threads = 1
                    options.log_severity_level = 3
                    if provider == _DML:
                        options.enable_mem_pattern = False
                        options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
                    choices = [_CPU]
                    if provider == _CORE_ML:
                        # MLProgram (macOS 12+) lets the OS schedule supported
                        # operations. Initialization failures retry on pure CPU.
                        choices.insert(0, (_CORE_ML, {"ModelFormat": "MLProgram", "MLComputeUnits": "ALL"}))
                    elif provider == _DML:
                        choices.insert(0, _DML)
                    session = ort.InferenceSession(self._model, sess_options=options, providers=choices)
                    inputs = session.get_inputs()
                    if len(inputs) != 1:
                        raise ValueError("检测模型输入数量错误。")
                    self._engine, self._input_name = session, inputs[0].name
                    self.provider = session.get_providers()[0]
                return
            except Exception as exc:
                error = exc
        raise ValueError("无法运行本地检测，请检查 NanoDet 模型和视觉运行环境。") from error

    def _predict(self, blob):
        while True:
            try:
                if self.provider == _CV:
                    self._engine.setInput(blob)
                    return self._engine.forward(self._engine.getUnconnectedOutLayersNames())
                result = self._engine.run(None, {self._input_name: blob})
                self.provider = self._engine.get_providers()[0]
                return result
            except Exception as exc:
                self._start(exc)

    def detect(self, bgr_frame):
        import numpy as np

        if (not isinstance(bgr_frame, np.ndarray) or bgr_frame.dtype != np.uint8
                or bgr_frame.ndim != 3 or bgr_frame.shape[2] != 3 or min(bgr_frame.shape[:2]) < 2):
            raise ValueError("检测画面必须为 BGR 三通道图像。")
        height, width = bgr_frame.shape[:2]
        found = {"player": [], "ball": []}
        for tile in _tiles(width, height, self.preset, self.sport):
            left, top, right, bottom = tile
            blob, fitted = _input(bgr_frame[top:bottom, left:right], self._cv2)
            # Lower scores can corroborate temporal motion, never seed a ball alone.
            for key, candidate in _decode(self._predict(blob), fitted, tile, (width, height), ball_minimum=.14):
                if key == "player":
                    candidate["tile"] = tile
                found[key].append(candidate)
        players = _suppress(found["player"], .52, 96)
        balls = _suppress(found["ball"], .4, 12)
        _ball_colors(bgr_frame, balls)
        _jerseys(bgr_frame, players, self._cv2, balls)
        return {"player": _distinct_players(players,height), "ball": balls}
