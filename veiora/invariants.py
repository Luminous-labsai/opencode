import ast
import json
import re
import time
from pathlib import Path

LOG_PATH = Path("veiora_trajectories.jsonl")


def log_trajectory(task_type: str, target: str, ok: bool, checks: dict, notes: str = ""):
    entry = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "task_type": task_type,
        "target": target,
        "ok": ok,
        "checks": checks,
        "notes": notes[:500],
    }
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def _extract_code(text: str, lang: str = "") -> str:
    pat = rf"```{lang}\s*(.*?)```" if lang else r"```(?:\w+)?\s*(.*?)```"
    m = re.search(pat, text, re.S | re.I)
    return m.group(1).strip() if m else text.strip()


def check_blender(text: str) -> dict:
    code = _extract_code(text, "python")
    checks = {
        "has_bpy": "import bpy" in code,
        "no_vector_tuple_bug": not bool(re.search(r"\.scale\s*==\s*\(\s*1\.0\s*,\s*1\.0\s*,\s*1\.0\s*\)", code)),
        "no_deprecated_auto_smooth": "use_auto_smooth" not in code,
        "no_raw_clearcoat_key": not bool(re.search(r'inputs\[\s*["\']Clearcoat["\']\s*\]', code)),
        "metric_scale_hint": ("METRIC" in code) or ("transform_apply" in code),
    }
    try:
        ast.parse(code)
        checks["valid_python_ast"] = True
    except SyntaxError:
        checks["valid_python_ast"] = False
    ok = all(checks.values())
    log_trajectory("invariant_check", "blender", ok, checks)
    return {"target": "blender", "ok": ok, "checks": checks}


def check_unity_cs(text: str) -> dict:
    code = _extract_code(text, "csharp")
    if "class " not in code:
        code = _extract_code(text, "cs")
    no_comments = re.sub(r"//.*", "", code)
    force_in_update = bool(re.search(r"void\s+Update\s*\([^)]*\)\s*\{[^}]*AddForce", no_comments, re.S))
    balanced = code.count("{") > 0 and code.count("{") == code.count("}")
    checks = {
        "balanced_braces": balanced,
        "no_force_in_update": not force_in_update,
        "uses_fixed_update_if_physics": ("FixedUpdate" in no_comments) if ("AddForce" in no_comments or "velocity" in no_comments) else True,
        "ccd_hint_if_vehicle": ("Continuous" in no_comments) if ("WheelCollider" in no_comments or "AddForce" in no_comments) else True,
    }
    ok = all(checks.values())
    log_trajectory("invariant_check", "unity", ok, checks)
    return {"target": "unity", "ok": ok, "checks": checks}


def check_ue5_cpp(text: str) -> dict:
    code = _extract_code(text, "cpp")
    has_raw_comp = bool(re.search(r"(?<!UPROPERTY\(\)\s)U[A-Z]\w+Component\s*\*\s*\w+\s*;", code))
    # Rough check: verify UPROPERTY appears near any UObject/Component pointer declaration
    uprop_ok = (not has_raw_comp) or ("UPROPERTY(" in code)
    balanced = code.count("{") == code.count("}")
    checks = {
        "balanced_braces": balanced,
        "uproperty_gc_safe": uprop_ok,
        "avoids_legacy_bind_axis": "BindAxis(" not in code,
    }
    ok = all(checks.values())
    log_trajectory("invariant_check", "ue5_cpp", ok, checks)
    return {"target": "ue5_cpp", "ok": ok, "checks": checks}


def check_ue5_vehicle_json(text: str) -> dict:
    raw = _extract_code(text, "json")
    m = re.search(r"\{.*\}", raw, re.S)
    obj = None
    if m:
        try:
            obj = json.loads(m.group(0))
        except json.JSONDecodeError:
            obj = None
    if not isinstance(obj, dict):
        res = {"valid_json": False}
        log_trajectory("invariant_check", "ue5_vehicle_json", False, res)
        return {"target": "ue5_vehicle_json", "ok": False, "checks": res}
    lw = obj.get("lane_width_cm")
    com_z = obj.get("center_of_mass_offset_z_cm")
    checks = {
        "valid_json": True,
        "lane_width_ok": True if lw is None else (isinstance(lw, (int, float)) and 250 <= lw <= 450),
        "com_below_axle": True if com_z is None else (isinstance(com_z, (int, float)) and com_z < 0),
        "substep_enabled": obj.get("substep_enabled", True) is True,
        "ccd_enabled": obj.get("ccd_enabled", True) is True,
    }
    ok = all(checks.values())
    log_trajectory("invariant_check", "ue5_vehicle_json", ok, checks)
    return {"target": "ue5_vehicle_json", "ok": ok, "checks": checks}


CHECKERS = {
    "blender": check_blender,
    "unity": check_unity_cs,
    "ue5_cpp": check_ue5_cpp,
    "ue5_vehicle_json": check_ue5_vehicle_json,
}


def run_check(code: str, target: str) -> dict:
    t = target.lower().strip()
    if t not in CHECKERS:
        return {"target": t, "ok": False, "error": f"Unknown target. Choose from: {list(CHECKERS.keys())}"}
    return CHECKERS[t](code)


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 3:
        print("Usage: python invariants.py <blender|unity|ue5_cpp|ue5_vehicle_json> <file>")
        sys.exit(2)
    out = run_check(Path(sys.argv[2]).read_text(encoding="utf-8"), sys.argv[1])
    print(json.dumps(out, indent=2))
    sys.exit(0 if out.get("ok") else 1)
