"""
Детекция YOLOv8 в формате ONNX через OpenCV DNN.
Логика препроцесса / NMS — по примеру Ultralytics YOLOv8-OpenCV-ONNX-Python (AGPL-3.0).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import tempfile
from typing import Any

import cv2
import numpy as np

COCO_CLASS_NAMES = (
    "person",
    "bicycle",
    "car",
    "motorcycle",
    "airplane",
    "bus",
    "train",
    "truck",
    "boat",
    "traffic light",
    "fire hydrant",
    "stop sign",
    "parking meter",
    "bench",
    "bird",
    "cat",
    "dog",
    "horse",
    "sheep",
    "cow",
    "elephant",
    "bear",
    "zebra",
    "giraffe",
    "backpack",
    "umbrella",
    "handbag",
    "tie",
    "suitcase",
    "frisbee",
    "skis",
    "snowboard",
    "sports ball",
    "kite",
    "baseball bat",
    "baseball glove",
    "skateboard",
    "surfboard",
    "tennis racket",
    "bottle",
    "wine glass",
    "cup",
    "fork",
    "knife",
    "spoon",
    "bowl",
    "banana",
    "apple",
    "sandwich",
    "orange",
    "broccoli",
    "carrot",
    "hot dog",
    "pizza",
    "donut",
    "cake",
    "chair",
    "couch",
    "potted plant",
    "bed",
    "dining table",
    "toilet",
    "tv",
    "laptop",
    "mouse",
    "remote",
    "keyboard",
    "cell phone",
    "microwave",
    "oven",
    "toaster",
    "sink",
    "refrigerator",
    "book",
    "clock",
    "vase",
    "scissors",
    "teddy bear",
    "hair drier",
    "toothbrush",
)


@dataclass
class DetectionBox:
    class_id: int
    confidence: float
    x: int
    y: int
    x2: int
    y2: int

    def as_dict(self) -> dict[str, Any]:
        name = (
            COCO_CLASS_NAMES[self.class_id]
            if 0 <= self.class_id < len(COCO_CLASS_NAMES)
            else str(self.class_id)
        )
        return {
            "class_id": self.class_id,
            "class_name": name,
            "confidence": float(self.confidence),
            "bbox": {"x": self.x, "y": self.y, "x2": self.x2, "y2": self.y2},
        }


def load_net(model_path: str) -> cv2.dnn.Net:
    path = Path(model_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(path)

    # OpenCV DNN на Windows часто падает на путях с не-ASCII (кириллица и т.д.).
    try:
        return cv2.dnn.readNetFromONNX(str(path))
    except cv2.error:
        tmp = Path(tempfile.gettempdir()) / "aurora_edge_yolov8n.onnx"
        tmp.write_bytes(path.read_bytes())
        return cv2.dnn.readNetFromONNX(str(tmp))


def infer_bgr(
    original_image: np.ndarray,
    model: cv2.dnn.Net,
    *,
    conf_thres: float = 0.25,
    iou_thres: float = 0.45,
) -> tuple[list[dict[str, Any]], float]:
    """
    Прогон одного кадра BGR. Возвращает список детекций (сериализуемые dict) и scale.
    """
    if original_image.ndim != 3 or original_image.shape[2] != 3:
        raise ValueError("Ожидается BGR-изображение HxWx3")

    height, width = original_image.shape[:2]
    length = max(height, width)
    image = np.zeros((length, length, 3), np.uint8)
    image[0:height, 0:width] = original_image
    scale = length / 640

    blob = cv2.dnn.blobFromImage(image, scalefactor=1 / 255, size=(640, 640), swapRB=True)
    model.setInput(blob)
    outputs = model.forward()
    outputs = np.array([cv2.transpose(outputs[0])])
    rows = outputs.shape[1]

    boxes: list[list[float]] = []
    scores: list[float] = []
    class_ids: list[int] = []

    for i in range(rows):
        classes_scores = outputs[0][i][4:]
        _min_score, max_score, _min_loc, (_x, max_class_index) = cv2.minMaxLoc(classes_scores)
        if max_score >= conf_thres:
            boxes.append(
                [
                    outputs[0][i][0] - (0.5 * outputs[0][i][2]),
                    outputs[0][i][1] - (0.5 * outputs[0][i][3]),
                    outputs[0][i][2],
                    outputs[0][i][3],
                ]
            )
            scores.append(float(max_score))
            class_ids.append(int(max_class_index))

    if not boxes:
        return [], scale

    idx = cv2.dnn.NMSBoxes(boxes, scores, conf_thres, iou_thres)
    if idx is None or len(idx) == 0:
        return [], scale

    idx = idx.flatten()

    detections: list[dict[str, Any]] = []
    for index in idx:
        index = int(index)
        box = boxes[index]
        x1 = round(box[0] * scale)
        y1 = round(box[1] * scale)
        x2 = round((box[0] + box[2]) * scale)
        y2 = round((box[1] + box[3]) * scale)

        cls_id = class_ids[index]
        det = DetectionBox(
            class_id=cls_id,
            confidence=scores[index],
            x=max(0, min(x1, width - 1)),
            y=max(0, min(y1, height - 1)),
            x2=max(0, min(x2, width - 1)),
            y2=max(0, min(y2, height - 1)),
        )

        detections.append(det.as_dict())

    return detections, scale
