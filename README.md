# Explain My Move

**Reviews your chess games and tells you why each move was good or bad, in plain English.**

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/review-dark.png">
  <img alt="A reviewed game. Black's move Bxg1 is marked as a blunder, because Qxa1+ would have won the rook on a1." src="docs/images/review-light.png">
</picture>

A chess engine can tell you that a move is worth `-2.41`. It cannot tell you that you moved the only piece protecting your rook. Explain My Move works that out: it takes Stockfish's analysis, finds what really happens on the board, and says it in one or two sentences.

Everything runs on your own computer. No account, no subscription, no limit on games.

## What it does

- **Reviews whole games.** Paste a PGN or a Lichess link, open a file, or fetch your recent games from Lichess or Chess.com. Every move gets a mark and a reason, and each reason is drawn on the board. The marks are the ones you may know from Chess.com, from Brilliant to Blunder, with Theory for known opening moves.
- **Sums up the game.** See where it turned, how accurate each player was, and the moments worth another look.
- **Answers "what if?"** Drag any piece at any point to try your own idea and hear what is right or wrong with it. You can also set up a position by hand.
- **Turns your mistakes into practice.** Positions you got wrong come back as puzzles. Solve one and it returns after 1, 3, 7, 16 and then 35 days. You can also go through the mistakes of a single game.
- **Shows your habits.** Insights groups the mistakes from all your games and tells you which one to work on first. If your games have clock times, it also shows how your moves hold up as time runs out.
- **Speaks at two levels.** Beginner avoids jargon. Intermediate uses chess terms and scores.
- **Keeps your games** on your computer, where you can search them. Any review, or all of them, can be saved as an annotated PGN that opens in Lichess, ChessBase and other programs.

## A look around

| The whole game at a glance | The best moves in any position |
|---|---|
| <picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/summary-dark.png"><img alt="A game summary with the turning point, both players' accuracy, a count of each mark and the key moments" src="docs/images/summary-light.png"></picture> | <picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/ideas-dark.png"><img alt="The three best moves in a position, each with its winning chances and a reason" src="docs/images/ideas-light.png"></picture> |
| **Practice from your own mistakes** | **Insights across all your games** |
| <picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/practice-dark.png"><img alt="A solved practice position. Rad1 is the best move because it lines the rook up on the d-file" src="docs/images/practice-light.png"></picture> | <picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/insights-dark.png"><img alt="Insights, with the habit that costs the most winning chances first" src="docs/images/insights-light.png"></picture> |

The app follows your computer's light or dark setting, and so do these pictures.

## Install

### Download the app

Get it from the [latest release](https://github.com/aymarri/Explain-My-Move-/releases/latest). You do not need Python.

- **Windows 10 and 11:** download `ExplainMyMove-Setup.exe` and open it. The app is then in your Start menu, with Stockfish included, and opens `.pgn` files. It needs no administrator rights.
- **macOS (Apple silicon) and Linux:** download `ExplainMyMove-macos.tar.gz` or `ExplainMyMove-linux.tar.gz`, unpack it and run `ExplainMyMove`.

The app is not signed, so Windows or macOS may warn you the first time you open it. In Windows, choose "More info" and then "Run anyway".

If you cannot install programs, `ExplainMyMove-windows-portable.zip` holds the same Windows app. Unpack it and open `ExplainMyMove.exe`.

### Or install it with Python

You need [Python 3.11.4 or newer](https://www.python.org/downloads/).

```bash
git clone https://github.com/aymarri/Explain-My-Move-.git
```

```bash
cd Explain-My-Move-
```

```bash
pip install .
```

```bash
explain-my-move
```

The app opens in its own window, or in a browser tab where that is not possible, and stops when you close it. If your terminal cannot find `explain-my-move`, use `python -m explain_my_move`.

If Stockfish is not on your computer yet, press the button to download it. The app fetches the official Stockfish 19 release and checks it against a known fingerprint before using it.

To build the app yourself, see [`packaging/ExplainMyMove.spec`](packaging/ExplainMyMove.spec), and [`packaging/ExplainMyMove.iss`](packaging/ExplainMyMove.iss) for the Windows installer.

### What goes over the internet

Reviews need no internet. The app only goes online to fetch games you ask for from Lichess or Chess.com, to download Stockfish if it is missing, and once a day to ask GitHub whether there is a newer version. That last one sends nothing about you or your games, and Settings can turn it off.

### Command line

```bash
explain-my-move review game.pgn --out reviewed.pgn
```

```bash
explain-my-move move start e4
```

`explain-my-move --help` lists everything.

### Keyboard

| Key | Does |
|---|---|
| Left, Right | Step through the game |
| Home, End | First and last position |
| Space | Play the game move by move, or pause |
| N, P | Next and previous key moment |
| B | Best moves in this position |
| F | Turn the board around |
| Esc | Leave your own line and go back to the game |
| H | Hint, in Practice |
| ? | Help, with what the marks mean |

Hold the right mouse button to draw an arrow, or right click a square to circle it.

## Can you trust the explanations?

Language models are fluent about chess but often wrong. In [one published test](https://arxiv.org/abs/2410.20811), 46% of GPT-4o's comments on chess moves mentioned illegal moves or pieces that were not there. This app does not use a language model. Every sentence comes from a rule that checks the claim on the board first.

**Are the sentences true?** `benchmarks/facts.py` explains real blunders and then checks every piece, square, move and relationship in the text again with separate code. On the 6,000 puzzles in this repository it checks 42,786 sentences and finds none that are false.

**Are the tactics real?** `benchmarks/motifs.py` compares the tactics found with the labels on 6,000 Lichess puzzles that were not used to write the rules. Precision is how often a reported tactic is right. Recall is how many of the real ones are found.

| Tactic | Version 1 precision | Version 2 precision | Version 1 recall | Version 2 recall |
|---|---|---|---|---|
| Fork | 25% | **89%** | 100% | 93% |
| Pin | 35% | **74%** | 78% | 46% |
| Skewer | 17% | **68%** | 99% | 88% |
| Discovered attack | 41% | **75%** | 92% | 66% |
| Double check | never found | **100%** | 0% | 83% |
| Free piece | 35% | **70%** | 100% | 53% |

Version 1 found more pins and free pieces because it reported them nearly everywhere: three of its four forks were not forks. Version 2 says less and is right far more often.

**Are the marks fair?** Moves are marked by how much they cost in winning chances, with [the limits Chess.com publishes](https://support.chess.com/en/articles/8572705-how-are-moves-classified-what-is-a-blunder-or-brilliant-etc).

**Is the accuracy right?** There is no official accuracy in chess: every site has its own formula. Most players compare with Chess.com, so this one was fitted to real games that Chess.com reviewed. On games kept apart for measuring, it is 2.6 points away on average, and within 5 points for 86% of players. The Lichess formula used before was 8.0 points away. `benchmarks/accuracy.py` repeats the measurement.

## Limits

- About a quarter of the mistakes in real games lose no material and break no simple rule. For those the app shows the better move and the best reply, but its reason is general.
- It plays through standard chess only, not variants.
- Winning chances come from a curve fitted to games between experienced players. A beginner can still win a position it calls lost.

## How it works

| File | Job |
|---|---|
| `engine.py` | Runs Stockfish. Searches a fixed number of positions, so the same game always gets the same review |
| `scoring.py` | Turns engine scores into winning chances, marks and accuracy |
| `exchange.py` | Works out who wins a series of captures on a square |
| `tactics.py` | Finds forks, pins, skewers and other tactics, and proves they win something |
| `strategy.py` | Development, king safety, pawns and piece activity |
| `explain.py` | Decides what mattered most about a move and says it |
| `review.py` | Reviews a whole game and tells its story |
| `library.py`, `habits.py` | Saved games, insights and practice, in one SQLite file |
| `clock.py` | Works out from the clock times how long each move took |
| `server.py`, `web/` | The interface, served only to your own computer |
| `window.py`, `instance.py` | The window on Windows, and keeping it to one running copy |

[docs/design.md](docs/design.md) explains the reasons behind these choices, and [CHANGELOG.md](CHANGELOG.md) lists what changed in each version.

## Development

```bash
pip install -e ".[dev]"
```

```bash
pytest
```

Tests that need Stockfish or a browser are skipped if those are missing. `explain-my-move install-engine` and `playwright install chromium` add them.

## The original version

This began as an OCR A-Level Computer Science project (H446). That version is kept unchanged on the [`ocr-a-level-nea`](https://github.com/aymarri/Explain-My-Move-/tree/ocr-a-level-nea) branch.

## Credits and licence

Made by Ammar. Released under the [GNU GPL v3](LICENSE).

- [Stockfish](https://stockfishchess.org) does the chess analysis (GPL v3). The Windows app includes it with its source code. Elsewhere it is downloaded.
- [pywebview](https://pywebview.flowrl.com) shows the window on Windows (BSD).
- [python-chess](https://github.com/niklasf/python-chess) handles the rules of chess (GPL v3).
- Chess pieces by [Colin M.L. Burnett](https://en.wikipedia.org/wiki/User:Cburnett) (GPL v2 or later).
- Button icons follow [Lucide](https://lucide.dev) (ISC).
- Opening names from [lichess-org/chess-openings](https://github.com/lichess-org/chess-openings) (CC0).
- Test puzzles from the [Lichess open database](https://database.lichess.org) (CC0).
