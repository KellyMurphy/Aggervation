# Winter Wonderland

A snowy version of Up North, in two versions: with Santa for Christmas (`winter`), and plain (`snow`), with the pines on the board, blue in place of red and no Christmas greeting. When each one shows is in [seasonal-themes.md](seasonal-themes.md).

## How it's made

Winter shares the original Lakeside layout rules via CSS `:is()` selectors, with a separate seasonal override block at the end of `style.css`. It uses the existing cedar board, with Santa in the middle instead of the pines (`drawSanta()` in `js/boardart.js`, with falling snow from `#santa-snow` in `style.css`), and preserves player colors and gameplay. Snow decoration is behind the interface, cannot intercept clicks, and stops animating for reduced-motion preferences.

## Seasonal image

Saved asset: `src/aggervation/web/static/images/winter-wonderland.png`.
Created with the built-in imagegen tool, using `lakeside-fire.png` as the edit target.

Final prompt:

> Use case: lighting-weather. Edit target: supplied lakeside background for an existing game website. Preserve its composition, photographic style, lake, two Adirondack chairs at right, campfire at right and wooden table across foreground. Transform into a snowy Christmas winter wonderland at blue hour: snow-covered pine boughs and shoreline, frozen misty lake, snow on chair edges and table edges while retaining visible warm wood tabletop. Tasteful warm white Christmas string lights on the framing pine branches and a small decorated evergreen near the chairs. Gentle sparse falling snow. Cozy amber fire against icy blues. No text, no logos, no people. Save as a separate seasonal background, never overwrite the input.
