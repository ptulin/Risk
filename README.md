# Risk (Online, 2-6 Players)

This is a standalone Risk-inspired online strategy project, separate from Pacman.

## Features (v1)

- 2 to 6 human players online
- Fill open seats with AI players in lobby (up to 6 total)
- Room codes for join/create
- Invite flow in UI (name + email)
- Board-game style world map with visual continents and territory graph
- Drag-and-drop interactions:
  - Reinforce: drag +1 chip to your territory
  - Attack: drag from your territory to adjacent enemy
  - Fortify: drag from your territory to adjacent friendly territory
- Turn phases: Reinforce -> Attack -> Fortify
- Dice combat system (Risk-style attacker/defender dice)
- Territory capture, elimination, win detection

## Invite Email Delivery

Invite endpoint supports SMTP when configured:

- `RISK_SMTP_HOST`
- `RISK_SMTP_PORT` (default `587`)
- `RISK_SMTP_USER`
- `RISK_SMTP_PASS`
- `RISK_SMTP_FROM`
- `RISK_SMTP_TLS` (`1` by default)
- `RISK_PUBLIC_BASE_URL` (default `https://disruptiveexperience.com/games/risk`)

If SMTP is not configured, the invite action still returns a shareable invite link.

## Run

```bash
cd /Users/patu/Documents/CursorProjects/Games/Risk
python3 server.py
```

Open:

- `http://localhost:8787`

## Deployment target

Intended route:

- `https://disruptiveexperience.com/games/risk`

Deploy this project as its own app/service and route `/games/risk` to this server.
