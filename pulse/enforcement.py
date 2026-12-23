"""잠수 방지 정책 — 아티스트가 최근 N일 동안 M자 이상 쓰지 않으면
  -> 아티스트 영구 정지 + 구독자 전액 환불
  -> 소속사가 있으면 소속사 + 소속 아티스트 전원 정지 + 전원 환불
정책 자체는 그대로 두고, 결제/환불 기록 · 정지 기록 · 사전 경고 · 만료 알림을 더했다.
"""
import time

from . import config
from .core import DAY, audit, emit, fmt_date, notify, now, policy
from .db import db, LOCK


# ───────────── 활동량 ─────────────
def idol_activity(idol, t):
    p = policy()
    window, need = p["window_days"] * DAY, p["min_chars"]
    rows = db.all("SELECT char_count, created_at FROM messages WHERE idol_id=? AND sender='idol' "
                  "AND created_at>? AND char_count>0 ORDER BY created_at DESC", idol["id"], t - window)
    total = sum(r["char_count"] for r in rows)
    grace_end = idol["joined_at"] + window
    deadline = grace_end
    if total >= need:
        acc = 0
        for r in rows:
            acc += r["char_count"]
            if acc >= need:
                deadline = max(grace_end, r["created_at"] + window)
                break
    # 가장 오래된 글이 기간 밖으로 빠지는 때 (그때 글자 수가 줄어든다)
    next_drop = None
    if rows:
        oldest = rows[-1]
        next_drop = {"at": oldest["created_at"] + window, "chars": oldest["char_count"]}
    return {"chars_7d": total, "min_chars": need, "window_days": p["window_days"], "deadline": deadline,
            "in_grace": t < grace_end, "need": max(0, need - total), "next_drop": next_drop,
            "risk": risk_level(total, need, deadline, t)}


def risk_level(total, need, deadline, t):
    if total >= need:
        return "safe"
    left = deadline - t
    return "danger" if left < 24 * 3600 else "warning" if left < 48 * 3600 else "short"


# ───────────── 결제 · 환불 ─────────────
def pay(sub_id, user_id, idol_id, amount, t):
    """시험 결제 기록. 실제 결제 대행사를 붙이면 여기서 승인 결과를 받아 status 를 정한다."""
    return db.insert("INSERT INTO payments(subscription_id,user_id,idol_id,amount,method,status,paid_at,updated_at) "
                     "VALUES (?,?,?,?,?,?,?,?)", sub_id, user_id, idol_id, amount, config.PAYMENT_MODE, "paid", t, t)


def refund_subscription(s, reason, t, sanction_id=None):
    """구독 하나를 전액 환불: 구독 상태 · 결제 상태 · 환불 기록을 함께 바꾼다"""
    db.run("UPDATE subscriptions SET status='refunded', ended_at=? WHERE id=?", t, s["id"])
    pay_row = db.one("SELECT * FROM payments WHERE subscription_id=? ORDER BY id LIMIT 1", s["id"])
    amount = s["amount"]
    if pay_row:
        amount = max(0, pay_row["amount"] - pay_row["refunded_amount"])
        db.run("UPDATE payments SET status='refunded', refunded_amount=amount, updated_at=? WHERE id=?", t, pay_row["id"])
    rid = db.insert("INSERT INTO refunds(subscription_id,user_id,idol_id,amount,reason,created_at,payment_id,sanction_id,"
                    "status,completed_at) VALUES (?,?,?,?,?,?,?,?,?,?)", s["id"], s["user_id"], s["idol_id"], amount,
                    reason, t, pay_row["id"] if pay_row else None, sanction_id, "completed", t)
    return rid, amount


# ───────────── 정지 ─────────────
def _sanction(target_type, target, kind, reason, t, actor=None, parent_id=None):
    return db.insert("INSERT INTO sanctions(target_type,target_id,target_name,kind,reason,created_at,actor_id,parent_id) "
                     "VALUES (?,?,?,?,?,?,?,?)", target_type, target["id"], target["name"], kind, reason, t,
                     actor["id"] if actor else None, parent_id)


def ban_idols(targets, reasons, t, kind="auto", actor=None, parent_id=None, kinds=None):
    """아티스트들을 정지하고 이용 중인 구독(다음 이용권 포함)을 모두 전액 환불"""
    for target in targets:
        reason = reasons[target["id"]]
        k = (kinds or {}).get(target["id"], kind)
        sid = _sanction("idol", target, k, reason, t, actor, parent_id)
        db.run("UPDATE idols SET status='banned', banned_at=?, ban_reason=? WHERE id=?", t, reason, target["id"])
        db.run("DELETE FROM auth_sessions WHERE user_id IN (SELECT id FROM users WHERE idol_id=?)", target["id"])
        subs = db.all("SELECT * FROM subscriptions WHERE idol_id=? AND status='active' AND expires_at>?", target["id"], t)
        total = 0
        refunded_users = {}
        for s in subs:
            rid, amount = refund_subscription(s, reason, t, sid)
            total += amount
            refunded_users.setdefault(s["user_id"], [0, rid])[0] += amount
        for uid, (amount, rid) in refunded_users.items():
            notify(uid, f"'{target['name']}' 계정이 정지되어 구독료 {amount:,}원이 전액 환불되었습니다.", t,
                   kind="refund", link=f"refund:{rid}")
        db.run("UPDATE sanctions SET refund_count=?, refund_amount=? WHERE id=?", len(subs), total, sid)
        audit(f"[정지] {target['name']} - {reason} / 구독자 {len(refunded_users)}명 환불 {total:,}원", t, actor=actor,
              action="idol_ban", target_type="idol", target_id=target["id"])
        emit([f"room:{target['id']}", f"feed:{target['id']}"], {"type": "room", "idol_id": target["id"], "banned": True})


def ban_agency(agency_id, reason, t, cause_idol=None, cause_reason=None, actor=None):
    agency = db.one("SELECT * FROM agencies WHERE id=?", agency_id)
    kind = "manual" if actor else "cascade"
    parent = _sanction("agency", agency, kind, reason, t, actor)
    db.run("UPDATE agencies SET status='banned', banned_at=?, ban_reason=? WHERE id=?", t, reason, agency_id)
    audit(f"[소속사 정지] {agency['name']} - {reason}", t, actor=actor, action="agency_ban",
          target_type="agency", target_id=agency_id)
    targets = db.all("SELECT * FROM idols WHERE agency_id=? AND status='active'", agency_id)
    cause_id = cause_idol["id"] if cause_idol else None
    ban_idols(targets, {i["id"]: (cause_reason if i["id"] == cause_id else reason) for i in targets}, t,
              kind=kind, actor=actor, parent_id=parent, kinds={cause_id: "auto"} if cause_id else None)


def inactive_reason():
    p = policy()
    return f"최근 {p['window_days']}일간 활동 기준({p['min_chars']}자) 미달 - 영구 정지"


def punish_inactive(idol, t):
    own = inactive_reason()
    if idol["agency_id"]:
        ban_agency(idol["agency_id"], f"소속 아티스트 '{idol['name']}' 활동 기준 미달로 소속사 전체 영구 정지",
                   t, cause_idol=idol, cause_reason=own)
    else:
        ban_idols([idol], {idol["id"]: own}, t)


def lift_ban(idol, t, actor, reason):
    """이의제기를 받아들이거나 관리자가 정지를 풀 때. 이미 한 환불은 되돌리지 않는다.
    다시 활동을 시작한 날부터 정책 기간만큼 새로 유예한다."""
    db.run("UPDATE idols SET status='active', banned_at=NULL, ban_reason=NULL, joined_at=? WHERE id=?", t, idol["id"])
    db.run("UPDATE sanctions SET lifted_at=?, lifted_by=?, lift_reason=? WHERE target_type='idol' AND target_id=? "
           "AND lifted_at IS NULL", t, actor["id"], reason, idol["id"])
    audit(f"[정지 해제] {idol['name']} - {reason}", t, actor=actor, action="idol_unban", target_type="idol",
          target_id=idol["id"])
    for u in db.all("SELECT id FROM users WHERE role='idol' AND idol_id=?", idol["id"]):
        notify(u["id"], f"정지가 풀렸어요. {fmt_date(t)}부터 다시 활동할 수 있어요.", t, kind="sanction")
    emit([f"room:{idol['id']}", f"feed:{idol['id']}"], {"type": "room", "idol_id": idol["id"]})


# ───────────── 정기 검사 ─────────────
_last = {"enforce": 0.0, "housekeep": 0.0}


def enforce(force=False):
    """기준 미달 아티스트 정지, 만료 처리, 사전 경고. 요청마다 부르되 10초에 한 번만 실제로 검사."""
    with LOCK:
        real = time.time()
        if not force and real - _last["enforce"] < 10:
            return []
        _last["enforce"] = real
        t = now()
        punished = []
        for idol in db.all("SELECT * FROM idols WHERE status='active' ORDER BY id"):
            if db.val("SELECT status FROM idols WHERE id=?", idol["id"]) != "active":
                continue
            act = idol_activity(idol, t)
            if not act["in_grace"] and act["chars_7d"] < act["min_chars"]:
                punish_inactive(idol, t)
                punished.append(idol["name"])
            elif act["chars_7d"] < act["min_chars"]:
                warn_idol(idol, act, t)
        expire_subscriptions(t)
        if real - _last["housekeep"] > 600 or force:
            _last["housekeep"] = real
            housekeep(t)
        db.commit()
        from .events import flush
        flush()
        return punished


def warn_idol(idol, act, t):
    """정지 48시간 · 24시간 전 아티스트에게 미리 알림 (마감 시각마다 한 번씩)"""
    left = act["deadline"] - t
    acc = db.one("SELECT id FROM users WHERE role='idol' AND idol_id=?", idol["id"])
    if not acc:
        return
    due = [h for h in config.WARN_HOURS if left < h * 3600]
    if due:
        hours = min(due)               # 가장 가까운 단계 하나만 (48시간 → 24시간 순서로 한 번씩)
        notify(acc["id"], f"{fmt_date(act['deadline'])}까지 {act['need']}자를 더 쓰지 않으면 계정이 정지되고 구독료가 "
                          f"모두 환불돼요.", t, kind="warning", dedupe=f"warn{hours}:{int(act['deadline'])}")


def expire_subscriptions(t):
    for s in db.all("SELECT s.*, i.name idol_name FROM subscriptions s JOIN idols i ON i.id=s.idol_id "
                    "WHERE s.status='active' AND s.expires_at<=?", t):
        db.run("UPDATE subscriptions SET status='expired', ended_at=expires_at WHERE id=?", s["id"])
    # 만료 알림: 다음 이용권이 없는 구독만, 가장 가까운 단계 하나만 (3일 전 → 1일 전)
    rows = db.all("SELECT s.*, i.name idol_name FROM subscriptions s JOIN idols i ON i.id=s.idol_id "
                  "WHERE s.status='active' AND s.started_at<=? AND s.expires_at>? AND s.expires_at<=? "
                  "AND NOT EXISTS (SELECT 1 FROM subscriptions n WHERE n.renewed_from=s.id AND n.status='active')",
                  t, t, t + max(config.EXPIRY_NOTICE_DAYS) * DAY)
    for s in rows:
        days = min(d for d in config.EXPIRY_NOTICE_DAYS if s["expires_at"] - t <= d * DAY)
        notify(s["user_id"], f"'{s['idol_name']}' 구독이 {fmt_date(s['expires_at'])}에 끝나요.", t,
               kind="expiry", link=f"room:{s['idol_id']}", dedupe=f"exp{days}:{s['id']}")


def housekeep(t):
    from . import security
    security.purge_sessions()
    # 메시지에 쓰이지 않은 첨부는 하루 뒤 지운다
    db.run("DELETE FROM media WHERE created_at<? AND id NOT IN (SELECT media_id FROM messages WHERE media_id IS NOT NULL)",
           time.time() - DAY)
    if config.DEMO_ENABLED:
        from . import demo
        demo.cleanup(t)


def enforcer_loop():
    while True:
        try:
            enforce(force=True)
        except Exception as e:  # noqa
            db.rollback()
            print("enforce error:", repr(e))
        time.sleep(30)
