# Security policy

## Supported versions

Only the latest release receives fixes.

## Reporting a vulnerability

Please **do not open a public issue** for security problems. Use GitHub's private
[*Report a vulnerability*](../../security/advisories/new) form on this repository instead.
Include what you found, how to reproduce it and the impact you expect. You should get an answer within
7 days; once a fix is released you will be credited unless you prefer otherwise.

## Design notes (what is in scope)

- The settings server (`rgbsync/webui.py`) listens on `127.0.0.1:47820` only. Every request must carry
  a matching `Host` header (DNS-rebinding protection), and every request that changes something (PUT /
  POST) must also carry `X-RGBSync: 1`, which a web page cannot send cross-origin without a CORS
  preflight that the server never approves. Anything that lets a website or another user change settings,
  read files, or run programs through this server is a vulnerability.
- Game listeners (Valve GSI HTTP, UDP telemetry) bind to `127.0.0.1` by default; GSI payloads must carry the
  random token RGB Sync wrote into the game's config file.
- Windows appearance changes (`rgbsync/wintheme.py`) only touch the current user's registry
  (`HKEY_CURRENT_USER`) and the wallpaper; a wallpaper path must be an existing image file.
- The app never needs admin rights; the installer installs per user.
- Out of scope: attacks that already require running code as the same Windows user.
