# -*- coding: utf-8 -*-
"""FC-RUB-04 gap C · 争用失败测：race_gf_gap_12 双会话同刻再琢。

同一原石两端同时再琢，必须单轨入账；双成功会叠出双份已琢。
"""
from __future__ import annotations

import threading

import pytest


def _mk(stone_no: str, facet_no: str, face_count: int, status: str = "精琢中") -> dict:
    from services import facet_svc

    return facet_svc.create_item(
        {
            "facet_no": facet_no,
            "stone_no": stone_no,
            "face_count": face_count,
            "status": status,
        },
        "tester",
    )


def test_gap_c_double_request_re_facet_single_track(gem_env):
    from services import facet_svc

    item = _mk("ST-GAP-C", "FC-GAP-C", 58)

    barrier = threading.Barrier(2, timeout=10)
    lock = threading.Lock()
    outcomes: list[str] = []

    def worker(tag: str) -> None:
        barrier.wait()
        try:
            facet_svc.re_facet(item["id"], tag)
            out = "ok"
        except ValueError as exc:
            out = "rejected:" + str(exc)
        with lock:
            outcomes.append(out)

    threads = [
        threading.Thread(target=worker, args=("t1",)),
        threading.Thread(target=worker, args=("t2",)),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)

    assert len(outcomes) == 2, outcomes
    assert outcomes.count("ok") == 1, outcomes

    row = facet_svc.get_item(item["id"])
    assert row["status"] == "已琢"
    assert int(row["face_count"]) == 58

    # 双写跨表账实联剔：跨表只认一笔再琢
    ledger = facet_svc.facet_ledger(item["id"])
    assert ledger["accepted"] == 1
    check = facet_svc.facet_ledger_check(item["id"])
    assert check["ok"] is True
