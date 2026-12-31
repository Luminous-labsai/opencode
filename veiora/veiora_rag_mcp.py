import json
import os
import re
import sqlite3
import subprocess
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
from huggingface_hub import snapshot_download
from mcp.server.fastmcp import FastMCP
from sentence_transformers import SentenceTransformer

import invariants

RAG_REPO = os.environ.get("VEIORA_RAG_REPO", "Luminous-Labs/Veiora-RAG-v1")
RAG_DIR = Path(os.environ.get("VEIORA_RAG_DIR", str(Path(__file__).parent / "rag_data")))
EMBED_MODEL = os.environ.get("VEIORA_EMBED_MODEL", "BAAI/bge-small-en-v1.5")
BLENDER_BIN = os.environ.get("BLENDER_BIN", "blender")

mcp = FastMCP("veiora-tools")

_state = {"ready": False, "conn": None, "embedder": None, "emb": None, "ids": []}


def _ensure_rag_loaded():
    if _state["ready"]:
        return
    db_file = RAG_DIR / "index.db"
    if not db_file.exists():
        RAG_DIR.mkdir(parents=True, exist_ok=True)
        snapshot_download(
            repo_id=RAG_REPO,
            repo_type="dataset",
            local_dir=str(RAG_DIR),
            token=os.environ.get("HF_TOKEN") or None,
        )
    conn = sqlite3.connect(str(db_file), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    emb = np.load(RAG_DIR / "embeddings.npy").astype(np.float32)
    ids = json.loads((RAG_DIR / "chunk_ids.json").read_text(encoding="utf-8"))
    embedder = SentenceTransformer(EMBED_MODEL, device="cpu")
    _state.update({"ready": True, "conn": conn, "embedder": embedder, "emb": emb, "ids": ids})


def _safe_fts_query(query: str) -> str:
    tokens = [t for t in re.sub(r"[^a-zA-Z0-9_ ]+", " ", query).split() if len(t) >= 2]
    return " OR ".join(tokens[:16])


@mcp.tool()
def veiora_rag_search(
    query: str,
    engine: str = "",
    version: str = "",
    top_k: int = 4,
) -> str:
    # Hybrid BM25 + BGE-small search over Veiora-RAG-v1.2 (Blender 4.2, UE 5.4, Unity 6.0, Physics)
    _ensure_rag_loaded()
    conn = _state["conn"]
    emb = _state["emb"]
    chunk_ids = _state["ids"]
    embedder = _state["embedder"]

    top_k = max(1, min(int(top_k), 8))
    where = ["tier <= 1"]
    params: List = []
    if engine.strip():
        where.append("(engine = ? OR engine = 'physics' OR engine = 'pipeline')")
        params.append(engine.strip().lower())
    if version.strip():
        where.append("(version = ? OR version = 'any')")
        params.append(version.strip())

    eligible = {
        int(r["id"]): dict(r)
        for r in conn.execute(f"SELECT * FROM chunks WHERE {' AND '.join(where)}", params).fetchall()
    }
    if not eligible:
        return "No matching verified docs found in Veiora-RAG for that filter."

    fts_q = _safe_fts_query(query)
    bm25_ranks: Dict[int, int] = {}
    if fts_q:
        rows = conn.execute(
            "SELECT rowid, bm25(chunks_fts) AS score FROM chunks_fts WHERE chunks_fts MATCH ? ORDER BY score LIMIT 40",
            (fts_q,),
        ).fetchall()
        rk = 1
        for r in rows:
            cid = int(r["rowid"])
            if cid in eligible:
                bm25_ranks[cid] = rk
                rk += 1

    q_vec = embedder.encode(
        f"Represent this sentence for searching relevant passages: {query}",
        normalize_embeddings=True,
    ).astype(np.float32)
    sims = emb @ q_vec
    order = np.argsort(-sims)[:60]
    vec_ranks: Dict[int, int] = {}
    rk = 1
    for idx in order:
        cid = chunk_ids[int(idx)]
        if cid in eligible:
            vec_ranks[cid] = rk
            rk += 1

    scored = []
    for cid, row in eligible.items():
        if cid not in bm25_ranks and cid not in vec_ranks:
            continue
        rrf = 0.0
        if cid in bm25_ranks:
            rrf += 1.0 / (60 + bm25_ranks[cid])
        if cid in vec_ranks:
            rrf += 1.0 / (60 + vec_ranks[cid])
        if row["tier"] == 0:
            rrf *= 1.15
        row["rrf_score"] = round(rrf, 5)
        scored.append(row)

    scored.sort(key=lambda x: x["rrf_score"], reverse=True)
    hits = scored[:top_k]
    if not hits:
        return "No relevant chunks matched."

    blocks = []
    for h in hits:
        blocks.append(
            f"### [TIER {h['tier']} | {h['engine'].upper()} {h['version']} | {h['title']}]\n"
            f"Source: {h['source']}\n{h['content']}"
        )
    return "## Verified Reference Context (Trust Over Memory)\n\n" + "\n\n---\n\n".join(blocks)


@mcp.tool()
def veiora_check_invariants(code: str, target: str = "blender") -> str:
    # Run hard Veiora engineering invariants. target: blender | unity | ue5_cpp | ue5_vehicle_json
    return json.dumps(invariants.run_check(code, target), indent=2)


@mcp.tool()
def veiora_run_blender(script_path: str, glb_path: str = "") -> str:
    # Run a Python script in headless Blender with --python-exit-code 1 and optional GLB bounds check
    proc = subprocess.run(
        [BLENDER_BIN, "--background", "--python-exit-code", "1", "--python", script_path],
        capture_output=True,
        text=True,
        timeout=180,
    )
    out = {
        "returncode": proc.returncode,
        "stdout_tail": proc.stdout[-800:],
        "stderr_tail": proc.stderr[-800:],
    }
    if proc.returncode == 0 and glb_path:
        try:
            import trimesh
            p = Path(glb_path)
            if p.exists() and p.stat().st_size > 200:
                sc = trimesh.load(str(p), force="scene")
                ext = [round(float(x), 3) for x in (sc.bounds[1] - sc.bounds[0])] if not sc.is_empty else []
                verts = sum(len(g.vertices) for g in sc.geometry.values()) if not sc.is_empty else 0
                faces = sum(len(g.faces) for g in sc.geometry.values()) if not sc.is_empty else 0
                out["glb_check"] = {"bytes": p.stat().st_size, "verts": verts, "faces": faces, "extents_m": ext}
            else:
                out["glb_check"] = {"error": f"GLB missing or empty: {glb_path}"}
        except Exception as e:
            out["glb_check"] = {"error": str(e)}
    invariants.log_trajectory("blender_exec", script_path, proc.returncode == 0, out)
    return json.dumps(out, indent=2)


if __name__ == "__main__":
    mcp.run(transport="stdio")
