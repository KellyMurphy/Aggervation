// Which theme to show. Loaded in the page's <head> without `defer`, so it runs before the first paint and
// the page never flashes the wrong one. The What's new page uses it too, so it needs nothing from other files.

const THEMES = ["winter", "lakeside", "default", "gameday"]; // "default" is the Classic look
const DEFAULT_THEME = "lakeside"; // for anyone who hasn't picked one

// A new theme to switch everyone to, once. It's shown in place of whatever they picked before it came out;
// anything they pick from then on is kept. Their earlier pick stays saved, so setting this back to ""
// (after the season) gives it back to them.
const FEATURED_THEME = "winter";

function currentTheme() {
  const picked = THEMES.includes(localStorage.aggTheme) ? localStorage.aggTheme : null;
  if (FEATURED_THEME && localStorage.aggThemePickedDuring !== FEATURED_THEME) return FEATURED_THEME;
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
