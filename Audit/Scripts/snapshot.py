"""Read-only project inventory. Output is exclusive to a new Audit/Evidence/<label>."""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import zipfile

AUDIT = Path(__file__).resolve().parents[1]
ROOT = AUDIT.parent
TEXT = set(".cs .cpp .h .ini .ps1 .py .md .asset .shader .asmdef .uproject .txt .json .hlsl .gitignore .yaml .sh .bat".split())


def git(*args):
    p = subprocess.run(["git", "--no-optional-locks", "-c", "core.quotepath=false", *args],
                       cwd=ROOT, capture_output=True, encoding="utf8", errors="replace")
    return {"exit": p.returncode, "stdout": p.stdout, "stderr": p.stderr}


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def snapshot(label, previous=None):
    for name in [label, previous]:
        if name and not re.fullmatch("[A-Za-z0-9_-]+", name):
            raise ValueError(name)
    out = AUDIT / "Evidence" / label
    out.mkdir(parents=True, exist_ok=False)
    info = {"start_utc": now(), "root": str(ROOT), "head": git("rev-parse", "HEAD"),
            "history": git("log", "-50", "--format=%H %cI %s"),
            "status": git("status", "--porcelain=v2", "-b", "-uall", "--", ".", ":(exclude)Audit"),
            "index": git("ls-files", "--stage", "--", ".", ":(exclude)Audit")}
    errors, files, dirs = [], {}, []
    with zipfile.ZipFile(out / "sources.zip", "x", zipfile.ZIP_DEFLATED) as z:
        for base, sub, names in os.walk(ROOT, onerror=lambda e: errors.append(str(e))):
            base = Path(base)
            sub[:] = sorted(s for s in sub if s != ".git" and base / s != AUDIT)
            dirs.append(base.relative_to(ROOT).as_posix())
            for name in sorted(names):
                path = base / name
                key = path.relative_to(ROOT).as_posix()
                try:
                    a = path.stat()
                    item = files[key] = {"bytes": a.st_size, "mtime_ns": a.st_mtime_ns}
                    if path.is_symlink() or a.st_size > 32 * 1024**2:
                        item["mode"] = "metadata_only"
                        continue
                    data = path.read_bytes()
                    b = path.stat()
                    if (a.st_mtime_ns, a.st_size) != (b.st_mtime_ns, len(data)) or a.st_size != b.st_size:
                        item["mode"] = "unstable"
                        continue
                    item["sha256"] = hashlib.sha256(data).hexdigest()
                    if (path.suffix.lower() in TEXT or name == ".gitignore") and len(data) < 2**21:
                        z.writestr(key, data)
                        item["archived"] = True
                except OSError as e:
                    errors.append(str(e))
    info.update(end_head=git("rev-parse", "HEAD"), end_utc=now(), errors=errors,
                directories=dirs, files=files)
    if previous:
        old = json.loads((out.parent / previous / "inventory.json").read_text("utf8"))["files"]
        shared = old.keys() & files.keys()
        info["delta"] = {"base": previous, "added": sorted(files.keys() - old.keys()),
                         "removed": sorted(old.keys() - files.keys()),
                         "changed": sorted(k for k in shared if old[k].get("sha256") != files[k].get("sha256")),
                         "unresolved": sorted(k for k in shared if not (old[k].get("sha256") and files[k].get("sha256")))}
    (out / "inventory.json").write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf8")
    print(info["start_utc"], info["head"]["stdout"].strip(), len(files), "files", len(errors), "errors")
    print(info.get("delta", {}))


if __name__ == "__main__":
    snapshot(*sys.argv[1:])
