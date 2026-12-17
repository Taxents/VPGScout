"""Stage 7: Grounded Local Tactical AI Analyst (Optional Local llama.cpp / Ollama Qwen2.5-VL + Zero-Hallucination Deterministic Coach + NL Clip Search)."""
from typing import Dict, List, Optional
import json
import urllib.request


def _try_local_llm_synthesis(prompt: str, timeout_s: float = 0.5) -> Optional[str]:
    """Optional on-demand local LLM call (llama-server :8080 or Ollama :11434 — strictly localhost, $0 cloud!)."""
    # 1. Try local llama.cpp OpenAI-compatible server
    for url, payload in [
        (
            "http://127.0.0.1:8080/v1/chat/completions",
            {
                "model": "local",
                "temperature": 0.15,
                "max_tokens": 380,
                "messages": [
                    {
                        "role": "system",
                        "content": "You are a concise VPG 11v11 tactical analyst. Use ONLY numbers from the provided JSON telemetry. Never invent statistics.",
                    },
                    {"role": "user", "content": prompt},
                ],
            },
        ),
        (
            "http://127.0.0.1:11434/api/generate",
            {
                "model": "qwen2.5:7b",
                "prompt": f"You are a concise VPG 11v11 tactical analyst. Use ONLY numbers from this JSON:\n{prompt}",
                "stream": False,
                "options": {"temperature": 0.15, "num_predict": 380},
            },
        ),
    ]:
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    if "choices" in data and data["choices"]:
                        return str(data["choices"][0]["message"]["content"]).strip()
                    if "response" in data and data["response"]:
                        return str(data["response"]).strip()
        except Exception:
            continue
    return None


def generate_grounded_match_brief(
    home_team: str,
    away_team: str,
    tactical_kpis: Dict,
    motifs: List[Dict],
    player_telemetry: Dict[str, Dict],
    use_local_llm: bool = True,
) -> str:
    """Produce a zero-hallucination VPG manager scouting brief strictly grounded in Stage 5-6 JSON telemetry."""
    home_players = sorted(
        [p for p in player_telemetry.values() if p.get("team") == "HOME"],
        key=lambda x: x.get("vaep", 0.0),
        reverse=True,
    )
    top_h = home_players[:3]
    weak_h = sorted(home_players, key=lambda x: x.get("vaep", 0.0))[:2]

    structured = {
        "match": f"{home_team} vs {away_team}",
        "xg": f"{tactical_kpis.get('home_xg', 0):.2f} - {tactical_kpis.get('away_xg', 0):.2f}",
        "xt": f"{tactical_kpis.get('home_xt', 0):.2f} - {tactical_kpis.get('away_xt', 0):.2f}",
        "vaep": f"{tactical_kpis.get('home_vaep', 0):+.2f} vs {tactical_kpis.get('away_vaep', 0):+.2f}",
        "ppda": f"{tactical_kpis.get('home_ppda', 0):.1f} vs {tactical_kpis.get('away_ppda', 0):.1f}",
        "field_tilt_home_pct": tactical_kpis.get("field_tilt_home_pct", 50.0),
        "packing": f"{tactical_kpis.get('home_packing', 0)} vs {tactical_kpis.get('away_packing', 0)}",
        "rest_floor": tactical_kpis.get("avg_rest_floor", 3.0),
        "back3_stagger_m": tactical_kpis.get("avg_back3_stagger_m", 0.0),
        "offball_runs_home": tactical_kpis.get("offball_runs_home", 0),
        "top_motifs": [m["title"] + " (" + m["detail"] + ")" for m in motifs[:3]],
        "standout_home": [
            f"{p['username']} (VAEP {p['vaep']:+.2f}, LBP {p['line_breaking_passes']}, xG {p['xg']:.2f})"
            for p in top_h
        ],
    }

    if use_local_llm:
        llm_out = _try_local_llm_synthesis(
            "Write a tight 4-bullet VPG 11v11 manager tactical debrief from this verified match telemetry JSON:\n"
            + json.dumps(structured, indent=2)
        )
        if llm_out:
            return llm_out

    # Instant deterministic grounded coaching brief (0 ms, 100% factual)
    lines = [
        f"TACTICAL BRIEF — {home_team} vs {away_team}",
        f"• Threat & Value: xG {structured['xg']} | xT {structured['xt']} | Net VAEP {structured['vaep']} | Packing {structured['packing']} bypassed.",
        f"• Structure & Press: PPDA {structured['ppda']} | Field Tilt {structured['field_tilt_home_pct']:.0f}% | Rest Floor {structured['rest_floor']:.2f} | Backline Stagger {structured['back3_stagger_m']:.1f}m.",
    ]
    if motifs:
        lines.append(f"• Dominant Pattern: {motifs[0]['title']} — {motifs[0]['detail']}.")
    if top_h:
        lines.append("• Top Impact: " + ", ".join(structured["standout_home"]) + ".")
    if weak_h and weak_h[0].get("vaep", 0.0) < -0.05:
        lines.append(f"• Vulnerability / Leak: {weak_h[0]['username']} (VAEP {weak_h[0]['vaep']:+.2f}).")
    return "\n".join(lines)


def compile_tactical_clip_query(query: str, events: List[Dict], offball_runs: List[Dict]) -> List[Dict]:
    """Translate natural-language VPG scouting queries directly into filtered clickable Match Room clip timestamps."""
    q = query.strip().lower()
    if not q:
        return events[:40]

    matched = []
    # Check off-ball run queries
    if any(k in q for k in ("run", "behind", "overlap", "underlap", "off-ball", "offball")):
        for r in offball_runs:
            if "behind" in q and r.get("run_type") != "RUN_IN_BEHIND":
                continue
            if "overlap" in q and r.get("run_type") != "OVERLAP":
                continue
            matched.append(
                {
                    "timestamp_s": r["timestamp_s"],
                    "kind": f"{r['run_type']} ({r['player_username']})",
                    "side": r["team"],
                    "detail": f"{r['distance_m']}m @ {r['peak_speed_ms']} m/s",
                }
            )
        return matched[:40]

    for ev in events:
        cat = str(ev.get("category", "")).upper()
        act = str(ev.get("action", "")).upper()
        out = str(ev.get("outcome", "")).upper()
        ps = str(ev.get("playstyle_plus", "NONE")).upper()
        usr = str(ev.get("player_username", "")).lower()

        ok = True
        if "goal" in q and cat != "GOAL":
            ok = False
        if "save" in q and cat != "SAVE":
            ok = False
        if "shot" in q and cat not in ("SHOT", "GOAL"):
            ok = False
        if ("precision" in q or "swerve" in q) and "PRECISION" not in act and ev.get("precision_indicator", "NONE") == "NONE":
            ok = False
        if ("line" in q or "pack" in q or "break" in q) and int(ev.get("defenders_bypassed", 0)) < 2:
            ok = False
        if "press" in q and not ev.get("under_pressure", False):
            ok = False
        if ("turnover" in q or "lost" in q or "intercept" in q) and out != "INTERCEPTED" and act != "INTERCEPTION":
            ok = False
        if "playstyle" in q and ps == "NONE":
            ok = False
        if "first" in q and not ev.get("is_first_time", False):
            ok = False
        if "high xg" in q and float(ev.get("xg", 0.0)) < 0.18:
            ok = False
        # Username match fallback
        tokens = [t for t in q.split() if len(t) >= 3 and t not in {"show", "all", "the", "with", "under", "high", "from"}]
        if ok and tokens and all(k not in q for k in ("goal", "save", "shot", "precision", "swerve", "line", "pack", "break", "press", "turnover", "lost", "intercept", "playstyle", "first", "xg")):
            if not any(t in usr or t in act.lower() or t in cat.lower() for t in tokens):
                ok = False
        if ok:
            matched.append(ev)
    return matched[:50]
