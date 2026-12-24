// Which theme to show. Loaded in the page's <head> without `defer`, so it runs before the first paint and
// the page never flashes the wrong one. The What's new page uses it too, so it needs nothing from other files.

const DEFAULT_THEME = "lakeside"; // for anyone who hasn't picked one
const THEMES = ["snow", "lakeside", "default", "gameday"]; // always on the list; "default" is the Classic look

// Holidays that move: each gives its day in a year. Months count from 0 in a Date.
function nthWeekday(year, month, weekday, nth) {
  const first = new Date(year, month - 1, 1).getDay();
  return new Date(year, month - 1, 1 + (weekday - first + 7) % 7 + (nth - 1) * 7);
}
const mothersDay = (year) => nthWeekday(year, 5, 0, 2);
const memorialDay = (year) => new Date(year, 4, 31 - (new Date(year, 4, 31).getDay() + 6) % 7); // last Monday
const fathersDay = (year) => nthWeekday(year, 6, 0, 3);
const laborDay = (year) => nthWeekday(year, 9, 1, 1);
const thanksgiving = (year) => nthWeekday(year, 11, 4, 4);
function easter(year) { // the usual sum for Western Easter (Meeus/Jones/Butcher)
  const a = year % 19, b = Math.floor(year / 100), c = year % 100;
  const d = (19 * a + b - Math.floor(b / 4) - Math.floor((b - Math.floor((b + 8) / 25) + 1) / 3) + 15) % 30;
  const e = (32 + 2 * (b % 4) + 2 * Math.floor(c / 4) - d - c % 4) % 7;
  const n = d + e - 7 * Math.floor((a + 11 * d + 22 * e) / 451) + 114;
  return new Date(year, Math.floor(n / 31) - 1, n % 31 + 1);
}
// The date so many days before a holiday that moves (after it, if negative), as [month, day].
const before = (holiday, days) => (year) => {
  const day = holiday(year);
  day.setDate(day.getDate() - days);
  return [day.getMonth() + 1, day.getDate()];
};

// Themes that take over by themselves every year, by the player's own clock: [month, day], first and last, or
// before() for a holiday that moves. The first match wins, so Valentine's Day is ahead of plain winter.
// Everyone is switched to each one once a year; anything they pick while it's on is kept. Their earlier pick
// stays saved, and comes back after the last season. "winter" is Winter Wonderland with Santa, for Christmas.
const SEASONS = [
  { theme: "winter", from: [12, 20], to: [12, 29] },
  { theme: "newyear", from: [12, 30], to: [1, 1] },
  { theme: "valentine", from: [2, 8], to: [2, 14] },
  { theme: "snow", from: [1, 2], to: [2, 29] },
  { theme: "stpatrick", from: [3, 11], to: [3, 17] },
  { theme: "easter", from: before(easter, 6), to: before(easter, 0) },
  { theme: "mothersday", from: before(mothersDay, 6), to: before(mothersDay, 0) },
  { theme: "memorialday", from: before(memorialDay, 6), to: before(memorialDay, 0) },
  { theme: "fathersday", from: before(fathersDay, 6), to: before(fathersDay, 0) },
  { theme: "july4", from: [6, 28], to: [7, 4] },
  { theme: "laborday", from: before(laborDay, 6), to: before(laborDay, 0) },
  { theme: "halloween", from: [10, 18], to: [10, 31] },
  { theme: "harvest", from: [11, 1], to: before(thanksgiving, 4) },
  { theme: "thanksgiving", from: before(thanksgiving, 3), to: before(thanksgiving, -3) }, // Monday to Sunday
];

function seasonOn(day) {
  const at = ([month, date]) => month * 100 + date;
  const now = at([day.getMonth() + 1, day.getDate()]); // getMonth() counts from 0
  const inYear = (date) => at(typeof date === "function" ? date(day.getFullYear()) : date);
  return SEASONS.find((season) => {
    const from = inYear(season.from), to = inYear(season.to);
    return from <= to ? now >= from && now <= to : now >= from || now <= to; // the second runs over the new year
  });
}

const TODAY = new Date();
const FEATURED_THEME = seasonOn(TODAY)?.theme || "";
// The year we're in, August to July, named by the year it ends in: December 2026 and January 2027 are both 2027.
// It must change on a day when no season is on, or everyone would be switched to that one twice.
const SEASON_YEAR = String(TODAY.getFullYear() + (TODAY.getMonth() >= 7 ? 1 : 0));
// Saved with each pick, to tell whether it was made since the featured theme came out this year.
const FEATURED_SEASON = FEATURED_THEME && FEATURED_THEME + SEASON_YEAR;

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
  // Plain winter follows on from Christmas, New Year's and Valentine's Day, so a pick made in any still counts.
  const since = during === FEATURED_SEASON || (FEATURED_THEME === "snow"
    && ["winter", "newyear", "valentine"].some((theme) => during === theme + SEASON_YEAR));
  if (FEATURED_THEME && !(picked && since)) return FEATURED_THEME;
  return picked || DEFAULT_THEME;
}

// Every theme but these two is Up North's layout with other colours and pictures. The holidays also share the
// .holiday rules in style.css; the older ones have rules of their own.
const isUpNorth = (theme) => !["default", "gameday"].includes(theme || "default");
const isHoliday = (theme) => isUpNorth(theme) && !["lakeside", "winter", "newyear", "snow"].includes(theme);

function showTheme(theme) {
  document.documentElement.classList.toggle("up-north", isUpNorth(theme));
  document.documentElement.classList.toggle("holiday", isHoliday(theme));
  if (theme === "default") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = theme;
}

function pickTheme(theme) {
  localStorage.aggTheme = theme;
  localStorage.aggThemePickedDuring = FEATURED_SEASON;
  showTheme(theme);
}

showTheme(currentTheme());
