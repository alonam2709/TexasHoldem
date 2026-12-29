# Texas Hold'em Vision & Probability Studio

A unified Python web application combining **Texas Hold'em hand evaluation, exact/Monte-Carlo probabilities, multi-opponent equity, and outs** with **YOLO playing-card detection, dual-corner clustering, and spatial table zone mapping**.

## Quick Start (Runs Out-of-the-Box)

```bash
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

## Plugging In or Training Neural YOLO Weights

Out of the box, the app runs immediately using its built-in **Classical CV Card Inspector + Synthetic Demo Scene Generator** (capable of detecting cards on contrasting backgrounds such as `assets/samples/scene_2c.png`).

To activate full neural **YOLOv8 / YOLO11** detection for arbitrary lighting and overlapping angles:

1. Install Ultralytics & OpenCV:
   ```bash
   pip install -r requirements.txt
   ```
2. Either drop any trained 52-card `.pt` or `.onnx` weights file into `models/` (e.g., `models/cards_yolo.pt`) and click **Rescan models/** in the UI, **or** convert your synthetic XML scenes and train a model directly:
   ```bash
   python3 dataset/convert_voc_yolo.py path/to/voc_scenes --output-dir data/cards_yolo
   python3 dataset/train_yolo.py --data dataset/cards_yolo.yaml --model yolo11n.pt --epochs 50 --export-onnx
   ```

---

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```
