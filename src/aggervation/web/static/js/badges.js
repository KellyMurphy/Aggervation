// The "New" badges on the What's new and How to play buttons. The What's new page loads this too, so it needs
// nothing from other files but theme.js.
"use strict";

// What this browser has seen: aggNewsSeen lists the What's new entries, aggLearnSeen is set by opening the lessons.
function newsSeen() {
  try {
    const seen = JSON.parse(localStorage.aggNewsSeen);
    return Array.isArray(seen) ? seen : [];
  } catch { return []; }
}

// The entries on show in a page or dialog, each named by its date and heading. (New Year's only counts while it's
// out. They're listed, not counted, because that one comes and goes.)
function newsIn(place) {
  return [...place.querySelectorAll(".change")]
    .filter((entry) => !entry.matches(".new-year-only") || THEMES.includes("newyear"))
    .map((entry) => `${entry.querySelector("time").dateTime} ${entry.querySelector("h2").textContent}`);
}

let newsKnown = []; // every entry there is now, once it's been fetched

function markNewsSeen(place) {
  localStorage.aggNewsSeen = JSON.stringify(newsIn(place));
  showBadges();
}

function showBadges() {
  const seen = newsSeen();
  const news = newsKnown.some((entry) => !seen.includes(entry));
  for (const b of document.querySelectorAll("#whats-new, .show-news")) b.classList.toggle("has-new", news);
  for (const b of document.querySelectorAll("#how-to-play, #table-how-to-play")) {
    b.classList.toggle("has-new", !localStorage.aggLearnSeen);
  }
}

if (location.pathname === "/whats-new") markNewsSeen(document);
else {
  if (location.pathname === "/learn") localStorage.aggLearnSeen = "1";
  showBadges();
  fetch("/whats-new").then((r) => r.text()).then((html) => {
    newsKnown = newsIn(new DOMParser().parseFromString(html, "text/html"));
    showBadges();
  }).catch(() => { /* no badge this time */ });
  // Seen in another tab, or on a page we've come back from with the Back button.
  window.addEventListener("storage", showBadges);
  window.addEventListener("pageshow", showBadges);
}
