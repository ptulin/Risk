#!/usr/bin/env python3
import json
import math
import os
import random
import re
import secrets
import smtplib
import threading
import time
from copy import deepcopy
from dataclasses import dataclass
from email.message import EmailMessage
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"

MAX_PLAYERS = 6
MIN_PLAYERS = 2
ROOM_TTL_SECONDS = 60 * 60 * 8

STARTING_ARMIES_BY_COUNT = {
    2: 40,
    3: 35,
    4: 30,
    5: 25,
    6: 20,
}

TERRITORIES = {
    "na1": {"name": "Arctic Gate", "continent": "north", "adj": ["na2", "na3", "eu1"]},
    "na2": {"name": "Pine Ridge", "continent": "north", "adj": ["na1", "na3", "na4"]},
    "na3": {"name": "Iron Bay", "continent": "north", "adj": ["na1", "na2", "na5"]},
    "na4": {"name": "Dust Plains", "continent": "north", "adj": ["na2", "na6", "sa1"]},
    "na5": {"name": "Cold Fjord", "continent": "north", "adj": ["na3", "na6", "eu2"]},
    "na6": {"name": "Frontier", "continent": "north", "adj": ["na4", "na5", "sa2"]},
    "eu1": {"name": "West Crown", "continent": "europe", "adj": ["na1", "eu2", "eu3", "af1"]},
    "eu2": {"name": "Central Hold", "continent": "europe", "adj": ["na5", "eu1", "eu4", "eu5"]},
    "eu3": {"name": "Frost March", "continent": "europe", "adj": ["eu1", "eu4", "as1"]},
    "eu4": {"name": "Amber Fields", "continent": "europe", "adj": ["eu2", "eu3", "eu6", "af2"]},
    "eu5": {"name": "East Bastion", "continent": "europe", "adj": ["eu2", "eu6", "as2"]},
    "eu6": {"name": "River Delta", "continent": "europe", "adj": ["eu4", "eu5", "af3"]},
    "af1": {"name": "Sun Coast", "continent": "africa", "adj": ["eu1", "af2", "af4", "sa1"]},
    "af2": {"name": "Lion Steppe", "continent": "africa", "adj": ["eu4", "af1", "af3", "af5"]},
    "af3": {"name": "Ivory Basin", "continent": "africa", "adj": ["eu6", "af2", "af6", "as3"]},
    "af4": {"name": "Cocoa Reach", "continent": "africa", "adj": ["af1", "af5", "sa2"]},
    "af5": {"name": "Nile Bridge", "continent": "africa", "adj": ["af2", "af4", "af6"]},
    "af6": {"name": "Cape Watch", "continent": "africa", "adj": ["af3", "af5", "as4"]},
    "sa1": {"name": "Amazonia", "continent": "south", "adj": ["na4", "af1", "sa2", "sa3"]},
    "sa2": {"name": "Andes", "continent": "south", "adj": ["na6", "af4", "sa1", "sa4"]},
    "sa3": {"name": "Gran Chaco", "continent": "south", "adj": ["sa1", "sa4", "as1"]},
    "sa4": {"name": "Patagonia", "continent": "south", "adj": ["sa2", "sa3", "as2"]},
    "as1": {"name": "Silk North", "continent": "asia", "adj": ["eu3", "sa3", "as2", "as3"]},
    "as2": {"name": "Steppe East", "continent": "asia", "adj": ["eu5", "sa4", "as1", "as4"]},
    "as3": {"name": "Spice Sea", "continent": "asia", "adj": ["af3", "as1", "as4"]},
    "as4": {"name": "Jade Coast", "continent": "asia", "adj": ["af6", "as2", "as3"]},
}

CONTINENT_BONUS = {
    "north": 3,
    "europe": 3,
    "africa": 3,
    "south": 2,
    "asia": 2,
}

CONTINENTS = {}
for tid, t in TERRITORIES.items():
    CONTINENTS.setdefault(t["continent"], []).append(tid)

PLAYER_COLORS = [
    "#ff6b6b",
    "#4dabf7",
    "#51cf66",
    "#ffd43b",
    "#b197fc",
    "#ffa94d",
]


def now() -> float:
    return time.time()


def make_room_code() -> str:
    letters = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(random.choice(letters) for _ in range(5))


def json_response(handler: BaseHTTPRequestHandler, status: int, payload: dict):
    body = json.dumps(payload).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(body)


def text_response(handler: BaseHTTPRequestHandler, status: int, text: str, content_type: str):
    body = text.encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


@dataclass
class ApiError(Exception):
    status: int
    message: str


class ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True


class GameStore:
    def __init__(self):
        self.rooms = {}
        self.lock = threading.Lock()

    def cleanup(self):
        cutoff = now() - ROOM_TTL_SECONDS
        dead = [code for code, room in self.rooms.items() if room.get("updated_at", 0) < cutoff]
        for code in dead:
            self.rooms.pop(code, None)

    def create_room(self, name: str):
        with self.lock:
            self.cleanup()
            for _ in range(200):
                code = make_room_code()
                if code not in self.rooms:
                    break
            else:
                raise ApiError(500, "Unable to generate room code")

            player_id = secrets.token_hex(16)
            player = {
                "id": player_id,
                "name": self.clean_name(name),
                "color": PLAYER_COLORS[0],
                "is_human": True,
                "alive": True,
                "joined_at": now(),
            }
            room = {
                "code": code,
                "host_id": player_id,
                "status": "lobby",
                "players": [player],
                "game": None,
                "log": [f"{player['name']} created room {code}."],
                "updated_at": now(),
            }
            self.rooms[code] = room
            return code, player_id

    def add_ai_player(self, code: str, host_id: str, name: str = ""):
        with self.lock:
            room = self.rooms.get(code.upper())
            if not room:
                raise ApiError(404, "Room not found")
            if room["status"] != "lobby":
                raise ApiError(400, "Can only add AI in lobby")
            if room["host_id"] != host_id:
                raise ApiError(403, "Only host can add AI players")
            if len(room["players"]) >= MAX_PLAYERS:
                raise ApiError(400, "Room is full")

            base_name = self.clean_name(name or f"AI {len(room['players'])}")
            used = {p["name"].lower() for p in room["players"]}
            if base_name.lower() in used:
                base_name = self.dedupe_name(base_name, used)

            player_id = secrets.token_hex(16)
            color = PLAYER_COLORS[len(room["players"]) % len(PLAYER_COLORS)]
            room["players"].append({
                "id": player_id,
                "name": base_name,
                "color": color,
                "is_human": False,
                "alive": True,
                "joined_at": now(),
            })
            room["log"].append(f"{base_name} (AI) was added.")
            room["updated_at"] = now()

    def remove_ai_player(self, code: str, host_id: str):
        with self.lock:
            room = self.rooms.get(code.upper())
            if not room:
                raise ApiError(404, "Room not found")
            if room["status"] != "lobby":
                raise ApiError(400, "Can only remove AI in lobby")
            if room["host_id"] != host_id:
                raise ApiError(403, "Only host can remove AI players")

            for idx in range(len(room["players"]) - 1, -1, -1):
                if not room["players"][idx]["is_human"]:
                    removed = room["players"].pop(idx)
                    room["log"].append(f"{removed['name']} (AI) was removed.")
                    room["updated_at"] = now()
                    return
            raise ApiError(400, "No AI players to remove")

    def join_room(self, code: str, name: str):
        with self.lock:
            room = self.rooms.get(code.upper())
            if not room:
                raise ApiError(404, "Room not found")
            if room["status"] != "lobby":
                raise ApiError(400, "Game already started")
            if len(room["players"]) >= MAX_PLAYERS:
                raise ApiError(400, "Room is full")

            clean = self.clean_name(name)
            used = {p["name"].lower() for p in room["players"]}
            if clean.lower() in used:
                clean = self.dedupe_name(clean, used)

            player_id = secrets.token_hex(16)
            color = PLAYER_COLORS[len(room["players"]) % len(PLAYER_COLORS)]
            room["players"].append({
                "id": player_id,
                "name": clean,
                "color": color,
                "is_human": True,
                "alive": True,
                "joined_at": now(),
            })
            room["log"].append(f"{clean} joined.")
            room["updated_at"] = now()
            return player_id

    def start_game(self, code: str, player_id: str):
        with self.lock:
            room = self.rooms.get(code.upper())
            if not room:
                raise ApiError(404, "Room not found")
            if room["host_id"] != player_id:
                raise ApiError(403, "Only host can start")
            if room["status"] != "lobby":
                raise ApiError(400, "Game already started")
            if len(room["players"]) < MIN_PLAYERS:
                raise ApiError(400, "Need at least 2 players")

            room["status"] = "in_progress"
            room["game"] = self.create_game_state(room["players"])
            room["updated_at"] = now()
            room["log"].append("Game started.")
            self.process_ai_turns(room)

    def get_state(self, code: str, player_id: str):
        with self.lock:
            room = self.rooms.get(code.upper())
            if not room:
                raise ApiError(404, "Room not found")
            if not any(p["id"] == player_id for p in room["players"]):
                raise ApiError(403, "Invalid player")
            room["updated_at"] = now()
            return self.sanitize_room(room, player_id)

    def apply_action(self, code: str, player_id: str, action: dict):
        with self.lock:
            room = self.rooms.get(code.upper())
            if not room:
                raise ApiError(404, "Room not found")
            game = room.get("game")
            if room["status"] != "in_progress" or not game:
                raise ApiError(400, "Game not in progress")

            player = self.find_player(room, player_id)
            if not player:
                raise ApiError(403, "Invalid player")

            if game["winner_id"]:
                raise ApiError(400, "Game is over")

            current_id = game["turn_order"][game["turn_index"]]
            if current_id != player_id:
                raise ApiError(400, "Not your turn")

            if action.get("type") == "reinforce":
                self.action_reinforce(room, player_id, action)
            elif action.get("type") == "attack":
                self.action_attack(room, player_id, action)
            elif action.get("type") == "end_attack":
                self.action_end_attack(room, player_id)
            elif action.get("type") == "fortify":
                self.action_fortify(room, player_id, action)
            elif action.get("type") == "end_turn":
                self.action_end_turn(room, player_id)
            else:
                raise ApiError(400, "Unsupported action")

            room["updated_at"] = now()
            self.process_ai_turns(room)

    def action_reinforce(self, room: dict, player_id: str, action: dict):
        game = room["game"]
        if game["phase"] != "reinforce":
            raise ApiError(400, "Not in reinforce phase")

        territory = action.get("territory")
        count = int(action.get("count", 1))
        if territory not in game["territories"]:
            raise ApiError(400, "Unknown territory")
        if count < 1:
            raise ApiError(400, "Invalid troop count")
        if game["reinforcements_left"] < count:
            raise ApiError(400, "Not enough reinforcements")

        spot = game["territories"][territory]
        if spot["owner"] != player_id:
            raise ApiError(400, "You must own that territory")

        spot["troops"] += count
        game["reinforcements_left"] -= count
        room["log"].append(f"{self.name_by_id(room, player_id)} reinforced {TERRITORIES[territory]['name']} (+{count}).")

        if game["reinforcements_left"] == 0:
            game["phase"] = "attack"
            room["log"].append(f"{self.name_by_id(room, player_id)} is now attacking.")

    def action_attack(self, room: dict, player_id: str, action: dict):
        game = room["game"]
        if game["phase"] != "attack":
            raise ApiError(400, "Not in attack phase")

        origin = action.get("from")
        target = action.get("to")
        dice = int(action.get("dice", 1))

        if origin not in game["territories"] or target not in game["territories"]:
            raise ApiError(400, "Unknown territory")
        if target not in TERRITORIES[origin]["adj"]:
            raise ApiError(400, "Territories are not adjacent")

        src = game["territories"][origin]
        dst = game["territories"][target]

        if src["owner"] != player_id:
            raise ApiError(400, "You must own attack origin")
        if dst["owner"] == player_id:
            raise ApiError(400, "Target must be enemy territory")
        if src["troops"] < 2:
            raise ApiError(400, "Need at least 2 troops to attack")

        max_attacker_dice = min(3, src["troops"] - 1)
        if dice < 1 or dice > max_attacker_dice:
            raise ApiError(400, f"Attacker dice must be 1..{max_attacker_dice}")

        defender_dice = min(2, dst["troops"])
        attack_rolls = sorted([random.randint(1, 6) for _ in range(dice)], reverse=True)
        defend_rolls = sorted([random.randint(1, 6) for _ in range(defender_dice)], reverse=True)

        losses_att = 0
        losses_def = 0
        for i in range(min(len(attack_rolls), len(defend_rolls))):
            if attack_rolls[i] > defend_rolls[i]:
                losses_def += 1
            else:
                losses_att += 1

        src["troops"] -= losses_att
        dst["troops"] -= losses_def

        attacker_name = self.name_by_id(room, player_id)
        room["log"].append(
            f"{attacker_name} attacked {TERRITORIES[target]['name']} from {TERRITORIES[origin]['name']} | "
            f"A:{attack_rolls} D:{defend_rolls} -> losses A-{losses_att} D-{losses_def}."
        )

        if dst["troops"] <= 0:
            prev_owner = dst["owner"]
            move = min(src["troops"] - 1, max(dice, 1))
            move = max(move, 1)
            dst["owner"] = player_id
            dst["troops"] = move
            src["troops"] -= move
            room["log"].append(
                f"{attacker_name} captured {TERRITORIES[target]['name']} moving {move} troops in."
            )
            self.handle_player_elimination(room, prev_owner)
            self.check_winner(room)

    def action_end_attack(self, room: dict, player_id: str):
        game = room["game"]
        if game["phase"] != "attack":
            raise ApiError(400, "Not in attack phase")
        game["phase"] = "fortify"
        room["log"].append(f"{self.name_by_id(room, player_id)} entered fortify phase.")

    def action_fortify(self, room: dict, player_id: str, action: dict):
        game = room["game"]
        if game["phase"] != "fortify":
            raise ApiError(400, "Not in fortify phase")
        if game.get("fortified_this_turn"):
            raise ApiError(400, "Fortify already used this turn")

        origin = action.get("from")
        target = action.get("to")
        count = int(action.get("count", 1))

        if origin not in game["territories"] or target not in game["territories"]:
            raise ApiError(400, "Unknown territory")
        if target not in TERRITORIES[origin]["adj"]:
            raise ApiError(400, "Fortify requires adjacent territories in v1")

        src = game["territories"][origin]
        dst = game["territories"][target]

        if src["owner"] != player_id or dst["owner"] != player_id:
            raise ApiError(400, "You must own both territories")
        if count < 1 or src["troops"] - count < 1:
            raise ApiError(400, "Must leave at least 1 troop behind")

        src["troops"] -= count
        dst["troops"] += count
        game["fortified_this_turn"] = True
        room["log"].append(
            f"{self.name_by_id(room, player_id)} fortified {TERRITORIES[target]['name']} from {TERRITORIES[origin]['name']} (+{count})."
        )

    def action_end_turn(self, room: dict, player_id: str):
        game = room["game"]
        if game["phase"] not in ("attack", "fortify"):
            raise ApiError(400, "You can end turn after reinforcements")

        self.advance_turn(room)

    def send_invite(self, code: str, player_id: str, invite_name: str, invite_email: str):
        with self.lock:
            room = self.rooms.get(code.upper())
            if not room:
                raise ApiError(404, "Room not found")
            inviter = self.find_player(room, player_id)
            if not inviter:
                raise ApiError(403, "Invalid player")

            clean_email = (invite_email or "").strip().lower()
            if not re.match(r"^[^\s@]+@[^\s@]+\.[^\s@]+$", clean_email):
                raise ApiError(400, "Invalid email address")
            clean_name = self.clean_name(invite_name or "Commander")

            base = os.environ.get("RISK_PUBLIC_BASE_URL", "https://disruptiveexperience.com/games/risk").rstrip("/")
            join_link = f"{base}?room={room['code']}"

            subject = f"Risk Online invite from {inviter['name']}"
            body = (
                f"Hi {clean_name},\\n\\n"
                f"{inviter['name']} invited you to play Risk Online.\\n"
                f"Join link: {join_link}\\n"
                f"Room code: {room['code']}\\n\\n"
                "Enter your name, paste the room code, and join."
            )

            delivery = "queued"
            detail = "Invite accepted."
            smtp_host = os.environ.get("RISK_SMTP_HOST", "").strip()
            if smtp_host:
                smtp_port = int(os.environ.get("RISK_SMTP_PORT", "587"))
                smtp_user = os.environ.get("RISK_SMTP_USER", "").strip()
                smtp_pass = os.environ.get("RISK_SMTP_PASS", "").strip()
                smtp_from = os.environ.get("RISK_SMTP_FROM", smtp_user or "risk@localhost").strip()
                use_tls = os.environ.get("RISK_SMTP_TLS", "1").strip() != "0"

                msg = EmailMessage()
                msg["From"] = smtp_from
                msg["To"] = clean_email
                msg["Subject"] = subject
                msg.set_content(body)
                try:
                    with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as smtp:
                        smtp.ehlo()
                        if use_tls:
                            smtp.starttls()
                            smtp.ehlo()
                        if smtp_user:
                            smtp.login(smtp_user, smtp_pass)
                        smtp.send_message(msg)
                    delivery = "sent"
                    detail = f"Invite sent to {clean_email}."
                except Exception as err:
                    delivery = "fallback"
                    detail = f"SMTP send failed: {err}. Share the invite link manually."
            else:
                delivery = "fallback"
                detail = "SMTP not configured. Share the invite link manually."

            room["log"].append(f"{inviter['name']} invited {clean_name} ({clean_email}).")
            room["updated_at"] = now()
            return {
                "delivery": delivery,
                "detail": detail,
                "invite_link": join_link,
                "room_code": room["code"],
                "email": clean_email,
                "invitee": clean_name,
            }

    def process_ai_turns(self, room: dict):
        game = room.get("game")
        if not game or room["status"] != "in_progress" or game.get("winner_id"):
            return

        for _ in range(120):
            current_id = game["turn_order"][game["turn_index"]]
            current = self.find_player(room, current_id)
            if not current or current["is_human"] or game.get("winner_id"):
                break
            self.run_ai_turn(room, current_id)
            if room["status"] == "finished":
                break

    def run_ai_turn(self, room: dict, player_id: str):
        game = room["game"]
        if game.get("winner_id"):
            return

        ai_name = self.name_by_id(room, player_id)
        room["log"].append(f"{ai_name} (AI) is taking a turn.")

        while game["phase"] == "reinforce" and game["reinforcements_left"] > 0:
            tid = self.ai_pick_reinforce_territory(game, player_id)
            self.action_reinforce(room, player_id, {"territory": tid, "count": 1})

        attacks_done = 0
        while game["phase"] == "attack" and attacks_done < 6 and not game.get("winner_id"):
            option = self.ai_pick_attack(game, player_id)
            if not option:
                break
            self.action_attack(room, player_id, option)
            attacks_done += 1
            if room["status"] == "finished":
                return

        if game["phase"] == "attack":
            self.action_end_attack(room, player_id)

        if game["phase"] == "fortify":
            fortify = self.ai_pick_fortify(game, player_id)
            if fortify:
                self.action_fortify(room, player_id, fortify)

        if room["status"] != "finished":
            self.action_end_turn(room, player_id)

    def ai_pick_reinforce_territory(self, game: dict, player_id: str) -> str:
        owned = [tid for tid, t in game["territories"].items() if t["owner"] == player_id]
        if not owned:
            return random.choice(list(game["territories"].keys()))
        best = None
        best_score = -999
        for tid in owned:
            terr = game["territories"][tid]
            enemy_neighbors = 0
            enemy_troops = 0
            for nbr in TERRITORIES[tid]["adj"]:
                nt = game["territories"][nbr]
                if nt["owner"] != player_id:
                    enemy_neighbors += 1
                    enemy_troops += nt["troops"]
            score = enemy_neighbors * 3 + enemy_troops - terr["troops"]
            if score > best_score:
                best_score = score
                best = tid
        return best or random.choice(owned)

    def ai_pick_attack(self, game: dict, player_id: str):
        choices = []
        for origin, src in game["territories"].items():
            if src["owner"] != player_id or src["troops"] < 2:
                continue
            for target in TERRITORIES[origin]["adj"]:
                dst = game["territories"][target]
                if dst["owner"] == player_id:
                    continue
                advantage = src["troops"] - dst["troops"]
                if advantage < 1:
                    continue
                score = advantage * 2 + dst["troops"]
                choices.append((score, origin, target))
        if not choices:
            return None
        choices.sort(reverse=True)
        _, origin, target = choices[0]
        src = game["territories"][origin]
        dice = min(3, src["troops"] - 1)
        return {"from": origin, "to": target, "dice": max(1, dice)}

    def ai_pick_fortify(self, game: dict, player_id: str):
        best = None
        best_score = 0
        for origin, src in game["territories"].items():
            if src["owner"] != player_id or src["troops"] < 3:
                continue
            for target in TERRITORIES[origin]["adj"]:
                dst = game["territories"][target]
                if dst["owner"] != player_id:
                    continue
                target_enemy_neighbors = 0
                for nbr in TERRITORIES[target]["adj"]:
                    if game["territories"][nbr]["owner"] != player_id:
                        target_enemy_neighbors += 1
                if target_enemy_neighbors < 1:
                    continue
                score = target_enemy_neighbors * 3 - dst["troops"]
                if score > best_score:
                    best_score = score
                    move = max(1, min(src["troops"] - 1, src["troops"] // 2))
                    best = {"from": origin, "to": target, "count": move}
        return best

    def advance_turn(self, room: dict):
        game = room["game"]
        if game["winner_id"]:
            return

        old_order = list(game["turn_order"])
        old_index = game["turn_index"] if old_order else 0
        old_current = old_order[old_index % len(old_order)] if old_order else None

        active = [pid for pid in old_order if self.player_alive(room, pid)]
        game["turn_order"] = active
        if len(active) <= 1:
            game["winner_id"] = active[0] if active else None
            room["status"] = "finished"
            return

        if old_current in active:
            current_index = active.index(old_current)
        else:
            current_index = 0
        next_index = (current_index + 1) % len(active)
        game["turn_index"] = next_index
        next_id = active[next_index]

        game["phase"] = "reinforce"
        game["reinforcements_left"] = self.calculate_reinforcements(game, next_id)
        game["fortified_this_turn"] = False
        game["last_combat"] = None

        room["log"].append(
            f"Turn: {self.name_by_id(room, next_id)} gets {game['reinforcements_left']} reinforcements."
        )

    def create_game_state(self, players: list):
        player_ids = [p["id"] for p in players]
        random.shuffle(player_ids)

        territories = {tid: {"owner": None, "troops": 0} for tid in TERRITORIES}
        ids = list(territories.keys())
        random.shuffle(ids)

        for idx, tid in enumerate(ids):
            owner = player_ids[idx % len(player_ids)]
            territories[tid]["owner"] = owner
            territories[tid]["troops"] = 1

        for pid in player_ids:
            owned = [tid for tid, t in territories.items() if t["owner"] == pid]
            target_total = STARTING_ARMIES_BY_COUNT[len(player_ids)]
            to_place = target_total - len(owned)
            while to_place > 0:
                tid = random.choice(owned)
                territories[tid]["troops"] += 1
                to_place -= 1

        game = {
            "territories": territories,
            "turn_order": player_ids,
            "turn_index": 0,
            "phase": "reinforce",
            "reinforcements_left": 0,
            "fortified_this_turn": False,
            "winner_id": None,
            "created_at": now(),
            "last_combat": None,
        }
        first = player_ids[0]
        game["reinforcements_left"] = self.calculate_reinforcements(game, first)
        return game

    def calculate_reinforcements(self, game: dict, player_id: str) -> int:
        owned = [tid for tid, t in game["territories"].items() if t["owner"] == player_id]
        base = max(3, math.floor(len(owned) / 3))
        continent = 0
        for c_name, c_territories in CONTINENTS.items():
            if all(game["territories"][tid]["owner"] == player_id for tid in c_territories):
                continent += CONTINENT_BONUS[c_name]
        return base + continent

    def check_winner(self, room: dict):
        game = room["game"]
        alive = [p["id"] for p in room["players"] if self.player_alive(room, p["id"])]
        if len(alive) == 1:
            game["winner_id"] = alive[0]
            room["status"] = "finished"
            room["log"].append(f"Winner: {self.name_by_id(room, alive[0])}.")

    def handle_player_elimination(self, room: dict, player_id: str):
        if not self.player_alive(room, player_id):
            pl = self.find_player(room, player_id)
            if pl and pl["alive"]:
                pl["alive"] = False
                room["log"].append(f"{pl['name']} was eliminated.")

    def player_alive(self, room: dict, player_id: str) -> bool:
        game = room["game"]
        return any(t["owner"] == player_id for t in game["territories"].values())

    def find_player(self, room: dict, player_id: str):
        for p in room["players"]:
            if p["id"] == player_id:
                return p
        return None

    def name_by_id(self, room: dict, player_id: str) -> str:
        pl = self.find_player(room, player_id)
        return pl["name"] if pl else "Unknown"

    def clean_name(self, name: str) -> str:
        text = (name or "Player").strip()
        text = " ".join(text.split())
        text = text[:18]
        return text or "Player"

    def dedupe_name(self, base: str, used: set) -> str:
        i = 2
        candidate = base
        while candidate.lower() in used:
            suffix = f" {i}"
            candidate = (base[: max(1, 18 - len(suffix))] + suffix).strip()
            i += 1
        return candidate

    def sanitize_room(self, room: dict, player_id: str):
        out = {
            "code": room["code"],
            "status": room["status"],
            "host_id": room["host_id"],
            "you": player_id,
            "players": [
                {
                    "id": p["id"],
                    "name": p["name"],
                    "color": p["color"],
                    "is_human": p["is_human"],
                    "alive": p["alive"],
                }
                for p in room["players"]
            ],
            "log": room["log"][-30:],
            "config": {
                "max_players": MAX_PLAYERS,
                "min_players": MIN_PLAYERS,
                "ai_supported": True,
                "open_slots": max(0, MAX_PLAYERS - len(room["players"])),
            },
        }

        if room["game"]:
            game = room["game"]
            out["game"] = {
                "turn_order": game["turn_order"],
                "turn_index": game["turn_index"],
                "phase": game["phase"],
                "reinforcements_left": game["reinforcements_left"],
                "winner_id": game["winner_id"],
                "fortified_this_turn": game["fortified_this_turn"],
                "territories": deepcopy(game["territories"]),
                "territory_defs": TERRITORIES,
                "continent_bonus": CONTINENT_BONUS,
            }
        else:
            out["game"] = None
        return out


STORE = GameStore()


class Handler(BaseHTTPRequestHandler):
    def normalize_path(self, path: str) -> str:
        if path == "/games/risk":
            return "/"
        if path.startswith("/games/risk/"):
            return "/" + path[len("/games/risk/"):]
        return path

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        path = self.normalize_path(parsed.path)

        if path == "/" or path == "/index.html":
            return self.serve_static("index.html", "text/html; charset=utf-8")
        if path == "/styles.css":
            return self.serve_static("styles.css", "text/css; charset=utf-8")
        if path == "/app.js":
            return self.serve_static("app.js", "application/javascript; charset=utf-8")
        if path == "/api/state":
            query = parse_qs(parsed.query)
            room = (query.get("room") or [""])[0]
            player = (query.get("player") or [""])[0]
            try:
                payload = STORE.get_state(room, player)
                return json_response(self, 200, {"ok": True, "state": payload})
            except ApiError as err:
                return json_response(self, err.status, {"ok": False, "error": err.message})

        return json_response(self, 404, {"ok": False, "error": "Not found"})

    def do_POST(self):
        parsed = urlparse(self.path)
        path = self.normalize_path(parsed.path)
        try:
            payload = self.read_json()
        except ApiError as err:
            return json_response(self, err.status, {"ok": False, "error": err.message})

        if path == "/api/create-room":
            try:
                code, player_id = STORE.create_room(payload.get("name", "Player"))
                return json_response(self, 200, {"ok": True, "code": code, "player": player_id})
            except ApiError as err:
                return json_response(self, err.status, {"ok": False, "error": err.message})

        if path == "/api/join-room":
            try:
                player_id = STORE.join_room(payload.get("code", ""), payload.get("name", "Player"))
                return json_response(self, 200, {"ok": True, "player": player_id})
            except ApiError as err:
                return json_response(self, err.status, {"ok": False, "error": err.message})

        if path == "/api/add-ai":
            try:
                STORE.add_ai_player(payload.get("code", ""), payload.get("player", ""), payload.get("name", ""))
                return json_response(self, 200, {"ok": True})
            except ApiError as err:
                return json_response(self, err.status, {"ok": False, "error": err.message})

        if path == "/api/remove-ai":
            try:
                STORE.remove_ai_player(payload.get("code", ""), payload.get("player", ""))
                return json_response(self, 200, {"ok": True})
            except ApiError as err:
                return json_response(self, err.status, {"ok": False, "error": err.message})

        if path == "/api/invite":
            try:
                result = STORE.send_invite(
                    payload.get("code", ""),
                    payload.get("player", ""),
                    payload.get("invite_name", ""),
                    payload.get("invite_email", ""),
                )
                return json_response(self, 200, {"ok": True, "result": result})
            except ApiError as err:
                return json_response(self, err.status, {"ok": False, "error": err.message})

        if path == "/api/start-game":
            try:
                STORE.start_game(payload.get("code", ""), payload.get("player", ""))
                return json_response(self, 200, {"ok": True})
            except ApiError as err:
                return json_response(self, err.status, {"ok": False, "error": err.message})

        if path == "/api/action":
            try:
                STORE.apply_action(payload.get("code", ""), payload.get("player", ""), payload.get("action", {}))
                return json_response(self, 200, {"ok": True})
            except ApiError as err:
                return json_response(self, err.status, {"ok": False, "error": err.message})

        return json_response(self, 404, {"ok": False, "error": "Not found"})

    def read_json(self):
        length_str = self.headers.get("Content-Length", "0")
        try:
            length = int(length_str)
        except ValueError:
            raise ApiError(400, "Invalid content length")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            raise ApiError(400, "Body must be JSON")

    def serve_static(self, filename: str, content_type: str):
        path = STATIC_DIR / filename
        if not path.exists():
            return json_response(self, 404, {"ok": False, "error": "Missing static file"})
        text_response(self, 200, path.read_text(encoding="utf-8"), content_type)

    def log_message(self, fmt, *args):
        return

def main():
    host = "0.0.0.0"
    port = 8787
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"Risk server running at http://{host}:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
