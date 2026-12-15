#!/usr/bin/env python3
"""
DUNGEON CRAWLER - a small roguelike for the terminal.

Pure standard library, ASCII-only output (safe on any Windows code page).

    python dungeon_crawler.py

Controls:
    W A S D / arrow keys   move, or attack by walking into a monster
    .  or space            wait one turn
    p                      drink a health potion
    >                      descend the stairs (when standing on them)
    q                      quit

Goal: reach floor 5 and kill the Demon Lord.
"""

import atexit
import os
import random
import sys
from collections import deque

# ---------------------------------------------------------------- constants

MAP_W = 48
MAP_H = 18
VIEW_RADIUS = 8
FINAL_FLOOR = 5

WALL = "#"
FLOOR = "."
STAIRS = ">"

PLAYER_CHAR = "@"

# name, char, hp, atk, df, xp, colour, min floor
MONSTERS = [
    ("Rat",        "r",  4,  2, 0,  4, "gray",    1),
    ("Bat",        "b",  3,  3, 0,  5, "magenta", 1),
    ("Goblin",     "g",  8,  4, 1, 10, "green",   2),
    ("Skeleton",   "S", 12,  6, 2, 16, "white",   3),
    ("Orc",        "O", 18,  9, 3, 26, "green",   4),
    ("Dark Mage",  "M", 14, 12, 1, 30, "magenta", 4),
    ("Troll",      "T", 26, 11, 4, 40, "cyan",    5),
    ("Demon Lord", "X", 85, 18, 7, 500, "red",    5),
]

ITEM_KINDS = ["potion", "gold", "sword", "shield", "scroll"]

# ---------------------------------------------------------------- terminal

ANSI = False


def enable_ansi():
    """Turn on VT escape sequences in the Windows console when possible."""
    global ANSI
    if os.name != "nt":
        ANSI = True
        return
    try:
        import ctypes

        handle = ctypes.windll.kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if not ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            ANSI = False
            return
        ANSI = bool(ctypes.windll.kernel32.SetConsoleMode(handle, mode.value | 0x0004))
    except Exception:
        ANSI = False


COLOURS = {
    "reset": "0", "bold": "1", "dim": "2",
    "red": "31", "green": "32", "yellow": "33", "blue": "34",
    "magenta": "35", "cyan": "36", "white": "37", "gray": "90",
}


def paint(text, colour=None, bold=False):
    if not ANSI or not colour:
        return text
    parts = []
    if bold:
        parts.append(COLOURS["bold"])
    parts.append(COLOURS.get(colour, "37"))
    return "\033[%sm%s\033[0m" % (";".join(parts), text)


def clear_screen():
    if ANSI:
        sys.stdout.write("\033[2J\033[H")
    else:
        os.system("cls" if os.name == "nt" else "clear")


def hide_cursor():
    if ANSI:
        sys.stdout.write("\033[?25l")
        sys.stdout.flush()


def show_cursor():
    if ANSI:
        sys.stdout.write("\033[?25h")
        sys.stdout.flush()


# ---------------------------------------------------------------- level gen

class Room(object):
    def __init__(self, x, y, w, h):
        self.x, self.y, self.w, self.h = x, y, w, h

    def centre(self):
        return self.x + self.w // 2, self.y + self.h // 2

    def touches(self, other):
        return not (
            self.x + self.w + 1 < other.x
            or other.x + other.w + 1 < self.x
            or self.y + self.h + 1 < other.y
            or other.y + other.h + 1 < self.y
        )

    def spots(self):
        for y in range(self.y + 1, self.y + self.h - 1):
            for x in range(self.x + 1, self.x + self.w - 1):
                yield x, y


def generate_dungeon(rng):
    """Carve rooms joined by corridors. Returns (tiles, rooms)."""
    while True:
        tiles = [[WALL] * MAP_W for _ in range(MAP_H)]
        rooms = []
        for _ in range(300):
            if len(rooms) >= 9:
                break
            w = rng.randint(5, 10)
            h = rng.randint(4, 6)
            room = Room(
                rng.randint(1, MAP_W - w - 2),
                rng.randint(1, MAP_H - h - 2),
                w, h,
            )
            if any(room.touches(other) for other in rooms):
                continue
            for y in range(room.y, room.y + room.h):
                for x in range(room.x, room.x + room.w):
                    tiles[y][x] = FLOOR
            if rooms:
                cx, cy = room.centre()
                px, py = rooms[-1].centre()
                if rng.random() < 0.5:
                    for x in range(min(px, cx), max(px, cx) + 1):
                        tiles[py][x] = FLOOR
                    for y in range(min(py, cy), max(py, cy) + 1):
                        tiles[y][cx] = FLOOR
                else:
                    for y in range(min(py, cy), max(py, cy) + 1):
                        tiles[y][px] = FLOOR
                    for x in range(min(px, cx), max(px, cx) + 1):
                        tiles[cy][x] = FLOOR
            rooms.append(room)
        if len(rooms) >= 4:
            return tiles, rooms


def line_of_sight(tiles, x0, y0, x1, y1):
    """Bresenham line; a wall in between blocks the view."""
    dx = abs(x1 - x0)
    dy = abs(y1 - y0)
    sx = 1 if x1 > x0 else -1
    sy = 1 if y1 > y0 else -1
    err = dx - dy
    x, y = x0, y0
    while (x, y) != (x1, y1):
        if (x, y) != (x0, y0) and tiles[y][x] == WALL:
            return False
        e2 = 2 * err
        if e2 > -dy:
            err -= dy
            x += sx
        if e2 < dx:
            err += dx
            y += sy
    return True


# ---------------------------------------------------------------- actors

class Monster(object):
    def __init__(self, name, char, hp, atk, df, xp, colour, x, y, is_boss=False):
        self.name = name
        self.char = char
        self.hp = hp
        self.max_hp = hp
        self.atk = atk
        self.df = df
        self.xp = xp
        self.colour = colour
        self.x = x
        self.y = y
        self.is_boss = is_boss
        self.awake = False

    def alive(self):
        return self.hp > 0


class Player(object):
    def __init__(self, name):
        self.name = name
        self.level = 1
        self.xp = 0
        self.xp_next = 20
        self.max_hp = 24
        self.hp = 24
        self.base_atk = 4
        self.base_df = 1
        self.gold = 0
        self.potions = 3
        self.weapon = ("Fists", 0)
        self.armor = ("Clothes", 0)
        self.x = 0
        self.y = 0

    @property
    def atk(self):
        return self.base_atk + self.weapon[1]

    @property
    def df(self):
        return self.base_df + self.armor[1]

    def gain_xp(self, amount, log):
        self.xp += amount
        while self.xp >= self.xp_next:
            self.xp -= self.xp_next
            self.level += 1
            self.xp_next = 22 * self.level
            self.max_hp += 6
            self.base_atk += 2
            if self.level % 2 == 0:
                self.base_df += 1
            self.hp = self.max_hp
            log(paint("Level up! You are now level %d." % self.level, "yellow", True))


# ---------------------------------------------------------------- the game

class Game(object):
    def __init__(self):
        self.rng = random.Random()
        self.player = None
        self.tiles = None
        self.rooms = []
        self.monsters = []
        self.items = {}
        self.visible = []
        self.explored = []
        self.floor = 1
        self.turns = 0
        self.messages = []
        self.running = True
        self.input_queue = None

    # ---- input -------------------------------------------------

    def read_key(self):
        """One keystroke if attached to a real console, else a line of text."""
        if self.input_queue is not None:
            if not self.input_queue:
                return "q"
            return self.input_queue.pop(0)

        if os.name == "nt" and sys.stdin.isatty():
            import msvcrt

            ch = msvcrt.getwch()
            if ch in ("\x00", "\xe0"):
                return {
                    "H": "up", "P": "down", "K": "left", "M": "right",
                }.get(msvcrt.getwch(), "")
            return ch.lower()

        try:
            return input("> ").strip().lower()
        except EOFError:
            return "q"

    # ---- setup -------------------------------------------------

    def new_game(self, name):
        self.player = Player(name)
        self.floor = 1
        self.turns = 0
        self.message(paint("You enter the dungeon. Find the stairs.", "cyan"))
        self.load_floor()

    def message(self, text):
        self.messages.append(text)
        self.messages = self.messages[-3:]

    def load_floor(self):
        self.tiles, self.rooms = generate_dungeon(self.rng)
        self.visible = [[False] * MAP_W for _ in range(MAP_H)]
        self.explored = [[False] * MAP_W for _ in range(MAP_H)]
        self.monsters = []
        self.items = {}

        self.player.x, self.player.y = self.rooms[0].centre()

        if self.floor < FINAL_FLOOR:
            sx, sy = self.rooms[-1].centre()
            self.tiles[sy][sx] = STAIRS
        else:
            sx, sy = self.rooms[-1].centre()

        self.spawn_monsters()
        self.spawn_items()
        self.update_fov()

        if self.floor == FINAL_FLOOR:
            self.message(paint("The air burns. The Demon Lord is here.", "red", True))

    def spawn_monsters(self):
        pool = [m for m in MONSTERS if m[7] <= self.floor and m[0] != "Demon Lord"]
        count = min(3 + self.floor, 9)
        rooms = self.rooms[1:]
        self.rng.shuffle(rooms)
        for room in rooms:
            if count <= 0:
                break
            template = self.rng.choice(pool)
            x, y = self.pick_spot(room)
            if x is None:
                continue
            self.monsters.append(
                Monster(template[0], template[1], template[2], template[3],
                        template[4], template[5], template[6], x, y)
            )
            count -= 1

        if self.floor == FINAL_FLOOR:
            boss = MONSTERS[-1]
            room = self.rooms[-1]
            x, y = self.pick_spot(room, free_only=False)
            if x is None:
                x, y = room.centre()
            self.monsters.append(
                Monster(boss[0], boss[1], boss[2], boss[3], boss[4],
                        boss[5], boss[6], x, y, is_boss=True)
            )

    def spawn_items(self):
        kinds = ["potion", "gold", "potion", "potion"]
        if self.floor >= 2:
            kinds += ["sword", "shield"]
        if self.floor >= 3:
            kinds += ["scroll"]
        rooms = list(self.rooms)
        self.rng.shuffle(rooms)
        plan = [self.rng.choice(kinds) for _ in range(min(6, len(rooms)))]
        if self.floor >= 2 and plan:
            plan[0] = self.rng.choice(["sword", "shield"])
        for room, kind in zip(rooms, plan):
            x, y = self.pick_spot(room)
            if x is None:
                continue
            self.items[(x, y)] = kind

    def occupied(self, x, y):
        if (x, y) in self.items:
            return True
        if (x, y) == (self.player.x, self.player.y):
            return True
        return any(m.x == x and m.y == y for m in self.monsters)

    def pick_spot(self, room, free_only=True):
        spots = list(room.spots())
        self.rng.shuffle(spots)
        for x, y in spots:
            if self.tiles[y][x] != FLOOR:
                continue
            if free_only and self.occupied(x, y):
                continue
            return x, y
        return None, None

    # ---- vision ------------------------------------------------

    def update_fov(self):
        px, py = self.player.x, self.player.y
        radius = VIEW_RADIUS
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                if dx * dx + dy * dy > radius * radius:
                    continue
                x, y = px + dx, py + dy
                if not (0 <= x < MAP_W and 0 <= y < MAP_H):
                    continue
                if line_of_sight(self.tiles, px, py, x, y):
                    self.visible[y][x] = True
                    self.explored[y][x] = True
        self.visible[py][px] = True

        for m in self.monsters:
            if self.visible[m.y][m.x]:
                m.awake = True

    # ---- drawing -----------------------------------------------

    def bar(self, value, maximum, width, colour):
        filled = max(0, min(width, int(round(width * value / maximum))))
        text = "[" + "#" * filled + "-" * (width - filled) + "]"
        if value <= maximum * 0.3:
            colour = "red"
        return paint(text, colour)

    def draw(self):
        p = self.player
        out = []
        inner = MAP_W

        out.append("+" + "=" * inner + "+")

        title = " DUNGEON CRAWLER"
        right = "Floor %d/%d  Turn %d " % (self.floor, FINAL_FLOOR, self.turns)
        pad = inner - len(title) - len(right)
        out.append("|" + paint(title, "yellow", True) + " " * max(0, pad) + right + "|")
        out.append("+" + "=" * inner + "+")

        hp_line = " HP %s %d/%d" % (self.bar(p.hp, p.max_hp, 12, "green"), p.hp, p.max_hp)
        xp_text = "Lvl %d  XP %d/%d" % (p.level, p.xp, p.xp_next)
        out.append("|" + fit(hp_line + "   " + xp_text, inner) + "|")

        gear_line = " ATK %d  DEF %d  Gold %d  Potions %d" % (
            p.atk, p.df, p.gold, p.potions)
        out.append("|" + fit(gear_line, inner) + "|")
        out.append("+" + "=" * inner + "+")

        for y in range(MAP_H):
            out.append("|" + "".join(self.cell(x, y) for x in range(MAP_W)) + "|")

        out.append("+" + "-" * inner + "+")
        recent = self.messages[-3:]
        for text in [""] * (3 - len(recent)) + recent:
            out.append("|" + fit(text, inner) + "|")
        out.append("+" + "-" * inner + "+")

        hint = " move:wasd .wait p:potion >:stairs q:quit"
        out.append("|" + fit(paint(hint, "gray"), inner) + "|")
        out.append("+" + "=" * inner + "+")

        boss = [m for m in self.monsters if m.is_boss and m.alive() and m.awake]
        if boss:
            b = boss[0]
            out.append(paint(" BOSS %s %s %d/%d" % (
                b.name, self.bar(b.hp, b.max_hp, 20, "red"), b.hp, b.max_hp), "red", True))

        clear_screen()
        sys.stdout.write("\n".join(out) + "\n")
        sys.stdout.flush()

    def cell(self, x, y):
        if not self.visible[y][x]:
            if self.explored[y][x]:
                tile = self.tiles[y][x]
                if tile == WALL:
                    return paint(WALL, "gray")
                return paint(FLOOR, "gray")
            return " "

        if (x, y) == (self.player.x, self.player.y):
            return paint(PLAYER_CHAR, "cyan", True)

        for m in self.monsters:
            if m.alive() and m.x == x and m.y == y:
                return paint(m.char, m.colour, True)

        if (x, y) in self.items:
            kind = self.items[(x, y)]
            return {
                "potion": paint("!", "red", True),
                "gold": paint("$", "yellow", True),
                "sword": paint("/", "white", True),
                "shield": paint("[", "blue", True),
                "scroll": paint("?", "magenta", True),
            }[kind]

        tile = self.tiles[y][x]
        if tile == STAIRS:
            return paint(STAIRS, "yellow", True)
        if tile == WALL:
            return paint(WALL, "gray")
        return FLOOR

    # ---- actions -----------------------------------------------

    def monster_at(self, x, y):
        for m in self.monsters:
            if m.alive() and m.x == x and m.y == y:
                return m
        return None

    def blocked(self, x, y):
        if not (0 <= x < MAP_W and 0 <= y < MAP_H):
            return True
        return self.tiles[y][x] == WALL

    def try_move(self, dx, dy):
        p = self.player
        nx, ny = p.x + dx, p.y + dy

        target = self.monster_at(nx, ny)
        if target is not None:
            self.attack(target)
            return True

        if self.blocked(nx, ny):
            return False

        p.x, p.y = nx, ny
        self.turns += 1

        if (nx, ny) in self.items:
            self.pick_up(nx, ny)

        self.update_fov()

        if self.tiles[ny][nx] == STAIRS:
            self.message(paint("Stairs down. Press > to descend.", "yellow"))
        return True

    def attack(self, monster):
        p = self.player
        damage = max(1, p.atk + self.rng.randint(0, 2) - monster.df)
        monster.hp -= damage
        self.turns += 1
        self.message("You hit the %s for %d." % (monster.name, damage))

        if not monster.alive():
            self.monsters.remove(monster)
            self.message(paint("The %s dies." % monster.name, "green"))
            p.gain_xp(monster.xp, self.message)
            gold = self.rng.randint(0, 5 + self.floor)
            if gold:
                p.gold += gold
                self.message("You loot %d gold." % gold)
            if monster.is_boss:
                self.victory()
                return
            return

        self.monster_turn()

    def pick_up(self, x, y):
        kind = self.items.pop((x, y))
        p = self.player
        if kind == "potion":
            p.potions += 1
            self.message(paint("Picked up a health potion.", "red"))
        elif kind == "gold":
            amount = self.rng.randint(5, 12) + self.floor * 2
            p.gold += amount
            self.message(paint("Picked up %d gold." % amount, "yellow"))
        elif kind == "sword":
            bonus = 3 + max(0, self.floor - 2)
            if p.weapon[1] < bonus:
                name = "Iron Sword" if bonus < 6 else "Fine Blade"
                p.weapon = (name, bonus)
                self.message(paint("You wield a %s (+%d ATK)." % (name.lower(), bonus), "white"))
            else:
                p.gold += 15
                self.message("Your blade is already better. You sell it for 15 gold.")
        elif kind == "shield":
            bonus = 2 + max(0, self.floor - 2) // 2
            if p.armor[1] < bonus:
                p.armor = ("Wooden Shield", bonus)
                self.message(paint("You strap on a shield (+%d DEF)." % bonus, "blue"))
            else:
                p.gold += 15
                self.message("Your armour is already better. You sell it for 15 gold.")
        elif kind == "scroll":
            for y2 in range(MAP_H):
                for x2 in range(MAP_W):
                    if self.tiles[y2][x2] != WALL:
                        self.explored[y2][x2] = True
            self.message(paint("The scroll reveals the whole floor!", "magenta"))

    def drink_potion(self):
        p = self.player
        if p.potions <= 0:
            self.message("You have no potions.")
            return
        if p.hp >= p.max_hp:
            self.message("You are already at full health.")
            return
        p.potions -= 1
        amount = 15 + 3 * self.floor
        healed = min(amount, p.max_hp - p.hp)
        p.hp += healed
        self.message(paint("You drink a potion (+%d HP)." % healed, "green"))
        self.turns += 1
        self.monster_turn()

    def wait(self):
        self.turns += 1
        self.monster_turn()

    def descend(self):
        if self.tiles[self.player.y][self.player.x] != STAIRS:
            self.message("There are no stairs here.")
            return
        self.floor += 1
        self.message(paint("You descend to floor %d." % self.floor, "cyan", True))
        self.load_floor()

    # ---- monsters ----------------------------------------------

    def monster_turn(self):
        p = self.player
        for m in list(self.monsters):
            if not m.alive():
                continue
            distance = abs(m.x - p.x) + abs(m.y - p.y)
            if not m.awake and distance > VIEW_RADIUS:
                continue
            if distance <= 1:
                damage = max(1, m.atk + self.rng.randint(-1, 2) - p.df)
                p.hp -= damage
                self.message(paint("The %s hits you for %d." % (m.name, damage), "red"))
                if p.hp <= 0:
                    p.hp = 0
                    self.death()
                    return
                continue
            self.step_towards(m, p.x, p.y)

        self.update_fov()

    def step_towards(self, m, tx, ty):
        options = []
        dx = (tx > m.x) - (tx < m.x)
        dy = (ty > m.y) - (ty < m.y)
        for cx, cy in ((dx, dy), (dx, 0), (0, dy)):
            if cx == 0 and cy == 0:
                continue
            candidate = (m.x + cx, m.y + cy)
            if candidate in options:
                continue
            options.append(candidate)
        for cx, cy in options:
            if self.blocked(cx, cy):
                continue
            if (cx, cy) == (self.player.x, self.player.y):
                continue
            if self.monster_at(cx, cy) is not None:
                continue
            m.x, m.y = cx, cy
            return

    # ---- end states --------------------------------------------

    def death(self):
        self.draw()
        print(paint("\n  YOU DIED on floor %d after %d turns." % (self.floor, self.turns),
                    "red", True))
        print("  Level %d, %d gold.\n" % (self.player.level, self.player.gold))
        self.running = False

    def victory(self):
        self.draw()
        print(paint("\n  The Demon Lord falls. You win!", "yellow", True))
        print("  Floor %d in %d turns, level %d.\n"
              % (self.floor, self.turns, self.player.level))
        self.running = False

    # ---- loop ---------------------------------------------------

    def play(self):
        global ANSI
        enable_ansi()
        hide_cursor()
        atexit.register(show_cursor)

        clear_screen()
        print(paint("\n  DUNGEON CRAWLER", "yellow", True))
        print("  A small roguelike.\n")
        print("  Reach floor %d and kill the Demon Lord." % FINAL_FLOOR)
        print("  Move with W A S D or the arrow keys.\n")
        try:
            name = input("  Name your hero: ").strip() or "Hero"
        except EOFError:
            name = "Hero"

        self.new_game(name)

        try:
            while self.running:
                self.draw()
                if not self.handle_key(self.read_key()):
                    break
        except KeyboardInterrupt:
            pass
        finally:
            show_cursor()

        print("\n  Thanks for playing.")
        try:
            input("  Press Enter to close.")
        except (EOFError, KeyboardInterrupt):
            pass
        print()

    def handle_key(self, key):
        """Apply one keypress. Returns False when the player wants to quit."""
        if key in ("q", "quit", "exit", "й"):
            return False
        if key in ("w", "up", "ц"):
            self.try_move(0, -1)
        elif key in ("s", "down", "ы"):
            self.try_move(0, 1)
        elif key in ("a", "left", "ф"):
            self.try_move(-1, 0)
        elif key in ("d", "right", "в"):
            self.try_move(1, 0)
        elif key in (".", " ", "", "wait"):
            self.wait()
        elif key in ("p", "potion", "з"):
            self.drink_potion()
        elif key in (">", "\r", "g", "descend", "ю"):
            self.descend()
        else:
            self.message("Unknown key: %r" % key)
        return True


def strip_ansi(text):
    out = []
    i = 0
    n = len(text)
    while i < n:
        if text[i] == "\033":
            i += 1
            if i < n and text[i] == "[":
                i += 1
                while i < n and text[i] not in "mK":
                    i += 1
                i += 1  # skip the command letter itself
            continue
        out.append(text[i])
        i += 1
    return "".join(out)


def fit(text, width):
    """Trim or pad a (possibly coloured) line to exactly `width` visible cells."""
    plain = strip_ansi(text)
    if len(plain) > width:
        return plain[:width]
    return text + " " * (width - len(plain))


def reachable(game, start):
    """All cells the player can walk to from `start`."""
    seen = {start}
    queue = deque([start])
    while queue:
        x, y = queue.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if (nx, ny) in seen or game.blocked(nx, ny):
                continue
            seen.add((nx, ny))
            queue.append((nx, ny))
    return seen


def self_test(rounds=120):
    """Generate many floors and prove every room and the stairs are reachable."""
    for seed in range(rounds):
        game = Game()
        game.rng = random.Random(seed)
        game.floor = 1 + seed % FINAL_FLOOR
        game.new_game("Test")
        start = (game.player.x, game.player.y)

        walkable = reachable(game, start)
        assert start in walkable
        for room in game.rooms:
            assert room.centre() in walkable, "seed %d: room cut off" % seed

        if game.floor < FINAL_FLOOR:
            stairs = [(x, y) for y in range(MAP_H) for x in range(MAP_W)
                      if game.tiles[y][x] == STAIRS]
            assert len(stairs) == 1, "seed %d: stairs missing" % seed
            assert stairs[0] in walkable, "seed %d: stairs unreachable" % seed

        for monster in game.monsters:
            assert game.tiles[monster.y][monster.x] != WALL
        assert len(game.items) >= 1, "seed %d: no loot" % seed

    print("self-test passed: %d floors generated and fully connected" % rounds)
    return 0


def main():
    if os.name == "nt":
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if "--self-test" in sys.argv:
        return self_test()
    Game().play()
    return 0


if __name__ == "__main__":
    sys.exit(main())
