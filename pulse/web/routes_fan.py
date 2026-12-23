"""팬: 아티스트 목록 · 구독(시작 · 연장 · 해지) · 대화방"""
import re

from .. import chat, config
from ..core import DAY, NICK_TOKEN, emit, fmt_date, notify, policy
from ..db import db
from ..enforcement import pay, refund_subscription
from ..errors import ApiError
from ..moderation import mask_bad
from ..security import as_int, as_text, limiter
from ..views import all_idols, get_idol, idol_view, notice_text
from .http import route


def _idol(iid):
    idol = get_idol(int(iid))
    if not idol:
        raise ApiError(404, "존재하지 않는 아티스트입니다.")
    return idol


@route("GET", "/idols")
def idols(ctx):
    u = ctx.need()
    return {"idols": [idol_view(i, u, ctx.t) for i in all_idols()], "now": ctx.t}


@route("GET", r"/idols/(\d+)")
def idol_detail(ctx, iid):
    u = ctx.need("fan")
    return {"idol": idol_view(_idol(iid), u, ctx.t), "now": ctx.t, "policy_text": notice_text()}


# ───────────── 구독 ─────────────
@route("POST", r"/idols/(\d+)/subscribe")
def subscribe(ctx, iid):
    u, idol = ctx.need("fan"), _idol(iid)
    if idol["status"] != "active":
        raise ApiError(403, "정지된 아티스트는 구독할 수 없습니다.")
    if chat.active_sub(u["id"], idol["id"], ctx.t) or chat.next_sub(u["id"], idol["id"], ctx.t):
        raise ApiError(409, "이미 구독 중입니다.")
    days = policy()["sub_days"]
    # 실제 결제를 붙이면: 결제 승인 → 구독 기록. 지금은 시험 결제(돈이 오가지 않음)로 기록한다.
    sid = db.insert("INSERT INTO subscriptions(user_id,idol_id,amount,started_at,expires_at) VALUES (?,?,?,?,?)",
                    u["id"], idol["id"], idol["price"], ctx.t, ctx.t + days * DAY)
    pay(sid, u["id"], idol["id"], idol["price"], ctx.t)
    top = db.val("SELECT COALESCE(MAX(id),0) FROM messages WHERE idol_id=? AND sender='idol'", idol["id"])
    if not chat.room_state(u["id"], idol["id"])["last_read_id"]:
        chat.set_room_state(u["id"], idol["id"], ctx.t, last_read_id=max(0, top - 1))
    notify(u["id"], f"'{idol['name']}' 구독을 시작했어요. ({idol['price']:,}원 / {days}일)", ctx.t, kind="subscription",
           link=f"room:{idol['id']}")
    emit([f"user:{u['id']}"], {"type": "subscribed", "idol_id": idol["id"]})
    return {"subscription_id": sid}


@route("POST", r"/idols/(\d+)/renew")
def renew(ctx, iid):
    """끝나기 7일 전부터 다음 이용권을 미리 산다 (지금 이용권이 끝나는 때부터 시작)"""
    u, idol = ctx.need("fan"), _idol(iid)
    if idol["status"] != "active":
        raise ApiError(403, "정지된 아티스트는 구독할 수 없습니다.")
    cur = chat.active_sub(u["id"], idol["id"], ctx.t)
    if not cur:
        raise ApiError(400, "구독 중일 때만 연장할 수 있어요.")
    if chat.next_sub(u["id"], idol["id"], ctx.t):
        raise ApiError(409, "이미 다음 이용권이 있어요.")
    if cur["expires_at"] - ctx.t > config.RENEW_BEFORE_DAYS * DAY:
        raise ApiError(400, f"끝나기 {config.RENEW_BEFORE_DAYS}일 전부터 연장할 수 있어요.")
    days = policy()["sub_days"]
    sid = db.insert("INSERT INTO subscriptions(user_id,idol_id,amount,started_at,expires_at,renewed_from) "
                    "VALUES (?,?,?,?,?,?)", u["id"], idol["id"], idol["price"], cur["expires_at"],
                    cur["expires_at"] + days * DAY, cur["id"])
    pay(sid, u["id"], idol["id"], idol["price"], ctx.t)
    notify(u["id"], f"'{idol['name']}' 구독을 연장했어요. {fmt_date(cur['expires_at'] + days * DAY)}까지 이용할 수 있어요.",
           ctx.t, kind="subscription", link=f"room:{idol['id']}")
    return {"subscription_id": sid}


@route("POST", r"/idols/(\d+)/unsubscribe")
def unsubscribe(ctx, iid):
    """지금 이용권은 해지(환불 없음), 아직 시작 전인 다음 이용권은 해지하면서 전액 환불"""
    u, idol = ctx.need("fan"), _idol(iid)
    db.run("UPDATE subscriptions SET status='cancelled', ended_at=? WHERE user_id=? AND idol_id=? AND status='active' "
           "AND started_at<=?", ctx.t, u["id"], idol["id"], ctx.t)
    for s in db.all("SELECT * FROM subscriptions WHERE user_id=? AND idol_id=? AND status='active' AND started_at>?",
                    u["id"], idol["id"], ctx.t):
        rid, amount = refund_subscription(s, "이용 시작 전 해지 - 전액 환불", ctx.t)
        notify(u["id"], f"'{idol['name']}' 다음 이용권을 해지해 {amount:,}원을 환불했어요.", ctx.t, kind="refund",
               link=f"refund:{rid}")
    return {}


@route("POST", r"/idols/(\d+)/nickname")
def nickname(ctx, iid):
    u, idol = ctx.need("fan"), _idol(iid)
    nick = mask_bad(as_text(ctx.json().get("nickname"), "닉네임", 1, 10))
    if NICK_TOKEN in nick or re.search(r"[{}<>]", nick):
        raise ApiError(400, "닉네임에 쓸 수 없는 글자가 있어요.")
    db.execute("INSERT INTO fan_profiles(user_id,idol_id,nickname) VALUES (?,?,?) "
               "ON CONFLICT(user_id,idol_id) DO UPDATE SET nickname=excluded.nickname", (u["id"], idol["id"], nick))
    return {}


@route("POST", r"/idols/(\d+)/room")
def room_settings(ctx, iid):
    """대화방 설정: 알림 끄기 · 즐겨찾기 · 목록 위에 고정 (어느 기기에서나 같게)"""
    u, idol = ctx.need("fan"), _idol(iid)
    b = ctx.json()
    vals = {k: 1 if b[k] else 0 for k in ("muted", "favorite", "pinned") if k in b}
    return {"room": chat.set_room_state(u["id"], idol["id"], ctx.t, **vals)}


# ───────────── 대화방 ─────────────
def _viewer(ctx, iid):
    u, idol = ctx.need("fan"), _idol(iid)
    if not chat.any_sub(u["id"], idol["id"]):
        raise ApiError(403, "구독 후 메시지를 볼 수 있습니다.")
    return u, idol


@route("GET", r"/idols/(\d+)/messages")
def messages(ctx, iid):
    u, idol = _viewer(ctx, iid)
    room = chat.fan_room(u, idol, ctx.t)
    args = (idol["id"], u["id"])
    rows, more = chat.page(chat.FAN_VISIBLE, args, ctx.query)
    return {"messages": chat.decorate(rows, u, room["nickname"], idol["name"]), "has_more": more,
            "cursor": chat.cursor_of(chat.FAN_VISIBLE, args), "room": room, "idol": idol_view(idol, u, ctx.t),
            "notice": chat.notice_of(idol, u, room["nickname"]), "now": ctx.t}


@route("GET", r"/idols/(\d+)/search")
def search(ctx, iid):
    u, idol = _viewer(ctx, iid)
    return {"results": chat.search(chat.FAN_VISIBLE, (idol["id"], u["id"]), ctx.query.get("q"),
                                   chat.nickname_of(u, idol["id"]))}


@route("GET", r"/idols/(\d+)/pins")
def pins(ctx, iid):
    u, idol = _viewer(ctx, iid)
    return {"pins": chat.pins_of(u, idol["id"], chat.FAN_VISIBLE, (idol["id"], u["id"]), chat.nickname_of(u, idol["id"]),
                                 idol["name"])}


@route("GET", r"/idols/(\d+)/drawer")
def drawer(ctx, iid):
    u, idol = _viewer(ctx, iid)
    return drawer_items(chat.FAN_VISIBLE, (idol["id"], u["id"]))


def drawer_items(where, args):
    """대화방 서랍: 사진·영상 · 음성 · 이모티콘 · 링크"""
    rows = db.all(f"SELECT m.id, m.kind, m.content, m.media_id, m.emoticon_id, m.created_at, m.sender, md.kind media_kind, "
                  f"md.duration FROM messages m LEFT JOIN media md ON md.id=m.media_id WHERE {where} AND m.deleted=0 "
                  f"AND (m.kind IN ('image','video','voice','emoticon') OR m.content LIKE ?) ORDER BY m.id DESC LIMIT 500",
                  *args, "%http%")
    out = {"media": [], "voice": [], "emoticons": [], "links": []}
    for r in rows:
        if r["kind"] in ("image", "video"):
            out["media"].append({"id": r["id"], "kind": r["kind"], "url": f"/media/{r['media_id']}", "created_at": r["created_at"]})
        elif r["kind"] == "voice":
            out["voice"].append({"id": r["id"], "url": f"/media/{r['media_id']}", "duration": r["duration"],
                                 "created_at": r["created_at"], "sender": r["sender"]})
        elif r["kind"] == "emoticon":
            out["emoticons"].append({"id": r["id"], "url": f"/emo/{r['emoticon_id']}.png", "created_at": r["created_at"]})
        else:
            for link in re.findall(r"https?://[^\s<>\"']+", r["content"]):
                out["links"].append({"id": r["id"], "url": link, "created_at": r["created_at"]})
    return out


@route("POST", r"/idols/(\d+)/reply")
def reply(ctx, iid):
    u, idol = ctx.need("fan"), _idol(iid)
    limiter.hit("send", str(u["id"]))
    return chat.fan_reply(u, idol, ctx.json(), ctx.t)


@route("POST", r"/idols/(\d+)/read")
def read(ctx, iid):
    u, idol = _viewer(ctx, iid)
    return chat.mark_read_fan(u, idol["id"], as_int(ctx.json().get("last_id"), "읽은 위치", 0), ctx.t)
