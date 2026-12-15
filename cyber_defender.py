#!/usr/bin/env python3
"""
CYBER DEFENDER: ROGUE INVADERS
An action-packed retro arcade terminal shooter built in Python.

Controls:
  [A] / [D] or Left/Right Arrows : Move
  [W] / [Space] or Up Arrow     : Shoot Laser
  [B]                           : Smart Bomb
  [P]                           : Pause / Unpause
  [M]                           : Toggle Sound Mute
  [T]                           : Toggle AI Autopilot
  [Q]                           : Quit Game

Usage:
  python cyber_defender.py          # Play interactively
  python cyber_defender.py --demo   # Watch AI Autopilot play
  python cyber_defender.py --test   # Run automated test suite
"""

import sys
import os
import time
import random
import math
import json
import threading

# Platform check for sound and keyboard input
IS_WINDOWS = sys.platform.startswith('win')

if IS_WINDOWS:
    import msvcrt
    import winsound
else:
    import select
    import tty
    import termios


# ==========================================
# COLOR & TERMINAL HELPERS
# ==========================================

class Colors:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    
    BLACK = "\033[30m"
    RED = "\033[31m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    BLUE = "\033[34m"
    MAGENTA = "\033[35m"
    CYAN = "\033[36m"
    WHITE = "\033[37m"

    BRIGHT_RED = "\033[91m"
    BRIGHT_GREEN = "\033[92m"
    BRIGHT_YELLOW = "\033[93m"
    BRIGHT_BLUE = "\033[94m"
    BRIGHT_MAGENTA = "\033[95m"
    BRIGHT_CYAN = "\033[96m"
    BRIGHT_WHITE = "\033[97m"

    BG_DARK = "\033[40m"
    BG_BLUE = "\033[44m"


class Terminal:
    @staticmethod
    def init():
        if IS_WINDOWS:
            os.system('')  # Enable VT100 ANSI sequences in Windows CMD/PowerShell
        sys.stdout.write("\033[?25l")  # Hide cursor
        sys.stdout.flush()

    @staticmethod
    def restore():
        sys.stdout.write("\033[?25h" + Colors.RESET)  # Show cursor
        sys.stdout.flush()

    @staticmethod
    def clear():
        sys.stdout.write("\033[2J\033[H")
        sys.stdout.flush()

    @staticmethod
    def move_cursor(r, c):
        sys.stdout.write(f"\033[{r};{c}H")


class SoundManager:
    def __init__(self, enabled=True):
        self.enabled = enabled and IS_WINDOWS

    def play(self, sound_type):
        if not self.enabled:
            return
        
        def _beep():
            try:
                if sound_type == 'shoot':
                    winsound.Beep(1200, 30)
                elif sound_type == 'hit':
                    winsound.Beep(400, 40)
                elif sound_type == 'explode':
                    winsound.Beep(180, 80)
                elif sound_type == 'powerup':
                    winsound.Beep(800, 50)
                    winsound.Beep(1500, 50)
                elif sound_type == 'bomb':
                    winsound.Beep(300, 150)
                elif sound_type == 'gameover':
                    winsound.Beep(300, 100)
                    winsound.Beep(200, 150)
                    winsound.Beep(100, 250)
            except Exception:
                pass

        threading.Thread(target=_beep, daemon=True).start()


# ==========================================
# KEYBOARD INPUT HANDLER
# ==========================================

class InputReader:
    def __init__(self):
        self.is_win = IS_WINDOWS
        if not self.is_win:
            self.old_settings = termios.tcgetattr(sys.stdin)

    def set_raw(self):
        if not self.is_win:
            tty.setcbreak(sys.stdin.fileno())

    def restore(self):
        if not self.is_win:
            termios.tcsetattr(sys.stdin, termios.TCSADRAIN, self.old_settings)

    def get_key(self):
        if self.is_win:
            if msvcrt.kbhit():
                ch = msvcrt.getch()
                if ch in (b'\x00', b'\xe0'):  # Arrow key prefix
                    if msvcrt.kbhit():
                        arrow = msvcrt.getch()
                        if arrow == b'K': return 'LEFT'
                        if arrow == b'M': return 'RIGHT'
                        if arrow == b'H': return 'UP'
                        if arrow == b'P': return 'DOWN'
                key = ch.decode('utf-8', errors='ignore').lower()
                if key == 'a': return 'LEFT'
                if key == 'd': return 'RIGHT'
                if key == 'w': return 'UP'
                if key == ' ': return 'SPACE'
                if key == 'b': return 'BOMB'
                if key == 'p': return 'PAUSE'
                if key == 'm': return 'MUTE'
                if key == 't': return 'AUTOPILOT'
                if key == 'q' or ch == b'\x1b': return 'QUIT'
            return None
        else:
            dr, _, _ = select.select([sys.stdin], [], [], 0)
            if dr:
                ch = sys.stdin.read(1)
                if ch == '\x1b':
                    dr2, _, _ = select.select([sys.stdin], [], [], 0.01)
                    if dr2:
                        seq = sys.stdin.read(2)
                        if seq == '[D': return 'LEFT'
                        if seq == '[C': return 'RIGHT'
                        if seq == '[A': return 'UP'
                        if seq == '[B': return 'DOWN'
                    return 'QUIT'
                if ch.lower() == 'a': return 'LEFT'
                if ch.lower() == 'd': return 'RIGHT'
                if ch.lower() == 'w': return 'UP'
                if ch == ' ': return 'SPACE'
                if ch.lower() == 'b': return 'BOMB'
                if ch.lower() == 'p': return 'PAUSE'
                if ch.lower() == 'm': return 'MUTE'
                if ch.lower() == 't': return 'AUTOPILOT'
                if ch.lower() == 'q': return 'QUIT'
            return None


# ==========================================
# GAME ENTITIES
# ==========================================

class Player:
    def __init__(self, x, y):
        self.x = x
        self.y = y
        self.hp = 100
        self.max_hp = 100
        self.score = 0
        self.bombs = 2
        self.triple_shot = 0
        self.shield = 0
        self.rapid_fire = 0
        self.char = "▲"

    def move(self, dx, min_x, max_x):
        self.x = max(min_x, min(max_x, self.x + dx))

    def update_buffs(self):
        if self.triple_shot > 0: self.triple_shot -= 1
        if self.shield > 0: self.shield -= 1
        if self.rapid_fire > 0: self.rapid_fire -= 1


class Enemy:
    TYPES = {
        'scout': {'char': 'v', 'hp': 1, 'color': Colors.BRIGHT_MAGENTA, 'score': 100, 'speed': 0.5},
        'interceptor': {'char': 'M', 'hp': 3, 'color': Colors.BRIGHT_YELLOW, 'score': 250, 'speed': 0.3},
        'dreadnought': {'char': 'W', 'hp': 8, 'color': Colors.BRIGHT_RED, 'score': 500, 'speed': 0.2},
        'boss': {'char': '◄[M-O-M]►', 'hp': 50, 'color': Colors.BRIGHT_CYAN + Colors.BOLD, 'score': 3000, 'speed': 0.15}
    }

    def __init__(self, x, y, enemy_type='scout'):
        self.x = float(x)
        self.y = float(y)
        self.type = enemy_type
        data = self.TYPES[enemy_type]
        self.char = data['char']
        self.hp = data['hp']
        self.max_hp = data['hp']
        self.color = data['color']
        self.score_value = data['score']
        self.speed = data['speed']
        self.dx = random.choice([-0.5, 0.5]) if enemy_type != 'boss' else 0.4
        self.width = len(self.char)

    def update(self, bounds_x):
        self.y += self.speed * 0.15
        self.x += self.dx * 0.3
        
        # Bounce on boundaries
        if self.x <= 1:
            self.x = 1
            self.dx *= -1
        elif self.x + self.width >= bounds_x - 1:
            self.x = bounds_x - 1 - self.width
            self.dx *= -1


class Bullet:
    def __init__(self, x, y, dy, is_player=True, damage=1, char="|", color=Colors.BRIGHT_GREEN):
        self.x = float(x)
        self.y = float(y)
        self.dy = float(dy)
        self.is_player = is_player
        self.damage = damage
        self.char = char
        self.color = color

    def update(self):
        self.y += self.dy


class PowerUp:
    TYPES = {
        'heal': {'char': '[H]', 'color': Colors.BRIGHT_GREEN, 'name': 'REPAIR (+30 HP)'},
        'triple': {'char': '[3]', 'color': Colors.BRIGHT_CYAN, 'name': 'TRIPLE SHOT'},
        'shield': {'char': '[S]', 'color': Colors.BRIGHT_BLUE, 'name': 'ENERGY SHIELD'},
        'bomb': {'char': '[B]', 'color': Colors.BRIGHT_YELLOW, 'name': '+1 SMART BOMB'},
        'rapid': {'char': '[F]', 'color': Colors.BRIGHT_MAGENTA, 'name': 'RAPID FIRE'},
        'mystery': {'char': '[?]', 'color': Colors.BRIGHT_WHITE + Colors.BOLD, 'name': 'MYSTERY BONUS (+1000 PTS)'}
    }

    def __init__(self, x, y):
        self.x = float(x)
        self.y = float(y)
        self.type = random.choice(list(self.TYPES.keys()))
        data = self.TYPES[self.type]
        self.char = data['char']
        self.color = data['color']
        self.name = data['name']

    def update(self):
        self.y += 0.3


class Particle:
    def __init__(self, x, y, color):
        self.x = float(x)
        self.y = float(y)
        self.dx = random.uniform(-0.8, 0.8)
        self.dy = random.uniform(-0.6, 0.6)
        self.char = random.choice(['*', '.', '+', 'o', '#'])
        self.color = color
        self.life = random.randint(3, 8)

    def update(self):
        self.x += self.dx
        self.y += self.dy
        self.life -= 1


# ==========================================
# GAME ENGINE
# ==========================================

class CyberDefenderGame:
    HIGH_SCORE_FILE = "high_score.json"

    def __init__(self, width=54, height=22, autopilot=False):
        self.width = width
        self.height = height
        self.autopilot = autopilot
        
        self.player = Player(width // 2, height - 2)
        self.enemies = []
        self.bullets = []
        self.powerups = []
        self.particles = []
        
        self.wave = 1
        self.game_over = False
        self.victory = False
        self.paused = False
        self.last_shoot_tick = -10
        self.ticks = 0
        
        self.sound = SoundManager(enabled=True)
        self.input_reader = InputReader()
        self.high_score = self.load_high_score()
        
        self.message = "CYBER DEFENDER INITIALIZED! DEFEND THE MATRIX!"
        self.message_time = 60

        self.spawn_wave()

    def load_high_score(self):
        try:
            if os.path.exists(self.HIGH_SCORE_FILE):
                with open(self.HIGH_SCORE_FILE, 'r') as f:
                    data = json.load(f)
                    return data.get('high_score', 0)
        except Exception:
            pass
        return 0

    def save_high_score(self):
        if self.player.score > self.high_score:
            self.high_score = self.player.score
            try:
                with open(self.HIGH_SCORE_FILE, 'w') as f:
                    json.dump({'high_score': self.high_score}, f)
            except Exception:
                pass

    def spawn_wave(self):
        self.enemies.clear()
        self.bullets.clear()
        self.powerups.clear()

        self.set_message(f"--- WAVE {self.wave} INCOMING ---")

        if self.wave % 4 == 0:
            # Boss Wave
            boss = Enemy(self.width // 2 - 4, 3, 'boss')
            # Adjust boss health based on wave scale
            boss.hp += (self.wave // 4) * 20
            boss.max_hp = boss.hp
            self.enemies.append(boss)
        else:
            num_enemies = min(5 + self.wave * 2, 18)
            cols = min(6, num_enemies)
            rows = (num_enemies + cols - 1) // cols
            
            types = ['scout']
            if self.wave >= 2: types.append('interceptor')
            if self.wave >= 3: types.append('dreadnought')

            start_y = 2
            spacing_x = (self.width - 10) // cols

            count = 0
            for r in range(rows):
                for c in range(cols):
                    if count >= num_enemies:
                        break
                    etype = random.choice(types)
                    ex = 5 + c * spacing_x
                    ey = start_y + r * 2
                    self.enemies.append(Enemy(ex, ey, etype))
                    count += 1

    def set_message(self, msg, duration=50):
        self.message = msg
        self.message_time = duration

    def player_shoot(self):
        cooldown = 2 if self.player.rapid_fire > 0 else 4
        if self.ticks - self.last_shoot_tick < cooldown:
            return

        self.last_shoot_tick = self.ticks
        self.sound.play('shoot')

        px = self.player.x
        py = self.player.y - 1

        if self.player.triple_shot > 0:
            self.bullets.append(Bullet(px - 1, py, -1, is_player=True, color=Colors.BRIGHT_CYAN))
            self.bullets.append(Bullet(px, py, -1.2, is_player=True, color=Colors.BRIGHT_GREEN))
            self.bullets.append(Bullet(px + 1, py, -1, is_player=True, color=Colors.BRIGHT_CYAN))
        else:
            self.bullets.append(Bullet(px, py, -1.2, is_player=True, color=Colors.BRIGHT_GREEN))

    def trigger_bomb(self):
        if self.player.bombs <= 0:
            self.set_message("NO SMART BOMBS REMAINING!")
            return

        self.player.bombs -= 1
        self.sound.play('bomb')
        self.set_message("SMART BOMB DEPLOYED!", 40)

        # Destroy all non-boss enemies and clear bullets
        for enemy in list(self.enemies):
            if enemy.type == 'boss':
                enemy.hp -= 25
                self.create_explosion(enemy.x + enemy.width / 2, enemy.y, Colors.BRIGHT_RED, count=15)
            else:
                self.player.score += enemy.score_value
                self.create_explosion(enemy.x, enemy.y, enemy.color)
                self.enemies.remove(enemy)

        self.bullets.clear()

    def create_explosion(self, x, y, color, count=8):
        for _ in range(count):
            self.particles.append(Particle(x, y, color))

    def ai_autopilot_step(self):
        """Intelligent autopilot for testing and demo mode."""
        px = self.player.x
        
        # Check immediate bullet threats directly above
        threats = [b for b in self.bullets if not b.is_player and abs(b.x - px) <= 2 and b.y > self.height - 8]
        
        if threats:
            # Dodge closest threat
            closest = min(threats, key=lambda b: b.y)
            if closest.x <= px:
                self.player.move(1, 2, self.width - 3)
            else:
                self.player.move(-1, 2, self.width - 3)
        else:
            # Target nearest enemy or powerup
            targets = self.enemies if self.enemies else self.powerups
            if targets:
                target = min(targets, key=lambda e: abs(e.x - px) + e.y * 0.1)
                tx = target.x + (target.width / 2 if hasattr(target, 'width') else 0)
                if tx < px - 0.5:
                    self.player.move(-1, 2, self.width - 3)
                elif tx > px + 0.5:
                    self.player.move(1, 2, self.width - 3)

        # Fire laser when aligned with an enemy
        if any(abs((e.x + getattr(e, 'width', 1) / 2) - px) <= 2.5 for e in self.enemies):
            self.player_shoot()
        elif random.random() < 0.3:
            self.player_shoot()

        # Deploy bomb if overwhelmed
        if len(self.enemies) >= 8 and self.player.bombs > 0 and random.random() < 0.05:
            self.trigger_bomb()

    def update(self):
        if self.paused or self.game_over:
            return

        self.ticks += 1
        self.player.update_buffs()

        if self.message_time > 0:
            self.message_time -= 1

        if self.autopilot:
            self.ai_autopilot_step()

        # Update Enemies
        for enemy in list(self.enemies):
            enemy.update(self.width)
            
            # Enemy Shooting Logic
            shoot_prob = 0.02 if enemy.type == 'scout' else 0.04
            if enemy.type == 'boss': shoot_prob = 0.15

            if random.random() < shoot_prob:
                if enemy.type == 'boss':
                    # Boss spread fire
                    bx = enemy.x + enemy.width / 2
                    self.bullets.append(Bullet(bx - 2, enemy.y + 1, 0.8, is_player=False, char="v", color=Colors.BRIGHT_RED))
                    self.bullets.append(Bullet(bx, enemy.y + 1, 1.0, is_player=False, char="V", color=Colors.BRIGHT_RED))
                    self.bullets.append(Bullet(bx + 2, enemy.y + 1, 0.8, is_player=False, char="v", color=Colors.BRIGHT_RED))
                else:
                    self.bullets.append(Bullet(enemy.x + enemy.width / 2, enemy.y + 1, 0.8, is_player=False, char="v", color=Colors.BRIGHT_YELLOW))

            # Check enemy reaching bottom
            if enemy.y >= self.height - 3:
                self.player.hp -= 20
                self.sound.play('hit')
                self.create_explosion(enemy.x, enemy.y, enemy.color)
                self.enemies.remove(enemy)
                if self.player.hp <= 0:
                    self.trigger_game_over()

        # Update Bullets
        for bullet in list(self.bullets):
            bullet.update()

            # Offscreen removal
            if bullet.y <= 1 or bullet.y >= self.height - 1:
                self.bullets.remove(bullet)
                continue

            # Player Bullet vs Enemies
            if bullet.is_player:
                hit_enemy = None
                for enemy in self.enemies:
                    if (enemy.x <= bullet.x <= enemy.x + enemy.width) and abs(enemy.y - bullet.y) <= 0.8:
                        hit_enemy = enemy
                        break

                if hit_enemy:
                    if bullet in self.bullets:
                        self.bullets.remove(bullet)
                    hit_enemy.hp -= bullet.damage
                    self.sound.play('hit')
                    self.create_explosion(bullet.x, bullet.y, hit_enemy.color, count=3)

                    if hit_enemy.hp <= 0:
                        self.sound.play('explode')
                        self.player.score += hit_enemy.score_value
                        self.create_explosion(hit_enemy.x, hit_enemy.y, hit_enemy.color, count=10)
                        
                        # Chance to drop powerup
                        if random.random() < 0.25:
                            self.powerups.append(PowerUp(hit_enemy.x, hit_enemy.y))

                        self.enemies.remove(hit_enemy)
            else:
                # Enemy Bullet vs Player
                if abs(self.player.x - bullet.x) <= 1.2 and abs((self.height - 2) - bullet.y) <= 0.8:
                    if bullet in self.bullets:
                        self.bullets.remove(bullet)
                    
                    if self.player.shield > 0:
                        self.sound.play('hit')
                        self.set_message("SHIELD ABSORBED ATTACK!")
                    else:
                        self.player.hp -= 15
                        self.sound.play('hit')
                        self.create_explosion(self.player.x, self.player.y, Colors.BRIGHT_RED)
                        if self.player.hp <= 0:
                            self.trigger_game_over()

        # Update Powerups
        for powerup in list(self.powerups):
            powerup.update()

            if powerup.y >= self.height - 1:
                self.powerups.remove(powerup)
                continue

            # Check collection
            if abs(self.player.x - powerup.x) <= 1.5 and abs((self.height - 2) - powerup.y) <= 1.0:
                self.sound.play('powerup')
                self.apply_powerup(powerup.type)
                self.set_message(f"POWERUP COLLECTED: {powerup.name}!")
                self.powerups.remove(powerup)

        # Update Particles
        for particle in list(self.particles):
            particle.update()
            if particle.life <= 0:
                self.particles.remove(particle)

        # Check wave complete
        if not self.enemies and not self.game_over:
            self.wave += 1
            self.player.score += 500
            self.save_high_score()
            self.spawn_wave()

    def apply_powerup(self, ptype):
        if ptype == 'heal':
            self.player.hp = min(self.player.max_hp, self.player.hp + 30)
        elif ptype == 'triple':
            self.player.triple_shot = 150
        elif ptype == 'shield':
            self.player.shield = 120
        elif ptype == 'bomb':
            self.player.bombs += 1
        elif ptype == 'rapid':
            self.player.rapid_fire = 150
        elif ptype == 'mystery':
            bonus = random.choice([500, 1000, 2000])
            self.player.score += bonus
            self.set_message(f"MYSTERY JACKPOT! +{bonus} POINTS!")

    def trigger_game_over(self):
        self.player.hp = 0
        self.game_over = True
        self.sound.play('gameover')
        self.save_high_score()
        self.set_message("CRITICAL FAILURE - SYSTEM DESTROYED")

    def render(self):
        buffer = []
        Terminal.move_cursor(1, 1)

        # Header Frame
        header = f"║ WAVE: {self.wave:<2} | SCORE: {self.player.score:<6} | HIGH: {self.high_score:<6} | BOMBS: {'💣'*self.player.bombs:<3} ║"
        top_border = "╔" + "═" * (len(header) - 13) + "╗"
        bot_border = "╠" + "═" * (len(header) - 13) + "╣"

        buffer.append(Colors.BRIGHT_CYAN + top_border + Colors.RESET)
        buffer.append(Colors.BRIGHT_CYAN + header + Colors.RESET)
        buffer.append(Colors.BRIGHT_CYAN + bot_border + Colors.RESET)

        # Playfield grid buffer
        grid = [[" " for _ in range(self.width)] for _ in range(self.height)]

        # Render Powerups
        for p in self.powerups:
            py, px = int(p.y), int(p.x)
            if 0 <= py < self.height and 0 <= px < self.width - len(p.char):
                for idx, c in enumerate(p.char):
                    grid[py][px + idx] = p.color + c + Colors.RESET

        # Render Enemies
        for e in self.enemies:
            ey, ex = int(e.y), int(e.x)
            if 0 <= ey < self.height:
                for idx, c in enumerate(e.char):
                    if 0 <= ex + idx < self.width:
                        grid[ey][ex + idx] = e.color + c + Colors.RESET

        # Render Bullets
        for b in self.bullets:
            by, bx = int(b.y), int(b.x)
            if 0 <= by < self.height and 0 <= bx < self.width:
                grid[by][bx] = b.color + b.char + Colors.RESET

        # Render Particles
        for part in self.particles:
            py, px = int(part.y), int(part.x)
            if 0 <= py < self.height and 0 <= px < self.width:
                grid[py][px] = part.color + part.char + Colors.RESET

        # Render Player
        py, px = self.player.y, int(self.player.x)
        if 0 <= py < self.height and 0 <= px < self.width:
            p_color = Colors.BRIGHT_CYAN
            if self.player.shield > 0: p_color = Colors.BRIGHT_BLUE
            grid[py][px] = p_color + self.player.char + Colors.RESET

        # Draw Playfield to screen with side borders
        for r in range(self.height):
            line = "".join(grid[r])
            buffer.append(Colors.BRIGHT_CYAN + "║" + Colors.RESET + line + Colors.BRIGHT_CYAN + "║" + Colors.RESET)

        # Health & Status Footer
        hp_percent = max(0, self.player.hp / self.player.max_hp)
        bar_len = 16
        filled = int(hp_percent * bar_len)
        hp_bar = Colors.BRIGHT_GREEN + "█" * filled + Colors.DIM + "░" * (bar_len - filled) + Colors.RESET
        
        status_buffs = ""
        if self.player.shield > 0: status_buffs += Colors.BRIGHT_BLUE + "[SHIELD] "
        if self.player.triple_shot > 0: status_buffs += Colors.BRIGHT_CYAN + "[TRIPLE] "
        if self.player.rapid_fire > 0: status_buffs += Colors.BRIGHT_MAGENTA + "[RAPID] "
        if self.autopilot: status_buffs += Colors.BRIGHT_YELLOW + "[AI AUTOPILOT] "

        footer_border = "╠" + "═" * (self.width) + "╣"
        footer_line = f" HP: [{hp_bar}] {self.player.hp:>3}% | BUFFS: {status_buffs:<15}"
        bottom_box = "╚" + "═" * (self.width) + "╝"

        buffer.append(Colors.BRIGHT_CYAN + footer_border + Colors.RESET)
        buffer.append(Colors.BRIGHT_CYAN + "║" + Colors.RESET + f"{footer_line:<{self.width + 12}}" + Colors.BRIGHT_CYAN + "║" + Colors.RESET)

        # Message Banner
        msg_str = f" >> {self.message} <<" if self.message_time > 0 else " Controls: [A/D] Move | [W/Space] Shoot | [B] Bomb | [T] Autopilot | [Q] Quit"
        buffer.append(Colors.BRIGHT_YELLOW + f" {msg_str:<{self.width}}" + Colors.RESET)
        buffer.append(Colors.BRIGHT_CYAN + bottom_box + Colors.RESET)

        # Pause or Game Over overlays
        if self.paused:
            buffer.append(Colors.BRIGHT_YELLOW + Colors.BOLD + "\n    *** GAME PAUSED - PRESS [P] TO RESUME ***\n" + Colors.RESET)
        elif self.game_over:
            buffer.append(Colors.BRIGHT_RED + Colors.BOLD + "\n    *** GAME OVER - PRESS [Q] TO QUIT OR RUN AGAIN ***\n" + Colors.RESET)

        sys.stdout.write("\n".join(buffer) + "\n")
        sys.stdout.flush()

    def run(self, max_ticks=None):
        if hasattr(sys.stdout, 'reconfigure'):
            try:
                sys.stdout.reconfigure(encoding='utf-8')
            except Exception:
                pass
        Terminal.init()
        Terminal.clear()
        self.input_reader.set_raw()

        try:
            while True:
                start_time = time.time()

                # Handle Input
                key = self.input_reader.get_key()
                if key == 'QUIT':
                    break
                elif key == 'LEFT':
                    self.player.move(-1, 2, self.width - 3)
                elif key == 'RIGHT':
                    self.player.move(1, 2, self.width - 3)
                elif key == 'UP' or key == 'SPACE':
                    self.player_shoot()
                elif key == 'BOMB':
                    self.trigger_bomb()
                elif key == 'PAUSE':
                    self.paused = not self.paused
                elif key == 'MUTE':
                    self.sound.enabled = not self.sound.enabled
                    self.set_message("SOUND MUTE TOGGLED")
                elif key == 'AUTOPILOT':
                    self.autopilot = not self.autopilot
                    self.set_message(f"AUTOPILOT {'ENABLED' if self.autopilot else 'DISABLED'}")

                self.update()
                self.render()

                if max_ticks and self.ticks >= max_ticks:
                    break

                # Frame cap ~20 FPS
                elapsed = time.time() - start_time
                sleep_time = max(0.01, 0.05 - elapsed)
                time.sleep(sleep_time)

        finally:
            self.input_reader.restore()
            Terminal.restore()


# ==========================================
# AUTOMATED SELF-TEST SUITE
# ==========================================

def run_automated_tests():
    print(Colors.BRIGHT_CYAN + "==========================================" + Colors.RESET)
    print(Colors.BRIGHT_YELLOW + "  RUNNING CYBER DEFENDER SUITE TESTS...   " + Colors.RESET)
    print(Colors.BRIGHT_CYAN + "==========================================" + Colors.RESET)

    # Test 1: Initialization
    game = CyberDefenderGame(autopilot=True)
    assert game.player.hp == 100, "Player HP should start at 100"
    assert len(game.enemies) > 0, "Initial wave should spawn enemies"
    print(f"[{Colors.BRIGHT_GREEN}PASS{Colors.RESET}] Test 1: Game Initialization & Wave Spawn")

    # Test 2: Movement & Bounds
    game.player.move(-100, 2, game.width - 3)
    assert game.player.x == 2, "Player should be clamped to min_x"
    game.player.move(100, 2, game.width - 3)
    assert game.player.x == game.width - 3, "Player should be clamped to max_x"
    print(f"[{Colors.BRIGHT_GREEN}PASS{Colors.RESET}] Test 2: Player Movement Bounds")

    # Test 3: Shooting & Bullets
    initial_bullets = len(game.bullets)
    game.player_shoot()
    assert len(game.bullets) == initial_bullets + 1, "Player shooting should create a bullet"
    print(f"[{Colors.BRIGHT_GREEN}PASS{Colors.RESET}] Test 3: Shooting Mechanic")

    # Test 4: Smart Bomb
    game.player.bombs = 1
    game.trigger_bomb()
    assert game.player.bombs == 0, "Smart bomb should decrement bomb count"
    assert len([e for e in game.enemies if e.type != 'boss']) == 0, "Smart bomb should clear non-boss enemies"
    print(f"[{Colors.BRIGHT_GREEN}PASS{Colors.RESET}] Test 4: Smart Bomb Ability")

    # Test 5: Headless Simulation (200 Ticks)
    print(f"[{Colors.BRIGHT_YELLOW}RUNNING{Colors.RESET}] Simulating 200 ticks of gameplay under AI Autopilot...")
    sim_game = CyberDefenderGame(autopilot=True)
    for _ in range(200):
        sim_game.update()
    print(f"[{Colors.BRIGHT_GREEN}PASS{Colors.RESET}] Test 5: Headless Simulation (Completed 200 ticks without crash, score: {sim_game.player.score})")

    # Test 6: High Score Persistence
    sim_game.player.score = 9999
    sim_game.save_high_score()
    loaded_hs = sim_game.load_high_score()
    assert loaded_hs == 9999, "High score should correctly save and load"
    print(f"[{Colors.BRIGHT_GREEN}PASS{Colors.RESET}] Test 6: High Score Persistence")

    print(Colors.BRIGHT_CYAN + "==========================================" + Colors.RESET)
    print(Colors.BRIGHT_GREEN + "  ALL AUTOMATED TESTS PASSED SUCCESSFULLY! " + Colors.RESET)
    print(Colors.BRIGHT_CYAN + "==========================================" + Colors.RESET)


# ==========================================
# MAIN ENTRY POINT
# ==========================================

if __name__ == "__main__":
    if "--test" in sys.argv:
        run_automated_tests()
    elif "--demo-ticks" in sys.argv:
        idx = sys.argv.index("--demo-ticks")
        ticks = int(sys.argv[idx + 1]) if idx + 1 < len(sys.argv) else 100
        game = CyberDefenderGame(autopilot=True)
        game.run(max_ticks=ticks)
    elif "--demo" in sys.argv:
        game = CyberDefenderGame(autopilot=True)
        game.run()
    else:
        game = CyberDefenderGame(autopilot=False)
        game.run()
