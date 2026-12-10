"""一键运行实验 2：完整输出写入 lab2_run.log，终端只打印摘要。"""

import os
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
LOG_FILE = BASE_DIR / "lab2_run.log"
SCRIPTS = ["demo.py"]
CHILD_ENV = {**os.environ, "PYTHONIOENCODING": "utf-8"}


def main() -> int:
    print("实验 2：课程管理与学习平台")
    logs, summaries = [], []
    for name in SCRIPTS:
        proc = subprocess.run(
            [sys.executable, str(BASE_DIR / name)],
            cwd=BASE_DIR,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=CHILD_ENV,
        )
        output = (proc.stdout or "") + (proc.stderr or "")
        logs.append(f"\n===== {name} =====\n{output}")
        if proc.returncode != 0:
            LOG_FILE.write_text("".join(logs), encoding="utf-8")
            print(output)
            print(f"[FAIL] {name} 运行失败，返回码 {proc.returncode}，完整输出见 {LOG_FILE.name}")
            return proc.returncode
        summaries += [line[len("[SUMMARY]"):].strip() for line in output.splitlines() if line.startswith("[SUMMARY]")]
        print(f"  [OK] {name}")

    LOG_FILE.write_text("".join(logs), encoding="utf-8")
    print("结果摘要")
    for summary in summaries:
        print("  - " + summary)
    print(f"完整明细已写入 {LOG_FILE.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
