// Which theme to show. Loaded in the page's <head> without `defer`, so it runs before the first paint and
// the page never flashes the wrong one. The What's new page uses it too, so it needs nothing from other files.

const DEFAULT_THEME = "lakeside"; // for anyone who hasn't picked one
const THEMES = ["snow", "lakeside", "default", "gameday"]; // always on the list; "default" is the Classic look

// Themes that take over by themselves every year, by the player's own clock: [month, day], first and last.
// Everyone is switched to each one once a year; anything they pick while it's on is kept. Their earlier pick
// stays saved, and comes back after the last season. "winter" is Winter Wonderland with Santa, for Christmas.
const SEASONS = [
  { theme: "winter", from: [12, 20], to: [12, 29] },
  { theme: "newyear", from: [12, 30], to: [1, 1] },
  { theme: "snow", from: [1, 2], to: [2, 29] },
];

function seasonOn(day) {
  const at = ([month, date]) => month * 100 + date;
  const now = at([day.getMonth() + 1, day.getDate()]); // getMonth() counts from 0
  return SEASONS.find(({ from, to }) => at(from) <= at(to)
    ? now >= at(from) && now <= at(to)
    : now >= at(from) || now <= at(to)); // runs over the new year
}

const TODAY = new Date();
const FEATURED_THEME = seasonOn(TODAY)?.theme || "";
// The winter we're in, named by the year it ends in: December 2026 and January 2027 are both 2027.
const WINTER = String(TODAY.getFullYear() + (TODAY.getMonth() >= 6 ? 1 : 0));
// Saved with each pick, to tell whether it was made since the featured theme came out this year.
const FEATURED_SEASON = FEATURED_THEME && FEATURED_THEME + WINTER;

// A seasonal theme is on the list only in its season, unless this is a test site started with
// AGGRAVATION_PREVIEW_THEMES=1 (server.py marks the page), which lists them all.
const PREVIEW_THEMES = "previewThemes" in document.documentElement.dataset;
for (const { theme } of SEASONS) {
  if (!THEMES.includes(theme) && (PREVIEW_THEMES || theme === FEATURED_THEME)) THEMES.unshift(theme);
}
document.documentElement.classList.toggle("new-year-out", THEMES.includes("newyear")); // shows its What's new entry

function currentTheme() {
  const picked = THEMES.includes(localStorage.aggTheme) ? localStorage.aggTheme : null;
  let during = localStorage.aggThemePickedDuring || "";
  if (during === "winter") during = "winter2027"; // saved before the year was added
  // Plain winter follows on from Christmas and New Year's, so a pick made in either still counts.
  const since = during === FEATURED_SEASON || (FEATURED_THEME === "snow" && during.endsWith(WINTER));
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
