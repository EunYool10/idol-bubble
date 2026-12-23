"""화면에 보낼 모양으로 바꾸기 (아티스트 · 회원 · 환불)"""
from . import config
from .chat import active_sub, next_sub, room_state, unread_count, nickname_of
from .core import NICK_TOKEN, avatar_url, display, policy
from .db import db
from .enforcement import idol_activity

IDOL_COLS = ("i.id, i.name, i.agency_id, i.price, i.color, i.joined_at, i.status, i.banned_at, i.ban_reason, i.bio, "
             "i.avatar_ver, i.is_demo, i.pinned_message_id, CASE WHEN i.avatar IS NULL THEN 0 ELSE 1 END has_avatar")


def get_idol(idol_id):
    return db.one(f"SELECT {IDOL_COLS} FROM idols i WHERE i.id=?", idol_id)


def all_idols(order="i.status='banned', i.id"):
    return db.all(f"SELECT {IDOL_COLS} FROM idols i ORDER BY {order}")


def subscriber_count(idol_id, t=None):
    return db.val("SELECT COUNT(DISTINCT user_id) FROM subscriptions WHERE idol_id=? AND status='active'", idol_id)


def idol_view(idol, user, t, fan_detail=True):
    """user: 보는 사람 (팬이면 구독·방 상태 포함, None 이면 관리자/아티스트 본인 화면)"""
    ag = db.one("SELECT id, name, status FROM agencies WHERE id=?", idol["agency_id"]) if idol["agency_id"] else None
    d = {"id": idol["id"], "name": idol["name"], "price": idol["price"], "color": idol["color"],
         "status": idol["status"], "ban_reason": idol["ban_reason"], "banned_at": idol["banned_at"],
         "joined_at": idol["joined_at"], "bio": idol["bio"] or "", "avatar": avatar_url("idol", idol),
         "agency": dict(ag) if ag else None, "subscribers": subscriber_count(idol["id"]),
         "is_demo": bool(idol.get("is_demo"))}
    if idol["status"] == "active":
        d["activity"] = idol_activity(idol, t)
    fan = user if user and user["role"] == "fan" else None
    sub = None
    if fan:
        sub = db.one("SELECT * FROM subscriptions WHERE user_id=? AND idol_id=? ORDER BY started_at DESC, id DESC LIMIT 1",
                     fan["id"], idol["id"])
        cur = active_sub(fan["id"], idol["id"], t)
        d["subscription"] = dict(cur or sub) if (cur or sub) else None
        d["subscribed"] = bool(cur)
        if fan_detail and sub:
            st = room_state(fan["id"], idol["id"])
            d["room"] = {"unread": unread_count(fan["id"], idol["id"]), "muted": bool(st["muted"]),
                         "favorite": bool(st["favorite"]), "pinned": bool(st["pinned"]),
                         "nickname": nickname_of(fan, idol["id"]),
                         "next_sub": bool(next_sub(fan["id"], idol["id"], t))}
    last = db.one("SELECT id, kind, content, created_at, deleted FROM messages WHERE idol_id=? AND sender='idol' "
                  "AND deleted=0 ORDER BY id DESC LIMIT 1", idol["id"])
    if last:
        content = None
        if sub or user is None or user["role"] != "fan":
            content = {"emoticon": "이모티콘", "image": "사진", "video": "영상", "voice": "음성 메시지"}.get(last["kind"]) \
                or last["content"]
            if fan:
                content = content.replace(NICK_TOKEN, d.get("room", {}).get("nickname") or display(fan))
        d["last_message"] = {"id": last["id"], "created_at": last["created_at"], "content": content}
    else:
        d["last_message"] = None
    return d


def notice_text(p=None):
    p = p or policy()
    return f"{p['window_days']}일 동안 {p['min_chars']}자 미만이면 구독료 전액 환불"


def refund_detail(r):
    """환불 한 건의 자세한 내용: 구독 기간 · 결제 상태 · 환불 상태 · 정지 사유 · 연대 정지"""
    sub = db.one("SELECT * FROM subscriptions WHERE id=?", r["subscription_id"])
    pay = db.one("SELECT * FROM payments WHERE id=?", r["payment_id"]) if r.get("payment_id") else None
    sanction = db.one("SELECT * FROM sanctions WHERE id=?", r["sanction_id"]) if r.get("sanction_id") else None
    parent = db.one("SELECT * FROM sanctions WHERE id=?", sanction["parent_id"]) if sanction and sanction.get("parent_id") else None
    idol = db.one("SELECT name FROM idols WHERE id=?", r["idol_id"])
    return {"id": r["id"], "amount": r["amount"], "reason": r["reason"], "created_at": r["created_at"],
            "status": r.get("status") or "completed", "completed_at": r.get("completed_at") or r["created_at"],
            "idol_name": idol["name"] if idol else "",
            "subscription": {"id": sub["id"], "started_at": sub["started_at"], "expires_at": sub["expires_at"],
                             "ended_at": sub["ended_at"], "status": sub["status"]} if sub else None,
            "payment": {"id": pay["id"], "amount": pay["amount"], "method": pay["method"], "status": pay["status"],
                        "paid_at": pay["paid_at"], "refunded_amount": pay["refunded_amount"]} if pay else None,
            "sanction": {"kind": sanction["kind"], "reason": sanction["reason"], "created_at": sanction["created_at"],
                         "target_name": sanction["target_name"]} if sanction else None,
            "cascade": {"target_name": parent["target_name"], "reason": parent["reason"]} if parent else None,
            "payment_mode": config.PAYMENT_MODE}
