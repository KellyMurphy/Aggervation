# Advanced bot: strategy to build in

Plays an experienced player makes that the current computer player doesn't.

The current bot ([src/aggervation/bot.py](../src/aggervation/bot.py)) tries every legal play and scores
the board that results. The score counts how far pegs have travelled, adds bonuses for pegs in home
and for blocking pegs, and subtracts 0.7 × the opponents' score. It looks one move ahead and knows
nothing about its partner's cards or about timing. That means it will never find the plays below,
because each one pays off turns later.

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
