"""대화 — 1:1 처럼 보이는 아티스트 메시지와 팬 답장

보이는 범위
- 팬: 그 아티스트의 메시지 전체 + 내가 보낸 답장 + 나에게 온 시스템 안내 (구독한 적이 있어야 함)
- 아티스트: 자기 메시지 + 모든 팬의 답장 (시스템 안내는 안 보임)
다른 팬의 답장은 절대 다른 팬에게 보이지 않는다. 그래서 아티스트는 팬 답장을 인용할 수 없다.
"""
import re

from . import config
from .core import (DAY, NICK_TOKEN, audit, bump, count_chars, display, emit, fmt_time, next_rev, notify)
from .db import db
from .errors import ApiError
from .moderation import has_bad, mask_bad
from .security import as_int, as_text

REACTIONS = ("heart", "like", "check", "laugh", "wow", "sad")
PAGE = 60
FAN_VISIBLE = "m.idol_id=? AND (m.sender='idol' OR (m.sender IN ('fan','system') AND m.user_id=?))"
IDOL_VISIBLE = "m.idol_id=? AND m.sender<>'system'"
MSG_COLS = ("m.*, COALESCE(fp.nickname, us.display_name, us.username) fan_name, "
            "CASE WHEN us.avatar IS NULL THEN 0 ELSE 1 END fan_has_avatar, us.avatar_ver fan_avatar_ver, "
            "md.kind media_kind, md.mime media_mime, md.duration media_duration")
MSG_FROM = ("FROM messages m LEFT JOIN users us ON us.id=m.user_id "
            "LEFT JOIN fan_profiles fp ON fp.user_id=m.user_id AND fp.idol_id=m.idol_id "
            "LEFT JOIN media md ON md.id=m.media_id")


# ───────────── 구독 · 팬 방 상태 ─────────────
def any_sub(user_id, idol_id):
    return bool(db.val("SELECT 1 FROM subscriptions WHERE user_id=? AND idol_id=?", user_id, idol_id))


def active_sub(user_id, idol_id, t):
    return db.one("SELECT * FROM subscriptions WHERE user_id=? AND idol_id=? AND status='active' AND started_at<=? "
                  "AND expires_at>? ORDER BY expires_at DESC LIMIT 1", user_id, idol_id, t, t)


def next_sub(user_id, idol_id, t):
    """미리 사 둔 다음 이용권"""
    return db.one("SELECT * FROM subscriptions WHERE user_id=? AND idol_id=? AND status='active' AND started_at>? "
                  "ORDER BY started_at LIMIT 1", user_id, idol_id, t)


def room_state(user_id, idol_id):
    r = db.one("SELECT * FROM room_state WHERE user_id=? AND idol_id=?", user_id, idol_id)
    return r or {"last_read_id": 0, "muted": 0, "favorite": 0, "pinned": 0}


def set_room_state(user_id, idol_id, t, **kv):
    cur = room_state(user_id, idol_id)
    vals = {k: kv.get(k, cur[k]) for k in ("last_read_id", "muted", "favorite", "pinned")}
    db.execute("INSERT INTO room_state(user_id,idol_id,last_read_id,muted,favorite,pinned,updated_at) VALUES (?,?,?,?,?,?,?) "
               "ON CONFLICT(user_id,idol_id) DO UPDATE SET last_read_id=excluded.last_read_id, muted=excluded.muted, "
               "favorite=excluded.favorite, pinned=excluded.pinned, updated_at=excluded.updated_at",
               (user_id, idol_id, vals["last_read_id"], vals["muted"], vals["favorite"], vals["pinned"], t))
    return vals


def nickname_of(u, idol_id):
    prof = db.one("SELECT nickname FROM fan_profiles WHERE user_id=? AND idol_id=?", u["id"], idol_id)
    return prof["nickname"] if prof else display(u)


def idol_account(idol_id):
    return db.one("SELECT * FROM users WHERE role='idol' AND idol_id=?", idol_id)


def fan_room(u, idol, t):
    """팬 상태: 아티스트별 닉네임, 구독 N일째, 답장 글자 수 한도(구독일수에 따라 증가), 남은 답장 수, 읽음"""
    first = db.val("SELECT MIN(started_at) FROM subscriptions WHERE user_id=? AND idol_id=?", u["id"], idol["id"])
    days = int((t - first) // DAY) + 1 if first else 0
    last_idol = db.val("SELECT MAX(created_at) FROM messages WHERE idol_id=? AND sender='idol'", idol["id"])
    used = db.val("SELECT COUNT(*) FROM messages WHERE idol_id=? AND sender='fan' AND user_id=? AND created_at>?",
                  idol["id"], u["id"], last_idol or 0)
    st = room_state(u["id"], idol["id"])
    acc = idol_account(idol["id"])
    idol_read = room_state(acc["id"], idol["id"])["last_read_id"] if acc else 0
    sub, nxt = active_sub(u["id"], idol["id"], t), next_sub(u["id"], idol["id"], t)
    return {"nickname": nickname_of(u, idol["id"]), "day_count": max(days, 0),
            "reply_limit": min(config.REPLY_BASE + (days - 1) * config.REPLY_STEP, config.REPLY_MAX) if days > 0 else config.REPLY_BASE,
            "replies_left": max(0, config.REPLIES_PER_MSG - used) if last_idol else 0,
            "replies_per_msg": config.REPLIES_PER_MSG,
            "muted_until": u["muted_until"] if u.get("muted_until") and u["muted_until"] > t else None,
            "last_read_id": st["last_read_id"], "idol_read_upto": idol_read,
            "notify_muted": bool(st["muted"]), "favorite": bool(st["favorite"]), "pinned": bool(st["pinned"]),
            "expires_at": sub["expires_at"] if sub else None,
            "next_sub": {"id": nxt["id"], "started_at": nxt["started_at"], "expires_at": nxt["expires_at"]} if nxt else None,
            "can_renew": bool(sub and not nxt and idol["status"] == "active"
                              and sub["expires_at"] - t <= config.RENEW_BEFORE_DAYS * DAY),
            "media_kinds": list(config.FAN_MEDIA_KINDS)}


def unread_count(user_id, idol_id):
    last = room_state(user_id, idol_id)["last_read_id"]
    return db.val("SELECT COUNT(*) FROM messages WHERE idol_id=? AND sender='idol' AND deleted=0 AND id>?", idol_id, last)


# ───────────── 메시지 모양 ─────────────
def preview_of(r):
    if r.get("deleted"):
        return "삭제된 메시지"
    return {"emoticon": "이모티콘", "image": "사진", "video": "영상", "voice": "음성 메시지"}.get(r["kind"]) or r["content"]


def msg_view(r, nickname=None):
    content = r["content"].replace(NICK_TOKEN, nickname) if nickname and r["sender"] == "idol" else r["content"]
    deleted = bool(r["deleted"])
    media = None
    if r.get("media_id") and not deleted:
        media = {"id": r["media_id"], "url": f"/media/{r['media_id']}", "kind": r.get("media_kind"),
                 "mime": r.get("media_mime"), "duration": r.get("media_duration")}
    return {"id": r["id"], "sender": r["sender"], "kind": "deleted" if deleted else r["kind"],
            "content": "" if deleted else content, "edited": bool(r.get("edited_at")) and not deleted,
            "emoticon": f"/emo/{r['emoticon_id']}.png" if r.get("emoticon_id") and not deleted else None,
            "media": media, "created_at": r["created_at"], "user_id": r["user_id"], "rev": r.get("rev") or 0,
            "auto": bool(r.get("auto")), "removed_by_admin": deleted and r.get("deleted_by") == "admin",
            "fan_name": r.get("fan_name") if r["sender"] == "fan" else None,
            "fan_avatar": (f"/img/user/{r['user_id']}?v={r['fan_avatar_ver']}"
                           if r["sender"] == "fan" and r.get("fan_has_avatar") else None),
            "reply_to": r.get("reply_to"), "client_id": r.get("client_id")}


def decorate(rows, viewer, nickname=None, idol_name=""):
    """메시지 목록에 인용한 메시지 · 반응 · 내가 고정한 표시를 붙인다 (한 번에 조회)"""
    views = [msg_view(r, nickname) for r in rows]
    ids = [v["id"] for v in views]
    if not ids:
        return views
    q = ",".join("?" * len(ids))
    counts, mine = {}, {}
    for r in db.all(f"SELECT message_id, kind, user_id FROM reactions WHERE message_id IN ({q})", *ids):
        counts.setdefault(r["message_id"], {}).setdefault(r["kind"], 0)
        counts[r["message_id"]][r["kind"]] += 1
        if r["user_id"] == viewer["id"]:
            mine[r["message_id"]] = r["kind"]
    pins = {r["message_id"] for r in db.all(f"SELECT message_id FROM pins WHERE user_id=? AND message_id IN ({q})",
                                             viewer["id"], *ids)}
    reply_ids = sorted({v["reply_to"] for v in views if v["reply_to"]})
    targets = {}
    if reply_ids:
        rq = ",".join("?" * len(reply_ids))
        for r in db.all(f"SELECT m.id, m.sender, m.kind, m.content, m.deleted, m.user_id, "
                        f"COALESCE(fp.nickname, us.display_name, us.username) fan_name FROM messages m "
                        f"LEFT JOIN users us ON us.id=m.user_id "
                        f"LEFT JOIN fan_profiles fp ON fp.user_id=m.user_id AND fp.idol_id=m.idol_id "
                        f"WHERE m.id IN ({rq})", *reply_ids):
            text = preview_of(r)
            if nickname and r["sender"] == "idol" and not r["deleted"]:
                text = text.replace(NICK_TOKEN, nickname)
            targets[r["id"]] = {"id": r["id"], "sender": r["sender"], "preview": text[:80],
                                "name": idol_name if r["sender"] == "idol" else (r["fan_name"] or "팬")}
    for v in views:
        v["reactions"] = counts.get(v["id"], {})
        v["my_reaction"] = mine.get(v["id"])
        v["pinned"] = v["id"] in pins
        v["reply"] = targets.get(v["reply_to"]) if v["reply_to"] else None
    return views


def page(where, args, q):
    """since(rev 이후 바뀐 것) / before(이전 페이지) / around(검색 결과 주변) / 기본(최근)"""
    base = f"SELECT {MSG_COLS} {MSG_FROM} WHERE {where}"
    if q.get("since") is not None:
        rows = db.all(base + " AND m.rev>? ORDER BY m.id", *args, as_int(q["since"], "since", 0))
        return rows, None
    if q.get("before"):
        rows = db.all(base + " AND m.id<? ORDER BY m.id DESC LIMIT ?", *args, as_int(q["before"], "before", 0), PAGE + 1)
        more = len(rows) > PAGE
        return list(reversed(rows[:PAGE])), more
    if q.get("around"):
        mid = as_int(q["around"], "around", 0)
        older = db.all(base + " AND m.id<? ORDER BY m.id DESC LIMIT ?", *args, mid, PAGE // 2 + 1)
        newer = db.all(base + " AND m.id>=? ORDER BY m.id LIMIT ?", *args, mid, PAGE // 2)
        more = len(older) > PAGE // 2
        return list(reversed(older[:PAGE // 2])) + newer, more
    rows = db.all(base + " ORDER BY m.id DESC LIMIT ?", *args, PAGE + 1)
    more = len(rows) > PAGE
    return list(reversed(rows[:PAGE])), more


def cursor_of(where, args):
    return db.val(f"SELECT COALESCE(MAX(m.rev),0) FROM messages m WHERE {where}", *args) or 0


def search(where, args, text, nickname=None):
    text = as_text(text, "검색어", 1, 50).lower()
    rows = db.all(f"SELECT m.id, m.sender, m.content, m.created_at FROM messages m WHERE {where} AND m.kind='text' "
                  f"AND m.deleted=0 ORDER BY m.id DESC LIMIT 5000", *args)
    out = []
    for r in rows:
        content = r["content"].replace(NICK_TOKEN, nickname) if nickname and r["sender"] == "idol" else r["content"]
        k = content.lower().find(text)
        if k >= 0:
            a = max(0, k - 18)
            out.append({"id": r["id"], "sender": r["sender"], "created_at": r["created_at"],
                        "snippet": ("…" if a else "") + content[a:k + len(text) + 40]})
            if len(out) >= 100:
                break
    return out


# ───────────── 보내기 ─────────────
def check_muted(u, t):
    if u.get("muted_until") and u["muted_until"] > t:
        raise ApiError(403, f"욕설 사용으로 채팅이 제한된 상태예요. {fmt_time(u['muted_until'])}에 해제돼요.", "muted")


def profanity_strike(u, idol_id, t):
    """욕설 1회 기록 + 시스템 봇 안내. 기준 초과 시 5시간 채팅 제한. 반환: 이번 기간 누적 횟수"""
    db.execute("INSERT INTO profanity_log(user_id,idol_id,created_at) VALUES (?,?,?)", (u["id"], idol_id, t))
    since = max(t - config.PROFANITY_WINDOW_H * 3600, u.get("muted_until") or 0)   # 제한이 풀린 뒤부터 다시 셈
    n = db.val("SELECT COUNT(*) FROM profanity_log WHERE user_id=? AND created_at>?", u["id"], since)
    if n >= config.PROFANITY_LIMIT:
        until = t + config.MUTE_HOURS * 3600
        db.run("UPDATE users SET muted_until=? WHERE id=?", until, u["id"])
        text = (f"[시스템] 욕설을 {n}회 사용했습니다. 운영정책에 따라 {config.MUTE_HOURS}시간 동안 채팅이 제한됩니다. "
                f"({fmt_time(until)}에 해제)")
        audit(f"[채팅 제한] {display(u)} - 욕설 {n}회, {config.MUTE_HOURS}시간", t, action="mute",
              target_type="user", target_id=u["id"])
    else:
        text = (f"[시스템] 욕설을 {n}회 사용했습니다. {config.PROFANITY_WINDOW_H}시간 안에 {config.PROFANITY_LIMIT}회 "
                f"사용하면 {config.MUTE_HOURS}시간 동안 채팅이 제한됩니다. (남은 기회 {config.PROFANITY_LIMIT - n}회)")
    db.execute("INSERT INTO messages(idol_id,sender,user_id,content,char_count,created_at,rev) VALUES (?,?,?,?,?,?,?)",
               (idol_id, "system", u["id"], text, 0, t + 0.001, next_rev()))
    return n


def parse_body(b, u, media_kinds, text_limit):
    """{content} / {emoticon_id} / {media_id} -> (kind, content, emoticon_id, media_id)"""
    if b.get("emoticon_id"):
        e = db.one("SELECT id FROM emoticons WHERE id=? AND user_id=? AND deleted=0",
                   as_int(b["emoticon_id"], "이모티콘"), u["id"])
        if not e:
            raise ApiError(404, "이모티콘을 찾을 수 없어요.")
        return "emoticon", "", e["id"], None
    if b.get("media_id"):
        m = db.one("SELECT id, kind, owner_id FROM media WHERE id=?", as_int(b["media_id"], "첨부"))
        if not m or m["owner_id"] != u["id"]:
            raise ApiError(404, "첨부 파일을 찾을 수 없어요. 다시 올려 주세요.")
        if m["kind"] not in media_kinds:
            raise ApiError(403, "이 대화방에서는 보낼 수 없는 첨부예요.")
        if db.val("SELECT 1 FROM messages WHERE media_id=?", m["id"]):
            raise ApiError(409, "이미 보낸 첨부예요.")
        return m["kind"], "", None, m["id"]
    content = b.get("content")
    if not isinstance(content, str) or not content.strip():
        raise ApiError(400, f"메시지는 1~{text_limit}자로 입력하세요.")
    content = as_text(content, "메시지", 1, 100_000)
    if len(content) > text_limit:
        raise ApiError(400, f"메시지는 1~{text_limit}자로 입력하세요.")
    return "text", content, None, None


def check_client_id(u, b):
    cid = b.get("client_id")
    if cid is None:
        return None, None
    if not isinstance(cid, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", cid):
        raise ApiError(400, "요청 값이 올바르지 않습니다.")
    dup = db.one("SELECT id FROM messages WHERE user_id=? AND client_id=?", u["id"], cid)
    return cid, dup


def check_reply_to(b, idol_id, u, role):
    if not b.get("reply_to"):
        return None
    rid = as_int(b["reply_to"], "답장할 메시지")
    m = db.one("SELECT id, sender, user_id, deleted, idol_id FROM messages WHERE id=?", rid)
    ok = m and m["idol_id"] == idol_id and not m["deleted"] and m["sender"] != "system"
    if ok and role == "idol":
        ok = m["sender"] == "idol"                 # 아티스트는 다른 팬에게 팬 답장이 보이면 안 되므로 자기 글만 인용
    elif ok:
        ok = m["sender"] == "idol" or m["user_id"] == u["id"]
    if not ok:
        raise ApiError(400, "답장할 메시지를 찾을 수 없어요.")
    return rid


def fan_reply(u, idol, b, t):
    if idol["status"] != "active":
        raise ApiError(403, "정지된 아티스트에게는 메시지를 보낼 수 없습니다.")
    if not active_sub(u["id"], idol["id"], t):
        raise ApiError(403, "구독 중일 때만 보낼 수 있어요.")
    cid, dup = check_client_id(u, b)
    if dup:
        return {"ok": True, "id": dup["id"], "duplicate": True}
    check_muted(u, t)
    room = fan_room(u, idol, t)
    kind, content, eid, mid = parse_body(b, u, config.FAN_MEDIA_KINDS, 100_000)
    if room["replies_left"] <= 0:
        raise ApiError(429, "아티스트의 다음 메시지가 오면 다시 답장할 수 있어요.", "reply_wait")
    if kind == "text" and len(content) > room["reply_limit"]:
        raise ApiError(400, f"지금은 {room['reply_limit']}자까지 보낼 수 있어요. (구독일이 늘수록 늘어나요)", "reply_limit")
    bad = kind == "text" and has_bad(content)
    reply_to = check_reply_to(b, idol["id"], u, "fan")
    msg_id = db.insert("INSERT INTO messages(idol_id,sender,user_id,kind,content,emoticon_id,media_id,char_count,created_at,"
                       "reply_to,client_id,rev) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", idol["id"], "fan", u["id"], kind,
                       mask_bad(content), eid, mid, 0, t, reply_to, cid, next_rev())
    emit([f"user:{u['id']}", f"feed:{idol['id']}"], {"type": "message", "idol_id": idol["id"], "sender": "fan"})
    out = {"ok": True, "id": msg_id}
    if bad:
        n = profanity_strike(u, idol["id"], t)
        return {**out, "profanity": n, "muted": n >= config.PROFANITY_LIMIT}
    from . import demo
    if demo.is_auto_reply_idol(idol):
        demo.schedule_auto_reply(idol["id"], kind, content)
    return out


def idol_post(u, idol, b, t):
    cid, dup = check_client_id(u, b)
    if dup:
        return {"ok": True, "id": dup["id"], "char_count": 0, "duplicate": True}
    kind, content, eid, mid = parse_body(b, u, config.IDOL_MEDIA_KINDS, config.IDOL_MSG_MAX)
    content = mask_bad(content)
    cc = count_chars(content) if kind == "text" else 0
    reply_to = check_reply_to(b, idol["id"], u, "idol")
    msg_id = db.insert("INSERT INTO messages(idol_id,sender,user_id,kind,content,emoticon_id,media_id,char_count,created_at,"
                       "reply_to,client_id,rev) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", idol["id"], "idol", u["id"], kind,
                       content, eid, mid, cc, t, reply_to, cid, next_rev())
    emit([f"room:{idol['id']}", f"feed:{idol['id']}"],
         {"type": "message", "idol_id": idol["id"], "sender": "idol", "name": idol["name"]})
    return {"ok": True, "id": msg_id, "char_count": cc}


# ───────────── 고치기 · 지우기 · 반응 · 고정 ─────────────
def channels_for(msg):
    if msg["sender"] == "idol":
        return [f"room:{msg['idol_id']}", f"feed:{msg['idol_id']}"]
    return [f"user:{msg['user_id']}", f"feed:{msg['idol_id']}"]


def own_message(u, message_id):
    msg = db.one("SELECT * FROM messages WHERE id=? AND deleted=0", message_id)
    if not msg or msg["user_id"] != u["id"] or msg["sender"] != ("idol" if u["role"] == "idol" else "fan"):
        raise ApiError(403, "내가 보낸 메시지만 수정·삭제할 수 있어요.")
    idol = db.one("SELECT * FROM idols WHERE id=?", msg["idol_id"])
    if not idol or idol["status"] != "active":
        raise ApiError(403, "정지된 아티스트의 대화방은 수정할 수 없어요.")
    return msg, idol


def delete_message(u, message_id):
    msg, idol = own_message(u, message_id)
    # 삭제하면 활동 글자 수에서도 빠짐 (쓰고 지우기로 기준 회피 방지)
    db.run("UPDATE messages SET deleted=1, char_count=0, rev=? WHERE id=?", next_rev(), msg["id"])
    if idol.get("pinned_message_id") == msg["id"]:
        db.run("UPDATE idols SET pinned_message_id=NULL WHERE id=?", idol["id"])
    emit(channels_for(msg), {"type": "message", "idol_id": msg["idol_id"], "change": "delete"})
    return {"ok": True}


def edit_message(u, message_id, b, t):
    msg, idol = own_message(u, message_id)
    if msg["kind"] != "text":
        raise ApiError(400, "텍스트 메시지만 수정할 수 있어요.")
    limit = config.IDOL_MSG_MAX if u["role"] == "idol" else fan_room(u, idol, t)["reply_limit"]
    content = b.get("content")
    content = as_text(content if isinstance(content, str) else "", "메시지", 0, 100_000)
    if not content or len(content) > limit:
        raise ApiError(400, f"메시지는 1~{limit}자로 입력하세요.")
    if u["role"] == "fan":
        check_muted(u, t)
        if has_bad(content):
            profanity_strike(u, msg["idol_id"], t)
    content = mask_bad(content)
    cc = count_chars(content) if msg["sender"] == "idol" else 0
    db.run("UPDATE messages SET content=?, char_count=?, edited_at=?, rev=? WHERE id=?", content, cc, t, next_rev(), msg["id"])
    emit(channels_for(msg), {"type": "message", "idol_id": msg["idol_id"], "change": "edit"})
    return {"ok": True, "char_count": cc}


def visible_to(u, msg):
    if msg["sender"] == "system":
        return u["role"] == "fan" and msg["user_id"] == u["id"]
    if u["role"] == "idol":
        return u["idol_id"] == msg["idol_id"]
    if u["role"] == "fan":
        if msg["sender"] == "fan":
            return msg["user_id"] == u["id"]
        return any_sub(u["id"], msg["idol_id"])
    return u["role"] == "admin"


def react(u, message_id, kind, t):
    msg = db.one("SELECT * FROM messages WHERE id=? AND deleted=0", message_id)
    if not msg or not visible_to(u, msg) or msg["sender"] == "system":
        raise ApiError(404, "메시지를 찾을 수 없어요.")
    idol = db.one("SELECT status FROM idols WHERE id=?", msg["idol_id"])
    if not idol or idol["status"] != "active":
        raise ApiError(403, "정지된 아티스트의 대화방이에요.")
    # 팬은 아티스트 메시지에, 아티스트는 팬 답장에 반응한다
    if (u["role"] == "fan" and msg["sender"] != "idol") or (u["role"] == "idol" and msg["sender"] != "fan"):
        raise ApiError(400, "이 메시지에는 반응을 남길 수 없어요.")
    if kind is None or kind == "":
        db.run("DELETE FROM reactions WHERE message_id=? AND user_id=?", message_id, u["id"])
    else:
        if kind not in REACTIONS:
            raise ApiError(400, "반응 종류가 올바르지 않습니다.")
        db.execute("INSERT INTO reactions(message_id,user_id,kind,created_at) VALUES (?,?,?,?) ON CONFLICT(message_id,user_id) "
                   "DO UPDATE SET kind=excluded.kind, created_at=excluded.created_at", (message_id, u["id"], kind, t))
    bump(message_id)
    emit(channels_for(msg), {"type": "message", "idol_id": msg["idol_id"], "change": "reaction"})
    return {"ok": True}


def toggle_pin(u, message_id, t):
    msg = db.one("SELECT * FROM messages WHERE id=? AND deleted=0", message_id)
    if not msg or not visible_to(u, msg):
        raise ApiError(404, "메시지를 찾을 수 없어요.")
    if db.val("SELECT 1 FROM pins WHERE user_id=? AND message_id=?", u["id"], message_id):
        db.run("DELETE FROM pins WHERE user_id=? AND message_id=?", u["id"], message_id)
        pinned = False
    else:
        if db.val("SELECT COUNT(*) FROM pins p JOIN messages m ON m.id=p.message_id WHERE p.user_id=? AND m.idol_id=?",
                  u["id"], msg["idol_id"]) >= 20:
            raise ApiError(400, "한 대화방에 20개까지 고정할 수 있어요.")
        db.execute("INSERT INTO pins(user_id,message_id,created_at) VALUES (?,?,?)", (u["id"], message_id, t))
        pinned = True
    bump(message_id)
    emit([f"user:{u['id']}"], {"type": "message", "idol_id": msg["idol_id"], "change": "pin"})
    return {"ok": True, "pinned": pinned}


def pins_of(u, idol_id, where, args, nickname=None, idol_name=""):
    rows = db.all(f"SELECT {MSG_COLS} {MSG_FROM} JOIN pins p ON p.message_id=m.id AND p.user_id=? "
                  f"WHERE {where} AND m.deleted=0 ORDER BY p.created_at DESC", u["id"], *args)
    return decorate(rows, u, nickname, idol_name)


def notice_of(idol, viewer, nickname=None):
    """아티스트가 모든 팬에게 고정한 공지"""
    if not idol.get("pinned_message_id"):
        return None
    r = db.one(f"SELECT {MSG_COLS} {MSG_FROM} WHERE m.id=? AND m.deleted=0", idol["pinned_message_id"])
    return decorate([r], viewer, nickname, idol["name"])[0] if r else None


def set_notice(idol, message_id):
    if message_id:
        m = db.one("SELECT id FROM messages WHERE id=? AND idol_id=? AND sender='idol' AND deleted=0", message_id, idol["id"])
        if not m:
            raise ApiError(404, "내가 보낸 메시지만 공지로 고정할 수 있어요.")
    db.run("UPDATE idols SET pinned_message_id=? WHERE id=?", message_id or None, idol["id"])
    emit([f"room:{idol['id']}", f"feed:{idol['id']}"], {"type": "room", "idol_id": idol["id"], "change": "notice"})
    return {"ok": True}


# ───────────── 읽음 ─────────────
def mark_read_fan(u, idol_id, last_id, t):
    top = db.val("SELECT COALESCE(MAX(id),0) FROM messages WHERE idol_id=? AND sender='idol'", idol_id)
    cur = room_state(u["id"], idol_id)["last_read_id"]
    new = max(cur, min(last_id, top))
    if new != cur:
        set_room_state(u["id"], idol_id, t, last_read_id=new)
        emit([f"user:{u['id']}"], {"type": "read", "idol_id": idol_id})
    return {"ok": True, "last_read_id": new}


def mark_read_idol(u, idol_id, last_id, t):
    top = db.val("SELECT COALESCE(MAX(id),0) FROM messages WHERE idol_id=? AND sender='fan'", idol_id)
    cur = room_state(u["id"], idol_id)["last_read_id"]
    new = max(cur, min(last_id, top))
    if new != cur:
        set_room_state(u["id"], idol_id, t, last_read_id=new)
        fans = db.all("SELECT DISTINCT user_id FROM messages WHERE idol_id=? AND sender='fan' AND id>? AND id<=?",
                      idol_id, cur, new)
        emit([f"user:{f['user_id']}" for f in fans], {"type": "read", "idol_id": idol_id, "by": "idol"})
    return {"ok": True, "last_read_id": new}


def read_counts(idol_id, message_ids):
    """아티스트가 보낸 메시지마다 아직 안 읽은 팬 수 (지금 구독 중인 팬 기준)"""
    if not message_ids:
        return {}
    fans = db.all("SELECT DISTINCT s.user_id, COALESCE(rs.last_read_id,0) last_read FROM subscriptions s "
                  "LEFT JOIN room_state rs ON rs.user_id=s.user_id AND rs.idol_id=s.idol_id "
                  "WHERE s.idol_id=? AND s.status='active'", idol_id)
    return {mid: sum(1 for f in fans if f["last_read"] < mid) for mid in message_ids}
