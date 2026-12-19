"""Print a Turkish act, or one article of it, as this repository has it on a date.

    python tools/in_force_on.py 2026-10-28 kanun/2709                 # the whole Constitution
    python tools/in_force_on.py 2026-10-28 kanun/5237 madde-7         # Turk Ceza Kanunu, art. 7
    python tools/in_force_on.py 2026-10-28 cbk/1 gecici-madde-1       # presidential decree 1, temporary art. 1

Reads the `In-force:` and `Consolidated:` trailers (the real dates; commit dates before 1970 would be clamped).
Acts with history (data/history-laws.csv) start at the publisher's earliest kept text; the others at the
current text as retrieved. A date before that has no version here.
A correction commit (Kind: correction) whose Corrects line closes its range (<act> <from>..<to>) is no version of its
own: the files it names are laid over the version in force on those days only, as tools/on.py and global-law's
tools/law.py read it (lexifina/turkey-law#1: Kanun 657 from 2014-09-11 to 2026-10-27).
Standard library only.
"""
import re
import subprocess
import sys

SPAN = re.compile(r'(?:(.*\S)\s+)?(\d{4}-\d{2}-\d{2})\.\.(\d{4}-\d{2}-\d{2})')


def git(*args: str) -> str:
    return subprocess.run(['git', *args], capture_output=True, text=True, encoding='utf-8', check=True).stdout


def commit_on(day: str, path: str) -> tuple[str | None, str | None, list]:
    """The last commit on or before `day` that touched `path`, the earliest date known for it, and the closed-range
    corrections touching it that hold the day ((commit, Files), oldest first)."""
    fmt = ('%H%x1f%(trailers:key=In-force,valueonly,separator=)%x1f%(trailers:key=Consolidated,valueonly,separator=)'
           '%x1f%(trailers:key=Kind,valueonly,separator=)%x1f%(trailers:key=Corrects,valueonly,separator=%x1e)'
           '%x1f%(trailers:key=Files,valueonly,separator=%x1e)')
    earliest = None
    found = None
    overlays = []
    for line in git('log', '--first-parent', f'--format={fmt}', 'main', '--', path).split('\n'):  # not splitlines(): \x1e
        if not line:
            continue
        h, inforce, consolidated, kind, cor, named = (line.split('\x1f') + [''] * 5)[:6]
        spans = [m for m in (SPAN.fullmatch(c.strip()) for c in cor.split('\x1e')) if m] if 'correction' in kind else []
        if spans:
            if any(m.group(2) <= day <= m.group(3) for m in spans):
                overlays.append((h, [p.strip() for p in named.split('\x1e') if p.strip()]))
            continue
        d = (inforce or consolidated).strip()
        if not d:
            continue
        earliest = d
        if found is None and d <= day:
            found = (h, d)
    return (found[0] if found else None), (found[1] if found else earliest), overlays[::-1]


def files_on(h: str | None, law: str, overlays: list) -> dict[str, str]:
    """{path: blob id} of the act's own files: commit h's, with each overlay's files laid over them (absent where the
    correction's tree lacks a file it names)."""
    def ls(c: str, *paths: str) -> dict[str, str]:
        out = {}
        for entry in git('-c', 'core.quotePath=false', 'ls-tree', c, '--', *paths).splitlines():
            meta, _, p = entry.partition('\t')
            if meta.split()[1] == 'blob':
                out[p] = meta.split()[2]
        return out
    files = ls(h, f'{law}/') if h else {}
    for c, named in overlays:
        if not named:
            named = [p for p in git('-c', 'core.quotePath=false', 'diff-tree', '-r', '--no-renames', '--no-commit-id',
                                    '--name-only', f'{c}^', c, '--', f'{law}/').split() if p.count('/') == law.count('/') + 1]
        named = [p for p in named if p.startswith(law + '/') and '/' not in p[len(law) + 1:]]
        have = ls(c, *named) if named else {}
        for p in named:
            if p in have:
                files[p] = have[p]
            else:
                files.pop(p, None)
    return files


def main() -> None:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')  # the laws use dashes and quotes outside the console code page
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    day, law = sys.argv[1], sys.argv[2].strip('/')
    unit = sys.argv[3] if len(sys.argv) > 3 else None
    if unit and unit.endswith('.md'):
        unit = unit[:-3]
    path = f'{law}/{unit}.md' if unit else law
    h, earliest, overlays = commit_on(day, path)
    if not h and not overlays:
        if earliest:
            sys.exit(f'{path}: no version on or before {day}; the record starts at {earliest}, '
                     'the earliest text the publisher keeps for this act')
        sys.exit(f'{path}: not found')
    files = files_on(h, law, overlays)
    if unit:
        if path not in files:
            sys.exit(f'{path}: not in the text on {day}')
        sys.stdout.write(git('cat-file', 'blob', files[path]))
        return
    names = None
    if f'{law}/index.txt' in files:
        names = [n for n in git('cat-file', 'blob', files[f'{law}/index.txt']).splitlines() if n]
    if names is None:
        names = sorted(p.rsplit('/', 1)[-1] for p in files)
    for n in names:
        if f'{law}/{n}' in files:
            sys.stdout.write(git('cat-file', 'blob', files[f'{law}/{n}']) + '\n')


if __name__ == '__main__':
    main()
