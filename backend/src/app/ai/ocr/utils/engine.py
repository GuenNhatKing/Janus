from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pyclipper
import torch
from shapely.geometry import Polygon

from app.ai.ocr.constants import (
    DET_DB_BOX_THRESH,
    DET_DB_THRESH,
    DET_DB_UNCLIP_RATIO,
    DET_LIMIT_SIDE_LEN,
    DET_MAX_CANDIDATES,
    DET_MIN_BOX_SIZE,
    DET_MODEL_PATH,
    MIN_OCR_SCORE,
    MIN_TEXT_LEN,
    ORT_GPU_MEM_LIMIT_BYTES,
    REC_BATCH_SIZE,
    REC_DICT_PATH,
    REC_IMAGE_SHAPE,
    REC_MODEL_PATH,
)
from app.core.exceptions import VideoProcessingError
from app.core.messages import AIModerationMessage
from app.utils.gpu import preload_nvidia_cuda_libs

_DET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32).reshape((1, 1, 3))
_DET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32).reshape((1, 1, 3))


@dataclass(frozen=True, slots=True)
class OCRTextLine:
    text: str
    score: float


def _load_character_dict(dict_path: Path, *, use_space_char: bool = True) -> list[str]:
    if not dict_path.is_file():
        raise VideoProcessingError(
            AIModerationMessage.OCR_MODEL_NOT_FOUND.value.format(path=dict_path)
        )
    chars: list[str] = ["blank"]
    with dict_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            chars.append(line.strip("\n\r"))
    if use_space_char:
        chars.append(" ")
    return chars


def _order_points_clockwise(pts: np.ndarray) -> np.ndarray:
    x_sorted = pts[np.argsort(pts[:, 0]), :]
    left_most = x_sorted[:2, :]
    right_most = x_sorted[2:, :]
    left_most = left_most[np.argsort(left_most[:, 1]), :]
    tl, bl = left_most
    right_most = right_most[np.argsort(right_most[:, 1]), :]
    tr, br = right_most
    return np.array([tl, tr, br, bl], dtype=np.float32)


def _clip_det_res(points: np.ndarray, img_h: int, img_w: int) -> np.ndarray:
    clipped = points.copy()
    clipped[:, 0] = np.clip(clipped[:, 0], 0, img_w - 1)
    clipped[:, 1] = np.clip(clipped[:, 1], 0, img_h - 1)
    return clipped


def _sort_boxes(boxes: list[np.ndarray]) -> list[np.ndarray]:
    sorted_boxes = sorted(boxes, key=lambda item: (item[0][1], item[0][0]))
    for i in range(len(sorted_boxes) - 1):
        for j in range(i, -1, -1):
            if (
                abs(sorted_boxes[j + 1][0][1] - sorted_boxes[j][0][1]) < 10
                and sorted_boxes[j + 1][0][0] < sorted_boxes[j][0][0]
            ):
                sorted_boxes[j], sorted_boxes[j + 1] = (
                    sorted_boxes[j + 1],
                    sorted_boxes[j],
                )
            else:
                break
    return sorted_boxes


def _get_mini_boxes(contour: np.ndarray) -> tuple[np.ndarray, float]:
    bounding_box = cv2.minAreaRect(contour)
    points = sorted(list(cv2.boxPoints(bounding_box)), key=lambda pt: pt[0])
    if points[1][1] > points[0][1]:
        index_1, index_4 = 0, 1
    else:
        index_1, index_4 = 1, 0
    if points[3][1] > points[2][1]:
        index_2, index_3 = 2, 3
    else:
        index_2, index_3 = 3, 2
    box = np.array(
        [points[index_1], points[index_2], points[index_3], points[index_4]],
        dtype=np.float32,
    )
    return box, float(min(bounding_box[1]))


def _box_score_fast(bitmap: np.ndarray, box_in: np.ndarray) -> float:
    h, w = bitmap.shape[:2]
    box = box_in.copy()
    xmin = int(np.clip(np.floor(box[:, 0].min()), 0, w - 1))
    xmax = int(np.clip(np.ceil(box[:, 0].max()), 0, w - 1))
    ymin = int(np.clip(np.floor(box[:, 1].min()), 0, h - 1))
    ymax = int(np.clip(np.ceil(box[:, 1].max()), 0, h - 1))
    mask = np.zeros((ymax - ymin + 1, xmax - xmin + 1), dtype=np.uint8)
    box[:, 0] -= xmin
    box[:, 1] -= ymin
    cv2.fillPoly(mask, box.reshape(1, -1, 2).astype(np.int32), 1)
    return float(cv2.mean(bitmap[ymin : ymax + 1, xmin : xmax + 1], mask)[0])


def _unclip(box: np.ndarray, unclip_ratio: float) -> list[list[float]]:
    poly = Polygon(box)
    if poly.length <= 0 or poly.area <= 0:
        return []
    distance = poly.area * unclip_ratio / poly.length
    offset = pyclipper.PyclipperOffset()
    offset.AddPath(box, pyclipper.JT_ROUND, pyclipper.ET_CLOSEDPOLYGON)
    expanded = offset.Execute(distance)
    return expanded


def _get_rotate_crop_image(img: np.ndarray, points: np.ndarray) -> np.ndarray:
    crop_width = int(
        max(
            np.linalg.norm(points[0] - points[1]),
            np.linalg.norm(points[2] - points[3]),
        )
    )
    crop_height = int(
        max(
            np.linalg.norm(points[0] - points[3]),
            np.linalg.norm(points[1] - points[2]),
        )
    )
    crop_width = max(1, crop_width)
    crop_height = max(1, crop_height)
    pts_std = np.float32(
        [
            [0, 0],
            [crop_width, 0],
            [crop_width, crop_height],
            [0, crop_height],
        ]
    )
    matrix = cv2.getPerspectiveTransform(points.astype(np.float32), pts_std)
    dst_img = cv2.warpPerspective(
        img,
        matrix,
        (crop_width, crop_height),
        borderMode=cv2.BORDER_REPLICATE,
        flags=cv2.INTER_CUBIC,
    )
    dst_h, dst_w = dst_img.shape[:2]
    if dst_h * 1.0 / max(1, dst_w) >= 1.5:
        dst_img = np.rot90(dst_img)
    return dst_img


class OnnxPaddleOCREngine:
    def __init__(
        self,
        *,
        det_model_path: str | Path = DET_MODEL_PATH,
        rec_model_path: str | Path = REC_MODEL_PATH,
        rec_dict_path: str | Path = REC_DICT_PATH,
        device: torch.device | str = "cuda",
        min_score: float = MIN_OCR_SCORE,
        min_text_len: int = MIN_TEXT_LEN,
        rec_image_shape: tuple[int, int, int] = REC_IMAGE_SHAPE,
        rec_batch_size: int = REC_BATCH_SIZE,
        det_limit_side_len: int = DET_LIMIT_SIDE_LEN,
        det_db_thresh: float = DET_DB_THRESH,
        det_db_box_thresh: float = DET_DB_BOX_THRESH,
        det_db_unclip_ratio: float = DET_DB_UNCLIP_RATIO,
    ) -> None:
        self.device = torch.device(device)
        self.min_score = min_score
        self.min_text_len = max(1, min_text_len)
        self.rec_image_shape = rec_image_shape
        self.rec_batch_size = max(1, rec_batch_size)
        self.det_limit_side_len = det_limit_side_len
        self.det_db_thresh = det_db_thresh
        self.det_db_box_thresh = det_db_box_thresh
        self.det_db_unclip_ratio = det_db_unclip_ratio

        det_path = Path(det_model_path)
        rec_path = Path(rec_model_path)
        dict_path = Path(rec_dict_path)
        for required_path in (det_path, rec_path, dict_path):
            if not required_path.is_file():
                raise VideoProcessingError(
                    AIModerationMessage.OCR_MODEL_NOT_FOUND.value.format(
                        path=required_path
                    )
                )

        self.characters = _load_character_dict(dict_path, use_space_char=True)

        if self.device.type == "cuda":
            preload_nvidia_cuda_libs()

        try:
            import onnxruntime as ort

            providers = self._build_providers()
            sess_options = ort.SessionOptions()
            sess_options.graph_optimization_level = (
                ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            )
            self.det_session = ort.InferenceSession(
                str(det_path),
                sess_options=sess_options,
                providers=providers,
            )
            self.rec_session = ort.InferenceSession(
                str(rec_path),
                sess_options=sess_options,
                providers=providers,
            )
        except VideoProcessingError:
            raise
        except Exception as exc:
            raise VideoProcessingError(
                AIModerationMessage.OCR_ENGINE_INIT_FAILED.value
            ) from exc

        if self.device.type == "cuda":
            if (
                "CUDAExecutionProvider" not in self.det_session.get_providers()
                or "CUDAExecutionProvider" not in self.rec_session.get_providers()
            ):
                raise VideoProcessingError(
                    AIModerationMessage.GPU_NOT_AVAILABLE.value
                )

        self.det_input_name = self.det_session.get_inputs()[0].name
        self.rec_input_name = self.rec_session.get_inputs()[0].name

    def _build_providers(self) -> list[Any]:
        if self.device.type == "cuda":
            cuda_options = {
                "device_id": self.device.index or 0,
                "arena_extend_strategy": "kSameAsRequested",
                "gpu_mem_limit": ORT_GPU_MEM_LIMIT_BYTES,
                "cudnn_conv_algo_search": "HEURISTIC",
            }
            return [
                ("CUDAExecutionProvider", cuda_options),
                "CPUExecutionProvider",
            ]
        return ["CPUExecutionProvider"]

    def _preprocess_det(
        self,
        frame_bgr: np.ndarray,
    ) -> tuple[np.ndarray, float, float]:
        src_h, src_w = frame_bgr.shape[:2]
        if max(src_h, src_w) > self.det_limit_side_len:
            if src_h > src_w:
                ratio = self.det_limit_side_len / float(src_h)
            else:
                ratio = self.det_limit_side_len / float(src_w)
        else:
            ratio = 1.0

        resize_h = max(int(round((src_h * ratio) / 32) * 32), 32)
        resize_w = max(int(round((src_w * ratio) / 32) * 32), 32)
        resized = cv2.resize(frame_bgr, (resize_w, resize_h))

        # Match PaddleOCR NormalizeImage: (img/255 - mean) / std on BGR channel order.
        normalized = (resized.astype(np.float32) / 255.0 - _DET_MEAN) / _DET_STD
        chw = normalized.transpose((2, 0, 1))[np.newaxis, ...]
        return np.ascontiguousarray(chw, dtype=np.float32), (
            resize_h / float(src_h)
        ), (resize_w / float(src_w))

    def _postprocess_det(
        self,
        pred: np.ndarray,
        src_h: int,
        src_w: int,
    ) -> list[np.ndarray]:
        prob_map = pred[0, 0]
        segmentation = prob_map > self.det_db_thresh
        mask = (segmentation.astype(np.uint8)) * 255
        contours, _ = cv2.findContours(
            mask,
            cv2.RETR_LIST,
            cv2.CHAIN_APPROX_SIMPLE,
        )
        num_contours = min(len(contours), DET_MAX_CANDIDATES)
        map_h, map_w = prob_map.shape[:2]
        boxes: list[np.ndarray] = []

        for idx in range(num_contours):
            contour = contours[idx]
            points, min_side = _get_mini_boxes(contour)
            if min_side < DET_MIN_BOX_SIZE:
                continue
            score = _box_score_fast(prob_map, points.reshape(-1, 2))
            if score < self.det_db_box_thresh:
                continue

            expanded = _unclip(points, self.det_db_unclip_ratio)
            if not expanded:
                continue
            expanded_arr = np.array(expanded[0], dtype=np.float32).reshape(-1, 1, 2)
            box, sside = _get_mini_boxes(expanded_arr)
            if sside < DET_MIN_BOX_SIZE + 2:
                continue

            box[:, 0] = np.clip(np.round(box[:, 0] / map_w * src_w), 0, src_w)
            box[:, 1] = np.clip(np.round(box[:, 1] / map_h * src_h), 0, src_h)
            ordered = _order_points_clockwise(box)
            clipped = _clip_det_res(ordered, src_h, src_w)
            rect_w = int(np.linalg.norm(clipped[0] - clipped[1]))
            rect_h = int(np.linalg.norm(clipped[0] - clipped[3]))
            if rect_w <= 3 or rect_h <= 3:
                continue
            boxes.append(clipped)

        return _sort_boxes(boxes)

    def _resize_norm_rec(self, img: np.ndarray, max_wh_ratio: float) -> np.ndarray:
        img_c, img_h, img_w = self.rec_image_shape
        target_w = max(img_w, int(img_h * max_wh_ratio))
        h, w = img.shape[:2]
        ratio = w / float(max(1, h))
        resized_w = (
            target_w
            if math.ceil(img_h * ratio) > target_w
            else int(math.ceil(img_h * ratio))
        )
        resized = cv2.resize(img, (max(1, resized_w), img_h))
        resized = resized.astype(np.float32)
        resized = resized.transpose((2, 0, 1)) / 255.0
        resized -= 0.5
        resized /= 0.5
        padded = np.zeros((img_c, img_h, target_w), dtype=np.float32)
        padded[:, :, : resized.shape[2]] = resized
        return padded

    def _decode_ctc(self, preds: np.ndarray) -> list[OCRTextLine]:
        indices = preds.argmax(axis=2)
        probs = preds.max(axis=2)
        results: list[OCRTextLine] = []
        vocab_size = len(self.characters)

        for seq_idx in range(len(indices)):
            text_idx = indices[seq_idx]
            text_prob = probs[seq_idx]
            selection = np.ones(len(text_idx), dtype=bool)
            selection[1:] = text_idx[1:] != text_idx[:-1]
            selection &= text_idx != 0
            selected_indices = text_idx[selection]
            selected_probs = text_prob[selection]
            chars = [
                self.characters[int(idx)]
                for idx in selected_indices
                if 0 < int(idx) < vocab_size
            ]
            text = "".join(chars).strip()
            score = float(selected_probs.mean()) if selected_probs.size > 0 else 0.0
            results.append(OCRTextLine(text=text, score=score))

        return results

    def detect_and_recognize(self, frame_bgr: np.ndarray) -> list[OCRTextLine]:
        if frame_bgr is None or frame_bgr.size == 0:
            return []

        src_h, src_w = frame_bgr.shape[:2]
        det_input, _, _ = self._preprocess_det(frame_bgr)
        det_output = self.det_session.run(None, {self.det_input_name: det_input})[0]
        boxes = self._postprocess_det(det_output, src_h, src_w)
        if not boxes:
            return []

        crops = [_get_rotate_crop_image(frame_bgr, box) for box in boxes]
        ratios = [crop.shape[1] / float(max(1, crop.shape[0])) for crop in crops]
        sorted_indices = np.argsort(ratios)

        img_h, img_w = self.rec_image_shape[1], self.rec_image_shape[2]
        ordered_results: list[OCRTextLine | None] = [None] * len(crops)

        for batch_start in range(0, len(crops), self.rec_batch_size):
            batch_end = min(len(crops), batch_start + self.rec_batch_size)
            batch_idx = sorted_indices[batch_start:batch_end]
            max_wh_ratio = img_w / float(img_h)
            for idx in batch_idx:
                max_wh_ratio = max(max_wh_ratio, ratios[int(idx)])

            batch_imgs = [
                self._resize_norm_rec(crops[int(idx)], max_wh_ratio)
                for idx in batch_idx
            ]
            rec_input = np.stack(batch_imgs, axis=0)
            rec_output = self.rec_session.run(
                None,
                {self.rec_input_name: rec_input},
            )[0]
            decoded = self._decode_ctc(rec_output)
            for idx, item in zip(batch_idx, decoded, strict=True):
                ordered_results[int(idx)] = item

        lines: list[OCRTextLine] = []
        for item in ordered_results:
            if item is None:
                continue
            text = item.text.strip()
            if (
                text
                and len(text) >= self.min_text_len
                and item.score >= self.min_score
            ):
                lines.append(OCRTextLine(text=text, score=round(item.score, 4)))
        return lines
