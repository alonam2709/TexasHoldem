"""Train a YOLOv8 / YOLO11 playing-card detector and export weights to `models/`."""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Train Ultralytics YOLO on the 52-card dataset.")
    parser.add_argument(
        "--data",
        type=Path,
        default=Path(__file__).with_name("cards_yolo.yaml"),
        help="Path to YOLO dataset YAML",
    )
    parser.add_argument("--model", type=str, default="yolo11n.pt", help="Base YOLO checkpoint (e.g. yolo11n.pt, yolov8s.pt)")
    parser.add_argument("--epochs", type=int, default=50, help="Number of training epochs")
    parser.add_argument("--imgsz", type=int, default=640, help="Training image resolution")
    parser.add_argument("--batch", type=int, default=16, help="Batch size")
    parser.add_argument("--export-onnx", action="store_true", help="Also export trained weights to ONNX")
    args = parser.parse_args()

    try:
        from ultralytics import YOLO
    except ImportError as exc:
        raise SystemExit(
            "Ultralytics is not installed yet. Install it with:\n"
            "  pip install ultralytics opencv-python"
        ) from exc

    yolo = YOLO(args.model)
    results = yolo.train(
        data=str(args.data),
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        project="runs/cards",
        name="texas_holdem_yolo",
    )

    best_pt = Path(results.save_dir) / "weights" / "best.pt"
    models_dir = Path(__file__).resolve().parent.parent / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    if best_pt.exists():
        dest_pt = models_dir / "cards_yolo.pt"
        shutil.copy2(best_pt, dest_pt)
        print(f"Copied best YOLO weights to {dest_pt}")

        if args.export_onnx:
            trained = YOLO(str(dest_pt))
            onnx_path = Path(trained.export(format="onnx", imgsz=args.imgsz))
            if onnx_path.exists():
                shutil.copy2(onnx_path, models_dir / "cards_yolo.onnx")
                print(f"Exported ONNX weights to {models_dir / 'cards_yolo.onnx'}")


if __name__ == "__main__":
    main()
