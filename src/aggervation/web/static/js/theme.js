// Which theme to show. Loaded in the page's <head> without `defer`, so it runs before the first paint and
// the page never flashes the wrong one. The What's new page uses it too, so it needs nothing from other files.

const THEMES = ["winter", "lakeside", "default", "gameday"]; // "default" is the Classic look

// The New Year's theme shows from December 30 to January 1 every year, by the player's own clock. It takes over
// from the featured theme by itself and hands back to it afterwards. A test site started with
// AGGRAVATION_PREVIEW_THEMES=1 shows every theme that isn't out (server.py marks the page). Give a later theme
// dates in the same way.
const PREVIEW_THEMES = "previewThemes" in document.documentElement.dataset;
const isNewYearSeason = (day) => // months count from 0: 11 is December
  (day.getMonth() === 11 && day.getDate() >= 30) || (day.getMonth() === 0 && day.getDate() === 1);
const NEW_YEAR_OUT = PREVIEW_THEMES || isNewYearSeason(new Date());
if (NEW_YEAR_OUT) THEMES.unshift("newyear");
document.documentElement.classList.toggle("new-year-out", NEW_YEAR_OUT); // shows its What's new entry
const DEFAULT_THEME = "lakeside"; // for anyone who hasn't picked one

// A new theme to switch everyone to, once. It's shown in place of whatever they picked before it came out;
// anything they pick from then on is kept. Their earlier pick stays saved, so setting "winter" back to
// "" (after the season) gives it back to them. New Year's still comes by itself.
const FEATURED_THEME = NEW_YEAR_OUT ? "newyear" : "winter";
// Saved with each pick, to tell whether it was made before or after the featured theme came out. New Year's has
// the year in it (the one starting), so everyone is switched to it again each year.
const FEATURED_SEASON = NEW_YEAR_OUT ? `newyear${new Date().getFullYear() + (new Date().getMonth() === 0 ? 0 : 1)}` : FEATURED_THEME;

function currentTheme() {
  const picked = THEMES.includes(localStorage.aggTheme) ? localStorage.aggTheme : null;
  const during = localStorage.aggThemePickedDuring || "";
  // When winter comes back after New Year's, a pick made during New Year's still counts, unless it was the
  // New Year's theme itself, which is gone.
  const since = during === FEATURED_SEASON || (FEATURED_THEME === "winter" && during.startsWith("newyear"));
  if (FEATURED_THEME && !(picked && since)) return FEATURED_THEME;
  return picked || DEFAULT_THEME;
}

function showTheme(theme) {
  if (theme === "default") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = theme;
}

function pickTheme(theme) {
  localStorage.aggTheme = theme;
  localStorage.aggThemePickedDuring = FEATURED_SEASON;
  showTheme(theme);
}

showTheme(currentTheme());
