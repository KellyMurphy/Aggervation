# Advanced bot: strategy to build in

Plays an experienced player makes that the current computer player doesn't.

The current bot ([src/aggervation/bot.py](../src/aggervation/bot.py)) tries every legal play and scores
the board that results. The score counts how far pegs have travelled, adds bonuses for pegs in home
and for blocking pegs, and subtracts 0.7 × the opponents' score. It looks one move ahead and knows
nothing about its partner's cards or about timing. That means it will never find the plays below,
because each one pays off turns later.

## How it fits in: a Hard Mode setting

Decided 2026-12-01: the advanced bot is an option, not a replacement.

- **The current bot stays the default.** It's a good match for new and casual players, so don't make
  it smarter or change how it plays. (Three bits of basic play have been added since: packing home,
  keeping a peg in range of the 6 shortcut, and keeping a block shut while it holds up an opponent.)
- **The advanced bot is "Hard Mode",** a setting you choose for the computer players.
- Build the advanced bot as its own player alongside `bot.py`, so the two can be compared and played
  against each other.

**Built (first version):** [src/aggervation/hard_bot.py](../src/aggervation/hard_bot.py). The host turns
it on in the waiting room. Its score covers these strategies:

| Strategy | How the score covers it |
| --- | --- |
| 1. Wait before your partner's home entry | A small bonus for a peg 1–4 spots before it, while the partner has a peg far from home |
| 2. Knock back and block | A bigger blocking bonus, plus the rest-of-hand look below (it sees an A or K left to come out with) |
| 3. Start spot and the 6 shortcut | The rest-of-hand look sees what a 6 left in hand could do next turn |
| 4. Pack the home row | Points off for each peg still to come in that can't reach a free home spot |
| 5. Off the home entry | Comes from strategy 7: a peg on the board can be hit, one in home can't |
| 6. Stop opponents near home | Steps past 60 count extra (more for a player's last peg), and opponents count 0.8, not 0.7 |
| 7. Out of reach | Each peg that an opponent's next card could hit (1–13 in front, 6 behind, or on their start) loses part of its value. How much depends on the chance they hold that card, worked out from the cards not seen yet this deal |

It also scores, for every play, what the cards left in hand could do next turn.

**Jacks** (added 2026-12-21):

- A jack is worth more when the player it skips could hit one of Hard Mode's pegs, or bring a peg
  home, with their next card (half of what that threatens, since skipping only delays it a turn).
  If the next player still holding cards is a teammate (the players between have folded), a jack
  counts against the play.
- When jacked, it lays the card the rest of its hand will miss least, instead of a fixed order. A
  jack still goes first, since it passes the skip on, unless that would skip a teammate.
- Against the default computer this made no clear difference (4 players: 76% both ways; every player
  for themselves: 68% vs 67%; 6 players: 81% vs 79%; all within the margin). Jacks don't come up
  often, so it mostly makes the plays look right.

The default computer now misses that it's been jacked 1 time in 5 (`MISS_JACK` in `bot.py`) and lays
the card it would have played, as people do. It's a mistake, not a strategy, so it fits "don't make it
smarter". Hard Mode always notices.

**Looking ahead, and playing fair** (added 2026-12-23):

- **Looking ahead:** for its best 6 plays, Hard Mode deals the cards nobody has seen out at random, up to
  16 times, and plays out the rest of the hand with everyone making simple plays. Where that leads, on
  average, counts 4 times as much as how the play looks now.
- **High and tight:** each hole a peg sits up its home counts, whatever the card, like the default computer.
- **10s:** a peg that's well along loses value when an opponent could swap it away.
- **Blocks:** worth more for each opponent's peg stuck behind them, and less for each teammate's.
- **No peeking:** it used to count folded cards as seen, though nobody is shown them. Now it only counts
  cards laid face up.
- **A watchdog:** after about a second it goes with the best play found so far, at random if several tie.

Each version against the Hard Mode before it (4 players, partners; 50% means no difference):

| Version | Won | Games |
| --- | --- | --- |
| No peeking alone | 49.0% ± 3.5 | 800 |
| No peeking, 10s | 49.6% ± 3.5 | 800 |
| No peeking, blocks | 48.1% ± 3.5 | 800 |
| No peeking, looking ahead a little (4 plays, 6 deals, counting once) | 51.7% ± 4.9 | 400 |
| All of it, looking ahead a little | 53.0% ± 4.9 | 400 |
| **All of it, looking ahead more (as built)** | **63.5% ± 4.7** | 400 |

Against the default computer, as built: 83.5% ± 5.1 of 200 games with 4 players, and 91.7% ± 7.0 of 60 with 6
(partners on). It takes about 0.1 s a play with 4 players and 0.2 s with 6. The slowest seen was 1.2 s.

So looking ahead is what makes it stronger. The other changes made no difference that could be measured
on their own. To go further, try more deals or smarter plays inside the look-ahead before adding rules.

Not built yet: working out what the partner holds from how they play.

**Testing it:** `uv run python tools/bot_match.py -n 200` plays Hard Mode against the default bot.
The two teams swap seats every game. `--easy-vs-easy` checks the match itself, and should come out
near 50%.

Results on 2026-12-01 (200 games each):

| Match | Hard Mode won |
| --- | --- |
| Partners on | 79% ± 6% |
| Partners off (Hard in Red & Blue's seats, but not a team) | 74% ± 6% |
| Default against default (the check) | 49% ± 7% |

Hard Mode took about 10 ms per play on average, and 0.9 s for its slowest play.

**Keep it fast.** Scoring the rest of the hand for every possible play adds up quickly. A hand of
three 7s with three pegs out once took nearly a minute for one play, because every way of splitting
one 7 was scored against every way of splitting the next. Now each board is scored once, cards of the
same rank are tried once, and a 7 left in hand is judged by moving one peg all 7. `bot_match.py`
prints the slowest play, so check it after changing the bot.

## 1. Wait just before your partner's home entry

A peg parked just before your **partner's** home entry lets your partner play a 10 to swap onto
that spot and go straight home.

- Stay there when you have other pegs you can play instead.

## 2. Knock your own peg back to base, then block

With a card to come out (A or K) plus a 6, or plus any move that lands on your own peg, it can pay
to send your own peg back to base on purpose. You then bring it out onto your start spot as a
**blocking** peg, which no peg can pass or land on.

- **The goal is to make your opponents fold:** keep them stuck behind the block so they can't get
  home.
- **The block also stops your partner.** Open it to let your partner through if you can, before
  they would have to fold their hand.
- **Weighing it up:** if your partner has other pegs they can likely play, keep it blocked. If the
  block is about to make your partner fold, open it.

This needs the rule that landing on your own peg sends it back to base (added 2026-11-30, from bug
report `20261130-010403-8TV8-6366-79c264`).

## 3. Keep a peg on your start spot for the 6 shortcut

A peg on its own start spot that backs up 6 lands exactly on its home entry, so its next forward
move goes straight into home instead of all the way round the board. The game already supports
this shortcut.

- A peg on start plus a 6 in hand is a strong combination.
- That's another reason not to hurry a peg off its start spot, on top of its blocking value
  (strategy 2).

**In the default computer too** (2026-12-24, from bug report `20261224-182442-MFP2-WCGU-034219`): Blue,
playing for Red, used a 9 to take Red's peg off its start when another peg could have used the card, and
Red held a 6. To the bot the two moves were a tie. It now gives 5 points (`SIX_BONUS`) to a team peg on its
start or up to 5 spots behind it, as basic play, like packing home. With the bonus it won 57.1% ± 3.1 of
1,000 games (4 players, partners on) against the bot without it. Not measured with 6 players.

## Swap start spots with your partner, but not too soon

When you and your partner each have a peg on your own start spots, a 10 that swaps them puts both
pegs halfway round the board (from Kelly, 2026-12-23).

- **Wait a turn if the hand has just been dealt:** your partner may hold a 6, and backing up 6 from
  their start is the shortcut home (strategy 3), which is worth more than half a lap.
- If they've had a turn and didn't back up, they probably don't have a 6, so swap.

## Ideas from watching people play

These come from replaying finished games and comparing each human play with what the current bot
would have played in the same spot. So far that's one game, `20261201-113238-CXNU-CW6J-f47b86`:
Kelly (RED) with three computers, partners on, which GREEN and YELLOW won. Kelly made 45 plays.
In 15 of them only one play was possible, and 39 of them were what the bot would have picked. The 6
that differed are below. One game is a small sample, so treat these as leads to test, not rules.

### 4. Keep the home row packed to the far end

Home has 4 spots, and no peg may jump another in home. A peg that stops near the front of home
leaves the spots beyond it out of reach for the pegs still to come, until it's moved up by an exact
small card.

- Kelly moved pegs up inside home on purpose. Play 161: an A moved a peg from the first home spot
  to the second, which reopened the way in for the last peg on the board. Play 86: a split 7 moved
  one peg to the back of home and took the peg waiting at the home entry in behind it.
- The bot sees a move inside home as only 1 step of progress, so it does this only when nothing
  else scores better.
- **To build in:** count how many pegs are still to come in against how many home spots they can
  still reach, and take points off for each one short. Prefer entering home as deep as possible.

### 5. Get pegs off the home entry and into home

A peg on its home entry is still on the board, where it can be landed on. In play 86 Kelly used a
7 to put that peg into home, instead of the bot's choice (a 10 swap that moved another peg much
further). Exact counts into home are hard to come by, so a card that gives one now is worth more
than its step count.

### 6. Stop an opponent's peg that's about to go home

Play 150: GREEN's last peg was sitting on GREEN's home entry. Kelly used a 10 to swap it far back,
even though Kelly's own peg lost more ground than GREEN's did. The bot scored this as a bad trade,
because it counts an opponent's step as 0.7 of its own wherever that step happens.

- **To build in:** weigh an opponent's progress more as their pegs get close to home, especially a
  player's last peg. When that peg is home, the player starts moving their partner's pegs, so it
  speeds up the whole team.
- Kelly confirmed this was the reason: to keep GREEN from getting home.

### 7. Don't stop where an opponent's peg can reach you

Play 97 shows the risk the hard way. Kelly's Q stopped 5 spots in front of a GREEN peg, and GREEN
sent it back to base with a 7 on the next turn. The bot doesn't look at this either: it never
considers what opponents can do next.

- **To build in:** take points off a peg that ends 1–13 spots in front of an opponent's peg (any
  card can reach that), and more off one that's 1–7 spots in front (a 7 can reach it and still move
  other pegs).
- **Behind counts too:** a peg that stops exactly 6 spots behind an opponent's peg can be sent back
  to base by that opponent backing up with a 6. Take points off that spot as well.

### Not strategy

- **Play 64, two 10s:** a mistake, not a tactic. Kelly swapped a peg off the home entry and back
  again with two 10s before noticing the 3 that went straight into home.
- **Play 89:** the bot's choice was better here. A 10 swapping Kelly's peg with partner BLUE's peg
  moved both of them forward (59 and 37 steps). Swaps with your partner that help you both are
  worth looking for, and the bot already finds them.
