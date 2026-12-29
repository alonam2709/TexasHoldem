"""Modernized Pascal VOC XML -> YOLO annotation converter with train/val splitter.

Upgrades `card-detection/playing-card-detection/convert_voc_yolo.py` for both
legacy Darknet lists and modern Ultralytics YOLOv8 / YOLO11 directory layouts.
"""

from __future__ import annotations

import argparse
import random
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import List, Sequence, Tuple


def voc_box_to_yolo(size: Tuple[int, int], box: Tuple[float, float, float, float]) -> Tuple[float, float, float, float]:
    width, height = size
    xmin, xmax, ymin, ymax = box
    dw = 1.0 / width
    dh = 1.0 / height
    x_center = ((xmin + xmax) / 2.0) * dw
    y_center = ((ymin + ymax) / 2.0) * dh
    w = (xmax - xmin) * dw
    h = (ymax - ymin) * dh
    return x_center, y_center, w, h


def convert_xml_annotation(xml_path: Path, classes: Sequence[str]) -> List[str]:
    tree = ET.parse(xml_path)
    root = tree.getroot()
    size_node = root.find("size")
    if size_node is None:
        return []
    width = int(size_node.findtext("width", "0"))
    height = int(size_node.findtext("height", "0"))
    if width <= 0 or height <= 0:
        return []

    class_to_id = {name: idx for idx, name in enumerate(classes)}
    lines: List[str] = []
    for obj in root.iter("object"):
        difficult = int(obj.findtext("difficult", "0"))
        cls_name = (obj.findtext("name") or "").strip()
        if difficult == 1 or cls_name not in class_to_id:
            continue
        bndbox = obj.find("bndbox")
        if bndbox is None:
            continue
        box = (
            float(bndbox.findtext("xmin", "0")),
            float(bndbox.findtext("xmax", "0")),
            float(bndbox.findtext("ymin", "0")),
            float(bndbox.findtext("ymax", "0")),
        )
        xc, yc, bw, bh = voc_box_to_yolo((width, height), box)
        lines.append(f"{class_to_id[cls_name]} {xc:.6f} {yc:.6f} {bw:.6f} {bh:.6f}")
    return lines


def convert_directory(
    images_dir: Path,
    classes_file: Path,
    output_dir: Path | None = None,
    val_ratio: float = 0.15,
    seed: int = 42,
) -> dict:
    classes = [line.strip() for line in classes_file.read_text().splitlines() if line.strip()]
    xml_files = sorted(images_dir.glob("*.xml"))

    if output_dir is None:
        # In-place YOLO .txt generation beside XML files
        converted = 0
        for xml_fn in xml_files:
            lines = convert_xml_annotation(xml_fn, classes)
            xml_fn.with_suffix(".txt").write_text("\n".join(lines) + ("\n" if lines else ""))
            converted += 1
        return {"converted": converted, "classes": len(classes), "mode": "in_place"}

    rng = random.Random(seed)
    shuffled = list(xml_files)
    rng.shuffle(shuffled)
    val_count = int(len(shuffled) * val_ratio)
    splits = {
        "val": shuffled[:val_count],
        "train": shuffled[val_count:],
    }

    counts = {"train": 0, "val": 0}
    for split_name, split_xmls in splits.items():
        img_out = output_dir / "images" / split_name
        lbl_out = output_dir / "labels" / split_name
        img_out.mkdir(parents=True, exist_ok=True)
        lbl_out.mkdir(parents=True, exist_ok=True)

        for xml_fn in split_xmls:
            img_fn = None
            for ext in (".jpg", ".jpeg", ".png"):
                candidate = xml_fn.with_suffix(ext)
                if candidate.exists():
                    img_fn = candidate
                    break
            if img_fn is None:
                continue
            lines = convert_xml_annotation(xml_fn, classes)
            shutil.copy2(img_fn, img_out / img_fn.name)
            (lbl_out / f"{xml_fn.stem}.txt").write_text("\n".join(lines) + ("\n" if lines else ""))
            counts[split_name] += 1

    return {"converted": sum(counts.values()), "splits": counts, "classes": len(classes), "mode": "ultralytics_split"}


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert Pascal VOC playing-card annotations to YOLO format.")
    parser.add_argument("images_dir", type=Path, help="Directory containing .xml and .jpg/.png card scenes")
    parser.add_argument(
        "--classes",
        type=Path,
        default=Path(__file__).with_name("cards.names"),
        help="Path to cards.names (52 classes)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Optional Ultralytics dataset root (creates images/{train,val} and labels/{train,val})",
    )
    parser.add_argument("--val-ratio", type=float, default=0.15, help="Validation split ratio")
    args = parser.parse_args()

    summary = convert_directory(args.images_dir, args.classes, args.output_dir, args.val_ratio)
    print(f"Conversion complete: {summary}")


if __name__ == "__main__":
    main()
