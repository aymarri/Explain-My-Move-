# ♟️ Explain My Move

**A desktop chess analyser that tells you *why* a move is good or bad, in plain English.**

![Python](https://img.shields.io/badge/Python-3.10%2B-blue?style=flat-square&logo=python&logoColor=white)
![Engine](https://img.shields.io/badge/Engine-Stockfish%2016-green?style=flat-square)
![GUI](https://img.shields.io/badge/GUI-Tkinter-orange?style=flat-square)
![Platform](https://img.shields.io/badge/Build-Windows-lightgrey?style=flat-square)
![License](https://img.shields.io/badge/License-GPL--3.0-blue?style=flat-square)

Chess engines are great at finding the best move and terrible at explaining it. A score of `+0.42` means little to someone still learning. Explain My Move takes Stockfish's analysis, checks each move against 18 chess rules (forks, pins, skewers, development and more), and turns the result into a short explanation:

| Move | Beginner mode | Intermediate mode |
|---|---|---|
| `e4` | Roughly equal. *"This move controls the centre of the board."* | +0.42. *"This move occupies a central square (d4/e4/d5/e5), increasing positional control."* |

Built by Ammar as an OCR A-Level Computer Science NEA project (Component 03/04).

## Contents

- [Features](#features)
- [Getting started](#getting-started)
- [Using the app](#using-the-app)
- [How it works](#how-it-works)
- [Configuration](#configuration)
- [Project structure](#project-structure)
- [Tests](#tests)
- [Known limitations](#known-limitations)
- [Troubleshooting](#troubleshooting)
- [License and credits](#license-and-credits)

## Features

- **Position analysis:** paste a FEN and get the top three moves, each with its own explanation.
- **Game review:** paste a PGN and step through the game, with every move graded and the engine's choice shown for the weak ones.
- **Two explanation levels:** Beginner avoids jargon and numbers, Intermediate adds chess terms and pawn scores.
- **Visual board:** highlighted moves, an evaluation bar, board flip, fullscreen, and dark and light themes.
- **Export:** copy the position as FEN, the moves as PGN, or the analysis as JSON.
- **Works without the engine:** if Stockfish is missing or fails, a simple material count takes over so the app keeps running.
- **Portable build:** one script packages everything, Stockfish included, into a single Windows `.exe`.

## Getting started

You need [Python 3.10+](https://www.python.org/downloads/) and [Stockfish](https://stockfishchess.org/download/). Stockfish is not included in this repository. The project targets Stockfish 16.

### 1. Get the code

```bash
git clone https://github.com/aymarri/Explain-My-Move-.git
cd Explain-My-Move-
pip install python-chess
```

### 2. Add Stockfish

Create a `stockfish` folder inside the project and put the engine there with exactly this name:

```text
stockfish\stockfish-windows-x86-64-avx2.exe
```

### 3. Choose how to run it

#### Option A: build the Windows app

```bat
pip install pyinstaller
build_exe.bat
```

The result is `dist\ExplainMyMove.exe`. It runs on other 64-bit Windows PCs without installing Python or Stockfish.

#### Option B: run from source

Open `engine_config.py` and set `_DEV_STOCKFISH_PATH` to the full path of your Stockfish file:

```python
_DEV_STOCKFISH_PATH = r"C:\path\to\stockfish-windows-x86-64-avx2.exe"
```

Then start the app:

```bash
python explain_my_move.py
```

> [!IMPORTANT]
> Without a valid path the app still opens, but it silently uses the basic material count instead of Stockfish. See [Troubleshooting](#troubleshooting) for how to check.

On Linux, running from source also works. Install Tkinter (`python3-tk` on Debian and Ubuntu) and point the path at your own Stockfish binary.

## Using the app

### Analyse a position

1. Keep the format set to **FEN**.
2. Paste a FEN, or leave the box empty for the starting position.
3. Click **Analyse Position** or press `Enter`.
4. Click any of the three ranked moves to see it on the board with its explanation.

A position to try, with White to move:

```text
r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4
```

### Review a game

1. Pick **Beginner** or **Intermediate** first. The wording is fixed when the review runs.
2. Set the format to **PGN** and paste a full game from Lichess, Chess.com or elsewhere.
3. Click **Analyse Position** and wait. Every move needs two engine searches, so a full game can take a while. Lowering the depth speeds it up.
4. Step through with **Prev** and **Next**, the arrow keys, or by clicking a move in the list.

The board shows the position *before* each move, with the move highlighted. Only the main line is reviewed, so side variations are skipped.

### Move grades

Grades in a game review depend on how much worse the move is than the engine's best. 100 centipawns (cp) is worth about one pawn.

| Symbol | Grade | Loss |
|:---:|---|---|
| ✓ | OK | under 100 cp |
| ?! | Inaccuracy | 100 to 199 cp |
| ? | Mistake | 200 to 399 cp |
| ?? | Blunder | 400 cp or more |

### Keyboard shortcuts

| Key | Action |
|---|---|
| `Enter` | Analyse |
| `←` / `→` | Previous or next move in a review |
| `Ctrl+F` | Flip the board |
| `Ctrl+D` | Switch between dark and light |
| `F11` / `Esc` | Enter or leave fullscreen |

### Export

| Option | What you get |
|---|---|
| **Copy FEN** | The position on the board |
| **Export PGN** | The moves leading to the position on the board, without comments |
| **Copy JSON** | The last position analysis: best move, score, explanation, ranked moves and timing |

All three copy to the clipboard.

## How it works

```mermaid
flowchart LR
    A[FEN or PGN] --> B[Stockfish]
    B --> C[Rank or grade moves]
    C --> D[Explanation rules]
    D --> E[Board, explanation card, JSON]
```

Stockfish decides **which** moves are best. The explanation engine then decides **why**, by testing the move against 18 rules in priority order and combining the top two that match. If none match, it falls back to a general message.

<details>
<summary><strong>All 18 explanation rules, in priority order</strong></summary>

| # | Rule ID | Triggers when the move |
|:---:|---|---|
| 1 | `promotion` | Promotes a pawn |
| 2 | `mate_threat` | Gives checkmate, or a check with two or fewer legal replies |
| 3 | `fork` | Attacks two or more pieces at once |
| 4 | `discovered_attack` | Uncovers an attack from a bishop, rook or queen |
| 5 | `pin` | Pins a piece to its king |
| 6 | `skewer` | Attacks a valuable piece with a lesser one behind it |
| 7 | `hanging_capture` | Captures an undefended piece |
| 8 | `check` | Gives check |
| 9 | `capture` | Captures anything else |
| 10 | `castling` | Castles |
| 11 | `central_control` | Lands on d4, e4, d5 or e5 |
| 12 | `development` | Brings a knight or bishop off the back rank |
| 13 | `open_file` | Puts a rook on a file with no pawns |
| 14 | `semi_open_file` | Puts a rook on a file with only enemy pawns |
| 15 | `knight_outpost` | Puts a knight on an advanced square guarded by a pawn |
| 16 | `passed_pawn` | Advances a passed pawn |
| 17 | `battery` | Lines up two rooks or queens |
| 18 | `back_rank` | Brings a rook or queen to the 7th rank (2nd for Black) |

</details>

For weak moves in a review, a separate check looks for the cause, such as a piece left undefended, a missed free capture, or a missed fork.

## Configuration

Mode and depth can be changed in the app. The other defaults are set in `load_config()` in `engine_config.py`. Changes made in the app are not saved between sessions.

| Setting | Default | Allowed | Purpose |
|---|:---:|:---:|---|
| `engine_depth` | 12 | 1 to 20 | How far ahead Stockfish searches |
| `timeout` | 10 s | 1 to 30 s | Time limit for each search |
| `multipv_count` | 3 | 1 to 3 | How many ranked moves to show |
| `bad_move_threshold` | 100 cp | 50 to 500 cp | Loss at which a move stops being OK |

The validator accepts a `multipv_count` of 4 or 5, but the interface only supports 3 and will not start with more.

## Project structure

| File | Role |
|---|---|
| `explain_my_move.py` | Tkinter interface and entry point |
| `engine_interface.py` | Stockfish communication, move ranking, bad move analysis |
| `explanation_engine.py` | The 18 rules and explanation text |
| `engine_config.py` | Settings, validation and Stockfish path |
| `output_formatter.py` | Score, JSON, PGN and FEN output |
| `game_statistics.py` | Accuracy and game summary (not yet connected to the interface) |
| `pgn_annotator.py` | PGN with comments and symbols (not yet connected to the interface) |
| `test_suite.py` | Test runner, T01 to T42 |
| `build_exe.bat`, `ExplainMyMove.spec` | Windows packaging |
| `total_lines.py` | Line counter for development (needs `pip install rich`) |

## Tests

```bash
python test_suite.py
```

Stockfish is not needed. The report is printed and also saved to `test_results.txt`.

| Tests | Area |
|---|---|
| T01 to T08 | Settings and validation |
| T09 to T21 | Explanation rules, word limits and modes |
| T22 to T27 | JSON, text and PGN output |
| T28 to T33 | Score formatting |
| T34 to T39 | Move grading boundaries |
| T40 to T42 | Behaviour without Stockfish |

**Current result: 41 of 42 pass.** T12 fails because its test position has the black king on the square where the pawn should promote, so the move is illegal. The fault is in the test position, not the promotion rule.

## Known limitations

- **Moves around checkmate can be graded wrongly.** A move that delivers checkmate is shown as a blunder in a game review, and moves close to a forced mate can also be misjudged.
- **Best moves are sometimes marked down.** The position is searched separately before and after each move, so the two scores can disagree even when you played the engine's choice.
- **Rules spot patterns, not outcomes.** A "fork" may involve defended pieces, for example.
- **Without Stockfish, Black's moves are ranked in the wrong order.** Treat fallback results as a rough guide only.
- **Statistics and annotated PGN are not in the interface yet.** Both modules exist and can be used from Python.

## Troubleshooting

| Problem | Fix |
|---|---|
| Not sure Stockfish is being used | Analyse a position and open **JSON Output**. `"timeout_flag": true` means the fallback was used. |
| Fallback used when running from source | Check `_DEV_STOCKFISH_PATH` in `engine_config.py`. |
| Fallback used in the `.exe` | Your CPU may not support AVX2. Download a more compatible Stockfish build, save it under the same filename, and rebuild. |
| Build script cannot find Stockfish | Check the folder and filename match [step 2](#2-add-stockfish) exactly. |
| `No module named 'chess'` | Run `pip install python-chess`. |
| `No module named 'tkinter'` | Reinstall Python with Tcl/Tk included, or install `python3-tk` on Linux. |
| Analysis is slow | Lower the depth. 8 is a good choice for quick reviews. |
| The `.exe` closes without an error | Remove `--windowed` from `build_exe.bat` and rebuild to see the message. |

## License and credits

Released under the [GNU General Public License v3.0](LICENSE).

Built with [Stockfish](https://stockfishchess.org/), [python-chess](https://python-chess.readthedocs.io/) and [PyInstaller](https://pyinstaller.org/).
