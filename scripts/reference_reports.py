"""Generate the two stage-02 submission formats by replaying the archive verbatim."""
import argparse
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from pyatnashki.problem import DIRECTIONS, parse, replay


def archive(*args):
    return subprocess.check_output(["tar", *map(str, args)])


def field(board, cols):
    return "\n".join(" ".join(str(t) if t else "=" for t in board[i:i + cols])
                     for i in range(0, len(board), cols))


def write_reports(source, dest, rar):
    names = archive("-tf", source).decode().splitlines()
    if len(names) != len(set(names)) or any(Path(n).name != n or not n.endswith(".txt") for n in names):
        raise ValueError("expected unique .txt files at the archive root")
    cases = []
    for name in names:
        puzzle = parse(archive("-xOf", source, name))
        if puzzle.order is None:
            raise ValueError(f"{name}: stage 02 expects a supplied ORDER")
        cases.append((name, puzzle, replay(puzzle, puzzle.order)))
    if not cases:
        raise ValueError("empty reference archive")
    compact, detailed = [], []
    for name, p, v in sorted(cases):
        count = len(p.order)
        total_tiles = len(p.board) - 1
        solved = "да" if v.placed == total_tiles else "нет"
        counts = ", ".join(f"{d}: {q}" for d, q in zip(DIRECTIONS, v.counts))
        compact.extend(("-" * 78, f"                         vvv Решение {name} vvv", "",
                        f"[ИНФОРМ] Исходный файл: {name}", "[ИНФОРМ] ORDER корректен",
                        f"[ИНФОРМ] Перемещений: {count} ({counts}), стоимость: {v.cost}",
                        f"[ИНФОРМ] Фишек на своих местах: {v.placed} из {total_tiles}",
                        f"[ИНФОРМ] Поле решено: {solved}",
                        f"[ИНФОРМ] Целевая функция F = {p.k} * {v.placed} - {v.cost} = {v.score}"))
    def natural(case):
        stem = Path(case[0]).stem
        return (0, int(stem)) if stem.isdigit() else (1, stem)

    for i, (name, p, v) in enumerate(sorted(cases, key=natural), 1):
        solved = "да" if v.placed == len(p.board) - 1 else "нет"
        detailed.append("\n\n".join((f"ТЕСТ {i:02d}/{len(cases)}: {name}\nПРОЙДЕН", f"Файл: {name}",
            f"Размер: {p.rows} x {p.cols}", "Начальное поле:", field(p.board, p.cols),
            f"Стоимость U D L R: {' '.join(map(str, p.costs))}", f"Награда K: {p.k}",
            "Режим: проверка ORDER", "Итоговое поле:", field(v.board, p.cols),
            f"Ходов: {len(p.order)}", "Допустимость ходов: да", f"Фишек на своих местах: {v.placed}",
            f"Общая стоимость ходов: {v.cost}", f"Поле решено: {solved}", f"Целевая функция F: {v.score}")))
    detailed.append(f"ИТОГИ\nВсего тестов: {len(cases)}\nПройдено: {len(cases)}\nОшибок: 0")
    dest.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest) as tmp:
        tmp = Path(tmp)
        report = tmp / "all_test_reports.txt"
        report.write_text(("\n\n" + "=" * 58 + "\n\n").join(detailed) + "\n", encoding="utf-8")
        package = tmp / "all_test_reports2.rar"
        subprocess.run([rar, "a", "-idq", "-ep", package, report], check=True)
        if (archive("-tf", package).decode().splitlines() != [report.name]
                or archive("-xOf", package, report.name) != report.read_bytes()):
            raise ValueError("RAR round-trip mismatch")
        log = tmp / "tests02report.log"
        log.write_text("\n".join(compact) + "\n", encoding="utf-8")
        package.replace(dest / package.name)
        log.replace(dest / log.name)
    return len(cases), sum(v.score for _, _, v in cases)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("archive", type=Path)
    ap.add_argument("dest", type=Path)
    ap.add_argument("--rar", default="rar", help="RAR command-line executable")
    args = ap.parse_args()
    print("cases, total F:", *write_reports(args.archive, args.dest, args.rar))
