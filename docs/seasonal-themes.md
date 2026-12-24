# Seasonal themes

Some themes take over by themselves every year, by each player's own clock.

| Dates | Theme | On the list | More |
|---|---|---|---|
| December 20 to 29 | Winter Wonderland with Santa (`winter`) | Only on these dates | [winter-theme.md](winter-theme.md) |
| December 30 to January 1 | New Year's Eve (`newyear`) | Only on these dates | [new-year-theme.md](new-year-theme.md) |
| January 2 to the end of February, except Valentine's week | Plain Winter Wonderland (`snow`) | All year | [winter-theme.md](winter-theme.md) |
| Super Bowl Sunday (date varies by year; not scheduled) | Super Bowl football party | Artwork only; not in game | [Background](seasonal-backgrounds/super-bowl-party.png) |
| February 8 to 14 | Valentine's Day (`valentine`) | Only on these dates | [Background](seasonal-backgrounds/valentine.png) |
| March 11 to 17 | St. Patrick's Day (`stpatrick`) | Only on these dates | [Background](seasonal-backgrounds/st-patricks-day.png) |
| The Monday before Easter to Easter Sunday | Easter (`easter`) | Only on these dates | [Background](seasonal-backgrounds/easter.png) |
| The week ending on Mother's Day, the second Sunday in May | Mother's Day (`mothersday`) | Only on these dates | [Background](seasonal-backgrounds/mothers-day.png) |
| The week ending on Memorial Day, the last Monday in May | Memorial Day (`memorialday`) | Only on these dates | [Background](seasonal-backgrounds/memorial-day.png) |
| The week ending on Father's Day, the third Sunday in June | Father's Day (`fathersday`) | Only on these dates | [Background](seasonal-backgrounds/fathers-day.png) |
| June 28 to July 4 | 4th of July (`july4`) | Only on these dates | [Background](seasonal-backgrounds/fourth-of-july.png) |
| The week ending on Labor Day, the first Monday in September | Labor Day (`laborday`) | Only on these dates | [Background](seasonal-backgrounds/labor-day.png) |
| October 18 to 31 | Halloween (`halloween`) | Only on these dates | [Background](seasonal-backgrounds/halloween.png) |
| November 1 to the Sunday before Thanksgiving | Fall Harvest (`harvest`) | Only on these dates | [Background](seasonal-backgrounds/fall-harvest.png) |
| Monday to Sunday of Thanksgiving week | Thanksgiving (`thanksgiving`) | Only on these dates | [Background](seasonal-backgrounds/thanksgiving.png) |

## How it works

- Everyone is switched to each one once a year, even if they had picked another theme before it started. Anything they pick while it's on is kept.
- Plain winter is gentler: it leaves alone anyone who picked a theme during Christmas, New Year's or Valentine's Day that's still on the list.
- Between seasons, players go back to the theme they last picked, or to Up North if they never picked one (or picked one that has gone).
- A page that is already open changes the next time it's loaded.

The dates are `SEASONS` in `src/aggervation/web/static/js/theme.js`. The browser remembers the season a player last picked a theme in, with its year (`aggThemePickedDuring`, such as `winter2027`). The year runs from August to July, so one winter has one year, and so does the 4th of July week.

To see every theme at any time, start a test site with `AGGRAVATION_PREVIEW_THEMES=1`.

## The holiday themes

Each one is Up North with its own background, colors, card backs and greeting, and a round picture in the exact middle of the board with the game's name above it, where phone players can see it (most of the background is hidden on a phone). Holiday dates are for the United States. A theme usually runs for the week ending on its day; Halloween gets two weeks, and Fall Harvest fills the time from then to Thanksgiving week.

The game loads smaller WebP copies of the pictures from `src/aggervation/web/static/images/holidays/`. The full-size originals and the prompts that made them are in [seasonal-backgrounds](seasonal-backgrounds/README.md).

## Adding or changing one

- **Dates:** `SEASONS` in `theme.js`. The first match wins, so Valentine's Day is listed before `snow`. For a day that moves, use `before(holiday, days)`.
- **Picker:** an `<option>` in `index.html`.
- **Look:** a block of colors, words and a picture near the end of `style.css`. The `.holiday` rules after the blocks are shared by all of them.
- **Board picture:** `images/holidays/board/<theme>.webp`, a square cut from the background, 480 pixels wide. Where each was cut is in [seasonal-backgrounds](seasonal-backgrounds/README.md#board-pictures).
- **Schedule:** the tables here and in the README.
- No season may be on at the start of August, when the saved year changes, or everyone would be switched to it twice.
