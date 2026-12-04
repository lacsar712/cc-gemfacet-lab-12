# -*- coding: utf-8 -*-
"""FC-RUB-04 gap A · 面数未满偷再琢，必须先红。

失败测甲：面数未满仍写出再琢，且正式列上涨。
过关只认：再琢现行不涨、拒因卡在精琢芯片、面数未满。
"""
from __future__ import annotations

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


def test_gap_a_not_full_re_facet_rejected_without_formal_growth(gem_env):
    from services import facet_svc

    item = _mk("ST-GAP-A", "FC-GAP-A", 50)
    before = [r for r in facet_svc.list_items(500) if r["stone_no"] == "ST-GAP-A"]
    assert len(before) == 1

    # 试再琢：面数未满，必须拒，不得写出再琢
    with pytest.raises(ValueError) as exc:
        facet_svc.re_facet(item["id"], "tester")
    assert "面数未满" in str(exc.value)

    # 再琢现行不涨：精琢册不新增，面数与状态不动
    after = [r for r in facet_svc.list_items(500) if r["stone_no"] == "ST-GAP-A"]
    assert len(after) == len(before)
    row = facet_svc.get_item(item["id"])
    assert row["status"] == "精琢中"
    assert int(row["face_count"]) == 50
    # 正式列不得冒出「精琢齐 / 已琢」
    assert all(r["status"] != "已琢" for r in after)

    # 拒因卡在精琢芯片，精琢列表可读
    chip = facet_svc.facet_chip(item["id"])
    assert chip["met"] is False
    assert chip["re_facetable"] is False
    assert "面数未满" in chip["last_reject_reason"]
    listed = [c for c in facet_svc.chip_map() if c["facet_id"] == item["id"]]
    assert len(listed) == 1
    assert "面数未满" in listed[0]["last_reject_reason"]

    # 面数尺达标线只有一个口径
    assert chip["required"] == 52
