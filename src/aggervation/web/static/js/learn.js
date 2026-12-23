// How to play (/learn): lessons on a practice table. The server sets out each one and says what to do
// (tutorial.py); this shows it above the board. Everything else is the ordinary game page.
"use strict";

const LEARN = "learn"; // stands in for a game's code: the practice table is at /ws/learn

function enterLessons() {
  document.body.classList.add("learning"); // hides what a lesson doesn't need (style.css)
  code = LEARN;
  connect();
}

// Added to the connection's address, so a reload comes back to the same lesson.
const lessonQuery = () => (code === LEARN ? `&lesson=${parseInt(sessionStorage.aggLesson, 10) || 0}` : "");

const lessonDone = () => !!(state && state.lesson && state.lesson.done);

// Is this peg one the lesson is pointing at?
const lessonPeg = (color, num) => !!(state.lesson && state.lesson.pegs.some(([c, n]) => c === color && n === num));

function goToLesson(number) {
  send({ type: "lesson", number });
}

function renderLesson() {
  const l = state && state.lesson;
  $("lesson").classList.toggle("hidden", !l);
  if (!l) return;
  sessionStorage.aggLesson = l.number;
  const last = l.number === l.titles.length - 1;
  $("lesson-count").textContent = `Lesson ${l.number + 1} of ${l.titles.length}`;
  $("lesson-title").textContent = l.titles[l.number];
  $("lesson-text").textContent = l.text;
  $("lesson").classList.toggle("done", l.done);
  $("lesson-back").disabled = l.number === 0;
  $("lesson-next").textContent = last ? "Play a game" : l.done ? "Next lesson" : "Skip";
  $("lesson-next").classList.toggle("primary", l.done);
  $("lesson-next").classList.toggle("hidden", last && !l.done);
}

function leaveLessons() {
  delete sessionStorage.aggLesson; // next time, start from the beginning
  location.href = "/";
}

$("lesson-back").onclick = () => goToLesson(state.lesson.number - 1);
$("lesson-again").onclick = () => goToLesson(state.lesson.number);
$("lesson-next").onclick = () => {
  if (state.lesson.number === state.lesson.titles.length - 1) leaveLessons();
  else goToLesson(state.lesson.number + 1);
};
$("lesson-leave").onclick = leaveLessons;
$("how-to-play").onclick = () => { delete sessionStorage.aggLesson; location.href = "/learn"; };
