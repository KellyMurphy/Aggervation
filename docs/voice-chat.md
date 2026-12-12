# Voice chat: plan

Text chat is built (the **Chat** button in the waiting room and at the table). This note covers what voice
chat would take. It isn't built yet.

## How it would work

- **Browser to browser (WebRTC).** Each player's browser sends its microphone straight to the other
  players. With 4 players that's 6 connections, which browsers handle fine. Audio doesn't go through our
  server, so it adds almost no load.
- **The game server only introduces them.** Browsers need to swap connection details ("offers" and
  "network candidates") before they can talk. These would go over the game's existing WebSocket: the
  server passes each one on to the named player and never looks inside. That's about 30 lines in
  `server.py`/`rooms.py`.
- **On the page:** a **Join voice** button (nobody's mic turns on until they press it), **Mute**, and a
  small speaker icon on each seat that lights up when that person talks. Computers have no voice.

## Things to know first

- **HTTPS is required.** Browsers only allow the microphone on secure pages. The hosted site is behind a
  proxy (maybe Cloudflare), so it's probably HTTPS already. Plain `http://localhost` also works for testing.
- **Some networks need a relay (TURN server).** Most home Wi-Fi works with only a free public STUN server.
  Some mobile networks and work/school networks block direct connections, so those players would join but
  hear nothing. Fixing that needs a TURN relay:
  - run our own (coturn, one more container), which needs UDP ports open on the router, **not** behind
    Cloudflare's normal proxy; or
  - use a hosted TURN service (some have free tiers).
  Starting with STUN only and adding TURN if people report silence is a reasonable plan.
- **Echo.** Browsers cancel echo by default. Headphones still help on laptops.
- **Testing.** It can't be unit-tested the way the game is. It needs a try on real phones and computers,
  ideally on different networks.

## The no-code option

Players can already use a phone call, FaceTime or Discord alongside the game. Built-in voice is mainly
worth it if that's a hassle for the people who play.
