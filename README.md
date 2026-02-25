# Risk (Online, 2-6 Players)

This is a standalone Risk-inspired online strategy project, separate from Pacman.

## Features (v1)

- 2 to 6 human players online
- Room codes for join/create
- Turn phases: Reinforce -> Attack -> Fortify
- Dice combat system (Risk-style attacker/defender dice)
- Territory capture, elimination, win detection

AI seats are intentionally deferred to a later version.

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
