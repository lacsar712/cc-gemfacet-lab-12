# -*- coding: utf-8 -*-
"""FC-RUB-04 gap B · 齐套灯/面数尺必须与精琢册同源。

失败测乙：对精琢齐套灯误把未满涂成可再琢。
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


def test_gap_b_lamp_and_ruler_do_not_paint_not_full_as_re_facetable(gem_env):
    from services import facet_svc, gem_gate, policy

    _mk("ST-GAP-B", "FC-GAP-B", 48)

    lamp = gem_gate.facet_lamp("ST-GAP-B")
    assert lamp["has_facet"] is True
    assert lamp["met"] is False
    assert lamp["lit"] is False
    assert lamp["re_facetable"] is False  # 失败测乙：未满不得被涂成可再琢
    assert "面数未满" in lamp["reason"]

    # 面数页对计数尺：两处同源，只认 policy 唯一口径
    page = facet_svc.page_bundle()
    ruler = page["face_ruler"]
    assert ruler["required"] == lamp["required"] == policy.FACET_FACE_REQUIRED
    assert ruler["track"] == "ruler"

    # 未满也落再琢列，但只落未满边；未满与再琢不得叠套
    queue = facet_svc.re_facet_queue()
    mine = [q for q in queue if q["stone_no"] == "ST-GAP-B"]
    assert len(mine) == 1
    assert mine[0]["side"] == "未满"
    assert "面数未满" in mine[0]["reason"]
    assert not any(q["side"] == "再琢" and q["stone_no"] == "ST-GAP-B" for q in queue)

    # 面数尺物化包拒刷回写
    with pytest.raises(ValueError):
        facet_svc.write_back_face_ruler({"stone_no": "ST-GAP-B", "face_count": 52})


def test_gap_b_full_face_count_still_re_facetable(gem_env):
    """精琢席只挡面数未满再琢——达标不得被误挡。"""
    from services import facet_svc, gem_gate

    item = _mk("ST-GAP-B2", "FC-GAP-B2", 56)
    lamp = gem_gate.facet_lamp("ST-GAP-B2")
    assert lamp["met"] is True
    assert lamp["re_facetable"] is True  # 达标不误挡
    assert lamp["lit"] is False          # 仍精琢中，未齐套，灯不亮
    out = facet_svc.re_facet(item["id"], "tester")
    assert out["status"] == "已琢"
    after = gem_gate.facet_lamp("ST-GAP-B2")
    assert after["lit"] is True
    assert after["re_facetable"] is False
