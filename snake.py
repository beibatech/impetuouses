#!/usr/bin/env python3
"""A small terminal Snake game with no third-party dependencies.

Run:
    python snake.py

Controls:
    Arrow keys / WASD   move
    P                   pause
    Q                   quit
    R                   restart after game over
"""

from __future__ import annotations

import argparse
import os
import random
import sys
import time
from collections import deque
from typing import Deque, Sequence

Point = tuple[int, int]

START_TICK = 0.16
MIN_TICK = 0.06
TICK_STEP = 0.004

DIRECTIONS: dict[str, Point] = {
    "up": (0, -1),
    "down": (0, 1),
    "left": (-1, 0),
    "right": (1, 0),
}

KEY_TO_DIRECTION: dict[str, Point] = {
    "up": DIRECTIONS["up"],
    "w": DIRECTIONS["up"],
    "down": DIRECTIONS["down"],
    "s": DIRECTIONS["down"],
    "left": DIRECTIONS["left"],
    "a": DIRECTIONS["left"],
    "right": DIRECTIONS["right"],
    "d": DIRECTIONS["right"],
}


class SnakeGame:
    """Game rules, kept separate from input and rendering."""

    def __init__(self, width: int = 34, height: int = 18, seed: int | None = None):
        if width < 8 or height < 6:
            raise ValueError("The board must be at least 8 x 6.")

        self.width = width
        self.height = height
        self._rng = random.Random(seed)

        center_x = width // 2
        center_y = height // 2
        self.snake: Deque[Point] = deque(
            [(center_x, center_y), (center_x - 1, center_y), (center_x - 2, center_y)]
        )
        self.direction: Point = DIRECTIONS["right"]
        self.pending_turns: Deque[Point] = deque()
        self.score = 0
        self.game_over = False
        self.won = False
        self.food: Point | None = None
        self._place_food()

    @property
    def head(self) -> Point:
        return self.snake[0]

    def turn(self, direction: Point) -> None:
        """Queue a turn, ignoring reversals and duplicate directions."""
        if self.game_over:
            return

        effective = self.pending_turns[-1] if self.pending_turns else self.direction
        if direction == effective:
            return
        if direction == (-effective[0], -effective[1]):
            return
        if len(self.pending_turns) < 2:
            self.pending_turns.append(direction)

    def step(self) -> None:
        """Advance the snake by one cell."""
        if self.game_over:
            return

        if self.pending_turns:
            self.direction = self.pending_turns.popleft()

        dx, dy = self.direction
        head_x, head_y = self.head
        new_head = (head_x + dx, head_y + dy)

        if not (0 <= new_head[0] < self.width and 0 <= new_head[1] < self.height):
            self.game_over = True
            return

        eating = new_head == self.food
        # When not eating, the tail cell is vacated this tick, so moving into
        # it is allowed. While eating, the tail stays put.
        body = self.snake if eating else list(self.snake)[:-1]
        if new_head in body:
            self.game_over = True
            return

        self.snake.appendleft(new_head)
        if eating:
            self.score += 10
            self._place_food()
        else:
            self.snake.pop()

    def _place_food(self) -> None:
        occupied = set(self.snake)
        free = [
            (x, y)
            for y in range(self.height)
            for x in range(self.width)
            if (x, y) not in occupied
        ]
        if not free:
            self.food = None
            self.game_over = True
            self.won = True
            return
        self.food = self._rng.choice(free)


def _enable_windows_ansi() -> bool:
    """Enable ANSI escape sequences in the classic Windows console."""
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        enable_virtual_terminal_processing = 0x0004
        return bool(
            kernel32.SetConsoleMode(
                handle, mode.value | enable_virtual_terminal_processing
            )
        )
    except Exception:
        return False


class Screen:
    """Small wrapper around ANSI output with a plain fallback."""

    HIDE_CURSOR = "\x1b[?25l"
    SHOW_CURSOR = "\x1b[?25h"
    RESET = "\x1b[0m"

    def __init__(self, color: bool = True):
        self.ansi = False
        if sys.stdout.isatty():
            self.ansi = os.name != "nt" or _enable_windows_ansi()
        self.color = color and self.ansi

    def __enter__(self) -> "Screen":
        if self.ansi:
            sys.stdout.write(self.HIDE_CURSOR)
            sys.stdout.flush()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self.ansi:
            sys.stdout.write(self.SHOW_CURSOR + self.RESET)
            sys.stdout.flush()

    def draw(self, frame: str) -> None:
        if self.ansi:
            sys.stdout.write("\x1b[H" + frame + "\x1b[J")
        else:
            os.system("cls" if os.name == "nt" else "clear")
            sys.stdout.write(frame)
        sys.stdout.flush()


class Renderer:
    BOLD_CYAN = "\x1b[1;36m"
    BRIGHT_GREEN = "\x1b[1;92m"
    GREEN = "\x1b[32m"
    BRIGHT_RED = "\x1b[1;91m"
    GRAY = "\x1b[90m"
    DIM = "\x1b[2m"
    RESET = "\x1b[0m"

    def __init__(self, width: int, height: int, color: bool = True):
        self.width = width
        self.height = height
        self.color = color

    def _paint(self, text: str, code: str) -> str:
        if not self.color:
            return text
        return f"{code}{text}{self.RESET}"

    def frame(
        self, game: SnakeGame, best: int, paused: bool, tick: float
    ) -> str:
        level = 1 + (game.score // 10) // 5
        head = self._paint("@", self.BRIGHT_GREEN)
        body = self._paint("o", self.GREEN)
        food = self._paint("*", self.BRIGHT_RED)
        snake_cells = set(game.snake)

        lines = [
            self._paint("  SNAKE", self.BOLD_CYAN)
            + f"   Score {game.score:<4}  Best {best:<4}  Level {level:<2}",
            self._paint("  +" + "-" * self.width + "+", self.GRAY),
        ]

        for y in range(self.height):
            row = [self._paint("  |", self.GRAY)]
            for x in range(self.width):
                cell = (x, y)
                if cell == game.head:
                    row.append(head)
                elif cell in snake_cells:
                    row.append(body)
                elif cell == game.food:
                    row.append(food)
                else:
                    row.append(" ")
            row.append(self._paint("|", self.GRAY))
            lines.append("".join(row))

        lines.append(self._paint("  +" + "-" * self.width + "+", self.GRAY))

        if game.won:
            status = "  YOU WIN! The board is full.   R restart   Q quit"
        elif game.game_over:
            status = "  GAME OVER   R restart   Q quit"
        elif paused:
            status = "  PAUSED   P resume   Q quit"
        else:
            status = "  Arrows / WASD move   P pause   Q quit"

        lines.append(self._paint(status, self.DIM))
        return "\n".join(lines) + "\n"


class Keyboard:
    """Non-blocking key reads on Windows and POSIX terminals."""

    WINDOWS_ARROWS = {"H": "up", "P": "down", "K": "left", "M": "right"}
    POSIX_ARROWS = {
        b"\x1b[A": "up",
        b"\x1b[B": "down",
        b"\x1b[C": "right",
        b"\x1b[D": "left",
    }

    def __enter__(self) -> "Keyboard":
        if os.name != "nt":
            import termios
            import tty

            self._fd = sys.stdin.fileno()
            self._old_settings = termios.tcgetattr(self._fd)
            tty.setcbreak(self._fd)
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if os.name != "nt":
            import termios

            termios.tcsetattr(self._fd, termios.TCSADRAIN, self._old_settings)

    def get_key(self) -> str | None:
        if os.name == "nt":
            return self._get_windows_key()
        return self._get_posix_key()

    def _get_windows_key(self) -> str | None:
        import msvcrt

        if not msvcrt.kbhit():
            return None
        char = msvcrt.getwch()
        if char in ("\x00", "\xe0"):
            return self.WINDOWS_ARROWS.get(msvcrt.getwch())
        if char == "\x03":
            raise KeyboardInterrupt
        return char.lower()

    def _get_posix_key(self) -> str | None:
        import select

        if not select.select([self._fd], [], [], 0)[0]:
            return None
        data = os.read(self._fd, 1)
        if data == b"\x1b":
            if select.select([self._fd], [], [], 0.02)[0]:
                data += os.read(self._fd, 2)
                return self.POSIX_ARROWS.get(data)
            return "escape"
        if data == b"\x03":
            raise KeyboardInterrupt
        return data.decode("utf-8", errors="ignore").lower()


def play(args: argparse.Namespace) -> None:
    game = SnakeGame(args.width, args.height)
    best = 0
    paused = False
    tick = START_TICK
    next_tick = time.monotonic() + tick
    running = True

    with Keyboard() as keyboard, Screen(color=not args.no_color) as screen:
        renderer = Renderer(args.width, args.height, color=screen.color)
        needs_redraw = True

        while running:
            changed = False

            while True:
                key = keyboard.get_key()
                if key is None:
                    break

                if key == "q":
                    running = False
                    break

                if game.game_over:
                    if key == "r":
                        game = SnakeGame(args.width, args.height)
                        paused = False
                        tick = START_TICK
                        next_tick = time.monotonic() + tick
                        changed = True
                    continue

                if key == "p":
                    paused = not paused
                    if not paused:
                        next_tick = time.monotonic() + tick
                    changed = True
                    continue

                if paused:
                    continue

                direction = KEY_TO_DIRECTION.get(key)
                if direction is not None:
                    game.turn(direction)
                    changed = True

            if not running:
                break

            now = time.monotonic()
            if not paused and not game.game_over and now >= next_tick:
                game.step()
                best = max(best, game.score)
                tick = max(MIN_TICK, START_TICK - (game.score // 10) * TICK_STEP)
                next_tick += tick
                if next_tick <= now:
                    next_tick = now + tick
                changed = True

            if changed or needs_redraw:
                screen.draw(renderer.frame(game, best, paused, tick))
                needs_redraw = False

            time.sleep(0.008)

    print(f"\n  Final score: {game.score}   Best: {best}\n")


def _fresh_game() -> SnakeGame:
    game = SnakeGame(width=12, height=10, seed=7)
    game.food = (10, 8)
    return game


def _test_initial_state() -> None:
    game = _fresh_game()
    assert len(game.snake) == 3
    assert len(set(game.snake)) == 3
    assert game.food not in game.snake
    assert game.head == (6, 5)


def _test_reverse_is_ignored() -> None:
    game = _fresh_game()
    game.turn(DIRECTIONS["left"])
    game.step()
    assert game.head == (7, 5)


def _test_turns_are_queued() -> None:
    game = _fresh_game()
    game.food = (0, 0)
    game.turn(DIRECTIONS["up"])
    game.turn(DIRECTIONS["left"])
    game.step()
    assert game.head == (6, 4)
    game.step()
    assert game.head == (5, 4)


def _test_eating_grows_the_snake() -> None:
    game = _fresh_game()
    game.snake = deque([(2, 2), (1, 2), (0, 2)])
    game.direction = DIRECTIONS["right"]
    game.pending_turns.clear()
    game.score = 0
    game.food = (3, 2)
    game.step()
    assert game.head == (3, 2)
    assert len(game.snake) == 4
    assert game.score == 10
    assert game.food not in game.snake


def _test_moving_into_vacated_tail_is_allowed() -> None:
    game = _fresh_game()
    game.snake = deque([(1, 1), (1, 2), (2, 2), (2, 1)])
    game.direction = DIRECTIONS["right"]
    game.pending_turns.clear()
    game.food = (9, 9)
    game.step()
    assert not game.game_over
    assert game.head == (2, 1)
    assert len(game.snake) == 4


def _test_wall_collision_ends_the_game() -> None:
    game = _fresh_game()
    game.snake = deque([(11, 5), (10, 5), (9, 5)])
    game.direction = DIRECTIONS["right"]
    game.pending_turns.clear()
    game.food = (0, 0)
    game.step()
    assert game.game_over
    assert game.head == (11, 5)


def _test_self_collision_ends_the_game() -> None:
    game = _fresh_game()
    game.snake = deque([(2, 1), (2, 2), (1, 2), (1, 1)])
    game.direction = DIRECTIONS["down"]
    game.pending_turns.clear()
    game.food = (9, 9)
    game.step()
    assert game.game_over


def _test_food_never_spawns_on_the_snake() -> None:
    game = _fresh_game()
    for _ in range(100):
        game._place_food()
        assert game.food not in game.snake


def _test_filling_the_board_wins() -> None:
    game = SnakeGame(width=8, height=6, seed=1)
    game.snake = deque(
        [(6, 0), (5, 0), (4, 0), (3, 0), (2, 0), (1, 0), (0, 0)]
        + [(x, y) for y in range(1, 6) for x in range(8)]
    )
    game.direction = DIRECTIONS["right"]
    game.pending_turns.clear()
    game.food = (7, 0)
    game.step()
    assert game.won
    assert game.game_over
    assert len(game.snake) == 8 * 6


def run_self_tests() -> int:
    tests: Sequence = (
        _test_initial_state,
        _test_reverse_is_ignored,
        _test_turns_are_queued,
        _test_eating_grows_the_snake,
        _test_moving_into_vacated_tail_is_allowed,
        _test_wall_collision_ends_the_game,
        _test_self_collision_ends_the_game,
        _test_food_never_spawns_on_the_snake,
        _test_filling_the_board_wins,
    )
    for test in tests:
        test()
        print(f"  ok  {test.__name__.removeprefix('_test_').replace('_', ' ')}")
    print(f"\nAll {len(tests)} checks passed.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Play Snake in the terminal.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--width", type=int, default=34, help="board width in cells")
    parser.add_argument("--height", type=int, default=18, help="board height in cells")
    parser.add_argument("--no-color", action="store_true", help="disable colors")
    parser.add_argument("--self-test", action="store_true", help="run rule checks and exit")
    args = parser.parse_args(argv)

    if args.width < 8 or args.height < 6:
        parser.error("width must be at least 8 and height at least 6")

    if args.self_test:
        return run_self_tests()

    try:
        play(args)
    except KeyboardInterrupt:
        print("\n  Game interrupted.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
