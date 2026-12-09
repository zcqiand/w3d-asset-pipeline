# -*- coding: utf-8 -*-
"""版本回归校验模块：资产变更前后指纹核对 + 版本号登记。

判定口径回指第 11 章表 11-1（资产合格唯一权威）：本模块零复述判据数值，
只有已通过质检段（asset-check / quality-gate 退出码 0 或 1）的资产才被
允许进入登记——"合不合格"由质检组件按表 11-1 判，本模块只回答
"变没变、变了什么、登记在哪个版本"。

登记文件结构（追加制，每轮一条记录）：
  {"records": [{"version", "date", "assets": {路径: 指纹}, "gate": {...}}]}
"""
import hashlib
import json
import time
from pathlib import Path


def fingerprint(path):
    """单件资产指纹：sha256 + 字节数，变更检测以此为凭。"""
    data = Path(path).read_bytes()
    return {
        "sha256": hashlib.sha256(data).hexdigest(),
        "bytes": len(data),
    }


def verify_against(prev_assets, new_assets):
    """变更前后指纹对照：分拣 changed / added / removed / unchanged。

    prev_assets / new_assets 均为 {路径: 指纹} 映射。
    """
    changed = sorted(p for p in new_assets
                     if p in prev_assets and new_assets[p] != prev_assets[p])
    added = sorted(p for p in new_assets if p not in prev_assets)
    removed = sorted(p for p in prev_assets if p not in new_assets)
    unchanged = sorted(p for p in new_assets
                       if p in prev_assets and new_assets[p] == prev_assets[p])
    return {
        "changed": changed,
        "added": added,
        "removed": removed,
        "unchanged": unchanged,
    }


def load_registry(registry_path):
    """读登记文件；不存在则返回空登记。"""
    path = Path(registry_path)
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"records": []}


def register_version(registry_path, version, assets, gate=None):
    """版本号登记：追加一条记录并回写登记文件。

    assets 为 {路径: 指纹}；gate 为质检段凭据摘要（退出码等），
    登记侧不重算判定——判定已由质检组件完成，这里只留档。
    """
    registry = load_registry(registry_path)
    record = {
        "version": version,
        "date": time.strftime("%Y-%m-%d"),
        "assets": assets,
        "gate": gate or {},
    }
    registry["records"].append(record)
    path = Path(registry_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(registry, ensure_ascii=False, indent=2), encoding="utf-8")
    return record
