import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Dict

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("veiora-assets")

ASSET_ROOT = Path(os.environ.get("VEIORA_ASSET_DIR", "./veiora_assets"))
MANIFEST_PATH = ASSET_ROOT / "veiora_assets_manifest.json"


def _slug(name: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_]+", "_", name.strip()).strip("_")
    return clean[:64] or "asset"


def _load_manifest() -> Dict:
    if MANIFEST_PATH.exists():
        try:
            return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {"version": 1, "assets": []}


def _save_manifest(data: Dict):
    ASSET_ROOT.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _record_asset(entry: Dict):
    manifest = _load_manifest()
    # Replace existing entry with same asset_id if regenerated
    manifest["assets"] = [a for a in manifest["assets"] if a.get("asset_id") != entry["asset_id"]]
    manifest["assets"].append(entry)
    _save_manifest(manifest)


def _post_json(url: str, payload: Dict, api_key: str = "") -> Dict:
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _dispatch_provider(kind: str, env_url_key: str, env_token_key: str, payload: Dict, entry: Dict) -> str:
    endpoint = os.environ.get(env_url_key, "").strip()
    token = os.environ.get(env_token_key, "").strip()
    entry["ts"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    if not endpoint:
        entry["mode"] = "dry_run"
        entry["status"] = "queued_no_provider"
        entry["note"] = f"Set {env_url_key} (and optional {env_token_key}) to call a live {kind} model."
        _record_asset(entry)
        return json.dumps(entry, indent=2)

    try:
        resp = _post_json(endpoint, payload, api_key=token)
        entry["mode"] = "live"
        entry["status"] = "completed"
        entry["provider_response"] = resp
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        entry["mode"] = "live"
        entry["status"] = "error"
        entry["error"] = str(e)
    _record_asset(entry)
    return json.dumps(entry, indent=2)


@mcp.tool()
def generate_3d_mesh(
    name: str,
    prompt: str,
    category: str = "prop",
    engine: str = "ue5",
    max_tris: int = 15000,
    image_path: str = "",
) -> str:
    # Request a hero or modular 3D GLB/FBX mesh from a specialist Text/Image-to-3D API
    slug = _slug(name)
    asset_id = f"SM_{slug}"
    unit = "cm" if engine.lower().startswith("ue") else "m"
    out_path = str(ASSET_ROOT / "meshes" / f"{asset_id}.glb")
    payload = {
        "asset_id": asset_id,
        "prompt": prompt,
        "category": category,
        "engine": engine,
        "units": unit,
        "max_tris": int(max_tris),
        "image_path": image_path,
        "output_format": "glb",
        "output_path": out_path,
    }
    entry = {
        "asset_id": asset_id,
        "kind": "3d_mesh",
        "engine": engine,
        "units": unit,
        "max_tris": int(max_tris),
        "expected_path": out_path,
        "prompt": prompt,
    }
    return _dispatch_provider("3D mesh", "VEIORA_3D_API_URL", "VEIORA_3D_API_KEY", payload, entry)


@mcp.tool()
def generate_pbr_texture(
    name: str,
    prompt: str,
    resolution: int = 2048,
    tileable: bool = True,
) -> str:
    # Request PBR texture set (albedo, normal, roughness, metallic) from a texture generator API
    slug = _slug(name)
    asset_id = f"T_{slug}"
    out_dir = str(ASSET_ROOT / "textures" / asset_id)
    payload = {
        "asset_id": asset_id,
        "prompt": prompt,
        "resolution": int(resolution),
        "tileable": bool(tileable),
        "maps": ["albedo", "normal", "roughness", "metallic"],
        "output_dir": out_dir,
    }
    entry = {
        "asset_id": asset_id,
        "kind": "pbr_texture",
        "resolution": int(resolution),
        "tileable": bool(tileable),
        "expected_path": out_dir,
        "prompt": prompt,
    }
    return _dispatch_provider("PBR texture", "VEIORA_TEX_API_URL", "VEIORA_TEX_API_KEY", payload, entry)


@mcp.tool()
def generate_sfx(
    name: str,
    prompt: str,
    duration_s: float = 4.0,
    loop: bool = False,
    sample_rate_hz: int = 48000,
) -> str:
    # Request a sound effect WAV (engine idle, tire squeal, exhaust pop, crash, UI)
    slug = _slug(name)
    asset_id = f"SFX_{slug}"
    out_path = str(ASSET_ROOT / "audio" / "sfx" / f"{asset_id}.wav")
    payload = {
        "asset_id": asset_id,
        "prompt": prompt,
        "duration_s": float(duration_s),
        "loop": bool(loop),
        "sample_rate_hz": int(sample_rate_hz),
        "format": "wav",
        "output_path": out_path,
    }
    entry = {
        "asset_id": asset_id,
        "kind": "sfx",
        "duration_s": float(duration_s),
        "loop": bool(loop),
        "sample_rate_hz": int(sample_rate_hz),
        "expected_path": out_path,
        "prompt": prompt,
    }
    return _dispatch_provider("SFX", "VEIORA_SFX_API_URL", "VEIORA_SFX_API_KEY", payload, entry)


@mcp.tool()
def generate_voice_line(
    name: str,
    text: str,
    speaker: str = "announcer",
    emotion: str = "intense",
    language: str = "en",
) -> str:
    # Request a voice/dialogue WAV from a TTS model API
    slug = _slug(name)
    asset_id = f"VO_{slug}"
    out_path = str(ASSET_ROOT / "audio" / "voice" / f"{asset_id}.wav")
    payload = {
        "asset_id": asset_id,
        "text": text,
        "speaker": speaker,
        "emotion": emotion,
        "language": language,
        "format": "wav",
        "output_path": out_path,
    }
    entry = {
        "asset_id": asset_id,
        "kind": "voice",
        "speaker": speaker,
        "emotion": emotion,
        "expected_path": out_path,
        "text": text,
    }
    return _dispatch_provider("voice", "VEIORA_VOICE_API_URL", "VEIORA_VOICE_API_KEY", payload, entry)


@mcp.tool()
def list_project_assets(kind: str = "") -> str:
    # List all generated/queued Veiora assets from veiora_assets_manifest.json
    manifest = _load_manifest()
    items = manifest.get("assets", [])
    if kind.strip():
        k = kind.strip().lower()
        items = [a for a in items if a.get("kind") == k]
    return json.dumps({"count": len(items), "assets": items}, indent=2)


if __name__ == "__main__":
    mcp.run(transport="stdio")
