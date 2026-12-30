# Aggravation

A pygame version of the Aggravation board game with house rules, played with a deck of cards instead of dice.
Four players race their pegs from base, around the board, and into home.

The house rules are in [basics/rules.txt](basics/rules.txt) and printed on the board art. The full rules,
as the game enforces them, are below.

## Rules

### The board

- Four players: Red, Green, Blue and Yellow. Each has 4 pegs, which start in their **base**.
- Pegs come out onto their colour's **start spot**, go once around the track, and turn into their own
  **home** row. You can't go around a second time.
- **Partners** (on by default) are the players sitting opposite each other: Red & Blue, and Green & Yellow.
  The host can turn partners off so everyone plays alone.
- Online, the host can also choose **six players** (see [Six players](#six-players) below).

### Dealing and turns

- Cards replace dice. Each **deal** uses a full, freshly shuffled 52-card deck, split into three
  **hands**: 5 cards each, then 4, then 4.
- Cards are dealt one at a time, starting with the player to the dealer's left, who also plays first.
  Turns go to the left.
- When everyone's cards from a hand are played, the next hand is dealt. After the third hand, the
  dealer moves one seat to the left and a new deal starts.
- On your turn you play one card and move with it. **If any card in your hand can be played, you must
  play one.**
- **Card laid is card played:** once you pick a card, you can't swap it for another.
- **Folding:** if none of your cards can be played, you fold. Your remaining cards are discarded, and
  you sit out until the next hand is dealt.

### The cards

| Card | What it does |
| --- | --- |
| **A** | Bring a peg out of base onto your start spot, **or** move 1 |
| **K** | Bring a peg out of base onto your start spot, **or** move 13 |
| **Q** | Move 12 |
| **J** | Move 11. Then the **next player is skipped**: they must lay a card without moving. If they lay a jack, the skip passes on to the player after them, and so on. |
| **10** | **Swap** one of your pegs on the track with any other peg on the track (yours, your partner's or an opponent's). It doesn't move forward 10. It's the only card that can move a blocking peg off its start spot. |
| **7** | **Split 7** forward among your pegs in play, in any amounts and in any order. You can use the same peg more than once, and all 7 must be used. **Every peg it passes or lands on goes back to base, even your own.** A 7 can't bring a peg out of base. |
| **6** | Move one of your pegs on the track **backwards** 6 |
| **2-5, 8, 9** | Move forward that many |

- Only an Ace or King brings a peg out of base. If your start spot holds a peg (anyone's, even your own),
  coming out sends it back to base, unless it's your own peg blocking there.
- While choosing a 7 online, you can take steps back off a peg you've moved until all 7 steps are used. The card then finishes automatically.
  For example, move a peg 4, take 2 back, and have 5 left to use.

### Moving, jumping and sending pegs home

- Pegs may **jump** over other pegs, except a blocking peg on its start spot, or any peg in a home row.
- **Landing** on any peg on the track sends it back to base: an opponent's, your partner's, or your own.
- A 7 goes further: it sends back **every** peg it passes as well as the one it lands on, your own
  included.
- Moving backwards with a 6 works the same way. You can't pass a blocking peg, and landing on any peg
  sends it to base.
- Only pegs on the track can be swapped (with a 10) or moved backwards (with a 6). Pegs in base or home
  can't.

### The start spot (blocking)

- A peg brought **straight out of base** with an Ace or King **blocks** its start spot. No peg can pass
  it or land on it, including your own, and it can't be sent back to base.
- It stops blocking as soon as it moves. A 10 swap is the only way for another player to move it.
- A peg that reaches the start spot any other way (for example by moving back with a 6, or by a swap)
  doesn't block.

### Home

- When a peg reaches its home entry it must turn into home, and it must move up the home row by an exact
  count. With 2 spaces left you need a 2 or an Ace; a 3 can't be played on that peg.
- Pegs in home are safe and can't be sent back. No peg may jump another peg in the home row.
- Pegs already in home can keep moving up the row (exact count) with any forward card, including part
  of a 7.
- **Shortcut:** each home entry is 6 holes behind its start spot. A peg that backs up with a 6 onto or
  behind its own home entry turns into home on its next forward move. The classic case is backing up 6
  from the start spot, which lands right on the home entry. A peg only part of the way past its start
  that backs up lands between the entry and the start, and still has to go all the way round.

### Partners and winning

- You play your own pegs until all 4 are home. After that, every card you play moves your **partner's**
  pegs, including bringing them out of base with an Ace or King.
- A 7 that brings your last peg home can use the rest of its count on your partner's pegs.
- Partner pegs are otherwise like anyone else's: landing on one, or passing it with a 7, sends it to base.
- **With partners**, a team wins when all 8 of its pegs are home. **Without partners**, the first player
  with all 4 pegs home wins.

### Six players

The same rules on a bigger, six-sided board, with these differences
(plans and decisions are in [docs/six-player.md](docs/six-player.md)):

- Six players: Red, Green, Orange, Blue, Yellow and Purple, in turn order.
- The deck has both **jokers** (54 cards). A joker is wild: play it as any card, A to K, and it does just
  what that card does. Played as a J, it skips the next player. If you're skipped, laying a joker counts as
  laying a jack, so the skip passes on.
- Each deal is two hands: 5 cards each, then 4.
- **Teams**, picked by the host: everyone for themselves, **3 teams of 2** (players opposite each other:
  Red & Blue, Green & Yellow, Orange & Purple), or **2 teams of 3** (every other seat: Red, Orange & Yellow
  against Green, Blue & Purple).
- Once all your pegs are home, each card you play can move the pegs of **any** teammate who isn't finished
  yet: you pick whose. A **7** can be split across both teammates' pegs, and so can the rest of a 7 that
  brings your last peg home.
- A team wins when all of its pegs are home (12 for a team of 3).

## Running it

Needs [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 and everything else for you).

## Playing online (website)

```
uv run aggervation-web
```

Then open http://localhost:8500.

- **Start a new game** gives you a code like `XU8R-D4FG` and an invite link to send to up to 3 friends
  (or 5, for a six-player game).
- Friends enter the code (or open the link) to join the **waiting room**, where everyone can pick a seat.
  The host can choose 4 or 6 players, pick the teams, put computers in seats, and start the game.
  Empty seats become computers.
- **Hard Mode** (off by default) makes the computers play like experienced players: they keep out of reach,
  stop opponents near home, keep their home row packed, play a jack when it hurts most, keep their best card
  when jacked, and think ahead to how the rest of the hand could go. The default computer is the better match for new
  players. Like a person, it sometimes (1 time in 5) misses that it's been jacked and lays the card it meant
  to play. The host turns Hard Mode on in the waiting room.
  The first person in a game with "kim" in their name (any case: Kim, kimmer, The Kim...) is seated in Green.
- Each player sees the board with their own cards face up and everyone else's face down, on their side of the board.
  Above the list of players, a line says how the teams are set up (for example "2 teams of 3: Red, Orange &
  Yellow vs Green, Blue & Purple", or "Everyone for themselves").
  **Card laid is card played:** clicking a card lays it face up for everyone, and you must play it.
  Cards played this hand stay face up in front of each player, and after each hand there's a short pause
  so everyone can look them over; the next hand is dealt when it ends. When someone folds, everyone sees
  "*Name* folds" (or, for you, "You have no playable Cards, Folding"). In a team game, when a player's last
  peg gets home, everyone sees "*Name* is home!". Any number of games can run at once, each with its own code.
- When the game is over, the host can **Play again** (a new game, same seats and settings) or go **Back to lobby**
  to change seats first. **Quit**, there or in the waiting room, closes the game for everyone when the host
  presses it (everyone goes back to the first page). When anyone else presses it, only they leave, and their seat is freed.
- A peg blocking its start spot has a bar across the track on each side, in its colour: nothing can pass it.
  The bars flash when it first comes out. A card you can't play because of a blocker says so when you tap it.
- When a jacked player lays their card, the jack zooms out from the player who played it with
  "Jacked by ..." (or "... jacked by ..." for everyone else), then zooms back.
- **Marks on pegs**, a checkbox in the waiting room and beside the board, puts a shape on each colour's pegs and beside
  each name, for anyone who finds the colours hard to tell apart: red dot, green plus, orange triangle, blue ring,
  yellow bar, purple square. It's each player's own choice, remembered by their browser, and off to start with.
- Several looks, picked in the waiting room or changed during play with **Your theme** (each player's own choice, remembered by their browser; other players' views stay unchanged):
  **Winter Wonderland** is a snowy version of Up North. It and the holiday themes take over by themselves; see
  [Theme schedule](#theme-schedule).
  **Up North — Lakeside Fire** (the usual default) adds a lakeside campfire backdrop, a smoked-cedar board, recessed holes
  and a pine-and-lake engraving, preserving all 128 original hole positions. **Classic** is the plain original look.
  **Game Day** is an afternoon game on the dining-room table with snacks, a notepad and sunlight through the window.
- Every move is shown: the peg lifts, travels over each hole it passes (into home, too), and settles in its
  new hole. Pegs sent back to base fly home after it lands.
- **Chat**: the button in the bottom corner opens the table chat, in the waiting room and during play.
  The 😀 button adds emoji. It shows a count of new messages while it's closed. Anyone who joins (or comes back) sees the recent
  messages, and the chat is kept if the server restarts. Voice chat isn't built yet; see
  [docs/voice-chat.md](docs/voice-chat.md).
- A **New** badge marks **What's new** when there's an update you haven't seen, and **How to play** until you've opened the lessons
  (each browser remembers).
- **Show Rules**, in the waiting room and beside the board, opens the house rules over the page at any time.
- A game everyone has left is paused, and after 15 minutes it's taken off the server.
- A game nobody has played in for an hour is taken off too, even if pages are still open on it. Playing a card,
  changing the waiting room or chatting all count; just having the page open doesn't.
  Anyone coming back within that time carries on where they left off.
- **Saved games:** a game taken off partway through is saved for a week. The next time anyone who had a seat
  in it opens the site (or its old link), they're asked whether to **Restore saved game** or **Start a new
  game**. Restoring brings it back with the same code and seats, so the others can rejoin with the same link.
  Closing the question without choosing asks again next time. A saved game is let go of when every player
  has chosen a new game, or after a week. Games still in the waiting room are just removed.
- Refreshing or reconnecting puts you back in your seat. If a player drops out, the computer covers their turns
  after 30 seconds until they're back.

Settings (environment variables): `PORT` (default 8500), `HOST` (default `0.0.0.0`),
`AGGRAVATION_BOT_DELAY` (seconds before a computer moves, default 2, time for the last move to be shown),
`AGGRAVATION_HAND_PAUSE` (seconds to look over the cards after each hand, default 5),
`AGGRAVATION_REPORTS_DIR` (where bug reports are saved, default `bug_reports`),
`AGGRAVATION_ABANDON_MINUTES` (how long a game everyone has left is kept, default 15),
`AGGRAVATION_IDLE_MINUTES` (how long a game nobody plays in is kept, default 60),
`AGGRAVATION_SAVED_DAYS` (how long a game taken off partway through is kept to restore, default 7),
`AGGRAVATION_GAMES_DIR` (where games are saved, default `games`),
`AGGRAVATION_PREVIEW_THEMES` (set to 1 on a test site to list the seasonal themes all year, off by default).

**Report a problem:** anyone in a game can press **Report a problem** and describe what went wrong. The server
saves one JSON file per report in the reports folder, holding the description, who sent it, the seats, what
the reporter's page was showing, and the whole game: every hand, the deck, and the history of every hand dealt
(with each player's cards), every card played and every fold since the start. To replay it, open the report
in the admin portal.
With Docker Compose, reports land in `./bug_reports` next to `docker-compose.yml`.

### Theme schedule

These themes take over by themselves every year, by each player's own clock:

| Dates | Theme | Can be picked |
|---|---|---|
| December 20 to 29 | Winter Wonderland, with Santa | On these dates |
| December 30 to January 1 | New Year's Eve | On these dates |
| January 2 to the end of February, except Valentine's week | Winter Wonderland | All year |
| February 8 to 14 | Valentine's Day | On these dates |
| March 11 to 17 | St. Patrick's Day | On these dates |
| The Monday before Easter to Easter Sunday | Easter | On these dates |
| The week ending on Mother's Day, the second Sunday in May | Mother's Day | On these dates |
| The week ending on Memorial Day, the last Monday in May | Memorial Day | On these dates |
| The week ending on Father's Day, the third Sunday in June | Father's Day | On these dates |
| June 28 to July 4 | 4th of July | On these dates |
| The week ending on Labor Day, the first Monday in September | Labor Day | On these dates |
| October 18 to 31 | Halloween | On these dates |
| November 1 to the Sunday before Thanksgiving | Fall Harvest | On these dates |
| Monday to Sunday of Thanksgiving week | Thanksgiving | On these dates |
| The rest of the year | Each player's own pick, or Up North if they never chose one | All year |

Everyone is switched to each one once a year, and can then pick another. Holiday dates are for the United States. How it works, and how to add a theme, are in
[docs/seasonal-themes.md](docs/seasonal-themes.md).

### Admin portal

The same server runs an admin portal on its own port: http://localhost:8501. It asks for the admin key, which is
`AGGRAVATION_ADMIN_KEY` if you set it, otherwise a random key printed in the server log at startup
(`docker compose logs` shows it).

- **Games in progress** lists every game with its players, hand and last activity. Click one to watch it live
  with every hand face up. You can step back through everything played so far; tick **Follow live** to catch up.
  **Send to all rooms**, under the list, puts a message from "Admin" in the chat of every game, waiting rooms included.
- **Bug reports** lists the reports players sent. Click one to see the description and replay the game from
  the first deal: step one play at a time (arrow keys), jump a whole hand (Page Up / Page Down), drag the slider,
  or click any line in the list of plays. It opens at the moment the report was sent.
  Each report has a status (**Reported**, **Reviewed+Bug**, **Reviewed-Closed**) and a comment you set from the
  report page (Ctrl+Enter saves). Earlier changes are kept. The list can be filtered by status, and
  **Hide closed** (on by default) leaves out Reviewed-Closed reports. Reviews are saved in the report files.
- **Finished games** lists every game that's over: played to the end, abandoned (a saved game nobody restored within a week, or that every player turned down), or (in
  older games) replaced by the host restoring a copied game. It shows who played, who won, how many plays and how long it took.
  Filter it to single-player or multiplayer games, and click one to replay it from the first deal.
- **Stats** counts the finished games: single player (one person and computers) and multiplayer (two or more
  people), how many were played to the end or abandoned, how often people beat the computers, the average
  game length, partners on or off, wins by colour, and each player's games and wins (by the name they typed).

While watching or replaying a game, **Find** picks out plays: choose a player, a card, or both, and the matching
turns light up in the list. The arrows beside it step from one match to the next. Going to a turn shows the board
as it was, then moves the pegs as in the game. Untick **Animate moves** to go straight to where they ended up.

Watching from the admin portal doesn't add you to the game. The admin port only listens on this computer
(`ADMIN_HOST`, default `127.0.0.1`; `ADMIN_PORT`, default 8501). Docker Compose publishes it on `127.0.0.1` only,
so to use it on a hosted server, reach it through an SSH tunnel rather than opening the port.

With Docker: `docker compose up --build -d`, then open http://localhost:8500 (`docker compose down` stops it;
set `AGGRAVATION_PORT=8080` to use another port).

To host it, build the included `Dockerfile` on any service that runs containers. Run a single instance:
each game is played on one server.

### Updating the live site

```
tools/deploy.sh
```

This rebuilds and restarts the Docker container, waits until the new version answers, then clears Cloudflare's cache for the
game's address, so nobody is sent old files. Other sites on the same domain keep their cache. To clear the cache without
updating the site, run `tools/deploy.sh --purge-only`.

It needs three settings in `.env` (kept out of git), and changes nothing if one is missing:

| Setting | What it is |
|---|---|
| `CLOUDFLARE_API_TOKEN` | An API token with one permission, **Zone > Cache Purge > Purge**, for your domain only. Make it in Cloudflare under **My Profile > API Tokens > Create Token > Create Custom Token** |
| `CLOUDFLARE_ZONE_ID` | The domain's zone ID, on its Overview page in Cloudflare |
| `CLOUDFLARE_HOSTNAME` | The game's address, such as `game.example.com` |

**Restarting keeps games.** Games are saved to the games folder (`AGGRAVATION_GAMES_DIR`, `./games` with Docker
Compose) a couple of seconds after each change, and again when the server stops. When it starts, it brings them
back, and players' pages reconnect by themselves. Restarting with `docker compose up --build -d` loses nothing;
a crash loses at most the last couple of seconds. Inside the folder:

- `active/` has one file per game on the server now. Games saved by an older version of the server are upgraded
  when they're loaded. A file that can't be loaded is renamed to `.bad` and skipped.
- `saved/` has one file per game taken off partway through, waiting for a player to restore it. It's deleted
  when the game is restored, turned down by every player, or a week old.
- `history/` has one gzipped file per finished game (`<id>.json.gz`, with the whole game, for replaying), and
  `index.jsonl`, one line per finished game, which the admin portal's list and stats are read from. Games
  finished before gzipping started are plain `<id>.json`. The admin portal replays both, so you can gzip them
  to save space (`gzip games/history/*.json`). Leave `index.jsonl` as it is.

**Open pages update themselves.** After an update, pages already open in a browser reload to the new version
by themselves. Players in a game keep their seat. The admin portal keeps what you were looking at, but waits
until an unsaved bug-report review is saved.

## Desktop version

```
uv run aggervation
```

### How to play

- **Choose players:** click each seat to switch it between Human and Computer, then **Start game**.
- **Partners:** players opposite each other are a team (Red & Blue vs Green & Yellow). Once all your pegs
  are home you play your partner's. Switch partners off on the setup screen for every-player-alone games.
- The current player's hand is shown in the middle of the board.
- **Pick a card** (click it or press its number), then **click the peg** to move. Pegs you can move have a white ring.
- **10:** click your peg, then the peg to swap with.
- **7:** click a peg, then the numbered marker where it should go. Keep going until all 7 spaces are used.
- **Card laid is card played:** once you pick a card you can't switch to another.
- **Esc** or right-click starts the peg choice over (the card stays picked).
- Players who can't play any card fold automatically until the next hand. The corner panels show each
  player's cards left, who's folded, and the dealer.
- Pegs moved by the last play have a coloured ring; the last few moves are listed under the cards.
- **Computer turns** pause briefly so you can follow them; press **Space** to hurry them.
- **Two or more people:** hands are hidden between turns. Pass the computer and click when ready.
- **N** starts over (back to choosing players). After a win, click **Play again**.

## Tests

```
uv run --with pytest pytest
```

To check the code for mistakes and untidiness (ruff, set up in `pyproject.toml`):

```
uv run ruff check .
```

Tests run in parallel on every CPU (pytest-xdist, set up in `pyproject.toml`). To run one test or
file on its own, add `-n0`, for example `uv run --with pytest pytest -n0 tests/test_rules.py`.

`tests/test_state_checks.py` plays random games on both boards and checks after every play that
everything adds up (each peg is where its moves say it is, and no cards are missing). It plays one
game per setup. For a longer search, after changing the rules or the computers:

```
AGGRAVATION_TEST_GAMES=20 uv run --with pytest pytest tests/test_state_checks.py
```

To see how Hard Mode does against the default computer, play them against each other (many games at
once, on every CPU):

```
uv run python tools/bot_match.py -n 200
uv run python tools/bot_match.py -n 200 --six   # six players, two teams of 3
```

## Project layout

| Path | What it is |
| --- | --- |
| `src/aggervation/main.py` | The window: setup screen, turns, pass-the-screen, game over |
| `src/aggervation/view.py` | Board geometry and drawing |
| `src/aggervation/selection.py` | Turning clicks into a play (card, then peg) |
| `src/aggervation/bot.py` | The computer player (the default) |
| `src/aggervation/hard_bot.py` | The Hard Mode computer player |
| `tools/bot_match.py` | Plays Hard Mode against the default computer and counts the wins |
| `docs/advanced-bot-strategy.md` | Plans and strategy ideas for a "Hard Mode" computer player |
| `docs/voice-chat.md` | What adding voice chat would take |
| `docs/six-player.md` | The six-player game: rules decisions and how it's built |
| `src/aggervation/web/server.py` | The website: pages, creating games, live connections |
| `src/aggervation/web/rooms.py` | One online game: codes, waiting room, seats, turns, chat |
| `src/aggervation/web/manager.py` | All the games on the server, and timed-out games waiting to be restored |
| `src/aggervation/web/views.py` | What each player sees of a game, and the admin portal's views |
| `src/aggervation/web/settings.py` | Timings and limits for online games |
| `src/aggervation/web/reports.py` | Saving players' bug reports |
| `src/aggervation/web/tutorial.py` | The How to play lessons: their boards, cards and words |
| `src/aggervation/web/static/voice/` | The lessons read aloud: one recording per line |
| `tools/record_lessons.py` | Makes those recordings (free, on your own computer). Run it after changing a lesson's words |
| `src/aggervation/web/store.py` | Saving games to disk (kept across restarts), saved games waiting to be restored, finished games, and stats |
| `src/aggervation/web/admin.py` | The admin portal (its own port): games list, live watching, bug reports |
| `src/aggervation/web/admin_static/` | The admin portal's page, including the replay viewer |
| `src/aggervation/web/static/` | The web page: HTML, CSS, and its scripts in `js/` |
| `src/aggervation/web/static/changes.html` | The "What's new" page, opened from the home page. Add each update at the top |
| `src/aggervation/game.py` | Dealing, turn order, folding, jack skips, winning |
| `src/aggervation/replay.py` | How the pegs moved in each turn of a recorded game, for the replay viewer |
| `src/aggervation/rules.py` | What each card allows and carrying out moves |
| `src/aggervation/models.py` | Pegs, positions, players |
| `src/aggervation/boards.py` | The 4- and 6-player boards: seats, deal and team sizes |
| `src/aggervation/versioning.py` | Upgrading saved games from older versions |
| `src/aggervation/cards.py` | Cards and the deck |
| `src/aggervation/layout_data.py` | Hole positions, generated from the board art (don't edit) |
| `src/aggervation/layout_data_6.py` | The same for the 6-player board (don't edit) |
| `tools/deploy.sh` | Updates the live site: rebuilds the Docker container, then clears Cloudflare's cache |
| `tools/extract_layout.py` | Reads the board SVGs and writes `layout_data.py` and `layout_data_6.py` |
| `basics/` | Board artwork (Illustrator + SVG) and the rules |
| `tests/` | Tests for the layout, rules, game flow, clicking, the bot and the app |

## Changing the board art

The game reads hole positions from `basics/Aggravation 4 Player Full Size.svg` and
`basics/Aggravation 6 Player Full Size.svg`. After editing a board in Illustrator:

1. Export it over that SVG. Keep the named rectangles `Red_base_zone`, `Red_start_zone`, `Red_home_zone`
   (and the same for each of the other colours) covering each player's holes.
2. Run `uv run python tools/extract_layout.py`. It writes `layout_data.py` and `layout_data_6.py`. It checks
   there are 96 track holes (144 on the 6-player board) and 4 base and 4 home holes per player, and stops
   with a message if not.
3. Run the tests.
