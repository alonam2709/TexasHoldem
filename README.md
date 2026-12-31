# ♠️ Texas Hold'em Vision & Probability Studio

> *"Point a camera at the felt — or click cards on the table — and get exact poker probabilities, multi-opponent equity, and game-theoretic hand strength in real time."*

![Python](https://img.shields.io/badge/Python-3.12-blue?logo=python&logoColor=white)
![YOLO](https://img.shields.io/badge/Vision-YOLOv8%20%7C%20YOLO11-00FFFF?logo=yolo)
![Poker](https://img.shields.io/badge/Poker_Math-Alberta_EHS_%26_Nash-eab308)
![SQLite](https://img.shields.io/badge/Database-SQLite-003B57?logo=sqlite&logoColor=white)
![Tests](https://img.shields.io/badge/Tests-13%2F13_Passing-22c55e)

---

## 💡 Origin & Inspiration

This repository unifies and modernizes **two separate projects I built in the past** — an older **Java Swing/Applet Texas Hold'em probability calculator** and a **Python synthetic playing-card dataset & YOLO corner-detection pipeline** — using AI-assisted engineering to spearhead their merger into one cohesive, browser-based application.

In their original forms, both projects had hard limitations: the Java calculator relied on deprecated Applet/Swing APIs, suffered from double-counting in static combinatorics formulas, and left its opponent-threat class (`HigherHandProbabilityFormulae`) as placeholder stubs; meanwhile, the vision repo only generated synthetic training data without live inference or poker integration. Unifying them in Python bridges **computer vision** directly into **exact poker math** — no cross-language glue required.

---

## 🔍 What It Does

| Stage | What Happens |
|-------|-------------|
| 👁️ **Multi-Backend Card Vision** | Detects all 52 playing cards from live webcam streams, uploaded photos, or sample scenes via **Ultralytics YOLOv8** (`.pt`), **OpenCV DNN** (`.onnx`/Darknet), or a zero-install **Classical CV fallback** |
| 🧩 **Corner Clustering & Zone Mapping** | Merges duplicate corner boxes of the same card into one physical card center `(cx, cy)`, splits **Your Pocket** vs. **Community Board** via an adjustable split line, and stabilizes live webcam frames (`3/5` rolling window) |
| 🧮 **Exact & Monte Carlo Odds** | Runs **100% exact enumeration** on the Flop (`1,081` runouts), Turn (`46` rivers), and River, plus fast Monte Carlo rollouts Pre-Flop across all 9 hand categories (`Exact Final` and `At Least ≥`) |
| 🧠 **Mathematical Hand Strength** | Transitions automatically from **169-hand $N$-opponent pre-flop rankings** to **University of Alberta `EHS`** (`HS`, `+PPot`, `-NPot`), with a live dropdown for **Sklansky–Chubukov Nash Push BB** and **Bill Chen** |
| 🎯 **Outs & River Threat Radar** | Lists exact next-street improving cards (**Outs**) on Flop/Turn, and enumerates all `990` unseen 2-card opponent holdings on the River to reveal every hand category that beats you |
| 🃏 **Interactive Table & History** | Supports manual 52-card clicking, random street dealing, a retro Java GIF sprite toggle, **Quiz / Hide** mode, and persistent **SQLite** hand logging with `.txt` / `.json` export |

---

## 🏗️ How We Built It

### Architecture

```text
┌──────────────────────────────────────────────────────────────────────┐
│                   Browser SPA (HTML5 Canvas + JS)                    │
│     Emerald Felt Table · 52-Card Picker · Vision HUD · Quiz Mode     │
└──────────────────────────────────┬───────────────────────────────────┘
                                   │ REST / JSON
┌──────────────────────────────────▼───────────────────────────────────┐
│              Python Multi-Threaded HTTP Server (app/server.py)       │
│                                                                      │
│  ┌───────────────────────────────┐  ┌─────────────────────────────┐  │
│  │       Vision Pipeline         │  │        Poker Engine         │  │
│  │  • CardDetector (YOLO / CV)   │  │  • O(1) Bitmask Evaluator   │  │
│  │  • Dual-Corner Deduplicator   │  │  • 169-Hand Equity Tables   │  │
│  │  • Pocket/Board Zone Splitter │  │  • Alberta EHS (HS/PPot/NP) │  │
│  │  • 5-Frame Temporal Stabilizer│  │  • Sklansky–Chubukov Nash   │  │
│  │  • Synthetic Scene Generator  │  │  • Exact & MC Outs/Threats  │  │
│  └───────────────┬───────────────┘  └──────────────┬──────────────┘  │
│                  │                                 │                 │
│           models/*.pt                       SQLite (hand_history.db) │
│        assets/ (sprites & samples)          & .txt / .json exports   │
└──────────────────────────────────────────────────────────────────────┘
```

### Tech Stack

| Layer | Technology |
|-------|-----------|
| **Frontend** | Vanilla ES6+, HTML5 Canvas (bounding-box & zone-split overlay), CSS Grid/Flexbox |
| **Backend** | Python 3.12 `ThreadingHTTPServer`, REST JSON API, SQLite3 |
| **Poker Math** | Custom bitmask/lookup-table 5/6/7-card evaluator, exact combinatorics & Monte Carlo |
| **Computer Vision** | Ultralytics YOLOv8/YOLO11 (`.pt`), PyTorch CPU, OpenCV, NumPy, SciPy, Pillow |
| **Dataset Tooling** | Pascal VOC XML → YOLO converter (`train`/`val` split), Ultralytics training/ONNX script |

### Mathematical Hand Strength Models

The table header features a live **Hand Strength** HUD with a scoring-model dropdown:

1. **Exact Equity & Alberta EHS *(Default — Pre-Flop + Post-Flop Combined)***
   - **Pre-Flop (169-Hand $N$-Opponent Equity & Percentile Rank):** Maps your pocket cards into the `169` canonical starting hands (partitioning all `1,326` deals) and updates your `#Rank / 169`, combo-weighted `Top %`, and `1v1 → 6-opponent` multi-way scaling dynamically as you change the opponent slider (`1`–`8`).
   - **Flop / Turn / River (University of Alberta `EHS`):** Automatically switches into Billings et al.'s decomposition:
     - **Current `HS`:** Exact percentage of unseen 2-card opponent hands you beat right now (plus $HS^N$ multi-way lead probability).
     - **Draw Upside (`PPot`):** Probability that future board cards improve you from behind to win.
     - **Outdraw Risk (`NPot`):** Vulnerability to being outdrawn when currently ahead.
     - **`EHS`:** $\text{EHS} = \text{HS}(1 - \text{NPot}) + (1 - \text{HS})\text{PPot}$, paired with an archetype badge (*Locked Monster*, *Vulnerable Made Hand*, *Strong Draw / Semi-Bluff*, etc.).
2. **Sklansky–Chubukov *(Dropdown Toggle — Game Theory / Nash Push BB)***
   - Displays the exact maximum effective stack (in Big Blinds) where shoving all-in face-up from the Small Blind is unexploitable (+EV against an optimal calling range), capturing blocker effects like `AKs` (`279.3 BB`) > `QQ` (`240.3 BB`).
3. **Bill Chen Formula *(Dropdown Toggle — Classic Heuristic)***
   - Preserves the classic mental-math point heuristic (`-1` to `20`) for side-by-side comparison against the exact models.

### Key Design Decisions

- **O(1) Lookup-Table Evaluator:** Precomputes suit-count nibbles, 13-bit straight/flush tables, and rank-multiplicity caches (`poker/evaluator.py`), allowing exact 1v1 Turn enumeration (`45,540` scenarios) and 4,000-rollout Monte Carlo simulations in milliseconds in pure Python.
- **Corner-Box Clustering over Whole-Card Boxing:** Because playing-card YOLO datasets label each printed corner separately (e.g., two `2c` boxes per card), `vision/table_mapper.py` clusters opposite corners of the same card into one unique physical card before feeding the poker engine.
- **Graceful Vision Fallback:** Runs out of the box with zero external ML installs via a NumPy/SciPy classical CV card inspector + synthetic felt scene generator, and hot-swaps to neural YOLO the moment `.pt` weights are placed in `models/`.

---

## 🤖 Pre-Trained YOLO Models & Credits

For real-world webcam and photo detection, this project supports drop-in 52-class **YOLOv8** checkpoints in `models/` (gitignored to keep the repo lightweight and switchable live from the UI dropdown):

| Local Filename in `models/` | Architecture & Size | Source / Credit | Notes |
| :--- | :--- | :--- | :--- |
| `yolov8s_mustafakemal0146.pt` | YOLOv8n (`6.3 MB`) | [mustafakemal0146/playing-cards-yolov8](https://huggingface.co/mustafakemal0146/playing-cards-yolov8) | **Best CPU all-rounder:** 50 epochs on Roboflow 52-card dataset; detected `2c` (`96%`) & overlapping `3d`/`5c` (`94%`/`91%`) in ~320 ms |
| `yolov8s_koolguy06.pt` | YOLOv8l (`87.7 MB`) | [koolguy06/playing-cards](https://huggingface.co/koolguy06/playing-cards) | Trained 50 epochs on ~24k Augmented Startups real card photos; `100%` accurate on overlap test (~1.5–1.9 s on CPU) |
| `yolov8s_PD-Mera.pt` | YOLOv8s (`22.5 MB`) | [PD-Mera/Playing-Cards-Detection](https://github.com/PD-Mera/Playing-Cards-Detection) | Reported `mAP50 ≈ 99.5%`; fast CPU inference (~92–290 ms) |
| `yolov8s_noorkhokhar99.pt` | YOLOv8s (`22.5 MB`) | [noorkhokhar99/Playing-Cards-Detection-with-YoloV8](https://github.com/noorkhokhar99/Playing-Cards-Detection-with-YoloV8) | YOLOv8 Small 52-class playing-card checkpoint |

> **Why YOLOv8 instead of YOLO11/YOLO12?** The strongest public real-photo 52-card checkpoints today were trained during the YOLOv8 wave on the 24k-image Augmented Startups / Roboflow dataset (whereas public YOLO11 poker weights trained on synthetic screenshots only hit ~58.6% class accuracy). Both `vision/detector.py` and `dataset/train_yolo.py` already support **YOLO11 / newer Ultralytics checkpoints** as direct drop-ins whenever real-photo weights are trained.

---

## 🚧 Challenges & What We Learned

1. **Eliminating Legacy Combinatorics Double-Counting:** Separate per-hand formulas in the original Java code (`calcStraight`, `calcXofaKind`) double-counted overlapping hands (e.g., counting a Full House inside Three of a Kind). Switching to a single fast 7-card evaluator with exact Flop/Turn enumeration guaranteed mutually exclusive categories summing to `100.0%` alongside cumulative `At Least ≥` odds.
2. **Legacy YOLOv8 Checkpoint Compatibility (`omegaconf`):** Early YOLOv8s checkpoints (`PD-Mera`, `noorkhokhar99`) failed silently on modern Ultralytics until `omegaconf` was added to `requirements.txt` and `CardDetector` surfaced load diagnostics in `status()`.
3. **Why Synthetic Cartoon Cards Don't Match Real-Photo YOLO:** Real-photo YOLO models expect real camera fonts and card geometry, while PIL-drawn synthetic felt scenes trigger `simulated_yolo_corners` when a neural model is active so spatial zone mapping can still be demonstrated cleanly with 1 click.
4. **Bridging Two Separate Repos Cleanly:** Unifying the Java assets (`assets/cards/*.gif`), dataset pipeline (`dataset/cards.names`, `convert_voc_yolo.py`), and modern Python math/UI into one structure eliminated all cross-language friction.

---

## 🔮 Future Improvements

- **Upgrade to Newer YOLO Generations (YOLO11 / YOLO12+):** Fine-tune `yolo11n.pt` or newer Ultralytics architectures (`dataset/train_yolo.py`) on the 24,000-image real-photo playing-card dataset for higher corner accuracy at lower latency.
- **CPU Inference Acceleration (ONNX / OpenVINO):** Export the top `.pt` checkpoints (`--export-onnx`) for smoother live webcam FPS without a dedicated GPU.
- **Pot Odds & Opponent Range Filtering:** Add pot/bet sizing inputs to compute live pot odds, required equity, EV, and range-vs-range matchups instead of random opponent holdings.
- **Occlusion-Resistant Street Locking:** Lock confirmed Flop/Turn/River cards across temporary hand occlusions during live webcam play until a hand reset is triggered.

---

## 🚀 Quick Start

```bash
# 1. Create virtual environment & install full YOLO + CV dependencies
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 2. Download pre-trained YOLOv8 playing-card weights into models/ (optional)
python3 models/download_models.py --all

# 3. Start the Web Studio (with YOLOv8 neural detection)
.venv/bin/python main.py --port 8000

# (Or run immediately without installing anything using built-in Classical CV & Demo Scenes)
python3 main.py --port 8000

# 4. Open http://127.0.0.1:8000 in your browser
```

### Running Tests

```bash
# Full suite including live YOLOv8 model inference checks (13/13 tests)
.venv/bin/python -m unittest discover -s tests -v

# Core poker, CV fallback, and API tests without .venv
python3 -m unittest discover -s tests -v
```

---

## 📁 Project Structure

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
│   ├── train_yolo.py           # Trains YOLO weights and exports to models/cards_yolo.pt
│   └── creating_playing_cards_dataset.ipynb  # Original synthetic card-scene dataset generator
├── app/                        # Web Server & Interactive Poker Table UI
│   ├── server.py               # Multi-threaded HTTP & JSON REST API server
│   └── static/                 # HTML5 Canvas Vision HUD + Virtual Poker Table SPA
├── models/                     # Drop-in .pt / .onnx YOLO weights (gitignored) + download_models.py
├── assets/                     # Card sprites (including retro Java GIFs) & sample test photos
└── tests/                      # Unit & integration test suite (13 tests)
```
