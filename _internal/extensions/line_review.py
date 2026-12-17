"""Material quality grades. Advisory seeds plus explicit per-asset annotations; no file I/O."""

LABELS = {"": "未分级", "review": "待复核", "approved": "可用", "blocked": "禁用"}
VALID = set(LABELS)

# F10.1 contact-sheet review. These remain advisory until a reviewer saves an annotation.
SEED = {
    "b6327b14cd8db656fadefc37bf105671b3e70087601d151cbb0aec40c7f99974": "画面为手机屏摄，自动发布前需替换或复核",
    "e6a945cd6cfec19fd9d76bffe3634800dc13f1272c4e56127900b2a642d3f264": "近距离正脸，需核对肖像与使用场景",
    "1eab5ffc50853b18cf85165d963c1055f2090fd1f325b40912b5b252efce8aec": "画面含明显招牌或屏幕文字，需复核",
    "035e7aea289e89c1f58b00aadb1187996e289537b14e12d637581978cabc61e0": "画面含手机屏摄和近景人物，需复核",
    "d4d46a7f851996dc80c5de07bf8f8356035bfd165ec6633e77cdad4764113248": "画面含明显招牌，需核对场景和标识",
    "4b8c32e1511a74e9c8b881f4efd1b12c31e580630948efe59446320069d67dfa": "画面偏暗且主体难辨认，需替换或复核",
}


def effective(asset):
    """A saved annotation overrides the advisory seed for the same content SHA."""
    asset = asset if isinstance(asset, dict) else {}
    quality = asset.get("quality", "")
    if quality in VALID and quality:
        return {"quality": quality, "review": str(asset.get("review", ""))[:200],
                "quality_label": LABELS[quality], "quality_source": "人工标注"}
    note = SEED.get(asset.get("sha"), "")
    if note:
        return {"quality": "review", "review": note, "quality_label": LABELS["review"],
                "quality_source": "F10.1联系表"}
    return {"quality": "", "review": str(asset.get("review", ""))[:200],
            "quality_label": LABELS[""], "quality_source": ""}


def enrich(asset):
    result = dict(asset)
    result.update(effective(result))
    return result


def catalog(rows):
    """Deduplicate original and desktop copies by SHA; manual annotations win."""
    unique = {}
    for raw in rows:
        if not isinstance(raw, dict) or not raw.get("sha"):
            continue
        item = enrich(raw)
        sha = item["sha"]
        previous = unique.get(sha)
        if previous is None or (previous["quality_source"] != "人工标注" and item["quality_source"] == "人工标注"):
            unique[sha] = item
    counts = {"approved": 0, "review": 0, "blocked": 0}
    items = []
    for item in unique.values():
        quality = item["quality"]
        if quality not in counts:
            continue
        counts[quality] += 1
        items.append({k: item.get(k, "") for k in ("id", "sha", "name", "role", "scope", "quality", "quality_label", "review", "quality_source")})
    items.sort(key=lambda x: ({"blocked": 0, "review": 1, "approved": 2}[x["quality"]], x["scope"], x["name"]))
    return {"total_unique": len(unique), "unrated": len(unique) - sum(counts.values()),
            "counts": counts, "items": items}


def flag_map(rows):
    return {x["sha"]: [x["review"] or x["quality_label"]] for x in catalog(rows)["items"]
            if x["quality"] in ("review", "blocked")}
