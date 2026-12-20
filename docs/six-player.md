# Six-player game

Plan and decisions for the 6-player version, worked on in the `six-player` branch.

## Rules

The rules are the same as the 4-player game, except for these:

- **Board:** `basics/Aggravation 6 Player Full Size.svg`. It has 144 track holes, 24 per seat, as on
  the 4-player board. Each home entry is 6 holes before that colour's start, so a peg goes 138 steps
  to reach it (90 on the 4-player board).
- **Seats, in turn order:** Red, Green, Orange, Blue, Yellow, Purple.
- **Deck:** 52 cards plus 2 jokers. A joker is wild: play it as any card (A to K), and it does
  exactly what that card does. A joker played as a J skips the next player, and a skipped
  player may lay a joker as a J to pass the skip on.
  Jokers are only in the 6-player game.
- **Deal:** a 5-card hand, then a 4-card hand (6 × 9 = 54, one full deck per deal). The dealer
  moves one seat left after each deal, as in the 4-player game.
- **Teams:** the host picks one of these:
  - **Everyone for themselves**
  - **3 teams of 2**: players opposite each other (Red & Blue, Green & Yellow, Orange & Purple)
  - **2 teams of 3**: every other seat (Red, Orange & Yellow against Green, Blue & Purple)
- **Finishing on a team:** once all your pegs are home, you play for your team. With each card
  you can move the pegs of **any** teammate who isn't finished yet. A **7** can be split across
  both teammates' pegs, and so can the rest of a 7 that brings your last peg home. A team wins when
  all its pegs are home (12 for a team of 3).

## How it's built

- The hole positions come from `tools/extract_layout.py`, which writes `layout_data.py` (4 players)
  and `layout_data_6.py` (6 players). Where two runs of holes meet at a sharp angle on the hexagon,
  three holes sit close together. "Always step to the nearest hole" cut those corners, so the
  extractor now searches for the path that visits every hole once.
- `boards.py` gives each board its track length, seats and turn order. Every `Player` carries its
  board, so the rules work out positions on the right one, and one server can run 4- and 6-player
  games side by side.
- Teams are a team size (1, 2 or 3). Your teammates are spaced evenly around the table.
- A joker is played by naming the card it stands for (`as_rank`). The rules only ever see that
  card, so the moves themselves didn't change.
- Saved games record the board and team size; older saves load as 4-player games.
- A 7 is always played as yourself: each part says whose peg it moves (`Move.partner_splits`
  holds the teammates' parts). Spread over two teammates' 8 pegs, a 7 can end thousands of
  different ways, so `rules._ally_splits` searches by the board each part leaves rather than by
  the order of the parts (many orders end the same). Even so, listing every one takes up to about
  2 seconds when all 8 of those pegs are out. The page doesn't list them: it builds a 7 a step
  at a time. Hard Mode ranks them by its quick score and scores only the best 40 in full
  (`hard_bot.SHORTLIST`). In test games, the slowest computer move took under 2 seconds.

## Not planned yet

- The desktop (pygame) version stays 4-player.
