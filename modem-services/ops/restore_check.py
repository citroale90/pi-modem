"""Validate a completed, file-based export on the backup host. Never open a live DB."""
import argparse
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import time
from contextlib import closing


def verify(root, sources, required, max_age_hours=192):
    root = root.resolve(strict=True)
    if not sources or not root.is_dir():
        raise ValueError('missing export')
    deadline = time.monotonic() + 180
    checked = []
    with tempfile.TemporaryDirectory(prefix='restore-test-') as tmp:
        for i, name in enumerate([*sources, *required]):
            path = root / name
            if (Path(name).is_absolute() or '..' in Path(name).parts or
                    path.resolve(strict=True) != path or not path.is_file()):
                raise ValueError('unsafe path')
            st = path.stat()
            if not 0 < st.st_size <= 512 * 1024**2:
                raise ValueError('invalid size')
            checked.append((path, st))
            if i >= len(sources):
                continue
            if not -60 <= time.time()-st.st_mtime <= max_age_hours*3600:
                raise ValueError('stale database')
            if any(Path(str(path)+suffix).exists() for suffix in ('-wal','-journal','-shm')):
                raise ValueError('not a standalone export')
            dest = Path(tmp) / 'restored.db'
            shutil.copyfile(path, dest)
            with closing(sqlite3.connect(dest.as_uri()+'?mode=ro&immutable=1', uri=True, timeout=1)) as db:
                db.set_progress_handler(lambda: int(time.monotonic() > deadline), 10000)
                db.execute('PRAGMA trusted_schema=OFF')
                db.execute('PRAGMA query_only=ON')
                if db.execute('PRAGMA integrity_check(1)').fetchall() != [('ok',)]:
                    raise ValueError('integrity check failed')
                if not db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' LIMIT 1").fetchone():
                    raise ValueError('empty database')
                if name.endswith('/reliability.sqlite3'):
                    db.execute('SELECT t,ok,rtt FROM samples LIMIT 1')
            dest.unlink()
        for path, st in checked:
            end = path.stat()
            if (st.st_dev,st.st_ino,st.st_mtime_ns,st.st_size)!=(end.st_dev,end.st_ino,end.st_mtime_ns,end.st_size):
                raise ValueError('export changed during test')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('export', type=Path)
    parser.add_argument('db', nargs='+')
    parser.add_argument('--require', action='append', default=[])
    parser.add_argument('--max-age-hours', type=int, default=192)
    parser.add_argument('--report',type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    if args.report and args.report.resolve().is_relative_to(args.export.resolve()):
        parser.error('Report must be outside the export')
    ok = False
    try:
        verify(args.export,args.db,args.require,args.max_age_hours)
        ok = True
    except (OSError,ValueError,sqlite3.Error,RuntimeError) as exc:
        print('Restore failed', type(exc).__name__)
    data=json.dumps(dict(t=int(time.time()),ok=ok,count=len(args.db)))
    if args.report:
        with tempfile.NamedTemporaryFile(dir=args.report.parent,mode='w',delete=False) as out:
            out.write(data+'\n')
        os.replace(out.name,args.report)
    print(data)
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
