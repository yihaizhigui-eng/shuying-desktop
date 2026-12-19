"""Screen proposed originals against actual local video before the ratio selection."""
from pathlib import Path

from .contract import EditError, number
from .evidence import obj, array, STRING
from .planning_prompts import ORIGINAL_REVIEW
from .skillbook import skill_context


VARIANT = obj({"usable": {"type": "BOOLEAN"}, "keepIn": {"type": "NUMBER"}, "keepOut": {"type": "NUMBER"}, "speech": STRING,
               "subtitle": STRING, "observed": STRING, "addedInformation": STRING, "reason": STRING})
REVIEW = obj({"reviews": array(obj({"id": STRING, "usable": {"type": "BOOLEAN"},
    "complete": {"type": "BOOLEAN"}, "observed": STRING, "addedInformation": STRING, "reason": STRING,
    "variants": array(VARIANT)}))})


def screen_originals(agent, offers, voices, sources, *, manual=False, coverage=None):
    directory = agent.model.evidence_dir / "original-screening"
    directory.mkdir(parents=True, exist_ok=False)
    by_id = {source["id"]: source for source in sources}
    voice_ids = [voice["id"] for voice in voices]
    accepted, batch, paths, seconds = [], [], [], 0

    def evaluate():
        data = {"finalScript": [{"id": v["id"], "text": v["text"]} for v in voices],
                "manual": manual, "candidates": [row for _, row in batch],
                "narrationCoverage": coverage,
                "editingSkills": skill_context(["original-event", "continuity-review"])}
        answer = agent.model.generate("original-screening", ORIGINAL_REVIEW, data, REVIEW, media=paths, max_tokens=8192)
        rows = answer.get("reviews")
        if not isinstance(rows, list) or [row.get("id") for row in rows] != [row["id"] for _, row in batch]:
            raise EditError("原片实看检查没有完整对应候选片段。")
        for (offer, candidate), review in zip(batch, rows):
            if any(type(review.get(key)) is not bool for key in ("usable", "complete")) or any(not isinstance(review.get(key), str) for key in ("observed", "addedInformation", "reason")):
                raise EditError("原片实看检查缺少实际内容依据。")
            if review["usable"] and review["complete"]:
                variants = review.get("variants")
                if not isinstance(variants, list) or not variants:
                    raise EditError("原片实看结果没有给出可独立保留的完整事件。")
                for index, variant in enumerate(variants):
                    if type(variant.get("usable")) is not bool:
                        raise EditError("原片事件版本缺少独立的保留判断。")
                    if not variant["usable"]:
                        continue
                    start, end = number(variant.get("keepIn"), "原片事件入点"), number(variant.get("keepOut"), "原片事件出点")
                    if not candidate["candidateIn"] - .001 <= start < end <= candidate["candidateOut"] + .001:
                        raise EditError("原片实看选出的完整事件超出候选范围。")
                    if any(not isinstance(variant.get(k), str) for k in ("speech", "subtitle", "observed", "addedInformation", "reason")):
                        raise EditError("原片实看结果缺少实际对白或内容依据。")
                    scene = offer["scene"]
                    offset = scene["start"] - candidate["candidateIn"]
                    accepted.append({**offer, "scene": {**scene, "id": f"{scene['id']}-v{index + 1}", "start": offset + start,
                        "end": offset + end, "speech": variant["speech"], "subtitle": variant["subtitle"]},
                        "review": {"parentCandidateId": scene["id"], "usable": True, "complete": True, **variant}})
            elif manual:
                raise EditError("原片标注未找到内容完整且相符的片段：" + review["reason"])

    for index, offer in enumerate(offers):
        scene = offer["scene"]
        source = by_id.get(scene["sourceId"])
        if source is None:
            raise EditError("原片实看检查找不到对应素材。")
        start, end = max(0, scene["start"] - 1.5), min(source["duration"], scene["end"] + 1.5)
        if batch and seconds + end - start > 75:
            evaluate()
            batch, paths, seconds = [], [], 0
        path = directory / f"candidate-{index}.mp4"
        agent.media.video_proxy(Path(source["path"]), path, start, end - start)
        position = -1 if offer["after"] == "before-first" else voice_ids.index(offer["after"])
        row = {"id": scene["id"], "file": path.name, "candidateIn": scene["start"] - start,
               "candidateOut": scene["end"] - start, "proposed": scene,
               "previousNarration": voices[position]["text"] if position >= 0 else "",
               "nextNarration": voices[position + 1]["text"] if position + 1 < len(voices) else "",
               "placementReason": offer["reason"]}
        batch.append((offer, row))
        paths.append(path)
        seconds += end - start
    if batch:
        evaluate()
    return accepted
