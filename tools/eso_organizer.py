"""Empire Selection Organizer v1.0.0: group custom empires by authority."""
import argparse
from collections import Counter
from pathlib import Path
import re
import sys
import os
import csv
import subprocess
import tempfile
from datetime import datetime, timezone
from contextlib import contextmanager

# File order is the reverse of the verified in-game display order.
CATEGORIES = {
    'auth_imperial': ('IMPERIAL', 'imperial', 'purple'),
    'auth_dictatorial': ('DICTATORIAL', 'dictatorial', 'red'),
    'auth_hive_mind': ('HIVE MIND', 'hive_mind', 'orange'),
    'auth_democratic': ('DEMOCRATIC', 'democratic', 'blue'),
    'auth_machine_intelligence': ('MACHINE INTELLIGENCE', 'machine_intelligence', 'dark_steel'),
    'auth_oligarchic': ('OLIGARCHIC', 'oligarchic', 'yellow'),
    'auth_corporate': ('CORPORATE', 'corporate', 'dark_teal'),
}
TOKEN = re.compile(rb'"(?:\\[\s\S]|[^"\\])*"|#[^\r\n]*|[{}=]|[^\s{}="#]+|\s+')


def tokens(data):
    """Tokenize without interpreting braces in strings or comments."""
    result = []
    pos = 0
    for m in TOKEN.finditer(data):
        if m.start() != pos:
            raise ValueError(f'Invalid token at byte {pos}')
        pos = m.end()
        if not m.group().isspace() and not m.group().startswith(b'#'):
            result.append(m)
    if pos != len(data):
        raise ValueError(f'Invalid token at byte {pos}')
    return result


def parse(data):
    """Return complete original empire blocks and their direct authority fields."""
    if data.startswith(b'\xef\xbb\xbf'):
        data = data[3:]
    ts = tokens(data)
    entries = []
    i = 0
    previous = 0
    while i < len(ts):
        if i+2 >= len(ts) or not ts[i].group().startswith(b'"') or ts[i+1].group() != b'=' or ts[i+2].group() != b'{':
            raise ValueError('Expected a quoted empire key and opening brace')
        start = ts[i].start()
        if data[previous:start].strip():
            raise ValueError('Top-level comments or unsupported content: refusing to discard them')
        key = ts[i].group()
        depth = 1
        j = i+3
        authorities = []
        while j < len(ts) and depth:
            t = ts[j].group()
            if depth == 1 and t == b'authority' and j+2 < len(ts) and ts[j+1].group() == b'=':
                authorities.append(ts[j+2].group().strip(b'"').decode('ascii'))
            if t == b'{': depth += 1
            elif t == b'}': depth -= 1
            j += 1
        if depth or len(authorities) != 1:
            raise ValueError(f'Unbalanced block or missing/duplicate authority: {key!r}')
        end = ts[j-1].end()
        entries.append((key, authorities[0], data[start:end]))
        previous = end
        i = j
    if data[previous:].strip():
        raise ValueError('Unsupported trailing content')
    return entries


def organize(data, template):
    """Replace ESO entries; preserve ordinary blocks byte-for-byte and stable order."""
    entries = parse(data)
    master = parse(template)
    if len(master) != 1 or master[0][1] != 'auth_eso_separator':
        raise ValueError('Expected one ESO master separator')
    block = master[0][2]
    for old, count in [(b'===== OLIGARCHIC =====',3),(b'eso_portrait_oligarchic',1),(b'"yellow"',3),(b'spawn_enabled=no',1),(b'spawn_as_fallen=no',1)]:
        if block.count(old) != count:
            raise ValueError(f'Unexpected template property: {old!r}')
    ordinary = [e for e in entries if e[1] != 'auth_eso_separator']
    unknown = sorted({e[1] for e in ordinary} - CATEGORIES.keys())
    if unknown:
        raise ValueError('Unsupported authorities; no output written: '+', '.join(unknown))
    if len({e[0] for e in ordinary}) != len(ordinary):
        raise ValueError('Duplicate empire keys; no output written')
    nl = b'\r\n' if b'\r\n' in data else b'\n'
    result = []
    counts = Counter(e[1] for e in ordinary)
    for authority, (label, portrait, color) in CATEGORIES.items():
        group = [e[2] for e in ordinary if e[1] == authority]
        if not group:
            continue
        separator = block.replace(b'===== OLIGARCHIC =====', f'===== {label} ====='.encode()).replace(b'eso_portrait_oligarchic', f'eso_portrait_{portrait}'.encode()).replace(b'"yellow"', f'"{color}"'.encode())
        separator = separator.replace(b'\r\n', b'\n').replace(b'\n', nl)
        result.extend(group + [separator])
    output = (b'\xef\xbb\xbf' if data.startswith(b'\xef\xbb\xbf') else b'') + nl.join(result) + (nl if result else b'')
    parsed = parse(output)
    actual = [e for e in parsed if e[1] != 'auth_eso_separator']
    expected = [e for a in CATEGORIES for e in ordinary if e[1] == a]
    if actual != expected or len(parsed)-len(actual) != len(counts) or len({e[0] for e in parsed}) != len(parsed):
        raise ValueError('Output validation failed')
    return output, counts

def remove_separators(data):
    """Remove ESO separators while preserving ordinary empire definitions."""

    entries = parse(data)

    # Retain every entry that is not an ESO separator.
    ordinary = [
        entry for entry in entries
        if entry[1] != "auth_eso_separator"
    ]

    removed = len(entries) - len(ordinary)

    # Preserve the original file exactly if no removal is needed.
    if not removed:
        return data, 0

    # Preserve the original newline convention and UTF-8 BOM.
    nl = b"\r\n" if b"\r\n" in data else b"\n"
    bom = b"\xef\xbb\xbf" if data.startswith(b"\xef\xbb\xbf") else b""

    # Reconstruct the file using only ordinary empire definitions.
    output = (
        bom
        + nl.join(entry[2] for entry in ordinary)
        + (nl if ordinary else b"")
    )

    # Verify that every ordinary empire remains intact and in order.
    if parse(output) != ordinary:
        raise ValueError("Separator removal validation failed.")

    return output, removed

def ensure_game_closed():
    """Fail closed if Windows process status cannot be checked."""
    if os.name != 'nt':
        raise ValueError('Apply and restore are currently supported only on Windows.')
    result = subprocess.run(['tasklist.exe', '/FO', 'CSV', '/NH'],
                            capture_output=True, text=True, errors='replace',
                            check=True, timeout=20)
    rows = list(csv.reader(result.stdout.splitlines()))
    if not any(len(row) >= 5 and row[1].strip().isdigit() for row in rows):
        raise ValueError('Cannot verify running processes; no replacement performed.')
    if any(row and row[0].casefold() == 'stellaris.exe' for row in rows):
        raise ValueError('Close Stellaris before applying or restoring.')


@contextmanager
def operation_lock(source):
    """Prevent concurrent ESO replacement operations on the same file."""
    lock = source.with_name(source.name + '.eso.lock')
    with lock.open('xb'):
        pass
    try:
        yield
    finally:
        lock.unlink()


def safe_replace(source, original, output):
    """Back up exact input and stage replacement on the same filesystem."""
    ensure_game_closed()
    with operation_lock(source):
        if source.read_bytes() != original:
            raise ValueError('Source changed; rerun after closing Stellaris.')
        if original == output:
            print('Already identical; no backup or replacement needed.')
            return None
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        backup = source.with_name(source.name + '.eso-' + stamp + '.bak')
        with backup.open('xb') as f:
            f.write(original)
            f.flush()
            os.fsync(f.fileno())
        if backup.read_bytes() != original:
            raise ValueError('Backup verification failed; original unchanged.')
        print(f'Backup created: {backup}')
        staged = None
        try:
            with tempfile.NamedTemporaryFile(dir=source.parent, prefix='.eso-', suffix='.tmp', delete=False) as f:
                staged = Path(f.name)
                f.write(output)
                f.flush()
                os.fsync(f.fileno())
            if staged.read_bytes() != output:
                raise ValueError('Staged output verification failed.')
            ensure_game_closed()
            if source.read_bytes() != original:
                raise ValueError('Source changed during processing; replacement cancelled.')
            os.replace(staged, source)
            staged = None
            print(f'Replacement completed: {source}')
        finally:
            if staged is not None:
                staged.unlink(missing_ok=True)
        return backup

def find_empire_file() -> Path:
    """Locate the default Stellaris empire design file."""
    import ctypes

    if sys.platform != "win32":
        raise RuntimeError(
            "Automatic path detection currently requires Windows."
        )

    buffer = ctypes.create_unicode_buffer(32768)

    result = ctypes.windll.shell32.SHGetFolderPathW(
        None,
        5,  # CSIDL_PERSONAL: Documents
        None,
        0,
        buffer
    )

    if result != 0:
        raise RuntimeError(
            "Unable to locate the Windows Documents directory."
        )

    empire_file = (
        Path(buffer.value)
        / "Paradox Interactive"
        / "Stellaris"
        / "user_empire_designs_v3.4.txt"
    )

    if not empire_file.is_file():
        raise FileNotFoundError(
            f"Empire design file not found: {empire_file}"
        )

    return empire_file

def main():
    """Read a source and write a new file only when explicitly requested."""
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source', type=Path, nargs="?")
    modes = p.add_mutually_exclusive_group()
    modes.add_argument('--output', type=Path, help='New preview file; existing files are never overwritten')
    modes.add_argument('--apply', action='store_true', help='Back up and replace the source')
    modes.add_argument('--restore', type=Path, help='Restore a backup, first backing up current source')
    modes.add_argument(
    "--remove-separators",
    action="store_true",
    help="Remove ESO category separators and back up the source"
    )
    # Locate the automation package in both script and executable modes.
    if getattr(sys, "frozen", False):
        package_root = Path(sys.executable).resolve().parent.parent
    else:
        package_root = Path(__file__).resolve().parent.parent

    default_template = (
        package_root
        / "eso_resources"
        / "eso_separator_template.txt"
    )

    p.add_argument(
        "--template",
        type=Path,
        default=default_template
    )
    args = p.parse_args()
    try:
        if args.source is None:
            args.source = find_empire_file()
        source = args.source.resolve(strict=True)
        original = source.read_bytes()
        
        if args.remove_separators:
            output, removed = remove_separators(original)

            print(f"ESO separators detected: {removed}")
            print(f"Ordinary empires retained: {len(parse(output))}")

            safe_replace(source, original, output)

            print("Separator removal completed successfully.")
            return 0
            
        if args.restore:
            backup = args.restore.resolve(strict=True)
            if backup == source or backup.parent != source.parent or not backup.name.startswith(source.name + '.eso-') or backup.suffix != '.bak':
                raise ValueError('Choose an ESO backup belonging to this source in the same directory.')
            output = backup.read_bytes()
            parse(output)
            safe_replace(source, original, output)
            return 0
        output, counts = organize(original, args.template.read_bytes())
        print('Expected display order:')
        for a in reversed(CATEGORIES):
            if counts[a]: print(f'  {CATEGORIES[a][0]}: {counts[a]}')
        print(f'Ordinary empires: {sum(counts.values())}; separators: {len(counts)}')
        if args.apply:
            safe_replace(source, original, output)
        elif args.output:
            with args.output.open('xb') as f: f.write(output)
            print(f'Preview written: {args.output}')
        else: print('Dry run only. No files changed.')
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        print(f'ERROR: {e}', file=sys.stderr)
        if isinstance(e, OSError):
            print('Check file paths, permissions and Windows Controlled Folder Access. Keep security protections enabled.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
