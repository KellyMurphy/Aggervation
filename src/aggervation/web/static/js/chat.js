// Table chat and its emoji picker.
"use strict";

// ---------- Table chat ----------
// Lines come from the server as {"type": "chat", lines}; on (re)connecting, "earlier" carries
// the whole recent chat. Shown with textContent only: chat is typed by other people.

let chatLastId = 0;
let chatUnread = 0;

function chatOpen() {
  return !$("chat-panel").classList.contains("hidden");
}

function setChatOpen(open) {
  if (!open) setEmojiOpen(false);
  $("chat-panel").classList.toggle("hidden", !open);
  $("chat-toggle").classList.toggle("hidden", open);
  $("chat-toggle").setAttribute("aria-expanded", String(open));
  if (open) {
    chatUnread = 0;
    showUnread();
    const box = $("chat-lines");
    box.scrollTop = box.scrollHeight;
    $("chat-input").focus();
  } else $("chat-toggle").focus();
}

function showUnread() {
  $("chat-unread").textContent = chatUnread > 9 ? "9+" : String(chatUnread);
  $("chat-unread").classList.toggle("hidden", chatUnread === 0);
}

function resetChat() {
  chatLastId = 0;
  chatUnread = 0;
  $("chat-lines").replaceChildren();
  $("chat-error").textContent = "";
  showUnread();
}

function onChat(msg) {
  const box = $("chat-lines");
  if (msg.earlier) { box.replaceChildren(); chatLastId = 0; }
  const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
  for (const line of msg.lines) {
    if (line.id <= chatLastId) continue; // already shown (e.g. sent again after a reconnect)
    chatLastId = line.id;
    const li = document.createElement("li");
    const who = document.createElement("b");
    who.textContent = line.name + ": ";
    if (line.color) seatStyle(li, line.color);
    li.classList.toggle("from-admin", !!line.admin); // so a player who calls themselves Admin doesn't look the same
    li.append(who, document.createTextNode(line.text));
    li.title = new Date(line.at * 1000).toLocaleTimeString();
    box.append(li);
    if (!msg.earlier && (line.admin || line.name !== state?.you?.name) && !chatOpen()) chatUnread++;
  }
  showUnread();
  if (atBottom || msg.earlier) box.scrollTop = box.scrollHeight;
}

// Emoji picker: a few handy ones for the table. (Phone keyboards' emoji work in the box too.)
const EMOJI = [
  "😀", "😂", "🤣", "😅", "😉", "😎", "🤔", "😬", "😱", "😭", "😡", "🤬",
  "😈", "🙄", "😴", "🥳", "👍", "👎", "👏", "🙌", "🙏", "💪", "🤞", "✌️",
  "🔥", "💥", "🎉", "🏆", "❤️", "💔", "🍀", "🎲", "🃏", "⏳", "🍺", "🍕",
];
for (const e of EMOJI) {
  const b = document.createElement("button");
  b.type = "button";
  b.textContent = e;
  b.onclick = () => {
    const input = $("chat-input");
    const at = input.selectionStart ?? input.value.length;
    const end = input.selectionEnd ?? at;
    if (input.value.length - (end - at) + e.length > input.maxLength) return; // box is full
    input.value = input.value.slice(0, at) + e + input.value.slice(end);
    input.focus();
    input.setSelectionRange(at + e.length, at + e.length);
  };
  $("emoji-grid").append(b);
}

function setEmojiOpen(open) {
  $("emoji-grid").classList.toggle("hidden", !open);
  $("emoji-toggle").setAttribute("aria-expanded", String(open));
}

$("emoji-toggle").onclick = () => setEmojiOpen($("emoji-grid").classList.contains("hidden"));

$("chat-toggle").onclick = () => setChatOpen(true);
$("chat-close").onclick = () => setChatOpen(false);
$("chat-panel").addEventListener("keydown", (e) => {
  if (e.key !== "Escape") return;
  e.stopPropagation();
  if (!$("emoji-grid").classList.contains("hidden")) setEmojiOpen(false);
  else setChatOpen(false);
});
$("chat-form").onsubmit = (e) => {
  e.preventDefault();
  const input = $("chat-input");
  const text = input.value.trim();
  if (!text) return;
  if (!send({ type: "chat", text })) {
    $("chat-error").textContent = $("elsewhere").classList.contains("hidden")
      ? "Not connected right now. Try again in a moment."
      : "This game is open in another tab. Press Play here to chat from this one.";
    return; // keep what they typed
  }
  $("chat-error").textContent = "";
  input.value = "";
  setEmojiOpen(false);
};
