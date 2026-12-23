"""관리자 — 통계는 모두 DB 값으로 계산한다. 주요 작업은 감사 기록(audit)에 남긴다."""
import gzip
import json
import time

from .. import chat, config
from ..accounts import admin_fan_name, make_user
from ..core import DAY, audit, day_key, decode_image, display, emit, notify, policy, reset_rev, set_setting, setting
from ..db import db
from ..enforcement import ban_agency, ban_idols, enforce, lift_ban
from ..errors import ApiError
from ..moderation import mask_bad
from ..security import as_int, as_text, check_password_policy, create_session, verify_pw, COLOR_RE
from ..views import all_idols, get_idol, idol_view
from .http import Raw, route


def q(sql, *a):
    return db.val(sql, *a) or 0


def _idols_with_stats(t):
    idols = [idol_view(i, None, t) for i in all_idols("i.status, i.id")]
    w7 = t - 7 * DAY
    for i in idols:
        iid = i["id"]
        i["login_id"] = db.val("SELECT username FROM users WHERE role='idol' AND idol_id=?", iid)
        i["stats"] = {
            "subs_total": q("SELECT COUNT(*) FROM subscriptions WHERE idol_id=?", iid),
            "revenue_active": q("SELECT COALESCE(SUM(amount),0) FROM subscriptions WHERE idol_id=? AND status='active'", iid),
            "revenue_total": q("SELECT COALESCE(SUM(amount),0) FROM payments WHERE idol_id=?", iid),
            "refunded": q("SELECT COALESCE(SUM(amount),0) FROM refunds WHERE idol_id=?", iid),
            "idol_msgs_7d": q("SELECT COUNT(*) FROM messages WHERE idol_id=? AND sender='idol' AND deleted=0 AND auto=0 "
                              "AND created_at>?", iid, w7),
            "fan_msgs_7d": q("SELECT COUNT(*) FROM messages WHERE idol_id=? AND sender='fan' AND deleted=0 AND created_at>?", iid, w7),
            "active_fans_7d": q("SELECT COUNT(DISTINCT user_id) FROM messages WHERE idol_id=? AND sender='fan' AND created_at>?", iid, w7),
            "last_idol_msg": db.val("SELECT MAX(created_at) FROM messages WHERE idol_id=? AND sender='idol' AND deleted=0 "
                                    "AND char_count>0", iid),
            "profanity": q("SELECT COUNT(*) FROM profanity_log WHERE idol_id=?", iid),
        }
    return idols


def _stats(t, idols):
    active = [i for i in idols if i["status"] == "active"]
    gross = q("SELECT COALESCE(SUM(amount),0) FROM payments")
    refunded = q("SELECT COALESCE(SUM(amount),0) FROM refunds")
    return {
        "fans": q("SELECT COUNT(*) FROM users WHERE role='fan' AND is_demo=0"),
        "demo_visitors": q("SELECT COUNT(*) FROM users WHERE role='fan' AND is_demo=1"),
        "active_subs": q("SELECT COUNT(*) FROM subscriptions WHERE status='active' AND started_at<=?", t),
        "subscribers": q("SELECT COUNT(DISTINCT user_id) FROM subscriptions WHERE status='active'"),
        "revenue": q("SELECT COALESCE(SUM(amount),0) FROM subscriptions WHERE status='active'"),
        "sales_total": gross, "refunded": refunded, "net_sales": gross - refunded,
        "refund_count": q("SELECT COUNT(*) FROM refunds"),
        "refund_auto": q("SELECT COALESCE(SUM(r.amount),0) FROM refunds r JOIN sanctions s ON s.id=r.sanction_id "
                         "WHERE s.kind IN ('auto','cascade')"),
        "refund_manual": q("SELECT COALESCE(SUM(r.amount),0) FROM refunds r JOIN sanctions s ON s.id=r.sanction_id "
                           "WHERE s.kind='manual'"),
        "refund_other": q("SELECT COALESCE(SUM(amount),0) FROM refunds WHERE sanction_id IS NULL"),
        "subs_total": q("SELECT COUNT(*) FROM subscriptions"),
        "idols_active": len(active), "idols_banned": len(idols) - len(active),
        "agencies_banned": q("SELECT COUNT(*) FROM agencies WHERE status='banned'"),
        "messages_today": q("SELECT COUNT(*) FROM messages WHERE sender IN ('idol','fan') AND created_at>?", t - DAY),
        "muted_now": q("SELECT COUNT(*) FROM users WHERE muted_until>?", t),
        "profanity_7d": q("SELECT COUNT(*) FROM profanity_log WHERE created_at>?", t - 7 * DAY),
        "appeals_pending": q("SELECT COUNT(*) FROM appeals WHERE status='pending'"),
        "at_risk": sum(1 for i in active if i["activity"]["risk"] in ("warning", "danger")),
    }


def _daily(t):
    days = [day_key(t - k * DAY) for k in range(13, -1, -1)]
    daily = {d: {"date": d, "idol_msgs": 0, "fan_msgs": 0, "new_subs": 0, "sales": 0, "refunds": 0,
                 "refund_amount": 0, "signups": 0, "profanity": 0} for d in days}
    since = t - 15 * DAY

    def bucket(sql, field, summed=False):
        for r in db.all(sql, since):
            k = day_key(r["ts"])
            if k in daily:
                daily[k][field] += (r["v"] if summed else 1)
    bucket("SELECT created_at ts FROM messages WHERE sender='idol' AND auto=0 AND created_at>?", "idol_msgs")
    bucket("SELECT created_at ts FROM messages WHERE sender='fan' AND created_at>?", "fan_msgs")
    bucket("SELECT paid_at ts FROM payments WHERE paid_at>?", "new_subs")
    bucket("SELECT paid_at ts, amount v FROM payments WHERE paid_at>?", "sales", True)
    bucket("SELECT created_at ts FROM refunds WHERE created_at>?", "refunds")
    bucket("SELECT created_at ts, amount v FROM refunds WHERE created_at>?", "refund_amount", True)
    bucket("SELECT created_at ts FROM users WHERE role='fan' AND is_demo=0 AND created_at>?", "signups")
    bucket("SELECT created_at ts FROM profanity_log WHERE created_at>?", "profanity")
    return [daily[d] for d in days]


def _audit_rows(limit, admin_only=False):
    where = "WHERE a.actor_id IS NOT NULL" if admin_only else ""
    return db.all(f"SELECT a.id, a.text, a.created_at, a.action, a.target_type, a.target_id, a.ip, a.actor_id, "
                  f"COALESCE(u.display_name, u.username) actor FROM audit a LEFT JOIN users u ON u.id=a.actor_id "
                  f"{where} ORDER BY a.id DESC LIMIT ?", limit)


def _recent_messages(limit):
    return db.all("SELECT m.id, m.sender, m.kind, m.content, m.deleted, m.deleted_by, m.edited_at, m.char_count, m.auto, "
                  "m.created_at, m.media_id, i.name idol, COALESCE(u.display_name, u.username) who FROM messages m "
                  "JOIN idols i ON i.id=m.idol_id LEFT JOIN users u ON u.id=m.user_id ORDER BY m.id DESC LIMIT ?", limit)


@route("GET", "/admin/overview")
def overview(ctx):
    ctx.need_admin()
    t = ctx.t
    idols = _idols_with_stats(t)
    w7, w14 = t - 7 * DAY, t - 14 * DAY
    trend = {"sales_7d": q("SELECT COALESCE(SUM(amount),0) FROM payments WHERE paid_at>?", w7),
             "sales_prev_7d": q("SELECT COALESCE(SUM(amount),0) FROM payments WHERE paid_at>? AND paid_at<=?", w14, w7),
             "refunds_7d": q("SELECT COALESCE(SUM(amount),0) FROM refunds WHERE created_at>?", w7),
             "msgs_7d": q("SELECT COUNT(*) FROM messages WHERE sender IN ('idol','fan') AND created_at>?", w7),
             "msgs_prev_7d": q("SELECT COUNT(*) FROM messages WHERE sender IN ('idol','fan') AND created_at>? AND created_at<=?", w14, w7),
             "signups_7d": q("SELECT COUNT(*) FROM users WHERE role='fan' AND is_demo=0 AND created_at>?", w7),
             "signups_prev_7d": q("SELECT COUNT(*) FROM users WHERE role='fan' AND is_demo=0 AND created_at>? AND created_at<=?", w14, w7)}
    return {"now": t, "offset_days": float(setting("time_offset", 0)) / DAY if config.DEV_TOOLS else 0,
            "policy": policy(), "dev_mode": config.DEV_TOOLS, "mode": config.MODE, "db": db.kind,
            "stats": _stats(t, idols), "trend": trend, "daily": _daily(t), "idols": idols,
            "agencies": _agencies(), "audit": _audit_rows(100), "admin_actions": _audit_rows(10, True),
            "recent_messages": _recent_messages(10),
            "appeals": db.all("SELECT a.*, COALESCE(u.display_name,u.username) who FROM appeals a JOIN users u ON "
                              "u.id=a.user_id WHERE a.status='pending' ORDER BY a.id LIMIT 20")}


def _agencies():
    out = []
    for a in db.all("SELECT * FROM agencies ORDER BY status, id"):
        out.append({**a, "idols": q("SELECT COUNT(*) FROM idols WHERE agency_id=?", a["id"]),
                    "subscribers": q("SELECT COUNT(*) FROM subscriptions s JOIN idols i ON i.id=s.idol_id WHERE "
                                     "i.agency_id=? AND s.status='active'", a["id"]),
                    "revenue": q("SELECT COALESCE(SUM(s.amount),0) FROM subscriptions s JOIN idols i ON i.id=s.idol_id "
                                 "WHERE i.agency_id=? AND s.status='active'", a["id"]),
                    "refunded": q("SELECT COALESCE(SUM(r.amount),0) FROM refunds r JOIN idols i ON i.id=r.idol_id "
                                  "WHERE i.agency_id=?", a["id"])})
    return out


@route("GET", "/admin/users")
def users(ctx):
    ctx.need_admin()
    rows = db.all(
        "SELECT u.id, u.username, u.display_name, u.provider, u.created_at, u.is_demo, u.muted_until, u.last_login_at, "
        "(SELECT COUNT(*) FROM subscriptions s WHERE s.user_id=u.id AND s.status='active') subs, "
        "(SELECT COUNT(*) FROM subscriptions s WHERE s.user_id=u.id) subs_total, "
        "(SELECT COALESCE(SUM(amount),0) FROM payments p WHERE p.user_id=u.id) spent, "
        "(SELECT COALESCE(SUM(amount),0) FROM refunds r WHERE r.user_id=u.id) refunded, "
        "(SELECT COUNT(*) FROM messages m WHERE m.user_id=u.id AND m.sender='fan') msgs, "
        "(SELECT MAX(created_at) FROM messages m WHERE m.user_id=u.id AND m.sender='fan') last_active, "
        "(SELECT COUNT(*) FROM profanity_log p WHERE p.user_id=u.id) profanity "
        "FROM users u WHERE role='fan' ORDER BY u.is_demo, u.id DESC LIMIT 1000")
    return {"users": rows, "now": ctx.t}


@route("GET", "/admin/billing")
def billing(ctx):
    ctx.need_admin()
    subs = db.all("SELECT s.id, s.amount, s.status, s.started_at, s.expires_at, s.ended_at, s.renewed_from, i.name idol, "
                  "COALESCE(u.display_name, u.username) fan, p.status pay_status, p.method pay_method "
                  "FROM subscriptions s JOIN idols i ON i.id=s.idol_id JOIN users u ON u.id=s.user_id "
                  "LEFT JOIN payments p ON p.subscription_id=s.id ORDER BY s.started_at DESC LIMIT 500")
    refunds = db.all("SELECT r.id, r.amount, r.reason, r.created_at, r.status, r.sanction_id, i.name idol, "
                     "COALESCE(u.display_name, u.username) fan, s.kind sanction_kind FROM refunds r "
                     "JOIN idols i ON i.id=r.idol_id JOIN users u ON u.id=r.user_id "
                     "LEFT JOIN sanctions s ON s.id=r.sanction_id ORDER BY r.created_at DESC LIMIT 500")
    pay = {r["status"]: {"count": r["n"], "amount": r["amt"]} for r in
           db.all("SELECT status, COUNT(*) n, COALESCE(SUM(amount),0) amt FROM payments GROUP BY status")}
    return {"subscriptions": subs, "refunds": refunds, "payments": pay, "payment_mode": config.PAYMENT_MODE}


@route("GET", "/admin/messages")
def messages(ctx):
    ctx.need_admin()
    profanity = db.all("SELECT p.created_at, i.name idol, COALESCE(u.display_name, u.username) fan, u.id user_id "
                       "FROM profanity_log p LEFT JOIN idols i ON i.id=p.idol_id JOIN users u ON u.id=p.user_id "
                       "ORDER BY p.created_at DESC LIMIT 200")
    return {"recent_messages": _recent_messages(300), "profanity": profanity}


@route("GET", "/admin/audit")
def audit_log(ctx):
    ctx.need_admin()
    return {"audit": _audit_rows(500)}


@route("GET", "/admin/sanctions")
def sanctions(ctx):
    ctx.need_admin()
    rows = db.all("SELECT s.*, COALESCE(a.display_name, a.username) actor, COALESCE(l.display_name, l.username) lifter "
                  "FROM sanctions s LEFT JOIN users a ON a.id=s.actor_id LEFT JOIN users l ON l.id=s.lifted_by "
                  "ORDER BY s.id DESC LIMIT 300")
    appeals = db.all("SELECT ap.*, COALESCE(u.display_name, u.username) who, i.name idol, "
                     "COALESCE(d.display_name, d.username) decider FROM appeals ap JOIN users u ON u.id=ap.user_id "
                     "LEFT JOIN idols i ON i.id=ap.idol_id LEFT JOIN users d ON d.id=ap.decided_by ORDER BY ap.id DESC LIMIT 300")
    return {"sanctions": rows, "appeals": appeals}


# ───────────── 바꾸는 작업 ─────────────
@route("POST", "/admin/policy")
def set_policy(ctx):
    admin, b = ctx.need_admin(), ctx.json()
    for k in config.DEFAULT_POLICY:
        set_setting(k, as_int(b.get(k), "정책 값", 1, 10000))
    audit(f"[정책 변경] {policy()}", ctx.t, actor=admin, action="policy", ip=ctx.ip)
    return {}


@route("POST", "/admin/idols")
def create_idol(ctx):
    admin, b = ctx.need_admin(), ctx.json()
    name = mask_bad(as_text(b.get("name"), "활동명", 1, 20))
    login = (b.get("login_id") if isinstance(b.get("login_id"), str) else "").strip()
    import re
    if not re.fullmatch(r"[A-Za-z0-9_]{3,20}", login):
        raise ApiError(400, "로그인 ID는 영문/숫자 3~20자로 정해 주세요.")
    check_password_policy(b.get("password") or "", login)
    if db.val("SELECT 1 FROM users WHERE LOWER(username)=LOWER(?)", login):
        raise ApiError(409, "이미 사용 중인 로그인 ID입니다.")
    agency_name = as_text(b.get("agency"), "소속사", 0, 30)
    agency_id = None
    if agency_name:
        ag = db.one("SELECT * FROM agencies WHERE name=?", agency_name)
        if ag and ag["status"] == "banned":
            raise ApiError(403, "영구 정지된 소속사에는 아티스트를 등록할 수 없습니다.")
        agency_id = ag["id"] if ag else db.insert("INSERT INTO agencies(name) VALUES (?)", agency_name)
    color = b.get("color") if COLOR_RE.fullmatch(b.get("color") or "") else "#8b5cf6"
    price = as_int(b.get("price") or 4500, "구독료", 0, 1_000_000)
    iid = db.insert("INSERT INTO idols(name,agency_id,price,color,joined_at) VALUES (?,?,?,?,?)",
                    name, agency_id, price, color, ctx.t)
    make_user(login, b["password"], role="idol", idol_id=iid, display=name, t=ctx.t)
    audit(f"[등록] 아티스트 '{name}' ({agency_name or '개인'})", ctx.t, actor=admin, action="idol_create",
          target_type="idol", target_id=iid, ip=ctx.ip)
    return {"id": iid}


@route("POST", r"/admin/users/(\d+)/unmute")
def unmute(ctx, uid):
    admin = ctx.need_admin()
    u = db.one("SELECT * FROM users WHERE id=?", int(uid))
    if not u:
        raise ApiError(404, "회원을 찾을 수 없습니다.")
    db.run("UPDATE users SET muted_until=NULL WHERE id=?", u["id"])
    audit(f"[채팅 제한 해제] {display(u)} (#{u['id']})", ctx.t, actor=admin, action="unmute", target_type="user",
          target_id=u["id"], ip=ctx.ip)
    notify(u["id"], "관리자가 채팅 제한을 풀었어요.", ctx.t, kind="sanction")
    return {}


@route("POST", r"/admin/idols/(\d+)/avatar")
def idol_avatar(ctx, iid):
    admin, b = ctx.need_admin(), ctx.json()
    idol = get_idol(int(iid))
    if not idol:
        raise ApiError(404, "아티스트를 찾을 수 없습니다.")
    img = decode_image(b["avatar"]) if b.get("avatar") else None
    db.run("UPDATE idols SET avatar=?, avatar_ver=avatar_ver+1 WHERE id=?", img, idol["id"])
    db.run("UPDATE users SET avatar=?, avatar_ver=avatar_ver+1 WHERE role='idol' AND idol_id=?", img, idol["id"])
    audit(f"[프로필 사진] {idol['name']} {'변경' if img else '삭제'}", ctx.t, actor=admin, action="idol_avatar",
          target_type="idol", target_id=idol["id"], ip=ctx.ip)
    return {}


def _reason(b):
    r = b.get("reason")
    return "관리자 수동 정지: " + ((r.strip() if isinstance(r, str) else "")[:200] or "운영정책 위반")


@route("POST", r"/admin/idols/(\d+)/ban")
def ban_idol(ctx, iid):
    admin = ctx.need_admin()
    idol = db.one("SELECT * FROM idols WHERE id=? AND status='active'", int(iid))
    if not idol:
        raise ApiError(404, "활성 아티스트가 아닙니다.")
    ban_idols([idol], {idol["id"]: _reason(ctx.json())}, ctx.t, kind="manual", actor=admin)
    return {}


@route("POST", r"/admin/agencies/(\d+)/ban")
def ban_ag(ctx, aid):
    admin = ctx.need_admin()
    ag = db.one("SELECT * FROM agencies WHERE id=? AND status='active'", int(aid))
    if not ag:
        raise ApiError(404, "활성 소속사가 아닙니다.")
    ban_agency(ag["id"], _reason(ctx.json()), ctx.t, actor=admin)
    return {}


@route("POST", r"/admin/idols/(\d+)/unban")
def unban(ctx, iid):
    admin = ctx.need_admin()
    idol = db.one("SELECT * FROM idols WHERE id=? AND status='banned'", int(iid))
    if not idol:
        raise ApiError(404, "정지된 아티스트가 아닙니다.")
    lift_ban(idol, ctx.t, admin, as_text(ctx.json().get("reason"), "해제 사유", 2, 200))
    return {}


@route("POST", r"/admin/appeals/(\d+)/decide")
def decide(ctx, aid):
    """이의제기 처리: accepted 면 정지/채팅 제한을 풀고, rejected 면 그대로 둔다. 결과는 본인에게 알림"""
    admin, b = ctx.need_admin(), ctx.json()
    ap = db.one("SELECT * FROM appeals WHERE id=? AND status='pending'", int(aid))
    if not ap:
        raise ApiError(404, "처리할 이의제기가 없습니다.")
    decision = b.get("decision")
    if decision not in ("accepted", "rejected"):
        raise ApiError(400, "처리 결과를 고르세요.")
    note = as_text(b.get("note"), "답변", 2, 500)
    db.run("UPDATE appeals SET status=?, admin_note=?, decided_at=?, decided_by=? WHERE id=?",
           decision, note, ctx.t, admin["id"], ap["id"])
    who = db.one("SELECT * FROM users WHERE id=?", ap["user_id"])
    if decision == "accepted":
        if ap["target"] == "ban":
            idol = db.one("SELECT * FROM idols WHERE id=?", ap["idol_id"])
            if idol and idol["status"] == "banned":
                lift_ban(idol, ctx.t, admin, f"이의제기 #{ap['id']} 받아들임: {note}")
        else:
            db.run("UPDATE users SET muted_until=NULL WHERE id=?", ap["user_id"])
    label = "받아들였어요" if decision == "accepted" else "받아들이지 않았어요"
    notify(ap["user_id"], f"이의제기를 {label}. 답변: {note}", ctx.t, kind="sanction")
    audit(f"[이의제기 {'수용' if decision == 'accepted' else '기각'}] {display(who) if who else ap['user_id']} - {note}",
          ctx.t, actor=admin, action="appeal_" + decision, target_type="appeal", target_id=ap["id"], ip=ctx.ip)
    return {}


@route("POST", r"/admin/messages/(\d+)/delete")
def remove_message(ctx, mid):
    """운영정책 위반 메시지 숨기기 (아티스트 메시지면 활동 글자 수에서도 빠짐)"""
    admin = ctx.need_admin()
    m = db.one("SELECT * FROM messages WHERE id=? AND deleted=0", int(mid))
    if not m:
        raise ApiError(404, "메시지를 찾을 수 없습니다.")
    from ..core import next_rev
    db.run("UPDATE messages SET deleted=1, deleted_by='admin', char_count=0, rev=? WHERE id=?", next_rev(), m["id"])
    db.run("UPDATE idols SET pinned_message_id=NULL WHERE pinned_message_id=?", m["id"])
    audit(f"[메시지 숨김] #{m['id']} ({m['sender']}) - {(m['content'] or m['kind'])[:40]}", ctx.t, actor=admin,
          action="message_remove", target_type="message", target_id=m["id"], ip=ctx.ip)
    emit(chat.channels_for(m), {"type": "message", "idol_id": m["idol_id"], "change": "delete"})
    return {}


# ───────────── 계정 전환 (관리자가 팬/아티스트 화면 보기) ─────────────
@route("POST", "/admin/switch")
def switch(ctx):
    admin = ctx.need_admin()
    target = ctx.json().get("target")
    if target == "fan":
        name = admin_fan_name()
        row = db.one("SELECT id FROM users WHERE username=?", name)
        uid = row["id"] if row else make_user(name, None, display="관리자(팬 보기)", t=ctx.t)
        if config.DEMO_ENABLED:
            from .. import demo
            demo.attach_demo(uid, ctx.t)
        label = "팬 화면"
    else:
        row = db.one("SELECT u.id, i.name FROM users u JOIN idols i ON i.id=u.idol_id WHERE u.role='idol' AND i.id=? "
                     "AND i.status='active'", as_int(target or 0, "대상"))
        if not row:
            raise ApiError(404, "전환할 수 있는 활동 중 아티스트가 아닙니다.")
        uid, label = row["id"], f"아티스트 '{row['name']}'"
    token = create_session(admin["id"], ctx.ip, ctx.h.headers.get("User-Agent"))
    from ..security import token_hash
    db.run("UPDATE auth_sessions SET acting_user_id=? WHERE token_hash=?", uid, token_hash(token))
    audit(f"[계정 전환] {label}로 보기", ctx.t, actor=admin, action="switch", target_type="user", target_id=uid, ip=ctx.ip)
    if ctx.auth_via == "cookie":
        from ..security import drop_session
        drop_session(ctx.token)
    ctx.set_session_cookie(token)
    return {"token": token}


@route("POST", "/admin/switch-back")
def switch_back(ctx):
    ctx.need_admin()
    from ..security import token_hash
    db.run("UPDATE auth_sessions SET acting_user_id=NULL WHERE token_hash=?", token_hash(ctx.token))
    return {}


# ───────────── 백업 ─────────────
@route("POST", "/admin/backup")
def backup(ctx):
    """전체 데이터 내려받기 (gzip JSON). 관리자 비밀번호를 한 번 더 확인한다."""
    admin = ctx.need_admin()
    if admin["pw_hash"] and not verify_pw(admin, ctx.json().get("password") or ""):
        raise ApiError(403, "관리자 비밀번호가 올바르지 않습니다.")
    from ..tools.backup import export_data
    data = gzip.compress(json.dumps(export_data(), ensure_ascii=False).encode(), 6)
    audit(f"[백업 내려받기] {len(data):,}바이트", ctx.t, actor=admin, action="backup", ip=ctx.ip)
    name = time.strftime("pulse-backup-%Y%m%d-%H%M.json.gz")
    return Raw(data, "application/gzip", {"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


# ───────────── 개발 모드 전용 시험 도구 ─────────────
def _dev_only():
    if not config.DEV_TOOLS:
        raise ApiError(404, "없는 API입니다.")


@route("POST", "/admin/advance")
def advance(ctx):
    _dev_only()
    admin, b = ctx.need_admin(), ctx.json()
    days = float(b.get("days", 1))
    if not 0 < days <= 60:
        raise ApiError(400, "1~60일 사이로 입력하세요.")
    set_setting("time_offset", float(setting("time_offset", 0)) + days * DAY)
    audit(f"[시간 이동] +{days:g}일", ctx.t, actor=admin, action="time_travel", ip=ctx.ip)
    db.commit()
    return {"punished": enforce(force=True)}


@route("POST", "/admin/reset")
def reset(ctx):
    _dev_only()
    admin = ctx.need_admin()
    for tb in ("agencies", "idols", "subscriptions", "payments", "refunds", "sanctions", "appeals", "messages",
               "notifications", "audit", "fan_profiles", "profanity_log", "reactions", "pins", "room_state"):
        db.run(f"DELETE FROM {tb}")
    db.run("DELETE FROM settings WHERE key<>'migrations'")
    db.run("UPDATE users SET muted_until=NULL")
    from .. import demo
    idol_users = [r["id"] for r in db.all("SELECT id FROM users WHERE role='idol'")]
    demo.delete_users(idol_users)
    visitors = [r["id"] for r in db.all("SELECT id FROM users WHERE is_demo=1 AND role='fan'")]
    demo.delete_users(visitors)
    reset_rev()
    t = time.time()
    demo.seed(t)
    fan = db.one("SELECT id FROM users WHERE username=?", admin_fan_name())
    if fan:
        demo.attach_demo(fan["id"], t)
    audit("[데이터 초기화]", t, actor=admin, action="reset", ip=ctx.ip)
    return {}
