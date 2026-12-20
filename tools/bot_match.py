"""Play the computer players against each other and count who wins.

Hard Mode (hard_bot.py) plays one team and the default bot (bot.py) the other. The two teams swap
seats every game, so neither gets more of the seat that plays first.

Run from the project root:
    uv run python tools/bot_match.py                  # 200 games, partners on
    uv run python tools/bot_match.py -n 1000 --seed 7
    uv run python tools/bot_match.py --no-partners    # hard in Red & Blue's seats, easy in the others
    uv run python tools/bot_match.py --easy-vs-easy   # a check: should come out near 50%
    uv run python tools/bot_match.py --six            # 6 players, two teams of 3 (with jokers)
"""

from __future__ import annotations

import argparse
import math
import random
import sys
import time
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from aggervation import bot, hard_bot  # noqa: E402
from aggervation.boards import board_for  # noqa: E402
from aggervation.game import Game  # noqa: E402

MAX_PLAYS = 5000  # a game that runs this long is stuck: count it as a draw


def play_game(args: tuple[int, int, bool, bool, int]) -> dict:
    """One game. Returns which side won, and how long each side took to choose."""
    seed, number, partners, easy_vs_easy, seats = args
    rng = random.Random(seed * 100_003 + number)
    # Even games: hard in every other seat from Red. Odd games: from Green. With partners these
    # are teams (Red & Blue, or with six players Red, Orange & Yellow).
    order = board_for(seats).order
    hard_seats = set(order[number % 2::2])
    team_size = (seats // 2 if partners else 1)
    game = Game(rng=rng, seats=seats, team_size=team_size)
    timing = {"hard": [0.0, 0, 0.0], "easy": [0.0, 0, 0.0]}  # total seconds, plays, slowest play
    plays = 0
    while not game.winner() and plays < MAX_PLAYS:
        side = "hard" if game.current_player.color in hard_seats else "easy"
        choose = bot.choose_play if easy_vs_easy or side == "easy" else hard_bot.choose_play
        t = time.perf_counter()
        card, move, as_rank = choose(game, rng)
        took = time.perf_counter() - t
        timing[side][0] += took
        timing[side][1] += 1
        timing[side][2] = max(timing[side][2], took)
        game.play_card(card, move, as_rank)
        plays += 1
    winners = {p.color for p in game.winners()}
    winner = None if not winners else ("hard" if winners <= hard_seats else "easy")
    return {"winner": winner, "plays": plays, "timing": timing}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-n", "--games", type=int, default=200)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--no-partners", action="store_true")
    ap.add_argument("--easy-vs-easy", action="store_true", help="both sides use the default bot")
    ap.add_argument("--six", action="store_true", help="6 players (teams of 3)")
    ap.add_argument("-j", "--jobs", type=int, default=None, help="processes (default: all CPUs)")
    a = ap.parse_args()

    seats = 6 if a.six else 4
    jobs = [(a.seed, i, not a.no_partners, a.easy_vs_easy, seats) for i in range(a.games)]
    started = time.perf_counter()
    with Pool(a.jobs) as pool:
        results = pool.map(play_game, jobs, chunksize=4)
    elapsed = time.perf_counter() - started

    hard = sum(1 for r in results if r["winner"] == "hard")
    easy = sum(1 for r in results if r["winner"] == "easy")
    draws = len(results) - hard - easy
    decided = hard + easy
    rate = hard / decided if decided else 0.0
    margin = 1.96 * math.sqrt(rate * (1 - rate) / decided) if decided else 0.0
    label = "Easy (as hard side)" if a.easy_vs_easy else "Hard"
    teams = "partners" if not a.no_partners else "no partners"
    print(f"{len(results)} {seats}-player games ({teams}), {elapsed:.0f}s")
    print(f"{label} won {hard}, Easy won {easy}" + (f", {draws} stuck" if draws else ""))
    print(f"{label} win rate: {rate:.1%} ± {margin:.1%} (95%)")
    for side in ("hard", "easy"):
        secs = sum(r["timing"][side][0] for r in results)
        count = sum(r["timing"][side][1] for r in results)
        slowest = max(r["timing"][side][2] for r in results)
        if count:
            print(f"  {side} side: {1000 * secs / count:.1f} ms per play on average, slowest {slowest:.2f}s")
    print(f"  {sum(r['plays'] for r in results) / len(results):.0f} plays per game on average")


if __name__ == "__main__":
    main()
