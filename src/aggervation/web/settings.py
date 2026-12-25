"""Timings and limits for online games, in one place. Some can be set with environment variables
(see the README).

Code reads these as ``settings.NAME`` when it runs, not ``from .settings import NAME``, so tests
can change them with monkeypatch.
"""

import os

# What a room is doing: the waiting room, a game being played, or a game that's over.
LOBBY, PLAYING, OVER = "lobby", "playing", "over"

# Seconds before a computer plays, so people can follow (env var lets tests speed it up).
BOT_DELAY = float(os.environ.get("AGGRAVATION_BOT_DELAY", "2.0"))
# Seconds everyone gets to look over the cards laid in a hand before the next one starts.
HAND_PAUSE = float(os.environ.get("AGGRAVATION_HAND_PAUSE", "5.0"))
JACKED_DELAY = 2.0  # more time after a jacked player lays a card, for the "Jacked by" announcement
LESSON_ANSWER_DELAY = 2.0  # in the lessons, before the player you jacked lays a card
DEAL_DELAY = 2.5  # more time after a hand is dealt, for the cards to be shown going round
# More time for each player who folded, for the "... folds" announcement. It's shown after the last
# move has played out (which BOT_DELAY covers), so this is the announcement's full length.
FOLD_DELAY = 2.6
BOT_FOLD_DELAY = 1.0  # the same for a computer that folds: its announcement is quicker (effects.js)
# When a person is dealt a hand they can't play, how long they get to look at it before they're
# shown folding. The computers, and everyone's pages, wait for it.
FOLD_LOOK = 4.0
EXTRA_STEP_DELAY = 0.7  # more time per extra part of the last move (a 7 in 3 parts is shown part by part)
DISCONNECT_GRACE = 30.0  # seconds a disconnected player's turn waits before a computer covers it
# The person who made the game is always its host. Only if they've been gone this long can someone
# else stand in (so a game is never stuck), and they're host again the moment they come back.
HOST_AWAY_LIMIT = 120.0
# A game everyone has left for this long is over: it's removed so it stops using memory.
ABANDON_AFTER = float(os.environ.get("AGGRAVATION_ABANDON_MINUTES", "15")) * 60
# A game no person has done anything in for this long is over too, even with pages still open
# (a tab left open overnight would otherwise keep it, and its computers, going for ever).
IDLE_AFTER = float(os.environ.get("AGGRAVATION_IDLE_MINUTES", "60")) * 60
# A game that times out partway through is saved, not thrown away, so its players can pick it up
# again (see RoomManager.suspend). It's kept this long, then recorded as abandoned.
KEEP_SAVED = float(os.environ.get("AGGRAVATION_SAVED_DAYS", "7")) * 24 * 3600
REPORTS_PER_ROOM = 25  # bug reports one game may send (so nobody can fill the disk)
FAILURE_WAIT_MAX = 60.0  # longest wait, in seconds, before trying again a game whose turn raised an error

# Table chat: kept in the room (and saved with it), newest last.
CHAT_KEEP = 60  # lines kept; older ones drop off
CHAT_MAX = 200  # characters per message
CHAT_BURST = 5  # messages one person may send per CHAT_WINDOW seconds (so nobody can flood it)
CHAT_WINDOW = 10.0
# Favourite seats: the first person in a game whose name contains one of these (any case:
# Kim, kimmer, The Kim, KIMster...) is put in that seat when they join.
NAME_SEATS = (("kim", "GREEN"),)
LOG_LINES = 8  # lines of the game's log each page is sent
