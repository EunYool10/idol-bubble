"""사진 · 영상 · 음성 첨부

- 올린 파일은 DB(media 표)에 저장한다. 서버 디스크가 지워지는 무료 호스팅에서도 남게.
- 파일 앞부분(매직 바이트)으로 실제 형식을 확인한다. 확장자·Content-Type 은 믿지 않는다.
- 보는 권한: 올린 사람, 그 메시지를 볼 수 있는 사람, 관리자.
"""
import time

from . import config
from .db import db
from .errors import ApiError

IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
VIDEO_TYPES = {"video/mp4", "video/webm", "video/quicktime"}
AUDIO_TYPES = {"audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg", "audio/wav", "audio/x-wav", "audio/aac"}


def sniff(data):
    """파일 앞부분으로 실제 MIME 형식 판별"""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "audio/wav"
    if data[:4] == b"OggS":
        return "audio/ogg"
    if data[:3] == b"ID3" or data[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return "audio/mpeg"
    if data[:2] in (b"\xff\xf1", b"\xff\xf9"):
        return "audio/aac"
    if data[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"                    # 영상인지 소리인지는 올린 종류로 정한다
    if data[4:8] == b"ftyp":
        brand = data[8:12]
        if brand == b"qt  ":
            return "video/quicktime"
        if brand in (b"M4A ", b"M4B "):
            return "audio/mp4"
        return "mp4"
    return None


def store(user, kind, data, declared_type, duration):
    if kind not in config.MEDIA_LIMITS:
        raise ApiError(400, "첨부 종류가 올바르지 않습니다.")
    lim = config.MEDIA_LIMITS[kind]
    if not data:
        raise ApiError(400, "빈 파일은 보낼 수 없어요.")
    if len(data) > lim["bytes"]:
        raise ApiError(413, f"파일이 너무 커요. {lim['bytes'] // (1024 * 1024)}MB까지 보낼 수 있어요.", "too_large")
    mime = sniff(data)
    if mime == "webm":
        mime = "video/webm" if kind == "video" else "audio/webm"
    elif mime == "mp4":
        mime = "video/mp4" if kind == "video" else "audio/mp4"
    allowed = {"image": IMAGE_TYPES, "video": VIDEO_TYPES, "voice": AUDIO_TYPES}[kind]
    if mime not in allowed:
        name = {"image": "사진(JPG·PNG·WEBP·GIF)", "video": "영상(MP4·WEBM·MOV)", "voice": "음성"}[kind]
        raise ApiError(415, f"{name} 파일만 보낼 수 있어요.", "unsupported_media")
    dur = None
    if lim["seconds"]:
        try:
            dur = float(duration) if duration not in (None, "") else None
        except ValueError:
            dur = None
        if dur is not None and (dur < 0 or dur > lim["seconds"] + 1):
            raise ApiError(400, f"{lim['seconds'] // 60}분 {lim['seconds'] % 60}초까지 보낼 수 있어요."
                           if lim["seconds"] % 60 else f"{lim['seconds'] // 60}분까지 보낼 수 있어요.")
    used = db.val("SELECT COALESCE(SUM(size),0) FROM media WHERE owner_id=?", user["id"]) or 0
    if used + len(data) > config.MEDIA_QUOTA:
        raise ApiError(413, "올린 파일이 너무 많아 더 올릴 수 없어요.", "quota")
    mid = db.insert("INSERT INTO media(owner_id,kind,mime,size,data,duration,created_at) VALUES (?,?,?,?,?,?,?)",
                    user["id"], kind, mime, len(data), data, dur, time.time())
    return {"id": mid, "kind": kind, "mime": mime, "size": len(data), "duration": dur, "url": f"/media/{mid}"}


def info(media_id):
    return db.one("SELECT id, owner_id, kind, mime, size, duration FROM media WHERE id=?", media_id)


def can_view(user, media_id):
    """사진·영상·음성은 그 메시지를 볼 수 있는 사람만"""
    m = info(media_id)
    if not m or not user:
        return None
    if user["role"] == "admin" or m["owner_id"] == user["id"]:
        return m
    for msg in db.all("SELECT idol_id, sender, user_id, deleted FROM messages WHERE media_id=?", media_id):
        if msg["deleted"]:
            continue
        if user["role"] == "idol" and user["idol_id"] == msg["idol_id"] and msg["sender"] != "system":
            return m
        if user["role"] == "fan":
            if msg["sender"] == "idol" and db.val("SELECT 1 FROM subscriptions WHERE user_id=? AND idol_id=?",
                                                  user["id"], msg["idol_id"]):
                return m
            if msg["user_id"] == user["id"]:
                return m
    return None


def data(media_id):
    row = db.one("SELECT data FROM media WHERE id=?", media_id)
    return bytes(row["data"]) if row else None
