"""Pick a model for this computer and say why.

Every number is computed here; no model is asked. The speed is an estimate until the health
check has measured this computer once, after which the measured value is used.
"""
from __future__ import annotations

from . import catalog, hardware

GB = 1024 ** 3
COMFORTABLE = 6.0     # tokens/s = about 10 Japanese characters (1.8 per token, measured with Qwen3.5): reading speed
ACCEPTABLE = 2.5
DEFAULT_CPU_BANDWIDTH = 25.0   # GB/s that an ordinary dual-channel PC really delivers
DEFAULT_GPU_BANDWIDTH = 150.0


def memory_needed(model: dict) -> float:
    """GB in memory: the file, plus about 1.5 GB for the context and work buffers."""
    return model["size"] / GB * 1.03 + 1.5


def memory_budget(hw: dict) -> float:
    """GB a model may use while Windows and Office keep running."""
    return hw["ram_gb"] - max(3.0, hw["ram_gb"] * 0.25)


def evaluate(model: dict, hw: dict, cpu_bandwidth: float | None = None) -> dict:
    need = memory_needed(model)
    vram = max((g["vram_gb"] for g in hw["gpus"]), default=0.0)
    on_gpu = need <= vram * 0.92
    fits = on_gpu or need <= memory_budget(hw)
    bandwidth = DEFAULT_GPU_BANDWIDTH if on_gpu else (cpu_bandwidth or DEFAULT_CPU_BANDWIDTH)
    tps = bandwidth / max(model["size"] / GB * model["active_share"], 0.1)
    if model["active_share"] < 1:
        tps *= 0.6  # MoE models lose part of the gain to routing
    return {"id": model["id"], "label": model["label"], "size": model["size"], "license": model["license"],
            "license_url": model["license_url"], "need_gb": round(need, 1), "fits": fits, "on_gpu": on_gpu,
            "est_tps": round(tps, 1), "use": model["use"], "moe": model["active_share"] < 1,
            "installed": catalog.installed(model), "disk_ok": model["size"] / GB + 2 <= hw["disk_free_gb"]
            or catalog.installed(model)}


def recommend(hw: dict, measured: dict[str, float] | None = None, crosscheck: bool = True) -> dict:
    """Returns the best model for daily use, a lighter one and a stronger one, plus the deep-mode model.

    ``measured`` maps model id -> tokens/s from earlier health checks on this computer.
    """
    measured = measured or {}
    bandwidth = None
    for model in catalog.models():
        if model["id"] in measured and model["active_share"] == 1:
            bandwidth = measured[model["id"]] * model["size"] / GB
    rows = []
    for model in catalog.models():
        row = evaluate(model, hw, bandwidth)
        if model["id"] in measured:
            row["measured_tps"] = round(measured[model["id"]], 1)
        row["tps"] = row.get("measured_tps", row["est_tps"])
        rows.append(row)

    usable = [r for r in rows if r["fits"] and r["use"] in ("fast", "both")]
    if not usable:
        return {"best": None, "light": None, "strong": None, "deep": None, "reason": "too_small", "all": rows}
    quick = [r for r in usable if r["tps"] >= COMFORTABLE]
    best = quick[-1] if quick else usable[0]
    lighter = [r for r in usable if rows.index(r) < rows.index(best)]
    stronger = [r for r in usable if rows.index(r) > rows.index(best) and r["tps"] >= ACCEPTABLE]
    # Deep mode runs at night, so a model larger than the memory is allowed when it is MoE:
    # only part of it is read for each token and the rest stays on the SSD.
    limit = hw["ram_gb"] * 1.8
    deep = [r for r in rows if r["moe"] and r["size"] / GB <= limit and r["disk_ok"]]
    reason = ("gpu" if best["on_gpu"] else "cpu_speed") if quick else "slow_pc"
    if crosscheck:
        best["llmfit"] = llmfit_verdict(best["id"])
    return {"best": best, "light": lighter[-1] if lighter else None, "strong": stronger[-1] if stronger else None,
            "deep": dict(deep[0], from_ssd=memory_needed(catalog.get(deep[0]["id"])) > memory_budget(hw)) if deep else None,
            "reason": reason, "budget_gb": round(memory_budget(hw), 1), "all": rows}


def llmfit_verdict(model_id: str) -> str | None:
    """Second opinion from llmfit: good / marginal / ... or None when it is unavailable."""
    data = hardware.llmfit_json("info", catalog.get(model_id)["base"])
    for item in data.get("models") or []:
        return item.get("fit_level")
    return None
