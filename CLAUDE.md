# CLAUDE.md

Notes for working in this repo. The README covers the rules and how to play and run the game. Read
it before changing game behaviour.

## What this is

**Aggravation** is a four-player board game played with cards instead of dice, using house rules. This
repo has two front ends that share one game engine:

- **Desktop** (pygame, hot-seat): `uv run aggervation` runs `aggervation.main:main`.
- **Website** (FastAPI, WebSockets, plain JS): `uv run aggervation-web` runs `aggervation.web.server:main`.
  The game is on :8500. The admin portal runs in the same process on 127.0.0.1:8501.

The package is spelled **`aggervation`**; the game is spelled **Aggravation**. Both spellings are
intentional and in use, so don't "fix" either one.

## Commands

```
uv run --with pytest pytest                 # all tests, in parallel (pytest-xdist; -n auto is set in pyproject.toml)
uv run --with pytest pytest -n0 tests/test_rules.py -k seven   # -n0: one test, no workers to start
AGGRAVATION_TEST_GAMES=20 uv run --with pytest pytest tests/test_state_checks.py   # longer random-game search
uv run ruff check .                         # lint (add --fix for the safe fixes)
uv run aggervation-web                      # website; admin key is printed in the log
uv run python tools/extract_layout.py       # regenerate layout_data*.py after editing a board SVG
tools/deploy.sh                             # update the live site: docker compose up --build -d, then clear Cloudflare's cache
```

Python 3.12 is managed by uv (`uv.lock` is committed). Lint with `uv run ruff check .` (ruff's default rules,
set up in `pyproject.toml`; `--fix` applies the safe fixes). Keep it clean. When a rule is wrong for one line, add
`# noqa: CODE - why` rather than turning the rule off. ruff's formatter isn't used. The JavaScript has no build
step and no tests.

## Architecture

Dependencies point one way: `cards` → `models` → `rules` → `game` → `bot`. Then the front ends sit on
top: `selection`/`view`/`main` for pygame, and `web/*` for the site.

- `layout_data.py` / `layout_data_6.py`: hole coordinates generated from `basics/*.svg` by
  `tools/extract_layout.py`. **Don't edit them by hand.** 96 track holes on the 4-player board, 144 on the
  6-player one, and 4 base and 4 home holes per colour.
- `boards.py`: `BOARD_4` and `BOARD_6`: seats in turn order, layout, hand sizes, jokers, allowed team sizes.
  Every `Player` carries its `board`, and the rules read the track length and start holes from it, so one
  server runs both sizes. There are no 4-player defaults to fall back on: `Player` needs its `board`, the
  rules' geometry helpers need one, and `PegPos.track(hole)` wraps only when given the track length. (A
  hidden 96 once put Yellow's pegs on Red's start.) Only the desktop game uses `BOARD_4` directly. The
  six-player rules and decisions are in `docs/six-player.md`.
- `models.py`: `PegPos(zone, index)` with zones BASE/TRACK/HOME. `Peg.travelled` counts steps from the
  player's start hole (90 = home entry; negative means just behind the start). `Peg.blocking` is set
  when an A/K brings a peg out onto its start. A peg's hole and `travelled` must agree:
  `rules.board_problems()` checks that, and `Game.problems()` adds the cards and turn. The server runs it
  after every play (`Room._check`) and saves a bug report the first time a game stops adding up.
- `rules.py`: pure functions over `list[Player]`. `legal_moves()` generates candidate `Move`s and filters
  them. `apply_move()` mutates a board, so call `copy_pegs()` first to try one out. 7-splits are
  built piece by piece (`seven_choices`, `seven_preview`, `is_legal_seven`), because one peg may move
  more than once. The module docstring is the authoritative summary of the rules as coded.
- `game.py`: stateful `Game`. It handles deals (per board: 5/4/4 from 52 cards, or 5/4 from 54 with
  jokers), turn order, jack skips (`skip_pending`), auto-folding, teams (`team_size` 1, 2 or 3;
  `controlled_colors` switches to unfinished teammates' pegs once yours are all home, and a move for a
  teammate's pegs carries `Move.color`; a 7 is always played as yourself, its teammates' parts in
  `Move.partner_splits` as `(color, peg, steps)`, and may be split across both teammates), jokers (`play_card(card, move, as_rank)`), and winning. No pygame here. `to_state()`/`from_state()` serialize the whole
  game, used for saving rooms, suspended games and bug reports. `history` records every deal, play and fold, and
  `last_paths` drives the move animation on the page. `hold_deal`/`deal_pending` let the website
  pause between hands.
- `replay.py`: `turn_paths()` rebuilds each recorded turn's peg routes from `history` (the same as
  `Game.last_paths`), so the admin viewer can animate any game, old ones included. It reads `Move.describe()`'s
  text, so keep the two in step (`tests/test_replay.py` checks).
- `bot.py`: greedy one-ply search. It tries every legal move, scores it with `evaluate()`, and picks
  randomly among ties. It packs its home "high and tight" (`HOME_DEPTH`, for any card) and prefers to leave
  a peg where a 6 would take it back to its home entry (`SIX_BONUS`), which are basic play. Beyond that, it stays the default computer player, a good match for new players: don't
  make it smarter. Like a person, it sometimes misses that it's been jacked (1 time in 5, `MISS_JACK`)
  and lays the card it meant to play.
- `hard_bot.py`: Hard Mode, chosen by the host (`Room.hard`). It scores every play with a richer score, then plays the best few
  out to the end of the hand against random deals of the unseen cards (`look_ahead`), which is where most of its strength
  comes from. It has time limits (`THINK_SECONDS` and others), since players are waiting and all games share one process. The score:
  danger from opponents' next card (by the odds they hold it), opponents near home, home-row packing,
  blocking, parking for the partner, when a jack hurts most, what to lay when jacked, and what the rest of the hand could do. Ideas and what's
  built are in `docs/advanced-bot-strategy.md`. `tools/bot_match.py` plays it against `bot.py`; run
  it after changing either one.
- `web/rooms.py`, `web/manager.py`, `web/views.py`, `web/settings.py`: `RoomManager` (manager.py) →
  `Room` (rooms.py; lobby/playing/over) wraps a `Game`. Timings and limits are in `settings.py`; code reads them
  as `settings.NAME` so tests can monkeypatch them. What each player and the admin portal sees is built by
  the `RoomViews` mixin in `views.py`, which `Room` inherits. It covers seats, the host,
  computer seats, disconnect grace (a computer covers after 30s), and cleanup of abandoned rooms and rooms no person has
  acted in for an hour (`last_human`, set by `_human_acted()`; reconnecting doesn't count). A game removed
  partway through is suspended, not ended (`RoomManager.suspend`): `manager.saved` keeps its `to_state()` and
  its ready-made "abandoned" record for `KEEP_SAVED` (7 days). It's offered to its seated players through
  `/api/saved` until one restores it (same code and seats) or all of them decline. `room.view(token)`
  builds each player's **private** view, where other hands are hidden. `turn_seq` increments on every play,
  and stale requests are rejected. Card and move choices are sent as **indexes** into the server's lists.
  A joker is sent with `as` (the rank it's played as); its moves are listed per rank in the view's `joker`.
  Chat (`Room.say`) is kept in `room.chat` and sent as its own `chat` message, not in the view, so a
  message doesn't redraw the table. The admin portal's message to all rooms (`Room.admin_say`) goes there too, marked `admin`. It sets `dirty` but not `_touch()`, so chatting never delays a computer's turn.
- `web/server.py`: HTTP and `/ws/{code}`. Each client message is dispatched by `handle()` and followed by
  `broadcast()`, which sends every socket its own view. A background `computer_turns()` loop (every 0.25s)
  plays bot turns, ends hand reviews, cleans up abandoned rooms, and every 2s saves changed rooms to disk.
  Each game's tick is guarded: an error is logged, that game waits longer before each retry (up to a
  minute), and the first error saves an automatic bug report (`Room.computer_failed`). If Hard Mode
  raises, the simple bot plays that turn instead. Hard Mode thinks in another thread, on a copy of the game
  (`hard_turn()`, `Room.hard_choice()`), so other games carry on; its play is dropped if the turn has changed by then. Don't remove the guard: without it, one error stops
  computers in every game. Games are played in memory, so run one process.
- `web/tutorial.py`: the How to play lessons at `/learn` (`LESSONS`), played over `/ws/learn` on a `PracticeRoom` the
  manager never sees, so nothing is saved, listed or counted. Moves come from the real rules; `LessonGame` changes
  only the turn order. A lesson's text states rules, so check it when a rule changes.
  Every line it can say (`lines_to_read()`) has a recording in `static/voice/` for the Read aloud checkbox: after
  changing the words, run `tools/record_lessons.py` (its docstring says how). A test fails if one is missing.
- `web/store.py`: JSON files in `AGGRAVATION_GAMES_DIR` (default `games/`). `active/<code>.json` holds rooms
  saved for restarts (`Room.to_state()`/`from_state()`; `dirty` is set by `_touch()`). `saved/<code>.json`
  holds suspended games waiting to be restored (`manager.take_saved_changes()` says what to write or delete). `history/<id>.json.gz`
  (plain `.json` in older games; both are read) holds finished games in full, and `history/index.jsonl` holds one summary line each. Stats are computed
  from the index, so there's no separate counter. A room makes its finished record in `_finish()`, which runs
  when a game is won or abandoned ("replaced" only appears in records from before the host's restore was removed). A game nobody
  played a card in isn't kept or counted, unless there's a bug report about it (`worth_keeping()`). The server collects records with
  `manager.take_finished()`. Rooms don't do file I/O themselves. Writes are temp-file-plus-rename with no
  fsync, run in a worker thread.
- `web/admin.py`: a second FastAPI app that watches the same `manager`. Every route needs the
  `X-Admin-Key` header (`AGGRAVATION_ADMIN_KEY`, or a random key printed at startup). It covers live
  watching, the bug-report list and review, and the replay viewer in `admin_static/`.
- `web/reports.py`: bug reports, one JSON file each in `AGGRAVATION_REPORTS_DIR` (default `bug_reports/`,
  which is git-ignored). Each includes the full `game` state, so the admin portal can replay a report.
- `web/freshness.py`: cache busting. **The site is hosted behind Cloudflare**, so any change players need to see
  must reach them past its cache. Pages, and files asked for without a version, are sent `Cache-Control: no-cache`.
  Asset URLs in the pages get `?v=<hash of static files>`, and a file asked for by the current version may be kept for
  a year, by Cloudflare too: any change to the files makes a new address. So link new scripts, styles and images from
  the HTML as `/static/...`, which adds the version. Files named in CSS or JS (such as the theme backgrounds) don't
  get one, so they're re-checked each time; don't give them a long cache time unless their address changes with them. Each page reads its own version from its script's `?v=`. The game page
  reloads when an update's `version` differs, or, when it's not in a game, when `/api/version` does (checked
  when the tab is looked at again). The admin page checks its own `/api/version` every 30s and reloads, keeping
  its view and filters, but it waits while a bug-report review has unsaved edits.
  `tools/deploy.sh` also clears Cloudflare's cache for the game's hostname after each update; always update the live site with it,
  not with `docker compose` alone.
  **Keep this in place.** Stale scripts have made fixes look broken before.
- `web/static/js/*.js`: the page, as plain scripts (no build step, no modules) that `index.html` loads in
  order with `defer`. They share their top-level names: a file may use anything from the files before it at
  load time, and any function once the page has loaded. `theme.js` (which theme to show, and `SEASONS`, the ones everyone is switched to once a year) runs in the `<head>`, on the What's new page too. `common.js` (shared state and helpers) comes first after it and
  `main.js` (start-up) last. A new file must be added to `index.html` (a test checks this). The files:
  `boardart` (the empty board: wood, holes, engraving) and `peganim` (pegs travelling hole by hole), which the
  admin viewer uses too, so they must use nothing from the other files, `pegmarks` (the "Marks on pegs" checkbox; the shapes are in `boardart`), `home`, `connection` (the socket and `onState`), `screens` (lobby, dialogs, saved games, reports), `table`
  (turn messages and each seat's cards), `board` (SVG from `/api/layout`), `moves` (peg animation, blocker
  gates), `effects` (confetti, dealing, jack and fold announcements), `play` (choosing a card and pegs),
  `chat`, `awake` (keeps a phone's screen on during a game),
  `learn` (the How to play lessons), `badges` (the "New" badges on What's new, until its newest entries are seen, and on How to play, until it's opened;
  the What's new page loads it too). `newyear` (the New Year's fireworks and clock). Themes: Up North/`lakeside`, the default; Winter Wonderland/`snow`; Classic/`default`; Game Day/`gameday`; and only in their seasons, Winter Wonderland with Santa/`winter`, New Year's Eve/`newyear` and eleven holidays (Valentine's Day to Thanksgiving). All but Classic and Game Day share Up North's layout (`.up-north`); the holidays share the `.holiday` rules and set only colours, words and a picture. `SEASONS` in `theme.js` has the dates each takes over, every year (`docs/seasonal-themes.md`, which also says how to add one; the README has the schedule as a table, so keep it in step). All game
  logic is on the server. The page only shows state and sends indexes.

## Conventions

- **Rules live in several places, so keep them in sync** when a rule changes: the `rules.py` docstring,
  the README "Rules" section, the Show Rules dialog in `web/static/index.html`, and the lessons in `web/tutorial.py`. `basics/rules.txt`
  holds the original house rules as printed on the board, so leave it alone.
- Docs and user-facing text are plain, short, everyday English (see the README). Code comments explain why.
- When players will notice a change, add it to the top of `web/static/changes.html` (the "What's new" page at
  `/whats-new`), in a sentence or two written for players. **Only player-facing changes go there**: nothing
  about the admin portal, tests, tools or code clean-up.
- Update the README's "Project layout" table and settings list when you add modules or env vars.
- Put design notes, strategy and plans under `docs/` and link them from the README. Don't keep them only in
  local memory.
- Tests use seeded `random.Random` and build boards directly. `tests/test_web.py` drives the server through
  FastAPI's `TestClient`, and an autouse fixture zeroes `HAND_PAUSE`. New timing constants in `settings.py`
  may need the same treatment.
- `tests/conftest.py` points `AGGRAVATION_GAMES_DIR` at a temp folder for every test.
- `tests/test_state_checks.py` plays random games on both boards and checks `Game.problems()` after every
  play. Run the longer search after changing the rules or the bots.
- If you add a field to `Room` that matters after a restart, add it to `Room.to_state()`/`_from_state()`.
- **Saved state must migrate.** When the shape of `Game.to_state()` or `Room.to_state()` changes, bump
  `STATE_VERSION`/`SAVE_VERSION` and add a step to `Game.STATE_MIGRATIONS`/`Room.SAVE_MIGRATIONS`
  (see `versioning.py`) that turns the old shape into the new one. That way games in progress come back
  after a restart, and old bug reports still load. Add a test that loads a save in the old
  shape. For an added field that has a safe default, reading it with `data.get(...)` is fine and needs
  no new version. If an old save really can't be converted, **tell the user plainly, before the change
  ships, that restarting the server will lose the games in progress.** Files that fail to load are put
  aside as `.bad`.
- `bug_reports/`, `games/`, `output/` and `.env` (which holds the admin key) are local files. Don't commit them.

## Environment variables

`PORT`, `HOST`, `ADMIN_PORT`, `ADMIN_HOST`, `AGGRAVATION_ADMIN_KEY`, `AGGRAVATION_BOT_DELAY`,
`AGGRAVATION_HAND_PAUSE`, `AGGRAVATION_REPORTS_DIR`, `AGGRAVATION_ABANDON_MINUTES`, `AGGRAVATION_IDLE_MINUTES`, `AGGRAVATION_SAVED_DAYS`, `AGGRAVATION_GAMES_DIR`, `AGGRAVATION_PREVIEW_THEMES`. `tools/deploy.sh` alone reads
`CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ZONE_ID` and `CLOUDFLARE_HOSTNAME`. The README has the defaults.
