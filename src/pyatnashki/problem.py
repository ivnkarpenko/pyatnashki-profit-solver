"""Input format, result serialization and independent physical replay."""

from dataclasses import dataclass
import re

DIRECTIONS = "UDLR"
DELTA = ((-1, 0), (1, 0), (0, -1), (0, 1))
HEADERS = {"DATA", "SIZE", "SCORE", "COST", "ORDER"}
INTEGER = re.compile(r"[+-]?[0-9]+\Z")
Move = tuple[int, int]


class PuzzleError(ValueError):
    def __init__(self, message, status="INPUT_REJECTED"):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True, slots=True)
class Puzzle:
    rows: int
    cols: int
    board: tuple[int, ...]
    k: int = 100
    costs: tuple[int, int, int, int] = (1, 1, 1, 1)
    order: tuple[Move, ...] | None = None
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Replay:
    board: tuple[int, ...]
    placed: int
    cost: int
    score: int
    counts: tuple[int, ...]


def decimal(token):
    if not INTEGER.fullmatch(token):
        raise ValueError(f"invalid integer {token[:40]!r}")
    # Process long decimal fields in chunks, independently of Python's
    # integer-string limit. The specification has no bound on K or COST.
    if len(token) < 1000:
        return int(token)
    digits = token.lstrip("+-")
    result = 0
    for offset in range(0, len(digits), 500):
        chunk = digits[offset:offset + 500]
        result = result * 10 ** len(chunk) + int(chunk)
    return -result if token.startswith("-") else result


def decode(raw):
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1251")


def parse(raw, *, strict=False):
    if isinstance(raw, bytes):
        try:
            raw = decode(raw)
        except UnicodeError as exc:
            raise PuzzleError("unsupported or damaged text encoding") from exc
    blocks = {}
    warnings = []
    block = None
    for line_number, line in enumerate(raw.splitlines(), 1):
        tokens = line.split("--", 1)[0].replace("/", " / ").split()
        while tokens:
            if block is None:
                name = tokens.pop(0)
                if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name):
                    raise PuzzleError(f"line {line_number}: expected a block, got {name!r}")
                block = name if strict else name.upper()
                if block not in HEADERS - {"SIZE"}:
                    if strict:
                        raise PuzzleError(f"line {line_number}: unknown block {block}")
                    warnings.append(f"line {line_number}: skipped block {block}")
                if block in blocks:
                    if strict:
                        raise PuzzleError(f"line {line_number}: repeated block {block}")
                    warnings.append(f"line {line_number}: using last block {block}")
                records = []
            if "/" in tokens:
                end = tokens.index("/")
                if end:
                    records.append((line_number, tokens[:end]))
                if block in HEADERS - {"SIZE"}:
                    blocks[block] = records
                block = None
                tokens = tokens[end + 1:]
            else:
                if (tokens and block in HEADERS
                        and tokens[0].upper() in HEADERS - {"SIZE"}):
                    raise PuzzleError(f"line {line_number}: missing / before {tokens[0]}")
                if tokens:
                    records.append((line_number, tokens))
                break
    if block is not None:
        raise PuzzleError(f"missing / at end of {block}")
    if not blocks.get("DATA"):
        raise PuzzleError("missing or empty DATA")
    size_line, size = blocks["DATA"][0]
    if len(size) != 3 or (size[0] if strict else size[0].upper()) != "SIZE":
        raise PuzzleError(f"line {size_line}: expected SIZE rows cols")
    try:
        rows, cols = map(decimal, size[1:])
    except ValueError as exc:
        raise PuzzleError(f"line {size_line}: invalid SIZE") from exc
    if not (1 <= rows <= 100 and 1 <= cols <= 100):
        raise PuzzleError(f"line {size_line}: dimensions must be in 1..100")
    data = blocks["DATA"][1:]
    if len(data) != rows:
        raise PuzzleError(f"DATA requires {rows} rows, got {len(data)}")
    board = []
    for number, row in data:
        if len(row) != cols:
            raise PuzzleError(f"line {number}: expected {cols} cells")
        try:
            board.extend(0 if token == "=" else decimal(token) for token in row)
        except ValueError as exc:
            raise PuzzleError(f"line {number}: invalid tile") from exc
        if any(token != "=" and value == 0 for token, value in zip(row, board[-cols:])):
            raise PuzzleError(f"line {number}: use = for the blank")
    if set(board) != set(range(rows * cols)):
        raise PuzzleError("DATA must contain one blank and each numbered tile exactly once")

    def values(key, default):
        if key not in blocks:
            return default
        try:
            result = tuple(decimal(token) for _, parts in blocks[key] for token in parts)
        except ValueError as exc:
            raise PuzzleError(f"{key} requires nonnegative integers") from exc
        if len(result) != len(default) or min(result) < 0:
            raise PuzzleError(f"{key} requires {len(default)} nonnegative integers")
        return result

    k, = values("SCORE", (100,))
    costs = values("COST", (1, 1, 1, 1))
    order = None
    if "ORDER" in blocks:
        moves = []
        for number, parts in blocks["ORDER"]:
            try:
                tile_text, direction = parts
                tile = decimal(tile_text)
                direction = direction if strict else direction.upper()
                if direction not in ("U", "D", "L", "R"):
                    raise ValueError("invalid direction")
                if not 1 <= tile < rows * cols:
                    raise ValueError("tile number out of range")
            except ValueError as exc:
                raise PuzzleError(f"line {number}: invalid ORDER move ({exc})",
                                  "ORDER_INVALID") from exc
            moves.append((tile, DIRECTIONS.index(direction)))
        order = tuple(moves)
    return Puzzle(rows, cols, tuple(board), k, costs, order, tuple(warnings))


def replay(puzzle, order):
    """Use tile coordinates, without the solver's blank-neighbor table."""
    board = list(puzzle.board)
    position = [0] * len(board)
    for cell, tile in enumerate(board):
        position[tile] = cell
    counts = [0, 0, 0, 0]
    for number, (tile, direction) in enumerate(order, 1):
        if not 1 <= tile < len(board) or not 0 <= direction < len(DELTA):
            raise PuzzleError(f"move {number}: invalid tile or direction", "ORDER_INVALID")
        origin = position[tile]
        row, col = divmod(origin, puzzle.cols)
        dr, dc = DELTA[direction]
        r2, c2 = row + dr, col + dc
        if (not 0 <= r2 < puzzle.rows or not 0 <= c2 < puzzle.cols
                or r2 * puzzle.cols + c2 != position[0]):
            raise PuzzleError(f"move {number}: {tile} {DIRECTIONS[direction]} cannot enter the blank",
                              "ORDER_INVALID")
        blank = position[0]
        board[origin], board[blank] = 0, tile
        position[0], position[tile] = origin, blank
        counts[direction] += 1
    placed = sum(tile == i for i, tile in enumerate(board, 1))
    cost = sum(count * price for count, price in zip(counts, puzzle.costs))
    return Replay(tuple(board), placed, cost, puzzle.k * placed - cost, tuple(counts))


def format_result(puzzle, order, result=None, *, optimal=None, upper_bound=None):
    lines = ["DATA", f"SIZE {puzzle.rows} {puzzle.cols}"]
    for i in range(0, len(puzzle.board), puzzle.cols):
        lines.append(" ".join(str(tile) if tile else "="
                              for tile in puzzle.board[i:i + puzzle.cols]))
    lines.extend(("/", "SCORE", f"{puzzle.k} /", "COST",
                  " ".join(map(str, puzzle.costs)) + " /"))
    if order is not None:
        lines.extend(("ORDER", *(f"{t} {DIRECTIONS[d]}" for t, d in order), "/"))
    if result is not None:
        lines.append(f"-- F = {result.score}, P = {result.placed}, cost = {result.cost}, moves = {len(order)}")
    if optimal is not None:
        lines.append(f"-- OPTIMALITY {'PROVEN' if optimal else 'NOT_CLAIMED'}")
    if upper_bound is not None:
        lines.append(f"-- UPPER_BOUND {upper_bound}")
    return "\n".join(lines) + "\n"
