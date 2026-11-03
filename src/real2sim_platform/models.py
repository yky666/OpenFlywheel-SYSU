"""Models submitted for evaluation, kept in the platform database (kind "model"), not in the repo.

A model is registered once (display name, description; older records also have `framework`) and then gains versions.
`versions` is append-only: each has a sequence number `version` (what evaluations refer to) and a version name the
submitter picks (`name`, e.g. 1.1.0.post; older versions have none and show as v<n>), says what changed from the
previous version, where its inference code is, where its weights are and what it was trained on (a platform dataset, or
data the platform has none of). Weights are a path on the DSW hosts (/mnt/data is the PAI OSS mount, /mnt/workspace the
NAS; older versions have oss:// paths): 5090-2 has little disk and no OSS credentials, so the coding agent relays them
from dsw-share1 into one evaluation's run directory and removes them afterwards. A new evaluation names a model and one
of its versions, and its request carries a copy of that version, so request.json stays what was evaluated.

Evaluations from before model registration are filed under models by importing a version from each (admins only,
`imported_from` = the evaluation): its weights are whatever that evaluation ran, a server path rather than OSS, and the
evaluation keeps its own request as it was.
"""

import re
import time

MODEL_ID = re.compile(r"[a-z][a-z0-9_-]{0,47}")
VERSION_NAME = re.compile(r"[0-9A-Za-z][0-9A-Za-z._+-]{0,31}")
DSW_PATH = re.compile(r"/mnt/(data|workspace)/\S+")
OSS_MOUNT = ("/mnt/data/", "oss://ai-yw2030-oss/2030-EAI/")  # ossfs mount on the DSW hosts (datagen/rsi_train.py)
MODEL_FIELDS = {"name", "framework", "description"}
VERSION_FIELDS = {
    "name",
    "label",
    "changes",
    "code",
    "weights",
    "train_dataset",
    "train_external",
    "train_data",
    "notes",
}


def model_error(doc):
    """Why a model record is malformed, or ""."""
    if not all(isinstance(doc.get(k, ""), str) for k in MODEL_FIELDS):
        return "显示名称和模型介绍都是文字"
    if not doc.get("name", "").strip():
        return "显示名称必填"
    return ""


def version_error(fields, versions, imported=None, datasets=()):
    """Why a new version is malformed, or ""; `versions`: the model's versions so far (the first has no previous
    version to differ from); `imported`: the evaluation it is imported from, whose checkpoint it must carry as its
    weights; `datasets`: the platform dataset ids it may name as its training data."""
    if not isinstance(fields, dict) or set(fields) - VERSION_FIELDS:
        return f"版本只能有 {'、'.join(sorted(VERSION_FIELDS))}"
    if not all(isinstance(v, str) for v in fields.values()):
        return "版本的各项都是文字"
    name = fields.get("name", "").strip()
    if name and not VERSION_NAME.fullmatch(name):
        return "版本号用字母、数字和 . _ + -，最多 32 个字符，例如 1.1.0、1.1.0.post"
    if name in {v.get("name") for v in versions}:
        return f"已有版本 {name}"
    if len(fields.get("label", "").strip()) > 40:
        return "版本标题最多 40 个字"
    if versions and not fields.get("changes", "").strip():
        return "写明这个版本较上一个版本改了什么"
    if not fields.get("code", "").strip():
        return "推理代码必填：代码仓地址 + 分支或 commit，或 DSW 上的路径；推理入口和启动命令"
    weights = fields.get("weights", "").strip()
    if imported is not None:
        if weights != ((imported.get("reg") or {}).get("checkpoint") or "").strip():
            return "导入的版本，权重要和那条评测记录的 checkpoint 一致"
        return ""
    if not name:
        return "填写版本号，例如 1.1.0"
    if not DSW_PATH.fullmatch(weights):
        mount, oss = OSS_MOUNT
        hint = f"，{weights} 在 DSW 上是 {mount}{weights[len(oss) :]}" if weights.startswith(oss) else ""
        return f"权重填 DSW 上的路径（/mnt/data/… 或 /mnt/workspace/…）{hint}"
    dataset, external = fields.get("train_dataset", "").strip(), fields.get("train_external", "").strip()
    if bool(dataset) == bool(external):
        return "训练数据从「数据集」里选一个，或写明平台外的数据"
    if dataset and dataset not in datasets:
        return f"没有数据集 {dataset}"
    return ""


def add_version(store, id_, fields, by, imported_from=None):
    """Append version n + 1 to model `id_`; returns the model, or None if there is no such model."""
    with store.lock, store.db:
        doc = store._get("model", id_)
        if not doc:
            return None
        versions = doc.get("versions") or []
        entry = {k: v.strip() for k, v in fields.items() if v.strip()}
        if imported_from:
            entry["imported_from"] = imported_from
        doc["versions"] = [*versions, {"version": len(versions) + 1, **entry, "by": by, "at": time.time()}]
        doc["_by"], doc["_at"] = by, time.time()
        store._put("model", doc)
    return doc


def imported(store, evaluation):
    """(model id, version) already imported from `evaluation`, or None: an evaluation files under one version only."""
    for doc in store.list("model"):
        for v in doc.get("versions") or []:
            if v.get("imported_from") == evaluation:
                return doc["id"], v["version"]
    return None


def version(doc, n):
    """Version `n` of model `doc`, or None."""
    return next((v for v in (doc or {}).get("versions") or [] if v.get("version") == n), None)
