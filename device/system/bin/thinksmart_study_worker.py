#!/opt/thinksmart-addons/venv/bin/python -B
"""Isolated native ARM64 local CV worker (V2 Pro) for ThinkSmart study companion.

Reads newline-delimited JSON requests from stdin and writes JSON responses to stdout.
Auto-selects the best installed offline models under /opt/thinksmart-study-local/models:
  1. face_landmarker.task                 (MediaPipe 478pt 3D face + iris + 52 ARKit blendshapes + 4x4 matrix)
  2. pose_landmarker_full.task [or lite]  (MediaPipe 33pt upper-body + wrist posture)
  3. nanodet-plus-m_416.onnx [or effdet0] (NanoDet-Plus 416 ONNX / EfficientDet-Lite0: cell phone / book / laptop / person)
  4. enet_b0_8_va_mtl.onnx [or mbf]       (HSEmotion EfficientNet-B0 224 / MobileFaceNet 112: 8 emotions + Valence/Arousal)

V2 additions:
  - Personalized 3-second desk posture baseline calibration (`cmd: "calibrate"` + relative drift rules)
  - Lower-desk temporal micro-motion & wrist stability scoring
  - Desk-collapse eye-distance fusion (`too_close` when lying/deep slouching onto desk)
  - Severe head-tilt (`|roll| >= 24 deg`) & fatigue (`valence <= -0.10 & arousal <= -0.10`) detection + Hybrid VLM escalation
"""
from __future__ import annotations

import base64
import io
import json
import math
import os
import sys
import time
import types
from pathlib import Path

sys.dont_write_bytecode = True
os.environ.setdefault('OMP_NUM_THREADS', '2')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '2')
os.environ.setdefault('MALLOC_ARENA_MAX', '2')
os.environ.setdefault('GLOG_minloglevel', '3')
os.environ.setdefault('TF_CPP_MIN_LOG_LEVEL', '3')

SITE_DIR = Path(os.environ.get('STUDY_LOCAL_SITE_DIR', '/opt/thinksmart-study-local/site-packages'))
MODELS_DIR = Path(os.environ.get('STUDY_LOCAL_MODELS_DIR', '/opt/thinksmart-study-local/models'))
if SITE_DIR.is_dir() and str(SITE_DIR) not in sys.path:
    sys.path.insert(0, str(SITE_DIR))
if os.path.isdir('/usr/lib/python3/dist-packages') and '/usr/lib/python3/dist-packages' not in sys.path:
    sys.path.append('/usr/lib/python3/dist-packages')

for _stub in ('cv2', 'matplotlib', 'matplotlib.pyplot', 'sounddevice'):
    if _stub not in sys.modules:
        sys.modules[_stub] = types.ModuleType(_stub)

import numpy as np
from PIL import Image

EMOTION_LABELS = (
    ('anger', '烦躁'),
    ('contempt', '不耐烦'),
    ('disgust', '抗拒'),
    ('fear', '紧张'),
    ('happiness', '开心'),
    ('neutral', '平静'),
    ('sadness', '低落'),
    ('surprise', '惊讶'),
)
_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32).reshape(1, 1, 3)
_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32).reshape(1, 1, 3)

# NanoDet-Plus BGR ImageNet normalization & watched COCO-80 class IDs
_ND_MEAN = np.array([103.53, 116.28, 123.675], dtype=np.float32).reshape(1, 1, 3)
_ND_STD = np.array([57.375, 57.12, 58.395], dtype=np.float32).reshape(1, 1, 3)
_COCO_WATCH = {0: 'person', 63: 'laptop', 67: 'cell phone', 73: 'book'}


def _rotation_matrix_to_euler_deg(mat4) -> tuple[float, float, float]:
    """Convert MediaPipe 4x4 facial transformation matrix to (pitch, yaw, roll) in degrees."""
    m = np.asarray(mat4, dtype=np.float64)
    if m.shape != (4, 4):
        return 0.0, 0.0, 0.0
    r = m[:3, :3]
    sy = math.sqrt(r[0, 0] * r[0, 0] + r[1, 0] * r[1, 0])
    if sy > 1e-6:
        pitch = math.degrees(math.atan2(r[2, 1], r[2, 2]))
        yaw = math.degrees(math.atan2(-r[2, 0], sy))
        roll = math.degrees(math.atan2(r[1, 0], r[0, 0]))
    else:
        pitch = math.degrees(math.atan2(-r[1, 2], r[1, 1]))
        yaw = math.degrees(math.atan2(-r[2, 0], sy))
        roll = 0.0
    return pitch, yaw, roll


def _softmax(x: np.ndarray) -> np.ndarray:
    z = x - float(np.max(x))
    e = np.exp(z)
    s = float(np.sum(e))
    return e / s if s > 0 else np.full_like(e, 1.0 / max(1, len(e)))


def _decode_rgb(jpeg_b64: str, rot_deg: int, max_side: int = 640) -> np.ndarray:
    raw = base64.b64decode(jpeg_b64, validate=True)
    with Image.open(io.BytesIO(raw)) as im:
        try:
            w0, h0 = im.size
            if max(w0, h0) > max_side:
                sc0 = max_side / float(max(w0, h0))
                im.draft('RGB', (max(16, int(round(w0 * sc0))), max(16, int(round(h0 * sc0)))))
        except Exception:
            pass
        im = im.convert('RGB')
        w, h = im.size
        if max(w, h) > max_side:
            scale = max_side / float(max(w, h))
            im = im.resize((max(16, int(round(w * scale))), max(16, int(round(h * scale)))), Image.Resampling.BILINEAR)
        r = int(rot_deg or 0) % 360
        if r == 90:
            im = im.transpose(Image.Transpose.ROTATE_270)
        elif r == 180:
            im = im.transpose(Image.Transpose.ROTATE_180)
        elif r == 270:
            im = im.transpose(Image.Transpose.ROTATE_90)
        return np.ascontiguousarray(np.asarray(im, dtype=np.uint8))


def _desk_thumb_gray(rgb: np.ndarray) -> np.ndarray:
    """Downsample lower-desk ROI (y >= 45%) to 96x40 float grayscale for zero-cost motion diff."""
    h = rgb.shape[0]
    roi = rgb[int(h * 0.45):, :, :]
    im = Image.fromarray(roi).convert('L').resize((96, 40), Image.Resampling.BILINEAR)
    return np.asarray(im, dtype=np.float32)


def _compute_motion_score(thumbs: list[np.ndarray]) -> float | None:
    if len(thumbs) < 2:
        return None
    diffs = [float(np.mean(np.abs(thumbs[i] - thumbs[i - 1]))) for i in range(1, len(thumbs))]
    return round(float(np.mean(diffs)), 2)


class LocalVisionPipeline:
    def __init__(self, models_dir: Path, enable_emotion: bool = True):
        import mediapipe as mp
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision as mp_vision
        try:
            import onnxruntime as ort
        except ImportError:
            ort = None

        self.mp = mp
        self._ort = ort
        self.models_dir = Path(models_dir)
        face_p = self.models_dir / 'face_landmarker.task'
        pose_p = self.models_dir / 'pose_landmarker_full.task'
        pose_variant = 'full'
        if not pose_p.is_file():
            pose_p = self.models_dir / 'pose_landmarker_lite.task'
            pose_variant = 'lite'

        nanodet_p = self.models_dir / 'nanodet-plus-m_416.onnx'
        effdet_p = self.models_dir / 'efficientdet_lite0.tflite'
        self._enet_p = self.models_dir / 'enet_b0_8_va_mtl.onnx'
        self._mbf_p = self.models_dir / 'mbf_va_mtl.onnx'

        self.face_det = mp_vision.FaceLandmarker.create_from_options(
            mp_vision.FaceLandmarkerOptions(
                base_options=mp_python.BaseOptions(model_asset_path=str(face_p)),
                running_mode=mp_vision.RunningMode.IMAGE,
                num_faces=1,
                min_face_detection_confidence=0.30,
                min_face_presence_confidence=0.30,
                output_face_blendshapes=True,
                output_facial_transformation_matrixes=True,
            )
        )
        self.pose_det = mp_vision.PoseLandmarker.create_from_options(
            mp_vision.PoseLandmarkerOptions(
                base_options=mp_python.BaseOptions(model_asset_path=str(pose_p)),
                running_mode=mp_vision.RunningMode.IMAGE,
                num_poses=1,
                min_pose_detection_confidence=0.30,
                min_pose_presence_confidence=0.30,
            )
        )

        self._ort_so = None
        if ort is not None:
            so = ort.SessionOptions()
            so.intra_op_num_threads = 2
            so.inter_op_num_threads = 1
            so.log_severity_level = 3
            so.enable_cpu_mem_arena = False
            so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            self._ort_so = so

        self.obj_mp = None
        self.obj_nd = None
        self.obj_nd_inp = ''
        self.obj_variant = ''
        if nanodet_p.is_file() and ort is not None and self._ort_so is not None:
            self.obj_nd = ort.InferenceSession(str(nanodet_p), sess_options=self._ort_so, providers=['CPUExecutionProvider'])
            self.obj_nd_inp = self.obj_nd.get_inputs()[0].name
            self.obj_variant = 'nanodet_m_416'
        elif effdet_p.is_file():
            self.obj_mp = mp_vision.ObjectDetector.create_from_options(
                mp_vision.ObjectDetectorOptions(
                    base_options=mp_python.BaseOptions(model_asset_path=str(effdet_p)),
                    running_mode=mp_vision.RunningMode.IMAGE,
                    max_results=6,
                    score_threshold=0.33,
                )
            )
            self.obj_variant = 'efficientdet_lite0'

        self.emo_sess = None
        self.emo_inp = ''
        self.emo_size = 112
        self.emo_variant = ''
        self._emo_tried = False
        if enable_emotion:
            self._ensure_emotion_model()

        self.variants = {
            'face': 'face_landmarker',
            'pose': pose_variant,
            'object': self.obj_variant or None,
            'emotion': self.emo_variant or None,
        }

    def _ensure_emotion_model(self) -> bool:
        if self.emo_sess is not None:
            return True
        if self._emo_tried or self._ort is None or self._ort_so is None:
            return False
        self._emo_tried = True
        try:
            if self._enet_p.is_file():
                self.emo_sess = self._ort.InferenceSession(str(self._enet_p), sess_options=self._ort_so, providers=['CPUExecutionProvider'])
                self.emo_inp = self.emo_sess.get_inputs()[0].name
                self.emo_size = 224
                self.emo_variant = 'enet_b0_224'
            elif self._mbf_p.is_file():
                self.emo_sess = self._ort.InferenceSession(str(self._mbf_p), sess_options=self._ort_so, providers=['CPUExecutionProvider'])
                self.emo_inp = self.emo_sess.get_inputs()[0].name
                self.emo_size = 112
                self.emo_variant = 'mbf_112'
        except Exception:
            self.emo_sess = None
            self.emo_variant = ''
        if hasattr(self, 'variants'):
            self.variants['emotion'] = self.emo_variant or None
        return self.emo_sess is not None

    def _run_nanodet(self, rgb: np.ndarray) -> dict[str, float]:
        # Letterbox-pad to 416x416 preserving aspect ratio (avoids 1.78x distortion on 16:9 / 9:16 frames)
        h, w, _ = rgb.shape
        scale = 416.0 / float(max(1, max(w, h)))
        nw = max(1, min(416, int(round(w * scale))))
        nh = max(1, min(416, int(round(h * scale))))
        resized = Image.fromarray(rgb).resize((nw, nh), Image.Resampling.BILINEAR)
        canvas = Image.new('RGB', (416, 416), (114, 114, 114))
        canvas.paste(resized, ((416 - nw) // 2, (416 - nh) // 2))
        bgr = np.asarray(canvas, dtype=np.float32)[:, :, ::-1]
        inp = np.ascontiguousarray(np.transpose((bgr - _ND_MEAN) / _ND_STD, (2, 0, 1))[None, ...], dtype=np.float32)
        out = self.obj_nd.run(None, {self.obj_nd_inp: inp})[0][0]
        cls_scores = out[:, :80]
        if float(cls_scores.max()) > 1.01 or float(cls_scores.min()) < -0.01:
            cls_scores = 1.0 / (1.0 + np.exp(-np.clip(cls_scores, -20.0, 20.0)))
        best = {}
        for cid, cname in _COCO_WATCH.items():
            sc = float(cls_scores[:, cid].max())
            if sc >= 0.30:
                best[cname] = round(sc, 3)
        return best

    def _run_emotion(self, rgb: np.ndarray, bbox_norm: tuple[float, float, float, float]) -> dict | None:
        if self.emo_sess is None:
            return None
        h, w, _ = rgb.shape
        x0, y0, x1, y1 = bbox_norm
        bw, bh = max(0.05, x1 - x0), max(0.05, y1 - y0)
        pad_x, pad_y = bw * 0.16, bh * 0.18
        px0 = max(0, int((x0 - pad_x) * w))
        py0 = max(0, int((y0 - pad_y) * h))
        px1 = min(w, int((x1 + pad_x) * w))
        py1 = min(h, int((y1 + pad_y) * h))
        if (px1 - px0) < 28 or (py1 - py0) < 28:
            return None
        sz = self.emo_size
        crop = Image.fromarray(rgb[py0:py1, px0:px1]).resize((sz, sz), Image.Resampling.BILINEAR)
        arr = (np.asarray(crop, dtype=np.float32) / 255.0 - _MEAN) / _STD
        chw = np.transpose(arr, (2, 0, 1))[None, ...]
        out = self.emo_sess.run(None, {self.emo_inp: chw})[0][0]
        probs = _softmax(out[:8])
        top_i = int(np.argmax(probs))
        emo_en, emo_cn = EMOTION_LABELS[top_i]
        val = float(max(-1.0, min(1.0, out[8]))) if len(out) > 8 else 0.0
        aro = float(max(-1.0, min(1.0, out[9]))) if len(out) > 9 else 0.0
        return {
            'emotion': emo_en,
            'emotion_cn': emo_cn,
            'emotion_prob': round(float(probs[top_i]), 3),
            'valence': round(val, 3),
            'arousal': round(aro, 3),
        }

    def analyze_frame(self, rgb: np.ndarray, run_emotion: bool = True, run_object: bool = True) -> dict:
        h, w, _ = rgb.shape
        mp_img = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=rgb)
        out = {
            'face': False,
            'pose': False,
            'person_obj': False,
            'phone_score': 0.0,
            'book_score': 0.0,
            'laptop_score': 0.0,
            'pitch': None,
            'yaw': None,
            'roll': None,
            'dist_cm': None,
            'face_h_ratio': None,
            'blink': None,
            'yawn': None,
            'gaze_away': None,
            'shoulder_tilt_deg': None,
            'nose_shoulder_ratio': None,
            'shoulder_width': None,
            'nose_y': None,
            'wrists': None,
            'emo': None,
        }

        # 1) FaceLandmarker: 478pt + iris + 52 blendshapes + 4x4 matrix
        f_res = self.face_det.detect(mp_img)
        if f_res.face_landmarks:
            lms = f_res.face_landmarks[0]
            out['face'] = True
            xs = [p.x for p in lms]
            ys = [p.y for p in lms]
            fx0, fx1 = max(0.0, min(xs)), min(1.0, max(xs))
            fy0, fy1 = max(0.0, min(ys)), min(1.0, max(ys))
            face_h = max(0.0, fy1 - fy0)
            # Orientation-invariant face height ratio (equals normalized height in landscape, invariant in portrait)
            out['face_h_ratio'] = round(face_h * float(h) / max(1.0, float(min(w, h))), 3)

            iris_dists = []
            if len(lms) >= 478:
                f_px = 0.87 * float(max(w, h))
                for idx_a, idx_b in ((469, 471), (470, 472), (474, 476), (475, 477)):
                    dx = (lms[idx_a].x - lms[idx_b].x) * w
                    dy = (lms[idx_a].y - lms[idx_b].y) * h
                    dia_px = math.hypot(dx, dy)
                    if dia_px >= 3.5:
                        iris_dists.append(f_px * 1.17 / dia_px)
            tz_cm = None
            if f_res.facial_transformation_matrixes:
                mat = np.asarray(f_res.facial_transformation_matrixes[0], dtype=np.float64)
                pitch, yaw, roll = _rotation_matrix_to_euler_deg(mat)
                out['pitch'] = round(pitch, 1)
                out['yaw'] = round(yaw, 1)
                out['roll'] = round(roll, 1)
                if mat.shape == (4, 4) and abs(float(mat[2, 3])) > 5.0:
                    tz_cm = abs(float(mat[2, 3]))
            if iris_dists:
                med_iris = float(np.median(iris_dists))
                out['dist_cm'] = round((med_iris * 0.65 + tz_cm * 0.35) if tz_cm else med_iris, 1)
            elif tz_cm:
                out['dist_cm'] = round(tz_cm, 1)

            if f_res.face_blendshapes:
                bs = {c.category_name: float(c.score) for c in f_res.face_blendshapes[0]}
                bl = 0.5 * (bs.get('eyeBlinkLeft', 0.0) + bs.get('eyeBlinkRight', 0.0))
                out['blink'] = round(bl, 3)
                out['yawn'] = round(bs.get('jawOpen', 0.0), 3)
                g_left = max(bs.get('eyeLookOutLeft', 0.0), bs.get('eyeLookInRight', 0.0))
                g_right = max(bs.get('eyeLookOutRight', 0.0), bs.get('eyeLookInLeft', 0.0))
                out['gaze_away'] = round(max(g_left, g_right), 3)

            if run_emotion and self._ensure_emotion_model():
                yaw_abs = abs(out['yaw']) if out['yaw'] is not None else 0.0
                if (out['face_h_ratio'] or 0.0) >= 0.09 and yaw_abs <= 45.0:
                    out['emo'] = self._run_emotion(rgb, (fx0, fy0, fx1, fy1))

        # 2) PoseLandmarker (Full preferred): 33pt upper-body + wrist geometry
        p_res = self.pose_det.detect(mp_img)
        if p_res.pose_landmarks:
            pl = p_res.pose_landmarks[0]
            if len(pl) >= 13:
                nose, ls, rs = pl[0], pl[11], pl[12]
                vis_ok = (getattr(ls, 'visibility', 1.0) >= 0.32 and getattr(rs, 'visibility', 1.0) >= 0.32)
                nose_vis = getattr(nose, 'visibility', 1.0) >= 0.28
                if vis_ok or nose_vis:
                    out['pose'] = True
                if nose_vis:
                    out['nose_y'] = round(float(nose.y), 3)
                elif len(pl) >= 9:
                    # Fallback head height from ears when child's nose is buried/occluded writing down
                    ear_ys = [float(pl[i].y) for i in (7, 8) if getattr(pl[i], 'visibility', 0.0) >= 0.28]
                    if ear_ys:
                        out['pose'] = True
                        out['nose_y'] = round(float(sum(ear_ys) / len(ear_ys)), 3)
                if vis_ok:
                    dx = (ls.x - rs.x) * w
                    dy = (ls.y - rs.y) * h
                    sw_px = math.hypot(dx, dy)
                    sw = sw_px / max(1.0, float(max(w, h)))
                    if abs(dx) > 12.0 and sw >= 0.08:
                        tilt = abs(math.degrees(math.atan2(dy, abs(dx))))
                        out['shoulder_tilt_deg'] = round(tilt, 1)
                        out['shoulder_width'] = round(sw, 3)
                        if out['nose_y'] is not None:
                            sh_mid_y = 0.5 * (ls.y + rs.y)
                            ns_px = (sh_mid_y - out['nose_y']) * h
                            # Scale pixel ratio by 16:9 reference so portrait and landscape yield identical values
                            out['nose_shoulder_ratio'] = round((ns_px / max(12.0, sw_px)) * (16.0 / 9.0), 3)
            if len(pl) >= 17:
                wr = {}
                for side, idx_w in (('L', 15), ('R', 16)):
                    if getattr(pl[idx_w], 'visibility', 0.0) >= 0.40:
                        wr[side] = (round(float(pl[idx_w].x), 3), round(float(pl[idx_w].y), 3))
                if wr:
                    out['wrists'] = wr

        # 3) ObjectDetector (NanoDet-Plus-m 416 preferred, EfficientDet-Lite0 fallback)
        if run_object and self.obj_nd is not None:
            objs = self._run_nanodet(rgb)
            out['phone_score'] = objs.get('cell phone', 0.0)
            out['book_score'] = objs.get('book', 0.0)
            out['laptop_score'] = objs.get('laptop', 0.0)
            if objs.get('person', 0.0) >= 0.45:
                out['person_obj'] = True
        elif run_object and self.obj_mp is not None:
            o_res = self.obj_mp.detect(mp_img)
            for det in (o_res.detections or []):
                for cat in (det.categories or []):
                    name = (cat.category_name or '').strip().lower()
                    sc = float(cat.score or 0.0)
                    if name == 'cell phone' and sc > out['phone_score']:
                        out['phone_score'] = round(sc, 3)
                    elif name == 'book' and sc > out['book_score']:
                        out['book_score'] = round(sc, 3)
                    elif name == 'laptop' and sc > out['laptop_score']:
                        out['laptop_score'] = round(sc, 3)
                    elif name == 'person' and sc >= 0.48:
                        out['person_obj'] = True
        return out

    def analyze_burst(
        self,
        frames_b64: list[str],
        rot_deg: int = 0,
        *,
        run_emotion: bool = True,
        baseline: dict | None = None,
        low_light: bool = False,
    ) -> dict:
        t0 = time.monotonic()
        per_frame = []
        thumbs = []
        emo_target = len(frames_b64) // 2
        for idx, b64 in enumerate(frames_b64):
            rgb = _decode_rgb(b64, rot_deg)
            thumbs.append(_desk_thumb_gray(rgb))
            per_frame.append(self.analyze_frame(rgb, run_emotion=(run_emotion and idx == emo_target)))
            if run_emotion and idx == emo_target and per_frame[-1]['emo'] is None and idx + 1 < len(frames_b64):
                emo_target = idx + 1
        motion = _compute_motion_score(thumbs)
        res = aggregate_burst(per_frame, baseline=baseline, motion_score=motion, low_light=low_light, rot_deg=rot_deg)
        res['ms'] = int(round((time.monotonic() - t0) * 1000))
        res['frames'] = len(frames_b64)
        res['rot'] = int(rot_deg or 0) % 360
        return res

    def calibrate_burst(self, frames_b64: list[str], rot_deg: int = 0) -> dict:
        t0 = time.monotonic()
        per_frame = []
        for b64 in frames_b64:
            rgb = _decode_rgb(b64, rot_deg)
            per_frame.append(self.analyze_frame(rgb, run_emotion=False, run_object=False))
        cal = compute_baseline(per_frame)
        cal['ms'] = int(round((time.monotonic() - t0) * 1000))
        cal['frames'] = len(frames_b64)
        cal['rot'] = int(rot_deg or 0) % 360
        cal['ns_v'] = 2
        return cal


def compute_baseline(per_frame: list[dict]) -> dict:
    """Compute a personalized desk-posture baseline from an upright calibration burst."""
    valid = [f for f in per_frame if f.get('face') or f.get('pose')]
    if len(valid) < max(1, (len(per_frame) + 1) // 2):
        raise ValueError('未清楚检测到人脸和双肩，请让孩子端正坐在书桌前后再校准')

    def _med(key):
        vals = [float(f[key]) for f in valid if f.get(key) is not None]
        return round(float(np.median(vals)), 3) if vals else None

    b = {
        'calibrated_at': int(time.time()),
        'dist_cm': _med('dist_cm'),
        'face_h_ratio': _med('face_h_ratio'),
        'pitch': _med('pitch'),
        'yaw': _med('yaw'),
        'roll': _med('roll'),
        'nose_shoulder': _med('nose_shoulder_ratio'),
        'shoulder_tilt': _med('shoulder_tilt_deg'),
        'shoulder_width': _med('shoulder_width'),
        'nose_y': _med('nose_y'),
    }
    if b['dist_cm'] is None and b['nose_shoulder'] is None and b['face_h_ratio'] is None:
        raise ValueError('画面角度过偏，未能提取有效坐姿基线，请调整位置后重试')
    return {k: v for k, v in b.items() if v is not None}


def _valid_num(d: dict | None, key: str, lo: float, hi: float) -> float | None:
    if not isinstance(d, dict):
        return None
    v = d.get(key)
    if type(v) in (int, float) and math.isfinite(v) and lo <= float(v) <= hi:
        return float(v)
    return None


def aggregate_burst(
    per_frame: list[dict],
    *,
    baseline: dict | None = None,
    motion_score: float | None = None,
    low_light: bool = False,
    rot_deg: int | None = None,
) -> dict:
    """Aggregate multi-frame local CV metrics into the canonical ThinkSmart study schema.

    Supports both universal desk-homework heuristics and relative-drift rules against a
    personalized 3-second desk posture baseline (`baseline`).
    """
    n = len(per_frame)
    if n == 0:
        return {
            'present': False, 'posture': 'unknown', 'too_close': False,
            'activity': 'absent', 'focused': False, 'note': '未采集到画面',
            'needs_vlm': False, 'vlm_reason': '', 'metrics': {},
        }
    maj = max(1, (n + 1) // 2) if n <= 2 else max(2, (n * 2 + 2) // 3)

    present_frames = [f for f in per_frame if f.get('face') or f.get('pose') or f.get('person_obj')]
    if len(present_frames) < max(1, (n + 1) // 2):
        return {
            'present': False, 'posture': 'unknown', 'too_close': False,
            'activity': 'absent', 'focused': False, 'note': '书桌前没有人',
            'needs_vlm': False, 'vlm_reason': '',
            'metrics': {'present_frames': len(present_frames), 'total_frames': n},
        }

    # Optional personalized baseline values (guard against cross-orientation or pre-v2 portrait mismatch)
    eff_base = baseline if isinstance(baseline, dict) else None
    if eff_base is not None and rot_deg is not None:
        cur_orient = (int(rot_deg) % 360) % 180
        raw_ns_v = eff_base.get('ns_v')
        if isinstance(raw_ns_v, bool):
            b_ns_v = 1
        else:
            try:
                b_ns_v = int(raw_ns_v) if raw_ns_v is not None else 1
            except (TypeError, ValueError):
                b_ns_v = 1
        b_rot = eff_base.get('rot')
        b_orient = None
        if b_rot is not None and not isinstance(b_rot, bool):
            try:
                b_orient = (int(b_rot) % 360) % 180
            except (TypeError, ValueError):
                b_orient = None
        if b_orient is not None and b_orient != cur_orient and b_ns_v < 2:
            eff_base = None
        elif b_ns_v < 2 and (b_orient != 0 if b_orient is not None else cur_orient != 0):
            # Legacy v1 portrait baseline (with or without rot=90/270) used unscaled 9:16 nose_shoulder/face_h_ratio
            eff_base = dict(eff_base)
            eff_base.pop('nose_shoulder', None)
            eff_base.pop('face_h_ratio', None)
    b_dist = _valid_num(eff_base, 'dist_cm', 18.0, 140.0)
    b_fh = _valid_num(eff_base, 'face_h_ratio', 0.06, 0.70)
    b_yaw = _valid_num(eff_base, 'yaw', -55.0, 55.0)
    b_roll = _valid_num(eff_base, 'roll', -35.0, 35.0)
    b_ns = _valid_num(eff_base, 'nose_shoulder', 0.15, 1.50)
    b_tilt = _valid_num(eff_base, 'shoulder_tilt', 0.0, 25.0)
    using_baseline = any(x is not None for x in (b_dist, b_fh, b_yaw, b_ns))

    pitches = [f['pitch'] for f in present_frames if f.get('pitch') is not None]
    yaws = [f['yaw'] for f in present_frames if f.get('yaw') is not None]
    rolls = [f['roll'] for f in present_frames if f.get('roll') is not None]
    dists = [f['dist_cm'] for f in present_frames if f.get('dist_cm') is not None]
    face_hs = [f['face_h_ratio'] for f in present_frames if f.get('face_h_ratio') is not None]
    tilts = [f['shoulder_tilt_deg'] for f in present_frames if f.get('shoulder_tilt_deg') is not None]
    ns_ratios = [f['nose_shoulder_ratio'] for f in present_frames if f.get('nose_shoulder_ratio') is not None]
    phone_scores = [float(f.get('phone_score') or 0.0) for f in present_frames]
    book_seen = any(float(f.get('book_score') or 0.0) >= 0.34 for f in present_frames)
    emos = [f['emo'] for f in present_frames if isinstance(f.get('emo'), dict)]
    emo = emos[0] if emos else None

    med_pitch = round(float(np.median(pitches)), 1) if pitches else None
    med_yaw = round(float(np.median(yaws)), 1) if yaws else None
    med_roll = round(float(np.median(rolls)), 1) if rolls else None
    med_dist = round(float(np.median(dists)), 1) if dists else None
    med_fh = round(float(np.median(face_hs)), 3) if face_hs else None
    med_tilt = round(float(np.median(tilts)), 1) if tilts else None
    med_ns = round(float(np.median(ns_ratios)), 3) if ns_ratios else None
    max_phone = max(phone_scores) if phone_scores else 0.0

    # Head & wrist temporal stability (match same-side L->L / R->R wrists to avoid left/right swap spikes)
    head_jitter = None
    if len(yaws) >= 2:
        head_jitter = round(float(max(yaws) - min(yaws)) + (float(max(pitches) - min(pitches)) if len(pitches) >= 2 else 0.0), 1)
    side_disps = []
    for side in ('L', 'R'):
        pts_s = [f['wrists'][side] for f in present_frames if isinstance(f.get('wrists'), dict) and side in f['wrists']]
        if len(pts_s) >= 2:
            side_disps.append(max(math.hypot(pts_s[i][0] - pts_s[i - 1][0], pts_s[i][1] - pts_s[i - 1][1]) for i in range(1, len(pts_s))))
    if side_disps:
        wrist_disp = round(max(side_disps), 3)
    else:
        wrist_pts = [f['wrists'][0] for f in present_frames if isinstance(f.get('wrists'), list) and f['wrists']]
        wrist_disp = round(max(math.hypot(wrist_pts[i][0] - wrist_pts[i - 1][0], wrist_pts[i][1] - wrist_pts[i - 1][1]) for i in range(1, len(wrist_pts))), 3) if len(wrist_pts) >= 2 else None

    # 1) Phone detection
    phone_strong_cnt = sum(1 for s in phone_scores if s >= 0.48)
    phone_detected = (phone_strong_cnt >= maj) or (n == 1 and max_phone >= 0.58)
    phone_suspect = (max_phone >= 0.34) and not phone_detected

    # 2) Posture detection (baseline-relative when calibrated, universal desk thresholds otherwise)
    lie_ns_thr = max(0.06, min(0.11, b_ns * 0.28)) if b_ns is not None else 0.08
    slouch_ns_thr = max(0.15, min(0.28, b_ns * 0.56)) if b_ns is not None else 0.20
    roll_thr = 21.0 if b_roll is not None else 23.0
    tilt_thr = max(16.0, (b_tilt + 10.0) if b_tilt is not None else 17.0)

    def _eff_roll(v):
        return abs(v - b_roll) if b_roll is not None else abs(v)

    def _eff_yaw(v):
        return abs(v - b_yaw) if b_yaw is not None else abs(v)

    lying_cnt = sum(
        1 for f in present_frames
        if (f.get('nose_shoulder_ratio') is not None and f['nose_shoulder_ratio'] < lie_ns_thr)
        or (f.get('nose_y') is not None and f['nose_y'] > 0.80)
    )
    tilted_cnt = sum(
        1 for f in present_frames
        if (f.get('roll') is not None and _eff_roll(f['roll']) >= roll_thr)
        or (f.get('shoulder_tilt_deg') is not None and f['shoulder_tilt_deg'] >= tilt_thr)
    )
    slouch_cnt = sum(
        1 for f in present_frames
        if (f.get('nose_shoulder_ratio') is not None and f['nose_shoulder_ratio'] < slouch_ns_thr)
        or (f.get('nose_y') is not None and f['nose_y'] > 0.80)
        or (f.get('shoulder_width') is not None and f['shoulder_width'] > 0.64 and f.get('nose_shoulder_ratio') is not None and f['nose_shoulder_ratio'] < 0.30)
    )

    if lying_cnt >= maj:
        posture = 'lying'
    elif slouch_cnt >= maj:
        posture = 'slouch'
    elif tilted_cnt >= maj:
        posture = 'tilted'
    elif pitches or tilts or ns_ratios:
        posture = 'good'
    else:
        posture = 'unknown'

    # 3) Eye distance / desk-collapse proximity
    dist_thr = max(24.0, min(42.0, b_dist * 0.72)) if b_dist is not None else 28.0
    fh_thr = max(0.30, min(0.54, b_fh * 1.32)) if b_fh is not None else 0.48
    close_cnt = sum(
        1 for f in present_frames
        if (f.get('dist_cm') is not None and f['dist_cm'] < dist_thr)
        or (f.get('face_h_ratio') is not None and f['face_h_ratio'] > fh_thr)
        or (f.get('nose_shoulder_ratio') is not None and f['nose_shoulder_ratio'] < 0.14)
    )
    too_close = (close_cnt >= maj) or (posture == 'lying')

    # 4) Sleep / drowsy & Fatigue (more conservative blink threshold in low light or active writing motion)
    blinks = [float(f['blink']) for f in present_frames if f.get('blink') is not None]
    med_blink = round(float(np.median(blinks)), 3) if blinks else None
    active_writing_motion = (motion_score is not None and motion_score >= 16.0)
    blink_thr = 0.78 if active_writing_motion else (0.62 if low_light else 0.55)
    blink_cnt = sum(1 for f in present_frames if f.get('blink') is not None and f['blink'] >= blink_thr)
    yawn_cnt = sum(1 for f in present_frames if f.get('yawn') is not None and f['yawn'] >= 0.58)
    sleeping = (blink_cnt >= maj) or (posture == 'lying' and not active_writing_motion and (blink_cnt >= 1 or not pitches))

    fatigue = False
    if emo and emo.get('valence') is not None and emo.get('arousal') is not None:
        if float(emo['valence']) <= -0.10 and float(emo['arousal']) <= -0.10:
            fatigue = True
    if yawn_cnt >= 2:
        fatigue = True

    # 5) Daydreaming / looking away (baseline-compensated yaw; steady writing is NOT daydreaming)
    yaw_thr = 32.0 if b_yaw is not None else 35.0
    away_cnt = sum(
        1 for f in present_frames
        if (f.get('yaw') is not None and _eff_yaw(f['yaw']) >= yaw_thr)
        or (f.get('yaw') is not None and _eff_yaw(f['yaw']) >= (yaw_thr - 8.0) and f.get('gaze_away') is not None and f['gaze_away'] >= 0.65)
    )
    daydreaming = (away_cnt >= maj) and not sleeping and not phone_detected

    # 6) Activity + Focused classification
    if phone_detected:
        activity, focused = 'phone', False
    elif sleeping:
        activity, focused = 'sleeping', False
    elif daydreaming:
        activity, focused = 'daydreaming', False
    elif posture == 'unknown' and not pitches and not tilts:
        activity, focused = 'other', False
    else:
        activity = 'reading' if (book_seen and med_pitch is not None and med_pitch > -16.0) else 'studying'
        focused = True

    # 7) Smart Hybrid escalation to Mac VLM
    needs_vlm = False
    vlm_reason = ''
    severe_tilt = (med_roll is not None and _eff_roll(med_roll) >= 24.0) or (med_tilt is not None and med_tilt >= 18.5)
    if phone_detected or phone_suspect:
        needs_vlm, vlm_reason = True, 'phone_check'
    elif sleeping:
        needs_vlm, vlm_reason = True, 'sleep_verify'
    elif activity == 'other' and posture == 'unknown':
        needs_vlm, vlm_reason = True, 'occluded_frame'
    elif not pitches and (tilts or ns_ratios):
        needs_vlm, vlm_reason = True, 'head_down_no_face'
    elif daydreaming:
        needs_vlm, vlm_reason = True, 'distraction_verify'
    elif posture in ('lying', 'slouch'):
        needs_vlm, vlm_reason = True, 'posture_verify'
    elif posture == 'tilted' and severe_tilt:
        needs_vlm, vlm_reason = True, 'tilt_verify'
    elif fatigue and (motion_score is not None and motion_score < 2.2):
        needs_vlm, vlm_reason = True, 'fatigue_verify'
    elif (head_jitter is not None and head_jitter >= 28.0) or (wrist_disp is not None and wrist_disp >= 0.28 and not book_seen):
        needs_vlm, vlm_reason = True, 'restless_verify'

    # 8) Concise Chinese note (<= 40 chars)
    parts = []
    if activity == 'phone':
        parts.append('检测到疑似手机')
    elif activity == 'sleeping':
        parts.append('持续闭眼似在打瞌睡')
    elif activity == 'daydreaming':
        parts.append('持续偏头张望')
    elif posture == 'lying':
        parts.append('趴在桌上')
    elif posture == 'slouch':
        parts.append('弯腰驼背')
    elif posture == 'tilted':
        parts.append('头肩明显歪斜')
    elif too_close:
        parts.append('眼睛离书桌偏近')
    elif activity == 'other':
        parts.append('局部遮挡待复核')
    else:
        parts.append('坐姿端正，专心学习')
    if yawn_cnt >= 1 and activity not in ('sleeping', 'phone'):
        parts.append('打哈欠')
    if too_close and '偏近' not in parts[0] and posture != 'lying':
        parts.append('离得偏近')
    if fatigue:
        parts.append('略显疲惫')
    elif emo and emo.get('emotion_cn'):
        parts.append(f"情绪{emo['emotion_cn']}")
    note = '，'.join(parts)[:40]

    metrics = {
        'face_frames': sum(1 for f in present_frames if f.get('face')),
        'pose_frames': sum(1 for f in present_frames if f.get('pose')),
        'pitch': med_pitch,
        'yaw': med_yaw,
        'roll': med_roll,
        'dist_cm': med_dist,
        'face_h_ratio': med_fh,
        'blink': med_blink,
        'shoulder_tilt': med_tilt,
        'nose_shoulder': med_ns,
        'phone_score': round(max_phone, 3),
        'book_seen': book_seen,
        'motion': motion_score,
        'head_jitter': head_jitter,
        'wrist_disp': wrist_disp,
        'baseline_used': using_baseline,
    }
    res = {
        'present': True,
        'posture': posture,
        'too_close': bool(too_close),
        'activity': activity,
        'focused': bool(focused),
        'note': note,
        'fatigue': fatigue,
        'needs_vlm': needs_vlm,
        'vlm_reason': vlm_reason,
        'metrics': {k: v for k, v in metrics.items() if v is not None},
    }
    if emo:
        res['emotion'] = emo['emotion']
        res['emotion_cn'] = emo['emotion_cn']
        res['valence'] = emo['valence']
        res['arousal'] = emo['arousal']
    return res


def main() -> int:
    try:
        os.nice(10)
    except OSError:
        pass
    t0 = time.monotonic()
    enable_emo = os.environ.get('STUDY_LOCAL_EMOTION', '1') != '0'
    pipe = LocalVisionPipeline(MODELS_DIR, enable_emotion=enable_emo)
    load_ms = int(round((time.monotonic() - t0) * 1000))
    sys.stdout.write(json.dumps({
        'ready': True,
        'load_ms': load_ms,
        'models': dict(pipe.variants),
    }, ensure_ascii=False) + '\n')
    sys.stdout.flush()

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            cmd = req.get('cmd')
            if cmd == 'quit':
                sys.stdout.write(json.dumps({'ok': True, 'bye': True}) + '\n')
                sys.stdout.flush()
                return 0
            if cmd == 'ping':
                sys.stdout.write(json.dumps({'ok': True, 'pong': True}) + '\n')
                sys.stdout.flush()
                continue
            if cmd == 'analyze':
                frames = req.get('frames_b64') or []
                rot = int(req.get('rot') or 0)
                run_emo = bool(req.get('emotion', True))
                baseline = req.get('baseline') if isinstance(req.get('baseline'), dict) else None
                low_light = bool(req.get('low_light', False))
                res = pipe.analyze_burst(
                    frames, rot_deg=rot, run_emotion=run_emo, baseline=baseline, low_light=low_light,
                )
                sys.stdout.write(json.dumps({'ok': True, 'result': res, 'models': dict(pipe.variants)}, ensure_ascii=False) + '\n')
                sys.stdout.flush()
                continue
            if cmd == 'calibrate':
                frames = req.get('frames_b64') or []
                rot = int(req.get('rot') or 0)
                cal = pipe.calibrate_burst(frames, rot_deg=rot)
                sys.stdout.write(json.dumps({'ok': True, 'baseline': cal}, ensure_ascii=False) + '\n')
                sys.stdout.flush()
                continue
            sys.stdout.write(json.dumps({'ok': False, 'error': f'unknown cmd: {cmd}'}) + '\n')
            sys.stdout.flush()
        except Exception as exc:
            sys.stdout.write(json.dumps({'ok': False, 'error': f'{type(exc).__name__}: {exc}'}, ensure_ascii=False) + '\n')
            sys.stdout.flush()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
