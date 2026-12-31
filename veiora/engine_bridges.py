import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional

# Optional trajectory logger reuse if running inside veiora/
try:
    import invariants
    _log_fn = invariants.log_trajectory
except Exception:
    _log_fn = None

UE5_ERR_RE = re.compile(
    r"(LogPython:\s*Error:|:\s*Error:|Ensure condition failed|Assertion failed|"
    r"EXCEPTION_ACCESS_VIOLATION|Fatal error:|error\s+C\d+:|error\s+LNK\d+:|"
    r"Unhandled Exception|Traceback \(most recent call last\))",
    re.I,
)

UNITY_ERR_RE = re.compile(
    r"(error\s+CS\d+:|NullReferenceException|MissingReferenceException|"
    r"AssertionException|Compilation failed|Scripts have compiler errors|"
    r"CRASH!!!|^\s*Exception:|UnassignedReferenceException)",
    re.I,
)


def _record(task_type: str, target: str, ok: bool, payload: Dict):
    if _log_fn is not None:
        try:
            _log_fn(task_type, target, ok, {"returncode": payload.get("returncode"), "error_count": len(payload.get("errors", []))}, str(payload.get("errors", [])[:2]))
        except Exception:
            pass


def parse_ue5_log(text: str, max_hits: int = 25) -> List[str]:
    hits = []
    lines = text.splitlines()
    for i, ln in enumerate(lines):
        if UE5_ERR_RE.search(ln):
            # Include 1 line of context after tracebacks/assertions
            snippet = ln.strip()
            if i + 1 < len(lines) and ("Traceback" in ln or "Assertion" in ln):
                snippet += " | " + lines[i + 1].strip()
            hits.append(snippet[:300])
            if len(hits) >= max_hits:
                break
    return hits


def parse_unity_log(text: str, max_hits: int = 25) -> List[str]:
    hits = []
    for ln in text.splitlines():
        if UNITY_ERR_RE.search(ln):
            hits.append(ln.strip()[:300])
            if len(hits) >= max_hits:
                break
    return hits


def _resolve_ue5_editor(editor_cmd: str = "") -> str:
    if editor_cmd:
        return editor_cmd
    env_bin = os.environ.get("UE5_EDITOR_CMD", "").strip()
    if env_bin:
        return env_bin
    ue_root = os.environ.get("UE5_ROOT", "").strip()
    if ue_root:
        if os.name == "nt":
            return str(Path(ue_root) / "Engine/Binaries/Win64/UnrealEditor-Cmd.exe")
        return str(Path(ue_root) / "Engine/Binaries/Linux/UnrealEditor-Cmd")
    return "UnrealEditor-Cmd.exe" if os.name == "nt" else "UnrealEditor-Cmd"


def _resolve_ue5_ubt(build_tool: str = "") -> str:
    if build_tool:
        return build_tool
    env_bin = os.environ.get("UE5_BUILD_TOOL", "").strip()
    if env_bin:
        return env_bin
    ue_root = os.environ.get("UE5_ROOT", "").strip()
    if ue_root:
        if os.name == "nt":
            return str(Path(ue_root) / "Engine/Build/BatchFiles/Build.bat")
        return str(Path(ue_root) / "Engine/Build/BatchFiles/Linux/Build.sh")
    return "Build.bat" if os.name == "nt" else "Build.sh"


def _resolve_unity(unity_bin: str = "") -> str:
    return unity_bin or os.environ.get("UNITY_BIN", "").strip() or ("Unity.exe" if os.name == "nt" else "unity-editor")


def _run_cmd(cmd: List[str], timeout_s: int, parser, task_type: str, target: str, dry_run: bool = False, log_file: Optional[Path] = None) -> Dict:
    if dry_run:
        return {"ok": True, "dry_run": True, "command": cmd, "errors": []}
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s)
    except FileNotFoundError:
        res = {"ok": False, "returncode": -1, "command": cmd, "errors": [f"Executable not found: {cmd[0]}"]}
        _record(task_type, target, False, res)
        return res
    except subprocess.TimeoutExpired:
        res = {"ok": False, "returncode": -2, "command": cmd, "errors": [f"Timed out after {timeout_s}s"]}
        _record(task_type, target, False, res)
        return res

    combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
    if log_file and log_file.exists():
        combined += "\n" + log_file.read_text(encoding="utf-8", errors="ignore")

    errors = parser(combined)
    ok = (proc.returncode == 0) and (len(errors) == 0)
    res = {
        "ok": ok,
        "returncode": proc.returncode,
        "command": cmd,
        "errors": errors,
        "tail": combined[-1200:],
    }
    _record(task_type, target, ok, res)
    return res


def run_ue5_python(
    uproject: str,
    script_path: str,
    null_rhi: bool = True,
    editor_cmd: str = "",
    timeout_s: int = 300,
    dry_run: bool = False,
) -> Dict:
    cmd = [
        _resolve_ue5_editor(editor_cmd),
        uproject,
        "-run=pythonscript",
        f"-script={script_path}",
        "-unattended",
        "-nop4",
        "-nosplash",
        "-stdout",
        "-FullStdOutLogOutput",
    ]
    if null_rhi:
        cmd.append("-NullRHI")
    return _run_cmd(cmd, timeout_s, parse_ue5_log, "ue5_python", script_path, dry_run=dry_run)


def run_ue5_build(
    uproject: str,
    target_name: str,
    platform: str = "Win64",
    config: str = "Development",
    build_tool: str = "",
    timeout_s: int = 900,
    dry_run: bool = False,
) -> Dict:
    cmd = [
        _resolve_ue5_ubt(build_tool),
        target_name,
        platform,
        config,
        f"-Project={uproject}",
        "-WaitMutex",
        "-FromMsBuild",
    ]
    return _run_cmd(cmd, timeout_s, parse_ue5_log, "ue5_build", target_name, dry_run=dry_run)


def run_ue5_tests(
    uproject: str,
    test_filter: str = "Veiora",
    report_dir: str = "",
    editor_cmd: str = "",
    timeout_s: int = 600,
    dry_run: bool = False,
) -> Dict:
    cmd = [
        _resolve_ue5_editor(editor_cmd),
        uproject,
        f"-ExecCmds=Automation RunTests {test_filter}; Quit",
        "-unattended",
        "-nop4",
        "-nosplash",
        "-NullRHI",
        "-stdout",
        "-FullStdOutLogOutput",
    ]
    if report_dir:
        cmd.append(f"-ReportExportPath={report_dir}")
    return _run_cmd(cmd, timeout_s, parse_ue5_log, "ue5_tests", test_filter, dry_run=dry_run)


def run_unity_method(
    project_path: str,
    execute_method: str,
    log_path: str = "./veiora_unity.log",
    nographics: bool = True,
    unity_bin: str = "",
    timeout_s: int = 600,
    dry_run: bool = False,
) -> Dict:
    lf = Path(log_path)
    cmd = [
        _resolve_unity(unity_bin),
        "-batchmode",
        "-quit",
        "-projectPath", project_path,
        "-executeMethod", execute_method,
        "-logFile", str(lf),
    ]
    if nographics:
        cmd.insert(2, "-nographics")
    return _run_cmd(cmd, timeout_s, parse_unity_log, "unity_method", execute_method, dry_run=dry_run, log_file=lf)


def main():
    if len(sys.argv) < 2:
        print("Usage: python engine_bridges.py <ue5-py|ue5-build|ue5-test|unity-run> [args] [--dry-run]")
        sys.exit(2)
    dry = "--dry-run" in sys.argv
    args = [a for a in sys.argv[1:] if a != "--dry-run"]
    mode = args[0]

    if mode == "ue5-py" and len(args) >= 3:
        res = run_ue5_python(args[1], args[2], dry_run=dry)
    elif mode == "ue5-build" and len(args) >= 3:
        res = run_ue5_build(args[1], args[2], dry_run=dry)
    elif mode == "ue5-test" and len(args) >= 2:
        flt = args[2] if len(args) >= 3 else "Veiora"
        res = run_ue5_tests(args[1], flt, dry_run=dry)
    elif mode == "unity-run" and len(args) >= 3:
        res = run_unity_method(args[1], args[2], dry_run=dry)
    else:
        print("Invalid arguments for mode:", mode)
        sys.exit(2)

    print(json.dumps(res, indent=2))
    sys.exit(0 if res.get("ok") else 1)


if __name__ == "__main__":
    main()
