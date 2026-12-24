// Which theme to show. Loaded in the page's <head> without `defer`, so it runs before the first paint and
// the page never flashes the wrong one. The What's new page uses it too, so it needs nothing from other files.

const THEMES = ["winter", "lakeside", "default", "gameday"]; // "default" is the Classic look

// The New Year's theme shows only between these days, by the player's own clock. It takes over from Winter
// Wonderland by itself and hands back to it afterwards. A test site started with AGGRAVATION_PREVIEW_THEMES=1
// shows every theme that isn't out yet (server.py marks the page). Give a later theme dates in the same way.
const PREVIEW_THEMES = "previewThemes" in document.documentElement.dataset;
const NEW_YEAR_FROM = new Date(2026, 11, 30); // months count from 0: this is December 30
const NEW_YEAR_UNTIL = new Date(2027, 0, 2); // gone from January 2
const NEW_YEAR_OUT = PREVIEW_THEMES || (Date.now() >= NEW_YEAR_FROM.getTime() && Date.now() < NEW_YEAR_UNTIL.getTime());
if (NEW_YEAR_OUT) THEMES.unshift("newyear");
document.documentElement.classList.toggle("new-year-out", NEW_YEAR_OUT); // shows its What's new entry
const DEFAULT_THEME = "lakeside"; // for anyone who hasn't picked one

// A new theme to switch everyone to, once. It's shown in place of whatever they picked before it came out;
// anything they pick from then on is kept. Their earlier pick stays saved, so setting this back to ""
// (after the season) gives it back to them.
const FEATURED_THEME = NEW_YEAR_OUT ? "newyear" : "winter";

function currentTheme() {
  const picked = THEMES.includes(localStorage.aggTheme) ? localStorage.aggTheme : null;
  // Picked since the featured theme came out. When winter comes back after New Year's, a pick made during
  // New Year's still counts, unless it was the New Year's theme itself, which is gone.
  const since = FEATURED_THEME === "winter" ? ["winter", "newyear"] : [FEATURED_THEME];
  if (FEATURED_THEME && !(picked && since.includes(localStorage.aggThemePickedDuring))) return FEATURED_THEME;
  return picked || DEFAULT_THEME;
}

function showTheme(theme) {
  if (theme === "default") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = theme;
}

function pickTheme(theme) {
  localStorage.aggTheme = theme;
  localStorage.aggThemePickedDuring = FEATURED_THEME;
  showTheme(theme);
}

showTheme(currentTheme());
