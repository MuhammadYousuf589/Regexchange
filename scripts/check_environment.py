import shutil
import subprocess
import sys
print("Python:", sys.version.split()[0])
failed = sys.version_info < (3, 12)
for name in ("git", "claude"):
    executable = shutil.which(name)
    if not executable:
        print(name + ": NOT FOUND; see INSTALLATION.md")
        failed = True
        continue
    try:
        result = subprocess.run([executable, "--version"], capture_output=True,
                                text=True, timeout=15, check=False)
        print(name + ":", (result.stdout or result.stderr).strip(), "exit", result.returncode)
        failed = failed or result.returncode != 0
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(name + ":", type(exc).__name__)
        failed = True
raise SystemExit(1 if failed else 0)
