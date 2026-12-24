# Winter Wonderland theme

Everyone is switched to Winter Wonderland the first time they open the site after it goes live, even if they had picked another theme. They can change it in the waiting room or with **Your theme** in a game, and that choice is kept.

This is `FEATURED_THEME` in `src/aggervation/web/static/js/theme.js`. The browser remembers which featured theme was on when the player last picked (`aggThemePickedDuring`). If it isn't the current one, the featured theme is shown. To switch everyone to a later new theme, add it to `THEMES` and the picker in `index.html`, and name it in `FEATURED_THEME`.

## Restore Lakeside Fire

Choose **Up North — Lakeside Fire** in either theme picker. The choice persists in that browser. The original `src/aggervation/web/static/images/lakeside-fire.png` and cedar board artwork are unchanged; no original images were overwritten or removed. Classic and Game Day remain available too.

The New Year's Eve theme takes over by itself on December 30 each year, and this one comes back on January 2 (see [new-year-theme.md](new-year-theme.md)). When the season is over, change `"winter"` to `""` in the `FEATURED_THEME` line, leaving `"newyear"` as it is. Players who never picked a theme go back to Lakeside Fire (`DEFAULT_THEME`), and those who had picked one before Christmas get it back. Anything picked during the season is kept.

Winter shares the original Lakeside layout rules via CSS `:is()` selectors, with a separate seasonal override block at the end of `style.css`. It uses the existing cedar board, with Santa in the middle instead of the pines (`drawSanta()` in `js/boardart.js`, with falling snow from `#santa-snow` in `style.css`), and preserves player colors and gameplay. Snow decoration is behind the interface, cannot intercept clicks, and stops animating for reduced-motion preferences.

## Seasonal image

Saved asset: `src/aggervation/web/static/images/winter-wonderland.png`.
Created with the built-in imagegen tool, using `lakeside-fire.png` as the edit target.

Final prompt:

> Use case: lighting-weather. Edit target: supplied lakeside background for an existing game website. Preserve its composition, photographic style, lake, two Adirondack chairs at right, campfire at right and wooden table across foreground. Transform into a snowy Christmas winter wonderland at blue hour: snow-covered pine boughs and shoreline, frozen misty lake, snow on chair edges and table edges while retaining visible warm wood tabletop. Tasteful warm white Christmas string lights on the framing pine branches and a small decorated evergreen near the chairs. Gentle sparse falling snow. Cozy amber fire against icy blues. No text, no logos, no people. Save as a separate seasonal background, never overwrite the input.
