"""아티스트 화면 · 메시지 공통(고치기 · 지우기 · 반응 · 고정) · 첨부 올리기 · 이모티콘"""
import base64
import re

from .. import chat, config, media
from ..core import fmt_date
from ..db import db
from ..errors import ApiError
from ..moderation import mask_bad
from ..security import as_int, limiter
from ..views import get_idol, idol_view
from .http import route
from .routes_fan import drawer_items


def _me_idol(ctx, allow_banned=False):
    u = ctx.need("idol")
    idol = get_idol(u["idol_id"])
    if not idol or (idol["status"] != "active" and not allow_banned):
        raise ApiError(403, "정지된 아티스트 계정입니다.", "idol_banned")
    return u, idol


def _meta(u, idol, t):
    fans_today = db.val("SELECT COUNT(DISTINCT user_id) FROM messages WHERE idol_id=? AND sender='fan' AND created_at>?",
                        idol["id"], t - 86400)
    replies_today = db.val("SELECT COUNT(*) FROM messages WHERE idol_id=? AND sender='fan' AND created_at>?",
                           idol["id"], t - 86400)
    st = chat.room_state(u["id"], idol["id"])
    unread = db.val("SELECT COUNT(*) FROM messages WHERE idol_id=? AND sender='fan' AND deleted=0 AND id>?",
                    idol["id"], st["last_read_id"])
    return {"idol": idol_view(idol, None, t), "fans_today": fans_today, "replies_today": replies_today,
            "unread_replies": unread, "last_read_id": st["last_read_id"], "nick_token": chat.NICK_TOKEN,
            "media_kinds": list(config.IDOL_MEDIA_KINDS), "now": t}


@route("GET", "/idol/home")
def home(ctx):
    u, idol = _me_idol(ctx)
    args = (idol["id"],)
    rows, more = chat.page(chat.IDOL_VISIBLE, args, ctx.query)
    msgs = chat.decorate(rows, u, None, idol["name"])
    own = [m["id"] for m in msgs if m["sender"] == "idol" and m["kind"] != "deleted"]
    return {**_meta(u, idol, ctx.t), "messages": msgs, "has_more": more,
            "cursor": chat.cursor_of(chat.IDOL_VISIBLE, args), "unread_counts": chat.read_counts(idol["id"], own),
            "notice": chat.notice_of(idol, u)}


@route("GET", "/idol/messages")
def idol_messages(ctx):
    return home(ctx)


@route("GET", "/idol/search")
def idol_search(ctx):
    u, idol = _me_idol(ctx)
    return {"results": chat.search(chat.IDOL_VISIBLE, (idol["id"],), ctx.query.get("q"))}


@route("GET", "/idol/drawer")
def idol_drawer(ctx):
    u, idol = _me_idol(ctx)
    return drawer_items(chat.IDOL_VISIBLE, (idol["id"],))


@route("POST", "/idol/post")
def post(ctx):
    u, idol = _me_idol(ctx)
    limiter.hit("send", str(u["id"]))
    return chat.idol_post(u, idol, ctx.json(), ctx.t)


@route("POST", "/idol/read")
def idol_read(ctx):
    u, idol = _me_idol(ctx)
    return chat.mark_read_idol(u, idol["id"], as_int(ctx.json().get("last_id"), "읽은 위치", 0), ctx.t)


@route("POST", "/idol/notice")
def notice(ctx):
    u, idol = _me_idol(ctx)
    mid = ctx.json().get("message_id")
    return chat.set_notice(idol, as_int(mid, "메시지") if mid else None)


@route("GET", "/idol/status", appeal_ok=True)
def status(ctx):
    """정지된 아티스트: 정지 사유 · 날짜 · 환불된 구독자 수 · 이의제기 상태"""
    u, idol = _me_idol(ctx, allow_banned=True)
    s = db.one("SELECT * FROM sanctions WHERE target_type='idol' AND target_id=? ORDER BY id DESC LIMIT 1", idol["id"])
    parent = db.one("SELECT * FROM sanctions WHERE id=?", s["parent_id"]) if s and s.get("parent_id") else None
    return {"idol": {"id": idol["id"], "name": idol["name"], "status": idol["status"], "ban_reason": idol["ban_reason"],
                     "banned_at": idol["banned_at"]},
            "sanction": s, "cascade": parent,
            "appeals": db.all("SELECT id, message, status, admin_note, created_at, decided_at FROM appeals "
                              "WHERE user_id=? ORDER BY id DESC", u["id"])}


# ───────────── 메시지 공통 ─────────────
@route("POST", r"/messages/(\d+)/edit")
def edit(ctx, mid):
    u = ctx.need()
    return chat.edit_message(u, int(mid), ctx.json(), ctx.t)


@route("POST", r"/messages/(\d+)/delete")
def delete(ctx, mid):
    u = ctx.need()
    return chat.delete_message(u, int(mid))


@route("POST", r"/messages/(\d+)/react")
def react(ctx, mid):
    u = ctx.need()
    kind = ctx.json().get("kind")
    return chat.react(u, int(mid), kind if isinstance(kind, str) else None, ctx.t)


@route("POST", r"/messages/(\d+)/pin")
def pin(ctx, mid):
    u = ctx.need()
    return chat.toggle_pin(u, int(mid), ctx.t)


# ───────────── 첨부 올리기 (본문 = 파일 그대로) ─────────────
@route("POST", "/media", raw=True)
def upload(ctx):
    u = ctx.need()
    if u["role"] not in ("fan", "idol"):
        raise ApiError(403, "권한이 없습니다.")
    kind = ctx.query.get("kind", "")
    allowed = config.IDOL_MEDIA_KINDS if u["role"] == "idol" else config.FAN_MEDIA_KINDS
    if kind not in allowed:
        raise ApiError(403, "보낼 수 없는 첨부 종류예요.")
    if u["role"] == "fan":
        from ..chat import check_muted
        check_muted(u, ctx.t)
    limiter.hit("upload", str(u["id"]))
    data = ctx.h.read_body(config.MEDIA_LIMITS[kind]["bytes"] + 1)
    return {"media": media.store(u, kind, data, ctx.h.headers.get("Content-Type"), ctx.query.get("duration"))}


# ───────────── 이모티콘 (팬/아티스트 공용) ─────────────
@route("GET", "/emoticons")
def emoticons(ctx):
    u = ctx.need()
    rows = db.all("SELECT id,name,created_at FROM emoticons WHERE user_id=? AND deleted=0 ORDER BY id DESC", u["id"])
    return {"emoticons": [{**r, "url": f"/emo/{r['id']}.png"} for r in rows]}


@route("POST", "/emoticons")
def add_emoticon(ctx):
    u, b = ctx.need(), ctx.json()
    name = mask_bad(((b.get("name") if isinstance(b.get("name"), str) else "") or "").strip()[:20]) or "이모티콘"
    m = re.fullmatch(r"data:image/png;base64,([A-Za-z0-9+/=]+)", b.get("image") or "")
    if not m:
        raise ApiError(400, "이미지 형식이 올바르지 않습니다.")
    img = base64.b64decode(m.group(1))
    if len(img) > 1_500_000 or not img.startswith(b"\x89PNG"):
        raise ApiError(400, "이미지가 너무 크거나 PNG가 아닙니다.")
    if db.val("SELECT COUNT(*) FROM emoticons WHERE user_id=? AND deleted=0", u["id"]) >= config.EMOTICON_MAX:
        raise ApiError(400, f"이모티콘은 최대 {config.EMOTICON_MAX}개까지 만들 수 있어요.")
    eid = db.insert("INSERT INTO emoticons(user_id,name,image,created_at) VALUES (?,?,?,?)", u["id"], name, img, ctx.t)
    return {"id": eid, "url": f"/emo/{eid}.png"}


@route("POST", r"/emoticons/(\d+)/delete")
def delete_emoticon(ctx, eid):
    u = ctx.need()
    db.run("UPDATE emoticons SET deleted=1 WHERE id=? AND user_id=?", int(eid), u["id"])
    return {}


__all__ = ["fmt_date"]
