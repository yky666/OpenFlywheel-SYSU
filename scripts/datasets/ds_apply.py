"""Write ds_report.py summaries into the platform's dataset inventory (a copy; publish it with r2s publish).

    ds_apply.py INVENTORY_IN SUMMARIES_DIR INVENTORY_OUT [INCOMING_DIR]
Only complete scans fill a version's numbers; a scan still running only adds a progress line to its note. Robot
trajectories (real / sim / mixed) fill the counted values; human video only its hours; other kinds (navigation,
motion capture, point tracking) only the raw record. Each write names how it was counted.
A summary named after a group fills that group's largest version; one named GROUP@VERSION fills that version.
With INCOMING_DIR (PATROL.md registrations), each ready, not pre-existing registration the inventory lacks first gets
its group and version, numbers unknown.
"""

import datetime
import glob
import json
import os
import re
import sys

ASSET_ONLY = {"LIBERO-plus", "RoboCasa"}  # their local archives hold scene / model assets, no demonstrations
TODAY = datetime.date.today().isoformat()
TAG = re.compile(r"【本地扫描[^】]*】")  # replaced on every sync, so later results refresh it
GROUP_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
CATALOG_URL = re.compile(r"https://(www\.)?(huggingface\.co|modelscope\.cn)/")  # the page refuses any other link
SOURCES = ("real", "sim", "ego", "mixed", "asset", "unknown")


def add_registered(inv, incoming):
    """Groups and versions for registered datasets the inventory lacks; returns what was added."""
    groups = {g["name"]: g for g in inv["groups"]}
    group_ids = {g["id"] for g in inv["groups"]}
    version_ids = {v["id"] for g in inv["groups"] for v in g["versions"]}
    added = []
    for path in sorted(glob.glob(os.path.join(incoming, "*.json"))):
        r = json.load(open(path))
        if r.get("existing") or r.get("status") != "ready" or not r.get("name"):
            continue
        if not GROUP_ID.fullmatch(r.get("id", "")):
            continue
        version = r.get("version") or r["name"]
        g = groups.get(r["name"])
        if g is None:
            gid = r.get("group_id") or r["id"]
            if not GROUP_ID.fullmatch(gid) or gid in group_ids:
                continue  # the id belongs to another group: left for a person
            g = groups[r["name"]] = {"id": gid, "name": r["name"], "versions": []}
            inv["groups"].append(g)
            group_ids.add(gid)
        vid = f"incoming-{r['id']}"
        if vid in version_ids or any(v["name"] == version for v in g["versions"]):
            continue
        url = r.get("url") or ""
        note = "巡检自动登记，待管理员补全" + (f"；来源 {url}" if url and not CATALOG_URL.match(url) else "")
        g["versions"].append(
            {
                "id": vid,
                "name": version,
                "url": url if CATALOG_URL.match(url) else "",
                "source": r.get("source") if r.get("source") in SOURCES else "unknown",
                "episodes": None,
                "hours": None,
                "gb": None,
                "state": "已下载",
                "selectedEpisodes": None,
                "selectedHours": None,
                "note": note + (f"；{r['note']}" if r.get("note") else ""),
                "selectionNote": "",
            }
        )
        version_ids.add(vid)
        inv["recordCount"] += 1
        added.append((f"{r['name']}@{version}", "registered"))
    return added


def main(src, sums, dst, incoming=None):
    inv = json.load(open(src))
    changed = add_registered(inv, incoming) if incoming else []
    by_name = {g["name"]: g for g in inv["groups"]}
    for p in sorted(glob.glob(os.path.join(sums, "*", "summary.json"))):
        s = json.load(open(p))
        group, _, version = s["name"].partition("@")
        g = by_name.get(group)
        if not g:
            continue
        if version:
            v = next((x for x in g["versions"] if x["name"] == version), None)
            if v is None:
                continue
        else:
            v = max(g["versions"], key=lambda x: x["gb"] or 0)  # the local copy that was scanned
        note = TAG.sub("", v.get("note") or "")
        if s["name"] in ASSET_ONLY and s["complete"]:
            if v["state"] != "仅资产（非轨迹）":
                v["state"] = "仅资产（非轨迹）"
                v["note"] = note + f"【本地扫描 {TODAY}：压缩包里只有场景 / 模型资产，没有示范轨迹】"
                changed.append((s["name"], "asset-only"))
            continue
        if not s["complete"]:
            pending = "、".join(s.get("parts_pending", []))
            extra = (f"；待扫：{pending}" if pending else "") + (f"；{s['gap']}" if s.get("gap") else "")
            v["note"] = note + (
                f"【本地扫描 {TODAY} 进行中：已读 {s['units_done']}/{s['units_planned']} 个单元，"
                f"{s['episodes']} 条、{s['hours']:.1f} h，完成前不计入{extra}】"
            )
            changed.append((s["name"], f"progress {s['units_done']}/{s['units_planned']}"))
            continue
        if not s["episodes"]:
            continue
        hours = round(s["hours"], 6) if s["hours"] and s["hours_known_frames"] >= s["frames"] else None
        how = "；".join(s["how"])
        v["note"] = note + (
            f"【本地扫描 {TODAY}：{s['units_done']} 个单元全部读完（压缩包按流解压，不落盘），"
            f"{s['episodes']} 条、{s['frames']} 帧{f'、{hours:.2f} h' if hours else '，帧率未知时长留空'}；{how}"
            f"；fps 分布 {s['fps']}；读取错误 {s['errors']} 处】"
        )
        v["episodes"] = s["episodes"]
        if hours is not None:
            v["hours"] = hours
        if v["source"] in ("real", "sim", "mixed"):
            v["selectedEpisodes"] = s["episodes"]
            v["selectedHours"] = hours
        elif v["source"] == "ego" and hours is not None:
            v["selectedHours"] = hours
        changed.append((s["name"], f"{s['episodes']} eps, {hours} h, source {v['source']}"))
    inv["date"] = TODAY
    json.dump(inv, open(dst, "w"), ensure_ascii=False, indent=1)
    for c in changed:
        print(*c)


if __name__ == "__main__":
    main(*sys.argv[1:])
