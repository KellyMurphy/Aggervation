# New Year's Eve theme

Winter Wonderland's lake at midnight, in navy and gold, with fireworks and a digital clock in the middle of the board. It counts down the days, hours, minutes and seconds to the new year, by the player's own clock. At midnight there's confetti, and on January 1 the clock is replaced by "Happy New Year" and the year in gold letters on the board.

## When it shows

It shows itself on **December 30** and goes away on **January 2**, every year, by each player's own clock. Nothing needs doing on either day, and the year on the clock works itself out.

- **December 30:** it appears in the theme pickers and on the What's new page, and takes over from Winter Wonderland. Everyone is switched to it once each year, and anything they pick after that is kept.
- **January 2:** it leaves the pickers and the What's new page, and plain Winter Wonderland takes over. Players who had picked a different theme keep it.

A page that is already open changes the next time it's loaded. The dates are in `SEASONS` in `src/aggervation/web/static/js/theme.js`; the whole year's schedule is in [seasonal-themes.md](seasonal-themes.md).

**To see it sooner**, start a test site with `AGGRAVATION_PREVIEW_THEMES=1`. It lists every theme, in season or not, for everyone who opens that site; pick the one to see. Docker Compose doesn't pass this setting on, so the live site can't show it early:

```
AGGRAVATION_PREVIEW_THEMES=1 PORT=8610 ADMIN_PORT=8611 AGGRAVATION_GAMES_DIR=/tmp/test-games uv run aggervation-web
```

## How it's made

- `js/newyear.js` has the fireworks, the countdown and midnight. `drawClockCase()` in `js/boardart.js` draws the clock's case.
- The colours are at the end of `style.css`. The layout is shared with Up North.
- The background is `winter-wonderland.png`, darkened, so there's no extra picture to download.
- The fireworks and confetti are left out for anyone whose device asks for reduced motion. The clock still counts.
