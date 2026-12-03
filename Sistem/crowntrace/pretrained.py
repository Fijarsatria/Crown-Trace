"""Optional, class-agnostic SawitGuard weights for CrownTrace Lab."""
from hashlib import file_digest
from importlib.util import find_spec
import os

from .dataset import ROOT
from .inference import Detection

FOLDER = ROOT / "results/external_pretrained_sawitguard_20261201"
WEIGHTS = {
    "sawitguard": FOLDER / "sawitguard_yolo12n_fold0.state.pth",
    "sawitguard_peru": FOLDER / "sawitguard_yolo12n_peru.state.pth",
}
DIGESTS = {
    WEIGHTS["sawitguard"]: "966ef956a69d907e7a33d004bb7574c8773d325cdc5bc7efefb8596f2e7a6dbe",
    WEIGHTS["sawitguard_peru"]: "51cc5bb226fe8936a22714b137cac51524463200f4b96dcbc8962d24599ee55a",
}


def available(path):
    if not path.is_file() or find_spec("ultralytics") is None:
        return False
    with path.open("rb") as data:
        return file_digest(data, "sha256").hexdigest() == DIGESTS[path]


class SawitGuardDetector:
    labels = ("palm_crown",)

    def __init__(self, weights):
        if not available(weights):
            raise ValueError("Bobot eksperimen SawitGuard belum siap.")
        os.environ.setdefault("YOLO_CONFIG_DIR", str(ROOT / ".research_yolo_config"))
        os.environ.setdefault("YOLO_OFFLINE", "true")
        import torch
        from ultralytics import YOLO, settings
        from ultralytics.nn.tasks import DetectionModel, yaml_model_load

        settings.update({"sync": False})
        payload = torch.load(weights, map_location="cpu", weights_only=True)
        network = DetectionModel(cfg=yaml_model_load("yolo12n.yaml"),
                                 nc=len(payload["names"]), verbose=False)
        network.load_state_dict(payload["state_dict"], strict=True)
        network.names = payload["names"]
        self.model = YOLO("yolo12n.yaml", task="detect")
        self.model.model = network.eval()
        self.version = "SawitGuard-YOLO12n@" + DIGESTS[weights][:12]

    def predict(self, image, size):
        output = self.model.predict(source=image, device="cpu", imgsz=640, conf=.05,
                                    iou=.60, agnostic_nms=True, max_det=500, verbose=False)[0]
        return [Detection(tuple(box), "palm_crown", score)
                for box, score in zip(output.boxes.xyxy.cpu().tolist(),
                                      output.boxes.conf.cpu().tolist(), strict=True)]
