# Design notes

Why the app works the way it does, and what was measured along the way.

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

## Marks and accuracy

Losing a pawn matters in an equal game and hardly at all when a queen ahead. Scores are therefore turned into winning chances first, with the curve Lichess fitted to real games.

**The marks** are the ones most players know from Chess.com, with [the limits it publishes](https://support.chess.com/en/articles/8572705-how-are-moves-classified-what-is-a-blunder-or-brilliant-etc): a move is excellent up to 2 percentage points, good up to 5, an inaccuracy up to 10, a mistake up to 20 and a blunder from there. Versions 2 and 3 used the Lichess limits, which call a move a blunder from 15. The rest is judged by rules:

- **Brilliant** needs a real sacrifice that is also one of the best moves, in a game that was not simply won anyway.
- **Great** is the only move that holds the position together, unless it was obvious.
- **Miss** needs a chance: the opponent's last move gave you an advantage, or you had a forced checkmate. The move lets it go and does no other harm. If it leaves you worse off than before the chance came, it is a mistake or a blunder.
- **Tricky** is a good move or an inaccuracy with only one good answer, and not an obvious one. Any other answer has to be a mistake that leaves the player who set the problem better off than the best move would have.
- **Theory** is an opening move that leads to a position in the opening list. A move that costs 10 points or more is called a mistake even if it has a name.

Chess.com also looks at the rating of the players. It does not say how, so this app marks everyone the same way. A few marks will therefore differ.

**Accuracy** was the Lichess formula until version 3.1. Players compare it with the number Chess.com shows, and against that it was off by 8.0 points on average. Chess.com does not publish its formula, but it does publish the accuracy of every game that was reviewed there. So 200 reviewed games, by players rated from 100 to 2800, were analysed again with this app, and the formula was fitted to them.

About twenty shapes of formula were compared. The chosen one has two parts. Each move loses accuracy with the winning chances it gave away, slowly at first and then quickly. The moves are then combined with a power mean, which leans towards the weakest ones. A plain average was much worse: it hides three blunders behind forty easy moves. Several others fitted about as well. This one is among the simplest, and unlike some of them it can never lower the total for a better move.

More was tried and made no difference: leaving out opening theory, and correcting for the rating of the player. One thing did help. For the marks, an advantage of ten pawns is as good as a forced checkmate. For accuracy it is not, because Chess.com still takes a little off for letting the checkmate go.

The four numbers in the formula come from 120 of the games. On the other 80, `benchmarks/accuracy.py` finds an average difference of 2.6 points, and half of the players are within 1.8. On 40 more games, looked at only after everything was decided, it was 2.4, and the quick setting did as well as the standard one. It will not reach zero: Chess.com runs its own engine at its own settings, so the two do not always agree on what the best move was.

A move costs only what it lost compared with the engine's best move in that position. Otherwise a player who finds the best move could lose accuracy because the engine changed its mind one move later.

## The engine

Stockfish searches a fixed number of positions instead of a fixed time. Time makes the answer depend on the computer and on what else is running. With a fixed count the same game gets the same review every time, which also makes the tests reliable. Several engines run side by side, one thread each, because that keeps the results repeatable.

The download comes from the official Stockfish release. Its SHA-256 fingerprint is written into `install.py`, so a changed file is refused before it is unpacked. The Windows installer is built with the same function, so the copy inside it has passed the same check.

## The interface

Version 1 used Tkinter. Version 2 is a page served by the app to your own computer, because a board with arrows, dragging, keyboard control, dark mode and screen reader labels is what browsers are good at. There is no framework and no build step: the files in `web/` are what the browser runs.

The colours are quiet on purpose: neutral surfaces, one green, and strong colour only where it means something. The loudest thing on the page is the mark next to a move. It looks the same on the board, in the explanation, in the lists and in the help. The icons are drawn for this app (`web/marks.svg`): the signs and colours follow Chess.com because players already know them, but its artwork is its own.

A local server can be reached by any page open in the same browser, so it refuses requests with another site's address, accepts only JSON for changes, and listens only on `127.0.0.1`. Text from games is never inserted as HTML.

## The Windows app

Version 2 was one file that unpacked itself on every start and opened a page in Edge. Windows could not list it, `.pgn` files could not belong to it, and Stockfish, which is a terminal program, opened a terminal window for every copy that was started. Version 3 is installed.

**The window** is drawn by WebView2, the part of Edge that comes with Windows for this purpose. The page is the same one every other system gets. Electron would bring a second browser of its own to do the same job. If the window has shown nothing after 25 seconds, the app uses the browser.

**One copy.** The first copy holds a lock on a file in the data folder. Windows lets go of the lock if the app crashes, so it can never be left behind. A later start hands over its game and ends.

**Trying it for real.** Most of this cannot be tested on another system, so `packaging/check_windows.py` runs on a Windows computer at GitHub for every change. It installs the app, reviews a game in the window, opens a `.pgn` file, starts the app twice, saves a game, updates and uninstalls. While it does that it looks for terminal windows a hundred times a second. It first starts Stockfish the old way, to prove that it would notice.

## Clock times

A mistake made with ten seconds left has another cure than one made with ten minutes left. When a game has clock times, Insights splits your moves by how much of the starting time was left. A mistake counts as played in a hurry if it took less than a hundredth of the starting time while more than a quarter was left, which is six seconds in a ten minute game. Games are compared by share and not by seconds, so blitz and long games can be read together.

## What was left out

Other review sites estimate a rating from a single game. One game says very little about strength, and nothing on the board can prove the number right or wrong, so the app does not show one.

## Practice

Your own mistakes are better practice material than random puzzles, because they come from positions you actually reach. They return on a simple Leitner schedule: 1, 3, 7, 16 and 35 days, and back to the start after a wrong answer. Any move that keeps your winning chances is accepted, not only the engine's first choice. Positions that were already lost are skipped.

Skipping a position, or playing the same mistake again, is not counted as an answer. The schedule should follow what you know, not where you clicked.

## Where the data comes from

- `tests/data/puzzles.csv`: 6,000 puzzles from the Lichess open database. They were set aside at the start and used only to measure. The rules were tuned on different puzzles.
- `tests/data/accuracy.jsonl`: scores of 200 games reviewed on Chess.com, with the accuracy it gave, from its [public data](https://www.chess.com/news/view/published-data-api). Only numbers were kept, no names and no moves.
- The grades benchmark uses games from the same database. They are too large to include, so `benchmarks/grades.py` takes a file you download.
