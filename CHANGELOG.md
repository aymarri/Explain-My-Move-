# Changelog

## 3.0.0

**A proper Windows app**

- An installer. It adds the app to the Start menu and to the list of installed apps, needs no administrator rights, and brings Stockfish along, so there is nothing left to download.
- Its own window, which remembers its size. If a computer cannot show it, the app opens in the browser as before.
- Double-click a `.pgn` file to open it in the app. A game opened while the app is running goes to the window you already have.
- Uninstalling removes everything except your saved games, and asks what to do with those.

**New**

- The mark of a move, such as `??` or `!`, is stamped on the square the piece went to.
- Set up any position by hand and ask about it.
- Practise the mistakes of one game, straight from its summary.
- Search your games, show only the ones you won, drew or lost, and save them all as one PGN file.
- Games with clock times show how long each move took. Insights compares your moves with plenty of time to the ones in time trouble, and counts the mistakes you played in a hurry.
- Drop a file on the window or paste a game on any page. A link to a Lichess game works too.
- Play through a game with Space, draw arrows and circles with the right mouse button, and press `?` for help.
- Four board colours, and quiet move sounds that can be turned off.
- Games you have already reviewed are marked when you fetch your recent games.
- A message when a review finishes while you are on another page, and when a new version is out. The second can be turned off.

**Fixed**

- On Windows, a review opened a terminal window for every copy of Stockfish. No terminal window opens any more.
- Starting the app twice ran it twice on the same saved games. The second start now brings the first one to the front.
- After a review, Stockfish kept its memory for as long as the app was open.
- Stopping a review that was still waiting for another one did nothing until its turn came.
- In Practice, Skip counted as a wrong answer and threw away what you had learned. So did playing your original mistake again, and a second click could count twice.
- Positions whose day to come back had arrived were put behind the new ones.
- On some Windows computers the page stayed empty, because another program had changed how scripts are labelled.
- A damaged file of saved games stopped the app from starting. It is now kept under another name, and the app starts with a new list.
- Files from older chess programs lost their accented letters.
- Dates such as `1852.??.??` were shown as unknown. The year is now kept.
- Keys did nothing with Caps Lock on.
- A piece held while the position changed stayed stuck to the pointer.
- Positions that cannot happen now get a reason and not only a refusal.
- In narrow windows some buttons were cut off.

## 2.1.0

**A cleaner look**

- Neutral backgrounds in light and dark, so the board and the colours that mean something stand out.
- New line icons for stepping through a game, which look the same on every computer.
- Insights highlights the habit that costs you most and keeps the others quiet.
- Accuracy is always written the same way, and the buttons under the board fit on one row in most window sizes.

**Fixed**

- A game with a mistyped or illegal move was cut short and reviewed as if it ended there. You now get a message, or in a file with several games it is left off the list. Games that skip a move are refused too.
- Files with more than 30 games lost the rest without saying so. Up to 300 are now listed, with a note when there are more.
- Switching between Beginner and Intermediate no longer resets the page.
- When a review finishes, you stay on the move you were looking at.
- A slow answer about a move you tried no longer pulls you back after you have moved on.
- The summary no longer calls a game clean when it contains a mistake or a blunder.
- One game with an unusual date no longer hides the whole list of games.
- Games marked as standard chess in lower case are now recognised.

## 2.0.0

Rebuilt from the ground up: whole-game reviews, explanations that are checked on the board, practice, insights, and an app that does not need Python.
