# Texas Hold'em Vision & Probability Studio

A unified Python web application combining **Texas Hold'em hand evaluation, exact/Monte-Carlo probabilities, multi-opponent equity, and outs** with **YOLO playing-card detection, dual-corner clustering, and spatial table zone mapping**.

## Project Origin

This repository merges and modernizes **two separate projects I built in the past** — an older **Java Swing/Applet Texas Hold'em probability calculator** and a **Python synthetic playing-card dataset & YOLO corner-detection pipeline** — using AI-assisted development to spearhead their unification into a single cohesive application:

- **From the legacy Java Poker Calculator:** Preserved the interactive 52-card picker, Pocket + Community layout, probability format/quiz toggles, hand-history export, and original retro card sprites — while replacing legacy Java combinatorics with a fast Python $O(1)$ lookup evaluator, exact Flop/Turn/River enumeration, multi-opponent Monte Carlo equity, University of Alberta `EHS`, and Sklansky–Chubukov Nash push/fold rankings.
- **From the Playing-Card Detection Project:** Preserved the synthetic dataset notebook, VOC-to-YOLO converter, and dual-corner detection paradigm — while adding live YOLOv8 `.pt` inference, corner-box clustering, temporal webcam stabilization, and spatial Pocket-vs-Board table mapping.

---

## Quick Start

```bash
# Run with full YOLOv8 neural detection (after setting up .venv):
.venv/bin/python main.py --port 8000

# Or run immediately out-of-the-box with built-in Classical CV & Demo Scenes:
python3 main.py --port 8000
```

Then open **http://127.0.0.1:8000** in your browser.

---

## Project Architecture

```text
TexasHoldem/
├── main.py                     # CLI entrypoint to launch the web dashboard
├── poker/                      # Core Texas Hold'em Engine
│   ├── cards.py                # 52-card definitions & parser ('Ah', '10s', 'Ts', 'A♠')
│   ├── evaluator.py            # Fast O(1) lookup-table 5/6/7-card hand evaluator
│   ├── preflop_tables.py       # 169-hand multi-opponent equities (N=1..8) & Sklansky-Chubukov Nash BB table
│   ├── ehs.py                  # University of Alberta Effective Hand Strength (HS, PPot, NPot, EHS)
│   ├── probabilities.py        # Exact Flop/Turn/River odds, MC Pre-Flop, 1-8 opponent equity & outs
│   └── history.py              # Persistent SQLite hand history logger + .txt/.json export
├── vision/                     # Card Detection & Table Zone Mapper
│   ├── detector.py             # Multi-backend detector: Ultralytics YOLO -> OpenCV DNN -> Classical CV
│   ├── table_mapper.py         # Merges 2 corner boxes of same card, splits Pocket vs Board, stabilizes frames
│   └── demo_scenes.py          # Synthetic felt table scene generator for 1-click end-to-end testing
├── dataset/                    # YOLO Dataset & Training Pipeline
│   ├── cards.names             # 52 playing-card classes
│   ├── cards_yolo.yaml         # Ultralytics YOLOv8 / YOLO11 dataset configuration
│   ├── convert_voc_yolo.py     # Pascal VOC XML -> YOLO converter with train/val split
│   └── train_yolo.py           # Trains YOLO weights and exports to models/cards_yolo.pt
├── app/                        # Web Server & Interactive Poker Table UI
│   ├── server.py               # Multi-threaded HTTP & JSON REST API server
│   └── static/                 # HTML5 Canvas Vision HUD + Virtual Poker Table SPA
├── models/                     # Drop-in .pt / .onnx YOLO weights (gitignored; switchable live in UI)
├── assets/                     # Card sprites (including retro Java GIFs) & sample test photos
└── tests/                      # Unit & integration test suite
```

---

## Mathematical Hand Strength Models

The poker table header includes a live **Hand Strength** panel with a scoring-model dropdown:

1. **Exact Equity & Alberta EHS *(Default — Pre-Flop + Post-Flop Combined)***
   - **Pre-Flop (169-Hand $N$-Opponent Equity & Percentile Rank):** Maps your hole cards to one of the 169 canonical starting hands (partitioning all 1,326 deals) and displays your precomputed equity against the selected number of opponents (`1`–`8`), your dynamic `#Rank / 169`, exact combo-weighted `Top %`, and `1v1 → 6-opponent` multi-way scaling.
   - **Flop / Turn / River (University of Alberta `EHS`):** Automatically transitions into Billings et al.'s Effective Hand Strength decomposition:
     - **Current `HS`:** Exact percentage of unseen 2-card opponent holdings you beat right now (plus $HS^N$ multi-way lead odds).
     - **Draw Upside (`PPot`):** Probability that future board cards improve you from behind to win.
     - **Outdraw Risk (`NPot`):** Vulnerability to being outdrawn when currently ahead.
     - **`EHS`:** $\text{EHS} = \text{HS}(1 - \text{NPot}) + (1 - \text{HS})\text{PPot}$, paired with an automatic hand archetype (*Locked Monster*, *Vulnerable Made Hand*, *Strong Draw / Semi-Bluff*, etc.).
2. **Sklansky–Chubukov *(Dropdown Toggle — Game Theory / Nash Push BB)***
   - Shows the maximum effective stack size (in Big Blinds) at which pushing all-in face-up from the Small Blind is unexploitable (+EV against an optimal calling range), along with your `S-C #Rank / 169` (e.g., `AA` = `∞ BB`, `KK` = `478.1 BB`, `AKs` = `279.3 BB` > `QQ` = `240.3 BB`).
3. **Bill Chen Formula *(Dropdown Toggle — Classic Heuristic)***
   - Displays the classic Bill Chen pre-flop point score (`-1` to `20`) and tier for quick comparison against the exact mathematical models.

---

## Pre-Trained YOLO Models & Credits

Out of the box, the app runs immediately using its built-in **Classical CV Card Inspector + Synthetic Demo Scene Generator** (capable of detecting cards on contrasting backgrounds such as `assets/samples/scene_2c.png`).

For real-world webcam and photo detection, this project uses four community-trained 52-class playing-card **YOLOv8** checkpoints (stored locally in `models/`, gitignored to keep the repository lightweight, and switchable live from the **Model Dropdown** in Vision Studio):

| Local Filename in `models/` | Architecture & Size | Source / Credit | Notes |
| :--- | :--- | :--- | :--- |
| `yolov8s_PD-Mera.pt` | YOLOv8s (22 MB) | [PD-Mera/Playing-Cards-Detection](https://github.com/PD-Mera/Playing-Cards-Detection) | Reported `mAP50 ≈ 99.5%` on 52 card classes; strong CPU speed/accuracy balance |
| `yolov8s_noorkhokhar99.pt` | YOLOv8s (22 MB) | [noorkhokhar99/Playing-Cards-Detection-with-YoloV8](https://github.com/noorkhokhar99/Playing-Cards-Detection-with-YoloV8) | YOLOv8 Small 52-class playing-card checkpoint |
| `yolov8s_mustafakemal0146.pt` | YOLOv8n (6 MB) | [mustafakemal0146/playing-cards-yolov8](https://huggingface.co/mustafakemal0146/playing-cards-yolov8) | Nano model trained 50 epochs on Roboflow 52-card dataset; fastest live webcam FPS on CPU |
| `yolov8s_koolguy06.pt` | YOLOv8l (84 MB) | [koolguy06/playing-cards](https://huggingface.co/koolguy06/playing-cards) | Large model trained 50 epochs on ~24k Augmented Startups real card photos; highest accuracy for tough angles |

### Setup & Switching Models

1. Install Ultralytics & OpenCV (recommended inside a `.venv`):
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
2. Place any of the `.pt` (or `.onnx`) weights above into `models/`, start `python3 main.py`, click **Rescan models/** in Vision Studio, and switch between models live using the detector dropdown.
3. **Or train your own weights** from synthetic/custom VOC XML scenes:
   ```bash
   python3 dataset/convert_voc_yolo.py path/to/voc_scenes --output-dir data/cards_yolo
   python3 dataset/train_yolo.py --data dataset/cards_yolo.yaml --model yolo11n.pt --epochs 50 --export-onnx
   ```

---

## Future Improvements

- **Upgrade to Newer YOLO Generations (YOLO11 / YOLO12+):** Right now the strongest publicly available pre-trained 52-card real-photo checkpoints are built on YOLOv8, whereas existing public YOLO11 poker checkpoints are mostly trained on synthetic screenshots. Because `vision/detector.py` uses the standard Ultralytics `YOLO()` interface (and `dataset/train_yolo.py` already supports `yolo11n.pt` or newer checkpoints), fine-tuning **YOLO11 / YOLO12** on the 24,000-image real-photo playing-card dataset is a direct drop-in upgrade.
- **CPU Inference Optimization (ONNX / OpenVINO):** Exporting the best `.pt` weights to `.onnx` or OpenVINO (`--export-onnx`) for higher live webcam FPS without a dedicated GPU.
- **Range-Based Equity & Pot Odds:** Adding pot-size / bet-size inputs to compute live pot odds, required equity, EV, and opponent range filtering instead of purely random opponent hands.
- **Automated Street Locking:** Persisting confirmed community cards across temporary hand occlusions during live webcam play until a new hand reset is triggered.

---

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```
