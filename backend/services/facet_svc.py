# -*- coding: utf-8 -*-
"""宝石切磨鉴证台 · 精琢面（宝石切磨主链，非渥堆/轧染/矿样同骨）。"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso
from services.policy import FACET_FACE_REQUIRED, face_count_met, facet_reject_reason, resolve_face_track


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM facet_cut ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM facet_cut WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '精琢中')
    data.setdefault("note", '')
    data.setdefault("actor", 'system')
    if data.get("facet_no") in (None, ""):
        raise ValueError("facet_no不能为空")
    if data.get("stone_no") in (None, ""):
        raise ValueError("stone_no不能为空")
    if data.get("face_count") in (None, ""):
        raise ValueError("face_count不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")
    data["face_count"] = int(float(data["face_count"]))
    # 写口同挡：面数未满不得直接落「已琢」（防绕过 re_facet 偷再琢）。
    from services.policy import validate_status
    validate_status("facet_cut", data["status"])
    if data["status"] == "已琢" and not face_count_met(data["face_count"]):
        raise ValueError(facet_reject_reason(data["face_count"]))

    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    if 'actor' in ['facet_no', 'stone_no', 'face_count', 'status', 'note', 'actor', 'created_at', 'updated_at']:
        data["actor"] = actor or data.get("actor") or "system"
    cols = ['facet_no', 'stone_no', 'face_count', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO facet_cut (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("facet_cut", item_id, "create", "精琢面写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("facet_cut", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    # 面数未满禁写「已琢」——精琢席对本表所有写口生效。
    if status == "已琢" and not face_count_met(old.get("face_count")):
        raise ValueError(facet_reject_reason(old.get("face_count")))
    with connect() as conn:
        conn.execute(
            "UPDATE facet_cut SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("facet_cut", item_id, "status", transition_note("facet_cut", str(old.get("status")), status), actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


def re_facet(item_id: int, actor: str, track: str | None = None) -> dict[str, Any]:
    """精琢席对单条精琢记录的执行再琢。

    FC-RUB-04：面数未满禁再琢。拒因落精琢芯片后抛出；达标才动正式列。
    同一原石两端同刻再琢只允许单轨入账（BEGIN IMMEDIATE 串行化）。
    """
    picked = resolve_face_track(track)
    done_at = now_iso()
    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM facet_cut WHERE id=?", (item_id,)).fetchone()
        if not row:
            conn.commit()
            raise ValueError("记录不存在")
        item = dict(row)
        stone_no = str(item.get("stone_no") or "")
        reason = facet_reject_reason(item.get("face_count"))
        if reason:
            _log_chip(conn, item_id, stone_no, "未满", 0, reason, actor, done_at)
            conn.commit()
            raise ValueError(reason)
        if str(item.get("status") or "") == "已琢":
            reason = "已琢不可重复再琢"
            _log_chip(conn, item_id, stone_no, "再琢", 0, reason, actor, done_at)
            conn.commit()
            raise ValueError(reason)
        if picked == "shadow":
            # 影子轨：记入琢台夹层册分流，不动正式列与面数指纹。
            _log_chip(conn, item_id, stone_no, "影子", 0, f"面数达标（{int(item.get('face_count') or 0)}），影子轨分流", actor, done_at)
            conn.commit()
        else:
            # 尺轨：达标写入正式列；条件更新保证并发下只有一端改得动。
            cur = conn.execute(
                "UPDATE facet_cut SET status='已琢', updated_at=? WHERE id=? AND status!='已琢'",
                (done_at, item_id),
            )
            if cur.rowcount != 1:
                reason = "已琢不可重复再琢"
                _log_chip(conn, item_id, stone_no, "再琢", 0, reason, actor, done_at)
                conn.commit()
                raise ValueError(reason)
            _log_chip(conn, item_id, stone_no, "再琢", 1, "", actor, done_at)
            conn.commit()
    audit("facet_cut", item_id, "re_facet", f"再琢轨道={picked}", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


def _log_chip(conn, facet_id: int, stone_no: str, side: str, accepted: int, reason: str, actor: str, ts: str) -> None:
    conn.execute(
        "INSERT INTO facet_chip_log(facet_id, stone_no, side, accepted, reason, actor, created_at) VALUES (?,?,?,?,?,?,?)",
        (facet_id, stone_no, side, accepted, reason, actor, ts),
    )


def facet_chip(item_id: int) -> dict[str, Any]:
    """精琢芯片：读单条记录的面数与最近一次再琢结论（含拒因）。"""
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    with connect() as conn:
        log = conn.execute(
            "SELECT * FROM facet_chip_log WHERE facet_id=? ORDER BY id DESC LIMIT 1", (item_id,)
        ).fetchone()
    met = face_count_met(item.get("face_count"))
    last_reason = str(log["reason"]) if log else ""
    re_facetable = met and str(item.get("status") or "") != "已琢"
    return {
        "facet_id": item_id,
        "stone_no": item.get("stone_no"),
        "face_count": int(item.get("face_count") or 0),
        "required": FACET_FACE_REQUIRED,
        "met": met,
        "re_facetable": re_facetable,
        "last_reject_reason": last_reason if not met or str(item.get("status") or "") == "已琢" else "",
    }


def chip_map() -> list[dict[str, Any]]:
    return [facet_chip(int(r["id"])) for r in list_items(500)]


def re_facet_queue() -> list[dict[str, Any]]:
    """再琢列：面数未满边落「未满」，已琢边落「再琢」，两者不叠套。"""
    out: list[dict[str, Any]] = []
    for r in list_items(500):
        stone_no = str(r.get("stone_no") or "")
        faces = int(r.get("face_count") or 0)
        reason = facet_reject_reason(faces)
        if reason:
            out.append({"facet_id": int(r["id"]), "stone_no": stone_no, "side": "未满", "face_count": faces, "reason": reason})
        elif str(r.get("status") or "") == "已琢":
            out.append({"facet_id": int(r["id"]), "stone_no": stone_no, "side": "再琢", "face_count": faces, "reason": ""})
    return out


def write_back_face_ruler(payload: dict[str, Any]) -> dict[str, Any]:
    """面数尺物化包只写不收：禁止外部刷回改写尺值。"""
    raise ValueError("面数尺物化包拒刷回写：达标线只由 policy.FACET_FACE_REQUIRED 定义")


def facet_ledger(item_id: int) -> dict[str, Any]:
    """琢台夹层册：分流正式再琢 / 影子轨 / 拒收三类流水。"""
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM facet_chip_log WHERE facet_id=? ORDER BY id", (item_id,)
        ).fetchall()
    records = [dict(r) for r in rows]
    return {
        "facet_id": item_id,
        "accepted": sum(1 for r in records if r["accepted"] and r["side"] == "再琢"),
        "shadow": sum(1 for r in records if r["side"] == "影子"),
        "rejected": sum(1 for r in records if not r["accepted"]),
        "rows": records,
    }


def facet_ledger_check(item_id: int) -> dict[str, Any]:
    """双写跨表账实联剔：夹层册正式笔数与精琢册状态须对得上。"""
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    ledger = facet_ledger(item_id)
    status = str(item.get("status") or "")
    if status == "已琢":
        ok = ledger["accepted"] == 1
    else:
        ok = ledger["accepted"] == 0
    return {
        "ok": ok,
        "facet_id": item_id,
        "status": status,
        "accepted": ledger["accepted"],
        "shadow": ledger["shadow"],
    }


def search_keyword(kw: str) -> list[dict[str, Any]]:
    kw = (kw or "").strip()
    rows = list_items(500)
    if not kw:
        return rows
    return [r for r in rows if kw in "|".join(str(v) for v in r.values())]


def summarize() -> dict[str, Any]:
    rows = list_items(500)
    by: dict[str, int] = {}
    for r in rows:
        st = str(r.get("status") or "未知")
        by[st] = by.get(st, 0) + 1
    return {"title": "精琢面", "total": len(rows), "by_status": by}
def page_bundle() -> dict[str, Any]:
    return {
        "service": "facet_svc.py",
        "title": "精琢面",
        "table": "facet_cut",
        "summary": summarize(),
        "face_ruler": {
            "required": FACET_FACE_REQUIRED,
            "track": "ruler",
            "writable": False,
            "note": "面数尺达标后物化入切面包；只读，拒外部刷回写。",
        },
        "re_facet_queue": re_facet_queue(),
        "note": "精琢面写口只服务本工序；下游可读须走 gem_gate 联读。",
    }


def stone_snapshot(stone_no: str) -> dict[str, Any]:
    with connect() as conn:
        stone = conn.execute("SELECT * FROM stone_intake WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        plan = conn.execute("SELECT * FROM cut_plan WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        rough = conn.execute("SELECT * FROM rough_grind WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        facet = conn.execute("SELECT * FROM facet_cut WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        clarity = conn.execute("SELECT * FROM clarity_grade WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        carat = conn.execute("SELECT * FROM carat_weigh WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        mount = conn.execute("SELECT * FROM mount_issue WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
        cert = conn.execute("SELECT * FROM cert_seal WHERE stone_no=? ORDER BY id DESC LIMIT 1", (stone_no,)).fetchone()
    return {
        "stone_no": stone_no,
        "stone": dict(stone) if stone else None,
        "plan": dict(plan) if plan else None,
        "rough": dict(rough) if rough else None,
        "facet": dict(facet) if facet else None,
        "clarity": dict(clarity) if clarity else None,
        "carat": dict(carat) if carat else None,
        "mount": dict(mount) if mount else None,
        "cert": dict(cert) if cert else None,
    }


def gem_check_01() -> str:
    """鉴证台值班核对 1：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对1 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_02() -> str:
    """鉴证台值班核对 2：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对2 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_03() -> str:
    """鉴证台值班核对 3：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对3 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_04() -> str:
    """鉴证台值班核对 4：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对4 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_05() -> str:
    """鉴证台值班核对 5：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对5 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_06() -> str:
    """鉴证台值班核对 6：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对6 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_07() -> str:
    """鉴证台值班核对 7：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对7 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_08() -> str:
    """鉴证台值班核对 8：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对8 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_09() -> str:
    """鉴证台值班核对 9：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对9 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_10() -> str:
    """鉴证台值班核对 10：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对10 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_11() -> str:
    """鉴证台值班核对 11：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对11 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_12() -> str:
    """鉴证台值班核对 12：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对12 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_13() -> str:
    """鉴证台值班核对 13：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对13 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_14() -> str:
    """鉴证台值班核对 14：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对14 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_15() -> str:
    """鉴证台值班核对 15：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对15 total=' + str(s['total']) + ' by=' + str(s['by_status'])

def gem_check_16() -> str:
    """鉴证台值班核对 16：精琢面与邻工序对照。"""
    s = summarize()
    return '精琢面核对16 total=' + str(s['total']) + ' by=' + str(s['by_status'])


def gem_bundle() -> list[str]:
    return [fn() for fn in [gem_check_01, gem_check_02, gem_check_03, gem_check_04, gem_check_05, gem_check_06, gem_check_07, gem_check_08, gem_check_09, gem_check_10, gem_check_11, gem_check_12, gem_check_13, gem_check_14, gem_check_15, gem_check_16]]
