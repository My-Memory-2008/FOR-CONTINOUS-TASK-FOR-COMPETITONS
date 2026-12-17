#!/usr/bin/env python3
"""Ensure all state files exist before optimizer starts.

Idempotent: never overwrites an existing file.
Run from repo root:  python3 bootstrap_state.py
"""
import json
import os
import shutil

DEFAULT_CFG = [0.55, 0.30, 1, 1, 1.0, 0.02, 1.6, 400.0, 1.0, 1.0]

# Files whose content is static on first creation.
STATIC_FILES = {
    "best_score.txt": "0\n",
    "best_cfg.txt": " ".join(str(x) for x in DEFAULT_CFG) + "\n",
    "evolution_log.csv": "timestamp,worker,score,cfg,note\n",
    "memory/playbook.md": (
        "# Playbook\n\n"
        "Distilled lessons from prior runs. Append short free-form notes "
        "below; keep them one line each.\n\n"
    ),
    "memory/scoreboard.json": json.dumps(
        {"families": {}, "history": []}, indent=2
    ) + "\n",
    "memory/rejected.log": "",
}


def make_champion(cfg):
    return {
        "cfg": list(cfg),
        "score": 0.0,
        "racing_score": 0.0,
        "mid_score": 0.0,
        "full_score": 0.0,
        "tier_history": [],
        "worker": None,
        "updated": None,
    }


def main():
    os.makedirs("memory", exist_ok=True)

    # 1) champion.json — needs a dict, not a raw string
    if os.path.exists("champion.json"):
        print("bootstrap: champion.json exists, keeping")
    else:
        with open("champion.json", "w") as f:
            json.dump(make_champion(DEFAULT_CFG), f, indent=2)
            f.write("\n")
        print("bootstrap: wrote champion.json (default cfg)")

    # 2) static-content files
    for name, content in STATIC_FILES.items():
        if os.path.exists(name):
            print(f"bootstrap: {name} exists, keeping")
            continue
        d = os.path.dirname(name)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(name, "w") as f:
            f.write(content)
        print(f"bootstrap: created {name}")

    # 3) best_source.cpp — seed from whatever source file exists
    if os.path.exists("best_source.cpp"):
        print("bootstrap: best_source.cpp exists, keeping")
    else:
        seeded = None
        for cand in ("engine.cpp", "submit.cpp", "submit_v9.cpp"):
            if os.path.exists(cand):
                shutil.copyfile(cand, "best_source.cpp")
                seeded = cand
                break
        if seeded:
            print(f"bootstrap: copied {seeded} -> best_source.cpp")
        else:
            print("bootstrap: WARN no source file found to seed "
                  "best_source.cpp; gate will fail this run")

    print("bootstrap: OK")


if __name__ == "__main__":
    main()
