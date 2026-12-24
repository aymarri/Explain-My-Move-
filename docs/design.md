# Design notes

Why version 2 works the way it does, and what was measured along the way.

## What was wrong with version 1

Version 1 was tested on real blunders from Lichess before anything was changed. The problems were deep enough that the rules were rewritten and not patched.

| Problem | Cause |
|---|---|
| Three of every four "forks" were not forks | Attacking two pieces was enough, even if both were protected or the attacker could be taken |
| Every checkmate was graded a blunder | The score after checkmate was read as "no advantage" |
| "This puts your king in check" was said about your own checks | After the move it is the opponent's king that is in check |
| Mate in 5 was described as mate in 3 | The count was already in moves and was halved again |
| Dropping from +9 to +5 was graded the same as dropping from +2 to -2 | Grades used raw pawn scores |
| Reviews were slow | Stockfish was started again for every position |
| It ran on one computer | The path to Stockfish was written into the code |
| Statistics and PGN export did nothing | They were written but never connected |
| Without an engine, Black was shown the worst moves first | Scores were from the mover's side but sorted as if from White's |

The material fallback was removed instead of fixed. Advice that ignores tactics is worse than none, and downloading Stockfish now takes one press.

## Why not a language model?

It was the obvious option, and the evidence is against it. [Kim et al.](https://arxiv.org/abs/2410.20811) found that 46% of GPT-4o's comments on chess moves mentioned illegal moves or pieces that were not there. Giving the model an engine's analysis helps, but does not make it reliable. Someone who is learning cannot tell which half to believe.

Rules have the opposite weakness: they are always checkable but can miss the point. So the effort went into two things: proving a claim before making it, and choosing which true claim matters most. It also keeps the app free, private and usable offline.

## Deciding that something is true

**Exchanges.** "Hanging" depends on who runs out of captures first, so `exchange.py` plays out the captures on a square with the cheapest piece each time. It respects pins and lets either side stop when going on would lose more.

**Tactics.** Finding the shape of a fork is easy. Saying it is worth something is not. `forced_gain` tries every legal reply, and a tactic counts only if material falls after all of them. A fork that loses the forking piece is not reported.

**Lines.** Material is counted only once captures in the engine's line are over. Stopping halfway through a trade is how programs end up announcing that you won a queen, one move before yours is taken.

**A second opinion.** `benchmarks/facts.py` reads the finished sentences and checks each claim again with separate code. It has caught real faults, such as "doubled pawns right in front of the king" when the king was two files away. The tests run part of it every time.

## Choosing what to say

A move usually has several true things to say about it. Each reason has a weight, and the heaviest ones are shown: checkmate, then material, then threats, then position. Weaker reasons that repeat a stronger one are dropped. At most three appear, because a list of eight explains nothing.

A bad move gets the reason it is bad first. The compliments it might also deserve are left out.

When nothing concrete was lost, the app says so and shows what the better move does. Roughly a quarter of the mistakes in real games end up here. Inventing a reason would look better and teach something false.

## Grades and accuracy

Losing a pawn matters in an equal game and hardly at all when a queen ahead. Scores are therefore turned into winning chances first, with the curve Lichess fitted to real games. A move is an inaccuracy, mistake or blunder when it costs 5, 10 or 15 percentage points.

Other thresholds were tried on 194,973 moves from games that Lichess had analysed. They fitted slightly differently but not better in a way worth explaining, so the published ones stayed. 93.4% of moves get the same mark. Nearly every difference is between two neighbouring marks: the two agree on whether a move was an error at all about 99.8% of the time.

Accuracy uses the published Lichess formula, with one change: a move costs only what it lost compared with the engine's best move in that position. Otherwise a player who finds the best move can lose accuracy because the engine changed its mind one move later.

**Brilliant** needs a real sacrifice that is also the best move and was not simply winning anyway. **Great** is the only move that holds the position together.

## The engine

Stockfish searches a fixed number of positions instead of a fixed time. Time makes the answer depend on the computer and on what else is running. With a fixed count the same game gets the same review every time, which also makes the tests reliable. Several engines run side by side, one thread each, because that keeps the results repeatable.

The download comes from the official Stockfish release. Its SHA-256 fingerprint is written into `install.py`, so a changed file is refused before it is unpacked.

## The interface

Version 1 used Tkinter. Version 2 is a page served by the app to your own computer, because a board with arrows, dragging, keyboard control, dark mode and screen reader labels is what browsers are good at. There is no framework and no build step: the files in `web/` are what the browser runs.

A local server can be reached by any page open in the same browser, so it refuses requests with another site's address, accepts only JSON for changes, and listens only on `127.0.0.1`. Text from games is never inserted as HTML.

## Practice

Your own mistakes are better practice material than random puzzles, because they come from positions you actually reach. They return on a simple Leitner schedule: 1, 3, 7, 16 and 35 days, and back to the start after a wrong answer. Any move that keeps your winning chances is accepted, not only the engine's first choice. Positions that were already lost are skipped.

## Where the data comes from

- `tests/data/puzzles.csv`: 6,000 puzzles from the Lichess open database. They were set aside at the start and used only to measure. The rules were tuned on different puzzles.
- The grades benchmark uses games from the same database. They are too large to include, so `benchmarks/grades.py` takes a file you download.
