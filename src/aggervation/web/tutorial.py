"""How to play: short lessons on a real board, each with its pegs and cards set out beforehand.

A lesson is played on a private practice table (a ``Room`` that the manager never sees, so it isn't
saved, listed or counted). The moves come from the real rules; only the turn order is different: the
player goes again after each card, and the other seats never play except to answer a jack.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from ..cards import Card
from ..game import Game
from ..models import PegPos, Player, Zone
from ..rules import IllegalMove, Move, apply_move, copy_pegs, position_after
from .rooms import Room, RoomError
from .settings import PLAYING

YOU = "RED"
TOKEN = "learner"  # the only person at a practice table


def _at(color: str, num: int, travelled: int) -> Callable[[list[Player]], bool]:
    """A goal: this peg ends up ``travelled`` steps from its start (91 to 94 are its home)."""
    return lambda players: any(
        peg.travelled == travelled and peg.pos.zone is not Zone.BASE
        for p in players if p.color == color for peg in p.pegs if peg.number == num)


def _sent_back(color: str, num: int) -> Callable[[list[Player]], bool]:
    return lambda players: any(
        peg.pos.zone is Zone.BASE for p in players if p.color == color for peg in p.pegs if peg.number == num)


def _came_out(players: list[Player]) -> bool:
    return any(peg.blocking for p in players if p.color == YOU for peg in p.pegs)


@dataclass(frozen=True)
class Step:
    text: str  # what to do, and why
    card: str | None  # the card to play (None: any)
    goals: tuple[Callable[[list[Player]], bool], ...] = ()  # what the board must look like after it
    hint: str = ""  # shown when the card is right but the move isn't
    pegs: tuple[tuple[str, int], ...] = ()  # pegs to point out


@dataclass(frozen=True)
class Lesson:
    title: str
    hand: tuple[str, ...]
    steps: tuple[Step, ...]
    done: str  # what they've learned
    # Pegs out of base: colour -> {peg number: steps from its start}. 0 is a blocking peg on its start.
    pegs: dict[str, dict[int, int]] = field(default_factory=dict)
    jacked_by: str | None = None  # this player has just jacked you
    # What the others lay when they're jacked, in order (everyone else holds a couple of cards for show).
    answers: dict[str, tuple[str, ...]] = field(default_factory=dict)


LESSONS = (
    Lesson(
        title="Getting out",
        hand=("A", "8"),
        pegs={"GREEN": {0: 20}},
        steps=(
            Step("You're Red. Get all four of your pegs out of base, round the board, and into home. Only an "
                 "Ace or a King brings a peg out. Click the Ace, then one of your pegs in base.",
                 "A", (_came_out,), pegs=((YOU, 0), (YOU, 1), (YOU, 2), (YOU, 3))),
            Step("Your peg is out! While it sits on its start spot, the gates mean nobody can pass it or land on "
                 "it. Most cards move a peg forward by their number, and a Queen moves 12. Play the 8 to set off.",
                 "8", (_at(YOU, 0, 8),), "Click your peg on the board.", ((YOU, 0),)),
        ),
        done="An Ace can also move a peg 1, and a King can move one 13. Remember: card laid is card played. "
             "Once you've put a card down, you have to play it.",
    ),
    Lesson(
        title="The shortcut home",
        hand=("A", "6", "4"),
        pegs={"BLUE": {0: 30}},
        steps=(
            Step("Three cards can take a peg from base all the way home. Start by bringing a peg out with the Ace.",
                 "A", (_came_out,), pegs=((YOU, 0), (YOU, 1), (YOU, 2), (YOU, 3))),
            Step("A 6 moves a peg backward. From your start spot, 6 back is the way into your home, so you skip "
                 "the whole trip round. Play the 6.",
                 "6", (_at(YOU, 0, 90),), "Click your peg on its start spot.", ((YOU, 0),)),
            Step("Now the 4 takes it into home, right to the top.",
                 "4", (_at(YOU, 0, 94),), "Click your peg by the way into home.", ((YOU, 0),)),
        ),
        done="Ace, 6, 4: home in three cards! If you get a peg out and you're holding a 6, look for this one.",
    ),
    Lesson(
        title="Sending pegs back",
        hand=("9", "5", "3"),
        pegs={YOU: {0: 10}, "GREEN": {0: 87}},
        steps=(
            Step("Land exactly on a peg and it goes back to its base. Green is nearly home, 5 spots in front of "
                 "you. Send it back!",
                 "5", (_sent_back("GREEN", 0),), "Click your peg on the board.", ((YOU, 0), ("GREEN", 0))),
        ),
        done="Jumping over a peg does nothing to it: you have to land on it. Watch out, because landing on your "
             "own peg sends it back too. Pegs in home are safe.",
    ),
    Lesson(
        title="Swapping with a 10",
        hand=("10", "8"),
        pegs={YOU: {0: 5}, "YELLOW": {0: 14}, "BLUE": {0: 0}},
        steps=(
            Step("A 10 swaps one of your pegs with any other peg on the track. Yellow's peg is just short of your "
                 "home. Play the 10, click your peg, then click Yellow's.",
                 "10", (_at(YOU, 0, 86),), "Swap with Yellow's peg: it's the one close to your home.",
                 ((YOU, 0), ("YELLOW", 0))),
            Step("That saved you most of the trip! You need the right number to get into home, because a peg "
                 "can't go past the end. The 8 fits. Take it home.",
                 "8", (_at(YOU, 0, 94),), "Click your peg on the track.", ((YOU, 0),)),
        ),
        done="A 10 is also the only card that can move someone's blocking peg off its start, like Blue's here. "
             "With partners, if you each have a peg on your start, swapping them puts you both halfway round "
             "the board. But early in a hand, give your partner a turn first: they may have a 6, to back up "
             "and take the shortcut home.",
    ),
    Lesson(
        title="Splitting a 7",
        hand=("7",),
        pegs={YOU: {0: 91, 1: 20}, "GREEN": {0: 94, 1: 93}, "YELLOW": {0: 46}},
        steps=(
            Step("You can split a 7 between your pegs, and it sends back every peg it passes, not just the one it "
                 "lands on. Move your peg in home up 3, then use the other 4 to run over Yellow.",
                 "7", (_at(YOU, 0, 94), _sent_back("YELLOW", 0)),
                 "Not quite: move the peg in home 3, and the peg on the track 4. Click a peg, then where it goes.",
                 ((YOU, 0), (YOU, 1), ("YELLOW", 0))),
        ),
        done="You have to use all 7 steps, and passing your own peg sends it back too. A 7 can't bring a peg "
             "out of base. In a six-player game with two teams, once all your own pegs are home, you can split a "
             "7 between both your teammates' pegs.",
    ),
    Lesson(
        title="Playing a jack",
        hand=("J", "J", "5"),
        pegs={YOU: {0: 10}, "GREEN": {0: 6}, "BLUE": {0: 8}},
        answers={"GREEN": ("2", "J", "9"), "BLUE": ("9", "2")},
        steps=(
            Step("A Jack moves 11, and the next player loses their turn. Green plays after you. Jack them!",
                 "J", (_at(YOU, 0, 21),), "Click your peg on the board.", ((YOU, 0),)),
            Step("Green has to lay a card, but their peg stays put: the card is wasted. Now play your other jack, and "
                 "see what happens when Green has one too.",
                 "J", (_at(YOU, 0, 32),), "Click your peg on the board.", ((YOU, 0),)),
        ),
        done="Watch: Green lays a jack of their own. It doesn't move their peg, but it passes the skip on, so now "
             "Blue has to lay a card without moving. A jack is great when the next player is about to get "
             "home, or to send you back.",
    ),
    Lesson(
        title="Getting jacked",
        hand=("K", "3", "9"),
        pegs={YOU: {0: 30}, "YELLOW": {0: 40}},
        jacked_by="YELLOW",
        steps=(
            Step("Now Yellow has jacked you. You lay a card, but nothing moves. Keep your King, since you'll need "
                 "it to bring a peg out. Lay a card you can do without.", None),
        ),
        done="If you're jacked and you have a jack yourself, lay it: the skip passes on to the next player.",
    ),
    Lesson(
        title="High and tight",
        hand=("8", "3"),
        pegs={YOU: {0: 91, 1: 85}, "BLUE": {0: 20}},
        steps=(
            Step("Pegs can't jump each other in home. Your 8 would bring a peg in, but it can't move: your first "
                 "peg is in the doorway. Use the 3 to move that peg up to the top.",
                 "3", (_at(YOU, 0, 94),), "Move the peg that's already in home.", ((YOU, 0),)),
            Step("Now there's room. Bring the other peg in with the 8.",
                 "8", (_at(YOU, 1, 93),), "Click your peg on the track.", ((YOU, 1),)),
        ),
        done="Keep your home packed high and tight, and the rest of your pegs can always get in. That's it, you're "
             "ready to play! If none of your cards can move, you fold until the next hand. With partners, "
             "you help each other once your own pegs are home. In a six-player game, a joker can be any card.",
    ),
)


ALREADY_DONE = "This lesson is done: go on to the next one"


def wrong_card(rank: str) -> str:
    return f"Good thinking, but this time play the {Card(rank, 'H').label}"


def lines_to_read() -> list[str]:
    """Everything a lesson can say. Each line has a recording, for people who want the lessons read
    aloud: run tools/record_lessons.py after changing the words."""
    lines = [ALREADY_DONE]
    for lesson in LESSONS:
        lines += [lesson.title, lesson.done]
        for step in lesson.steps:
            lines += [step.text, step.hint, wrong_card(step.card) if step.card else ""]
    return [line for line in dict.fromkeys(lines) if line]


class LessonGame(Game):
    """The real game, except that the turn comes straight back to the player, and nobody folds."""

    allow: Callable[[Card, Move | None], None] | None = None  # raises IllegalMove if it isn't the lesson's play

    def play_card(self, card: Card, move: Move | None = None, as_rank: str | None = None) -> None:
        if self.allow and self.current_player.color == YOU:
            self.allow(card, move)
        super().play_card(card, move, as_rank)

    def _next_player(self) -> None:
        you = self.players.index(self.player(YOU))
        # A jack still skips the next player, who has to lay a card (and may pass it on with a jack).
        self.current_idx = self._left_of(self.current_idx) if self.skip_pending else you

    def _fold_stuck_players(self) -> None:
        pass

    def set_out(self, lesson: Lesson) -> None:
        """Lay out a lesson's pegs and cards."""
        for player in self.players:
            out = lesson.pegs.get(player.color, {})
            for peg in player.pegs:
                peg.travelled = out.get(peg.number, 0)
                peg.blocking = out.get(peg.number) == 0
                peg.pos = (position_after(player.color, peg.travelled, self.board) if peg.number in out
                           else PegPos.base(peg.number))
            # The others hold a few cards for show (Green needs one to lay when it's jacked).
            if player.color == YOU:  # two of a kind need different suits
                player.hand = [Card(r, "HD"[lesson.hand[:i].count(r)]) for i, r in enumerate(lesson.hand)]
            else:
                player.hand = [Card(r, "S") for r in lesson.answers.get(player.color, ("2", "9"))]
        self.current_idx = self.players.index(self.player(YOU))
        self.played = {p.color: [] for p in self.players}
        self.skip_pending = lesson.jacked_by is not None
        self.skip_by, self.skip_jack = lesson.jacked_by, ("JS" if lesson.jacked_by else None)
        if lesson.jacked_by:
            self.played[lesson.jacked_by] = [Card("J", "S")]
        self.log, self.history = [], []
        self.last_moved, self.last_paths, self.last_folded, self.last_jacked = set(), [], [], None


class PracticeRoom(Room):
    def _check(self) -> None:
        """The cards on a practice table are made up, so they never add up to a deck."""


class Tutorial:
    """One person going through the lessons."""

    def __init__(self, number: int = 0):
        self.room = PracticeRoom(code="PRACTICE", host_token=TOKEN, team_size=1)
        self.room.join(TOKEN, "You")
        self.room.computers = {c for c in self.room.order if c != YOU}
        self.game = LessonGame(team_size=1)
        self.game.allow = self._allow
        self.room.game = self.game
        self.room.phase = PLAYING
        self.go(number)

    @property
    def lesson(self) -> Lesson:
        return LESSONS[self.number]

    @property
    def step(self) -> Step | None:
        """What to do now, or None when the lesson is finished."""
        return self.lesson.steps[self.at] if self.at < len(self.lesson.steps) else None

    def go(self, number: int) -> None:
        """Start a lesson (or start it again)."""
        self.number = max(0, min(number, len(LESSONS) - 1))
        self.at = 0
        self.game.set_out(self.lesson)
        # Two turns on, so the page doesn't take the new board for a move it should show.
        self.room._new_turn()
        self.room._new_turn()

    def _right_card(self, card: Card) -> Step:
        step = self.step
        if step is None:
            raise IllegalMove(ALREADY_DONE)
        if step.card is not None and card.rank != step.card:
            raise IllegalMove(wrong_card(step.card))
        return step

    def _allow(self, card: Card, move: Move | None) -> None:
        step = self._right_card(card)
        if move is None:
            return
        trial = copy_pegs(self.game.players)
        apply_move(trial, YOU, move)
        if not all(goal(trial) for goal in step.goals):
            raise IllegalMove(step.hint)

    def lay(self, card_idx: int, turn_seq: int) -> None:
        card = self.room._my_card(TOKEN, card_idx, turn_seq)
        try:
            self._right_card(card)
        except IllegalMove as e:
            raise RoomError(str(e)) from e
        self.room.lay(TOKEN, card_idx, turn_seq)

    def play(self, card_idx: int, move_idx: int | None, turn_seq: int, seven=None) -> None:
        self.room.play(TOKEN, card_idx, move_idx, turn_seq, seven=seven)
        self.at += 1

    def seven(self, card_idx: int, segments, turn_seq: int) -> dict:
        return self.room.seven(TOKEN, card_idx, segments, turn_seq)

    def answer_due(self) -> bool:
        """True when a jacked computer has a card to lay."""
        return self.game.current_player.color != YOU

    def answer(self) -> None:
        self.game.play_card(self.game.current_player.hand[0])
        self.room._after_play()

    def view(self) -> dict:
        """The table as the player sees it, plus the lesson."""
        view = self.room.view(TOKEN)
        step = self.step
        hand = [c.rank for c in self.game.player(YOU).hand]
        view["lesson"] = {
            "number": self.number,
            "titles": [lesson.title for lesson in LESSONS],
            "text": step.text if step else self.lesson.done,
            "done": step is None,
            "card": hand.index(step.card) if step and step.card else None,
            "pegs": [list(p) for p in step.pegs] if step else [],
        }
        return view
