from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
ADB_PATH = ROOT / ".tools" / "platform-tools" / "adb.exe"

TB_APP = "com.taobao.taobao"
TMALL_APP = "com.tmall.wireless"
ALIPAY_APP = "com.eg.android.AlipayGphone"
FISH_APP = "com.taobao.idlefish"


@dataclass(frozen=True)
class TaskSpec:
    script_name: str
    required_app: str | None = None
    app_label: str | None = None


TASKS: list[TaskSpec] = [
    TaskSpec("\u6dd8\u91d1\u5e01\u4efb\u52a1.py", TB_APP, "\u6dd8\u5b9d"),
    TaskSpec("\u6dd8\u5b9d\u73b0\u91d1\u7b7e\u5230.py", TB_APP, "\u6dd8\u5b9d"),
    TaskSpec("\u6dd8\u5b9d\u82ad\u82ad\u519c\u573a.py", TB_APP, "\u6dd8\u5b9d"),
    TaskSpec("\u5929\u732b\u6447\u94b1\u6811.py", TMALL_APP, "\u5929\u732b"),
    TaskSpec("\u652f\u4ed8\u5b9d\u6253\u5361.py", ALIPAY_APP, "\u652f\u4ed8\u5b9d"),
    TaskSpec("\u652f\u4ed8\u5b9d\u519c\u573a.py", ALIPAY_APP, "\u652f\u4ed8\u5b9d"),
    TaskSpec("\u95f2\u9c7c\u73b0\u91d1\u7b7e\u5230.py", FISH_APP, "\u95f2\u9c7c"),
    TaskSpec("\u95f2\u9c7c\u6254\u9ab0\u5b50.py", FISH_APP, "\u95f2\u9c7c"),
]


def configure_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def run_command(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")


def get_connected_devices() -> list[str]:
    if not ADB_PATH.exists():
        return []

    completed = run_command([str(ADB_PATH), "devices"])
    if completed.returncode != 0:
        return []

    devices: list[str] = []
    for line in completed.stdout.splitlines():
        line = line.strip()
        if not line or line.startswith("List of devices attached"):
            continue
        if "\tdevice" in line:
            devices.append(line.split("\t", 1)[0])
    return devices


def get_installed_packages(serial: str) -> set[str]:
    completed = run_command([str(ADB_PATH), "-s", serial, "shell", "pm", "list", "packages"])
    if completed.returncode != 0:
        return set()

    packages: set[str] = set()
    for line in completed.stdout.splitlines():
        line = line.strip()
        if line.startswith("package:"):
            packages.add(line.removeprefix("package:"))
    return packages


def describe_skip(task: TaskSpec) -> str:
    if task.app_label and task.required_app:
        return f"\u672a\u5b89\u88c5 {task.app_label}\uff0c\u8df3\u8fc7 {task.script_name}"
    return f"\u8df3\u8fc7 {task.script_name}"


def main() -> int:
    configure_utf8()
    print("\u51c6\u5907\u987a\u5e8f\u6267\u884c\uff1a\u6dd8\u5b9d -> \u5929\u732b -> \u652f\u4ed8\u5b9d -> \u95f2\u9c7c")
    print("\u8fd0\u884c\u524d\u4f1a\u5148\u68c0\u67e5\u624b\u673a\u91cc\u662f\u5426\u5b89\u88c5\u5bf9\u5e94 APP\uff0c\u6ca1\u5b89\u88c5\u7684\u4efb\u52a1\u4f1a\u81ea\u52a8\u8df3\u8fc7\u3002")

    devices = get_connected_devices()
    installed_packages: set[str] = set()
    if devices:
        installed_packages = get_installed_packages(devices[0])
        print(f"\u68c0\u6d4b\u5230\u8bbe\u5907\uff1a{devices[0]}")
    else:
        print("\u672a\u68c0\u6d4b\u5230\u5df2\u8fde\u63a5\u8bbe\u5907\uff0c\u5c06\u76f4\u63a5\u6309\u539f\u903b\u8f91\u6267\u884c\uff0c\u5177\u4f53\u662f\u5426\u80fd\u8fd0\u884c\u7531\u5404\u811a\u672c\u81ea\u884c\u5224\u65ad\u3002")

    results: list[tuple[str, str, int | None]] = []

    for task in TASKS:
        script_path = ROOT / task.script_name
        print()
        print(f"==== \u5f00\u59cb\u6267\u884c: {task.script_name} ====")

        if not script_path.exists():
            print(f"\u8df3\u8fc7\uff0c\u4e0d\u5b58\u5728: {script_path}")
            results.append((task.script_name, "missing", 404))
            continue

        if installed_packages and task.required_app and task.required_app not in installed_packages:
            print(describe_skip(task))
            results.append((task.script_name, "skipped", None))
            continue

        completed = subprocess.run([sys.executable, str(script_path)], cwd=ROOT)
        results.append((task.script_name, "success" if completed.returncode == 0 else "failed", completed.returncode))

        if completed.returncode == 0:
            print(f"==== \u6267\u884c\u5b8c\u6210: {task.script_name} ====")
        else:
            print(f"==== \u6267\u884c\u5931\u8d25: {task.script_name}, exit={completed.returncode} ====")

    print()
    print("==== \u6c47\u603b ====")
    failed = False
    for script_name, status, return_code in results:
        if status == "success":
            print(f"[\u6210\u529f] {script_name}")
        elif status == "skipped":
            print(f"[\u8df3\u8fc7] {script_name}")
        elif status == "missing":
            print(f"[\u7f3a\u5931] {script_name} (file not found)")
            failed = True
        else:
            failed = True
            print(f"[\u5931\u8d25] {script_name} (exit={return_code})")

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
