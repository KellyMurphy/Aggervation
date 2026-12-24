# Seasonal themes

Some themes take over by themselves every year, by each player's own clock.

| Dates | Theme | On the list | More |
|---|---|---|---|
| December 20 to 29 | Winter Wonderland with Santa (`winter`) | Only on these dates | [winter-theme.md](winter-theme.md) |
| December 30 to January 1 | New Year's Eve (`newyear`) | Only on these dates | [new-year-theme.md](new-year-theme.md) |
| January 2 to the end of February | Plain Winter Wonderland (`snow`) | All year | [winter-theme.md](winter-theme.md) |

## How it works

- Everyone is switched to each one once a year, even if they had picked another theme before it started. Anything they pick while it's on is kept.
- Plain winter is gentler: it leaves alone anyone who picked a theme during Christmas or New Year's that's still on the list.
- After February, players go back to the theme they last picked, or to Up North if they never picked one (or picked one that has gone).
- A page that is already open changes the next time it's loaded.

The dates are `SEASONS` in `src/aggervation/web/static/js/theme.js`. The browser remembers the season a player last picked a theme in, with its year (`aggThemePickedDuring`, such as `winter2027`). The year runs from July to June, so one winter has one year.

To see every theme at any time, start a test site with `AGGRAVATION_PREVIEW_THEMES=1`.

## Ideas for more

More are planned. None of these are built, and how long each one runs isn't decided. Holiday dates are for the United States.

| Theme | When the day falls |
|---|---|
| Valentine's Day | February 14 |
| St. Patrick's Day (green, shamrocks) | March 17 |
| Easter | Moves: a Sunday from March 22 to April 25 |
| Mother's Day | Moves: second Sunday in May |
| Memorial Day (start of summer) | Moves: last Monday in May |
| Father's Day | Moves: third Sunday in June |
| 4th of July | July 4 |
| Labor Day (end of summer) | Moves: first Monday in September |
| Halloween | October 31 |
| Fall harvest | Between Halloween and Thanksgiving |
| Thanksgiving | Moves: fourth Thursday in November |

To add one, put it in `SEASONS`, in the picker in `index.html` and in `style.css`, and in the tables here and in the README. Things to know first:

- **Valentine's Day falls inside plain winter.** The first match in `SEASONS` wins, so list it before `snow`.
- **Some days move each year** (see the table). `SEASONS` only takes fixed dates so far, so these need a way to work out the day.
