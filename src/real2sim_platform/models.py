"""Models submitted for evaluation, kept in the platform database (kind "model"), not in the repo.

Register once (display name, description; older records also have `framework`), then add versions. Each version has an
append-only sequence number `version` (what evaluations refer to) and a submitter-chosen `name` (shown as v{name};
legacy rows without `name` show as v<n>). Metadata (diff, code, weights, training data) can be edited in place; new
versions are still appended. Weights are DSW paths (/mnt/data, /mnt/workspace; legacy oss:// allowed if unchanged).
5090-2 relays them from dsw-share1 for one run. Evaluations copy the chosen version into request.json.

Admins may import a pre-registration evaluation as a version (`imported_from`): weights stay that run's checkpoint.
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


def _weights_error(weights, prior=""):
    """Why weights are invalid for a new path, or "" (unchanged legacy paths are kept)."""
    weights = (weights or "").strip()
    prior = (prior or "").strip()
    if not weights:
        return "填写权重路径"
    if DSW_PATH.fullmatch(weights) or (prior and weights == prior):
        return ""
    mount, oss = OSS_MOUNT
    hint = f"，{weights} 在 DSW 上是 {mount}{weights[len(oss) :]}" if weights.startswith(oss) else ""
    return f"权重填 DSW 上的路径（/mnt/data/… 或 /mnt/workspace/…）{hint}"


def version_error(fields, versions, imported=None, datasets=(), seq=None, prior=None):
    """Why version fields are malformed, or "". New version: `seq` and `prior` are None. Update: `seq` is the sequence
    number and `prior` is that version before the edit."""
    if not isinstance(fields, dict) or set(fields) - VERSION_FIELDS:
        return f"版本只能有 {'、'.join(sorted(VERSION_FIELDS))}"
    if not all(isinstance(v, str) for v in fields.values()):
        return "版本的各项都是文字"
    name = fields.get("name", "").strip()
    if name and not VERSION_NAME.fullmatch(name):
        return "版本号用字母、数字和 . _ + -，最多 32 个字符，例如 1.1.0、1.1.0.post"
    taken = {v.get("name") for v in versions if seq is None or v.get("version") != seq}
    if name in taken:
        return f"已有版本 {name}"
    if len(fields.get("label", "").strip()) > 40:
        return "版本标题最多 40 个字"
    first = not versions if seq is None else seq == 1
    if not first and not fields.get("changes", "").strip():
        return "写明这个版本较上一个版本改了什么"
    if not fields.get("code", "").strip():
        return "推理代码必填：代码仓地址 + 分支或 commit，或 DSW 上的路径；推理入口和启动命令"
    weights = fields.get("weights", "").strip()
    if imported is not None:
        if weights != ((imported.get("reg") or {}).get("checkpoint") or "").strip():
            return "导入的版本，权重要和那条评测记录的 checkpoint 一致"
        return ""
    if prior and prior.get("imported_from"):
        if name != (prior.get("name") or "").strip():
            return "从评测导入的版本不能改版本号"
        if weights != (prior.get("weights") or "").strip():
            return "从评测导入的版本不能改权重"
        return ""
    if not name:
        return "填写版本号，例如 1.1.0"
    if err := _weights_error(weights, (prior or {}).get("weights", "")):
        return err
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


def update_version(store, id_, seq, fields, by):
    """Change one version's metadata; sequence number and import linkage stay. Returns the model, or None."""
    if not isinstance(seq, int) or seq < 1:
        return None
    with store.lock, store.db:
        doc = store._get("model", id_)
        if not doc:
            return None
        versions = doc.get("versions") or []
        i = next((j for j, v in enumerate(versions) if v.get("version") == seq), None)
        if i is None:
            return None
        prior = versions[i]
        merged = {k: (prior.get(k) or "") if isinstance(prior.get(k), str) else "" for k in VERSION_FIELDS}
        for k, v in fields.items():
            if k in VERSION_FIELDS and isinstance(v, str):
                merged[k] = v.strip()
        if merged.get("train_dataset"):
            merged["train_external"] = ""
        elif merged.get("train_external"):
            merged["train_dataset"] = ""
        entry = {k: merged[k] for k in VERSION_FIELDS if merged[k]}
        if merged.get("train_dataset"):
            entry["train_dataset"] = merged["train_dataset"]
        elif merged.get("train_external"):
            entry["train_external"] = merged["train_external"]
        keep = {k: prior[k] for k in ("version", "by", "at", "imported_from") if k in prior}
        extra = {k: prior[k] for k in prior if k not in VERSION_FIELDS and k not in keep}
        versions[i] = {**extra, **entry, **keep}
        doc["versions"] = versions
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
