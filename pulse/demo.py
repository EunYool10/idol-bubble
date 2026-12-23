"""시연 데이터 · 시연 방문자 계정 · 시연 아티스트 자동 답장

운영 모드(production)에서는 이 파일의 어떤 것도 실행되지 않는다.
- 시연 데이터(아티스트·소속사·메시지)는 is_demo=1 로 표시해 실제 데이터와 섞이지 않게 한다.
- 시연에 들어온 방문자마다 시연 팬 계정을 새로 만들고, 하루가 지나면 지운다.
- 시연 서버(demo)는 하루에 한 번 시연 데이터를 처음 상태로 되돌린다.
"""
import os
import secrets
import threading
import time

from . import config
from .core import DAY, count_chars, next_rev, notify, now, setting, set_setting
from .db import db, LOCK
from .events import emit, flush

# ───────────── 시연용: 아이돌 '중순' 정상 방 + 정지된 방 ─────────────
DEMO_ACTIVE, DEMO_BANNED, DEMO_FAN = "jungsoon", "jungsoon_off", "demo"
DEMO_ACTIVE_MSGS = [  # (며칠 전, 보낸 사람, 내용)
    (5.0, "idol", "{닉네임} 안녕! 중순이야 ☺️ 드디어 여기서 만나네 반가워"),
    (4.98, "fan", "중순아 반가워!!"),
    (3.0, "idol", "오늘 안무 연습만 여섯 시간 했어… 다리가 후들후들한데 {닉네임} 생각하면서 버텼다 ㅎㅎ"),
    (2.97, "fan", "고생했어 푹 쉬어 ㅠㅠ"),
    (1.0, "idol", "내일 깜짝 라이브 할지도? 아직 비밀이야 {닉네임}한테만 말해주는 거야 🤫"),
    (0.25, "idol", "오늘 녹음 끝! 신곡 진짜 좋아서 빨리 들려주고 싶다 조금만 기다려줘"),
    (0.08, "idol", "{닉네임} 밥은 먹었어? 나는 방금 김치볶음밥 먹었어 오늘도 잘 버티자 우리"),
]
DEMO_BANNED_MSGS = [
    (18.0, "idol", "안녕 {닉네임}! 자주 올게 약속!"),
    (17.9, "fan", "약속이다!!"),
    (15.0, "idol", "요즘 바빠서 자주 못 와서 미안해 ㅠㅠ"),
    (9.0, "idol", "곧 올게…"),
    (6.0, "fan", "중순아 어디 갔어…?"),
]


# 추가 시연 아티스트 (채팅방): (로그인ID, 이름, 색, 상태메시지, 말투 꼬리, 대화)
DEMO_EXTRA = [
    ("eunyool", "은율", "#4d8dff", "밤하늘 보는 거 좋아해요 🌙", "", [
        (4.0, "idol", "{닉네임} 안녕! 은율이야 ☺️ 여기서 자주 얘기하자"),
        (3.98, "fan", "은율아 반가워!"),
        (2.0, "idol", "어제 바닷가 갔는데 밤하늘이 진짜 예뻤어. {닉네임}한테도 보여주고 싶었다 🌌"),
        (1.0, "idol", "요즘 새벽 감성 플레이리스트 만들고 있는데 {닉네임}이 좋아하는 노래도 넣고 싶어. 추천해 줄 수 있어?"),
        (0.5, "idol", "담요 두르고 바람 쐬는 중~ {닉네임}은 오늘 하루 어땠어? 나는 생각보다 괜찮았어"),
    ]),
    ("yechan", "예찬", "#22c39a", "사과밭에서 뛰어노는 중 🐶🍏", " 멍!", [
        (3.0, "idol", "멍멍! {닉네임} 안녕 나 예찬이야 🐶 오늘 처음 인사하는 거지?"),
        (2.98, "fan", "예찬아 너무 귀여워ㅠㅠ"),
        (1.5, "idol", "오늘 사과밭 잔디에서 신나게 뛰어놀았어! 사과는 아직 초록색이라 못 먹었어 🍏"),
        (0.8, "idol", "방금 귀 쫑긋 세우고 산책 나갈 준비 완료! {닉네임}이랑 같이 잔디밭 뛰어다니면 진짜 신날 것 같아 멍멍"),
        (0.3, "idol", "{닉네임} 간식 있어? 나 엎드려서 기다리는 중이야… 꼬리 살랑살랑 🐾"),
    ]),
]
DEMO_SUFFIX = {login: suffix for login, _, _, _, suffix, _ in DEMO_EXTRA}

# ───────────── 시연용 자동 답장 (중순) ─────────────
AUTO_REPLY_DELAY = float(os.environ.get("AUTO_REPLY_DELAY", "1.5"))
AUTO_RULES = [  # (키워드들, 답장 후보들) — 위에서부터 먼저 걸리는 규칙 사용
    (("안녕", "하이", "hi", "hello", "반가", "왔어", "왔다"), [
        "{닉네임} 안녕~! 와줘서 고마워 ☺️ 오늘 하루는 어땠어?",
        "어 {닉네임}이다!! 기다리고 있었어 ㅎㅎ",
        "{닉네임} 하이하이 👋 오늘도 와줬네 너무 좋다",
        "안녕 {닉네임}! 방금 딱 {닉네임} 생각하고 있었는데 신기하다"]),
    (("사랑", "좋아해", "좋아함", "최고", "짱", "멋져", "귀여", "예뻐", "잘생"), [
        "나도 {닉네임} 진짜 많이 좋아해 💜 이렇게 말 걸어줘서 너무 고마워",
        "헉 갑자기 그러면 나 부끄러워… 🙈 {닉네임}이 더 최고야",
        "{닉네임}한테 그런 말 들으면 하루 종일 기분 좋아 ㅎㅎ",
        "고마워 {닉네임}! 그 말 저장해놓고 힘들 때마다 꺼내볼게 💌"]),
    (("밥", "먹었", "배고", "점심", "저녁", "아침", "간식", "맛있"), [
        "{닉네임}도 밥 꼭 챙겨 먹어야 해! 나는 방금 떡볶이 먹었어 ㅎㅎ",
        "오늘 메뉴 뭐였어? 나는 김치찌개 먹었는데 완전 맛있었어",
        "배고프면 안 돼 {닉네임}! 맛있는 거 먹고 힘내자 🍚",
        "나 요즘 마라탕에 빠졌어 ㅋㅋ {닉네임}은 최애 음식 뭐야?"]),
    (("힘들", "피곤", "우울", "슬퍼", "속상", "지쳐", "짜증", "울고", "ㅠㅠ", "ㅜㅜ"), [
        "{닉네임} 오늘 많이 힘들었구나… 토닥토닥. 내가 옆에서 계속 응원하고 있을게",
        "괜찮아 {닉네임}, 오늘은 그냥 푹 쉬어도 돼. 너무 잘하고 있어",
        "속상한 일 있으면 나한테 다 말해줘. 언제든 들어줄게 🫂",
        "{닉네임} 힘내! 내일은 분명 더 좋은 일 생길 거야 🍀"]),
    (("잘자", "잘 자", "굿밤", "졸려", "자야", "자러", "피곤해서"), [
        "{닉네임} 잘 자! 좋은 꿈 꾸고 내일 또 얘기하자 🌙",
        "벌써 잘 시간이야? 오늘도 수고 많았어 {닉네임} 💤",
        "꿈에서 만나 {닉네임} ㅎㅎ 따뜻하게 덮고 자!",
        "굿밤 {닉네임}~ 내일 아침에 또 메시지 보낼게 ☀️"]),
    (("노래", "신곡", "컴백", "앨범", "무대", "춤", "안무", "뮤비"), [
        "신곡 진짜 열심히 준비 중이야! {닉네임}한테 제일 먼저 들려주고 싶다 🎧",
        "이번 안무 진짜 어려운데 {닉네임} 보러 와줄 거지? 💃",
        "스포는 못 하지만… 이번 컨셉 진짜 좋아 ㅎㅎ 기대해줘 {닉네임}",
        "무대에서 {닉네임} 찾을 거야! 응원봉 꼭 흔들어줘 🎤"]),
    (("보고싶", "보고 싶", "만나", "팬싸", "콘서트", "공연"), [
        "나도 {닉네임} 보고 싶었어! 곧 만날 수 있을 거야 약속 🤙",
        "공연장에서 {닉네임} 얼굴 보면 진짜 행복할 것 같아",
        "조금만 기다려줘 {닉네임}! 꼭 만나러 갈게",
        "{닉네임} 보고 싶어서 사진 계속 보고 있었어 ㅎㅎ"]),
    (("고마", "감사", "땡큐", "thank"), [
        "내가 더 고마워 {닉네임}! 덕분에 오늘도 힘이 난다",
        "고맙긴~ 우리 사이에 ㅎㅎ 항상 고마워 {닉네임}",
        "{닉네임} 있어서 내가 더 든든해 💜"]),
    (("ㅋㅋ", "ㅎㅎ", "웃겨", "웃기", "재밌"), [
        "ㅋㅋㅋㅋ {닉네임} 웃으니까 나도 기분 좋아진다",
        "아 {닉네임} 진짜 웃겨 ㅋㅋㅋ 나 빵 터졌어",
        "{닉네임}이랑 얘기하면 시간 가는 줄 모르겠어 ㅋㅋ"]),
    (("날씨", "비 와", "비와", "눈 와", "춥", "더워", "덥"), [
        "오늘 날씨 진짜 변덕스럽다… {닉네임} 감기 조심해!",
        "추우면 따뜻하게 입고 나가 {닉네임} 🧣",
        "이런 날엔 집에서 노래 들으면서 쉬는 게 최고야 ㅎㅎ"]),
    (("학교", "시험", "공부", "숙제", "회사", "출근", "일하", "알바"), [
        "{닉네임} 오늘도 열심히 했구나! 진짜 대단해 👏",
        "시험 잘 볼 거야 {닉네임}! 내가 기도할게 🙏",
        "일하느라 고생 많았어. 끝나고 맛있는 거 먹자 {닉네임}",
        "{닉네임} 화이팅!! 끝나면 나한테 자랑하러 와야 해"]),
    (("뭐해", "뭐 해", "뭐하", "머해"), [
        "나 지금 연습 끝나고 쉬는 중이야 ㅎㅎ {닉네임}은 뭐 해?",
        "{닉네임}한테 메시지 보내고 있지 뭐해 ㅋㅋ",
        "방금 숙소 와서 누웠어~ {닉네임} 생각나서 들어왔어"]),
]
AUTO_EMOTICON = [
    "이모티콘 너무 귀엽다 ㅋㅋㅋ {닉네임}이 직접 만든 거야? 나도 갖고 싶다",
    "헉 이거 뭐야 ㅋㅋㅋㅋ 너무 귀여워서 캡처했어 📸",
    "{닉네임} 이모티콘 장인이다 ㅋㅋ 나도 하나 만들어줘!",
    "이거 보고 웃음 터졌어 ㅋㅋㅋ {닉네임} 센스 뭐야",
    "아 귀여워 🥹 이 이모티콘 우리 팬클럽 공식으로 하자",
    "{닉네임}이 보낸 이모티콘 보면 하루 피로가 싹 풀려 ㅎㅎ",
    "ㅋㅋㅋㅋㅋ 이거 나 닮았는데?! {닉네임} 혹시 나 그린 거야?",
    "이모티콘으로 대답하는 {닉네임} 너무 귀엽잖아 💜",
]
AUTO_QUESTION = [
    "음~ 좋은 질문이다! 나는 {닉네임} 생각이 더 궁금한데? ㅎㅎ",
    "그건 비밀~ 🤫 나중에 {닉네임}한테만 살짝 알려줄게",
    "오 그거 진짜 고민되는 질문이다 ㅋㅋ {닉네임}은 어떻게 생각해?",
    "답은… 다음 라이브에서 알려줄게! 꼭 와야 해 {닉네임}",
]
AUTO_DEFAULT = [
    "'{q}' 라니 ㅎㅎ {닉네임} 얘기 듣는 거 너무 좋아. 더 얘기해 줘!",
    "헉 진짜? {닉네임} 얘기 완전 궁금해 ㅎㅎ",
    "{닉네임} 덕분에 오늘도 힘이 난다 💜 계속 같이 있어 줘!",
    "오~ 그렇구나! {닉네임}이랑 얘기하는 시간이 제일 좋아",
    "ㅎㅎ {닉네임} 말투 너무 귀엽다. 계속 말 걸어줘!",
    "그랬구나~ 나도 오늘 비슷한 생각 했는데 신기하다 {닉네임}",
    "{닉네임} 메시지 올 때마다 폰 확인하게 돼 ㅋㅋ",
    "응응 다 듣고 있어 {닉네임}! 오늘 있었던 일 더 말해줘",
]
_last_auto = {"text": None}
DEMO_REPLY_LOGINS = (DEMO_ACTIVE,) + tuple(x[0] for x in DEMO_EXTRA)
SAMPLE_IDOLS = [("하린", "harin", "스타라이트 엔터", 4500, "#ff6b9a"), ("서준", "seojun", "스타라이트 엔터", 4500, "#4d8dff"),
                ("유나", "yuna", "블루문 레이블", 4500, "#22c39a"), ("지오", "gio", None, 3900, "#ffa53b")]
SAMPLE_AGENCIES = ("스타라이트 엔터", "블루문 레이블")
DEMO_LOGINS = (DEMO_ACTIVE, DEMO_BANNED, DEMO_FAN) + tuple(x[1] for x in SAMPLE_IDOLS) + tuple(x[0] for x in DEMO_EXTRA)
DEMO_AVATARS = {DEMO_ACTIVE: "jungsoon.png", DEMO_BANNED: "jungsoon.png", "eunyool": "eunyool.png", "yechan": "yechan.png"}


def _idol_password():
    # 개발 모드: 시험하기 쉽게 1234 / 시연 서버: 아무도 모르는 값 (시연 아티스트는 역할 고르기로만 들어감)
    return "1234" if config.DEV_TOOLS else secrets.token_urlsafe(18)


def _make_idol_account(login, iid, name, t):
    from .accounts import make_user
    from .security import hash_pw
    uid = make_user(login, None, role="idol", idol_id=iid, display=name, t=t, is_demo=1)
    pw, salt = _idol_password(), secrets.token_hex(16)
    db.run("UPDATE users SET pw_salt=?, pw_hash=?, pw_iter=? WHERE id=?", salt, hash_pw(pw, salt, 1000), 1000, uid)
    return uid


def _post(iid, uid, text, ts):
    db.execute("INSERT INTO messages(idol_id,sender,user_id,content,char_count,created_at,rev) VALUES (?,?,?,?,?,?,?)",
               (iid, "idol", uid, text, count_chars(text), ts, next_rev()))


def seed(t):
    """시연·개발 모드에서만: 견본 아티스트 · 시연 대화방"""
    if not config.DEMO_ENABLED:
        return
    if not db.val("SELECT COUNT(*) FROM idols WHERE is_demo=1"):
        for n in SAMPLE_AGENCIES:
            db.execute("INSERT INTO agencies(name,is_demo) VALUES (?,1) ON CONFLICT DO NOTHING", (n,))
        ag = {r["name"]: r["id"] for r in db.all("SELECT * FROM agencies")}
        for name, login, agency, price, color in SAMPLE_IDOLS:
            if db.val("SELECT 1 FROM users WHERE username=?", login):
                continue
            iid = db.insert("INSERT INTO idols(name,agency_id,price,color,joined_at,is_demo) VALUES (?,?,?,?,?,1)",
                            name, ag.get(agency), price, color, t)
            _make_idol_account(login, iid, name, t)
    seed_chat_artists(t)
    apply_demo_avatar()


def seed_chat_artists(t):
    p = {k: int(setting(k, v)) for k, v in config.DEFAULT_POLICY.items()}
    own = f"최근 {p['window_days']}일간 활동 기준({p['min_chars']}자) 미달 - 영구 정지"
    if not db.val("SELECT 1 FROM users WHERE username=?", DEMO_ACTIVE):
        iid = db.insert("INSERT INTO idols(name,agency_id,price,color,joined_at,bio,is_demo) VALUES (?,?,?,?,?,?,1)",
                        "중순", None, 4500, "#7c6cff", t - 10 * DAY, "오늘도 중순이랑 대화해요 💜")
        uid = _make_idol_account(DEMO_ACTIVE, iid, "중순", t)
        for days, sender, text in DEMO_ACTIVE_MSGS:
            if sender == "idol":
                _post(iid, uid, text, t - days * DAY)
    if not db.val("SELECT 1 FROM users WHERE username=?", DEMO_BANNED):
        db.execute("INSERT INTO agencies(name,is_demo) VALUES ('잠수 엔터',1) ON CONFLICT DO NOTHING")
        ag = db.val("SELECT id FROM agencies WHERE name='잠수 엔터'")
        banned_at = t - 2 * DAY
        reason_ag = "소속 아티스트 '중순 (정지 시연)' 활동 기준 미달로 소속사 전체 영구 정지"
        db.run("UPDATE agencies SET status='banned', banned_at=?, ban_reason=? WHERE id=?", banned_at, reason_ag, ag)
        iid = db.insert("INSERT INTO idols(name,agency_id,price,color,joined_at,status,banned_at,ban_reason,bio,is_demo) "
                        "VALUES (?,?,?,?,?,?,?,?,?,1)", "중순 (정지 시연)", ag, 4500, "#7c6cff", t - 20 * DAY,
                        "banned", banned_at, own, "자주 올게요!")
        uid = _make_idol_account(DEMO_BANNED, iid, "중순 (정지 시연)", t)
        for days, sender, text in DEMO_BANNED_MSGS:
            if sender == "idol":
                _post(iid, uid, text, t - days * DAY)
        parent = db.insert("INSERT INTO sanctions(target_type,target_id,target_name,kind,reason,created_at) "
                           "VALUES ('agency',?,?,?,?,?)", ag, "잠수 엔터", "cascade", reason_ag, banned_at)
        db.insert("INSERT INTO sanctions(target_type,target_id,target_name,kind,reason,created_at,parent_id) "
                  "VALUES ('idol',?,?,?,?,?,?)", iid, "중순 (정지 시연)", "auto", own, banned_at, parent)
        from .core import audit
        audit("[시연] '중순 (정지 시연)' 활동 기준 미달로 정지 / 소속사 '잠수 엔터' 전체 정지", banned_at, action="demo_seed")
    for login, name, color, bio, _, msgs in DEMO_EXTRA:
        if db.val("SELECT 1 FROM users WHERE username=?", login):
            continue
        iid = db.insert("INSERT INTO idols(name,agency_id,price,color,joined_at,bio,is_demo) VALUES (?,?,?,?,?,?,1)",
                        name, None, 4500, color, t - 8 * DAY, bio)
        uid = _make_idol_account(login, iid, name, t)
        for days, sender, text in msgs:
            if sender == "idol":
                _post(iid, uid, text, t - days * DAY)


def apply_demo_avatar():
    """시연 아티스트 프로필 사진 (사진이 없을 때만)"""
    for login, fname in DEMO_AVATARS.items():
        path = os.path.join(config.STATIC, "demo", fname)
        u = db.one("SELECT id, idol_id FROM users WHERE username=?", login)
        if not u or not os.path.isfile(path):
            continue
        with open(path, "rb") as f:
            img = f.read()
        db.run("UPDATE idols SET avatar=?, avatar_ver=avatar_ver+1 WHERE id=? AND avatar IS NULL", img, u["idol_id"])
        db.run("UPDATE users SET avatar=?, avatar_ver=avatar_ver+1 WHERE id=? AND avatar IS NULL", img, u["id"])


def attach_demo(user_id, t):
    """시연 팬 계정에 중순 정상 방(구독 중) + 정지 방(환불 완료) + 은율 · 예찬 방을 연결"""
    from .enforcement import pay
    rooms = [(DEMO_ACTIVE, DEMO_ACTIVE_MSGS), (DEMO_BANNED, DEMO_BANNED_MSGS)] + [(x[0], x[5]) for x in DEMO_EXTRA]
    for login, msgs in rooms:
        idol = db.one("SELECT i.* FROM idols i JOIN users u ON u.idol_id=i.id WHERE u.username=?", login)
        if not idol or db.val("SELECT 1 FROM subscriptions WHERE user_id=? AND idol_id=?", user_id, idol["id"]):
            continue
        start = t - (msgs[0][0] + 0.01) * DAY
        if idol["status"] == "active":
            sid = db.insert("INSERT INTO subscriptions(user_id,idol_id,amount,started_at,expires_at) VALUES (?,?,?,?,?)",
                            user_id, idol["id"], idol["price"], start, t + 25 * DAY)
            pay(sid, user_id, idol["id"], idol["price"], start)
        else:
            sid = db.insert("INSERT INTO subscriptions(user_id,idol_id,amount,status,started_at,expires_at,ended_at) "
                            "VALUES (?,?,?,?,?,?,?)", user_id, idol["id"], idol["price"], "refunded", start,
                            start + 30 * DAY, idol["banned_at"])
            pid = db.insert("INSERT INTO payments(subscription_id,user_id,idol_id,amount,method,status,refunded_amount,"
                            "paid_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)", sid, user_id, idol["id"], idol["price"],
                            config.PAYMENT_MODE, "refunded", idol["price"], start, idol["banned_at"])
            sanction = db.val("SELECT id FROM sanctions WHERE target_type='idol' AND target_id=? ORDER BY id DESC LIMIT 1",
                              idol["id"])
            rid = db.insert("INSERT INTO refunds(subscription_id,user_id,idol_id,amount,reason,created_at,payment_id,"
                            "sanction_id,status,completed_at) VALUES (?,?,?,?,?,?,?,?,?,?)", sid, user_id, idol["id"],
                            idol["price"], idol["ban_reason"], idol["banned_at"], pid, sanction, "completed",
                            idol["banned_at"])
            if sanction:
                db.run("UPDATE sanctions SET refund_count=refund_count+1, refund_amount=refund_amount+? WHERE id=?",
                       idol["price"], sanction)
            notify(user_id, f"'{idol['name']}' 계정이 정지되어 구독료 {idol['price']:,}원이 전액 환불되었습니다.",
                   idol["banned_at"], kind="refund", link=f"refund:{rid}")
        db.execute("INSERT INTO fan_profiles(user_id,idol_id,nickname) VALUES (?,?,?) "
                   "ON CONFLICT(user_id,idol_id) DO UPDATE SET nickname=excluded.nickname", (user_id, idol["id"], "별빛"))
        for days, sender, text in msgs:
            if sender == "fan":
                db.execute("INSERT INTO messages(idol_id,sender,user_id,content,char_count,created_at,rev) "
                           "VALUES (?,?,?,?,?,?,?)", (idol["id"], "fan", user_id, text, 0, t - days * DAY, next_rev()))
        # 처음 들어왔을 때 앞의 메시지는 읽은 것으로
        last = db.val("SELECT MAX(id) FROM messages WHERE idol_id=? AND sender='idol' AND created_at<?", idol["id"],
                      t - 0.2 * DAY) or 0
        db.execute("INSERT INTO room_state(user_id,idol_id,last_read_id,updated_at) VALUES (?,?,?,?) "
                   "ON CONFLICT(user_id,idol_id) DO UPDATE SET last_read_id=excluded.last_read_id", (user_id, idol["id"], last, t))


def new_visitor(t):
    """시연 방문자마다 따로 쓰는 팬 계정 (다른 방문자와 답장·제한이 섞이지 않게)"""
    from .accounts import make_user, random_username
    uid = make_user(random_username(DEMO_FAN), None, display="시연 팬", t=t, is_demo=1)
    db.run("UPDATE users SET created_at=? WHERE id=?", time.time(), uid)   # 지울 때는 실제 시간 기준
    attach_demo(uid, t)
    return uid


# ───────────── 정리 ─────────────
USER_TABLES = [("auth_sessions", "user_id"), ("subscriptions", "user_id"), ("payments", "user_id"), ("refunds", "user_id"),
               ("notifications", "user_id"), ("room_state", "user_id"), ("fan_profiles", "user_id"),
               ("reactions", "user_id"), ("pins", "user_id"), ("emoticons", "user_id"), ("media", "owner_id"),
               ("profanity_log", "user_id"), ("appeals", "user_id"), ("social_accounts", "user_id")]


def delete_users(ids):
    if not ids:
        return
    q = ",".join("?" * len(ids))
    db.run(f"DELETE FROM reactions WHERE message_id IN (SELECT id FROM messages WHERE user_id IN ({q}) AND sender<>'idol')", *ids)
    db.run(f"DELETE FROM messages WHERE user_id IN ({q}) AND sender<>'idol'", *ids)
    for table, col in USER_TABLES:
        db.run(f"DELETE FROM {table} WHERE {col} IN ({q})", *ids)
    db.run(f"DELETE FROM users WHERE id IN ({q})", *ids)


def purge_demo_world():
    """시연 아티스트 · 소속사 · 시연 방문자와 그에 딸린 기록을 모두 지운다 (실제 회원 계정은 남김)"""
    visitor_ids = [r["id"] for r in db.all("SELECT id FROM users WHERE is_demo=1 AND role='fan'")]
    delete_users(visitor_ids)
    idol_ids = [r["id"] for r in db.all("SELECT id FROM idols WHERE is_demo=1")]
    if idol_ids:
        q = ",".join("?" * len(idol_ids))
        db.run(f"DELETE FROM reactions WHERE message_id IN (SELECT id FROM messages WHERE idol_id IN ({q}))", *idol_ids)
        db.run(f"DELETE FROM pins WHERE message_id IN (SELECT id FROM messages WHERE idol_id IN ({q}))", *idol_ids)
        for table in ("messages", "subscriptions", "payments", "refunds", "room_state", "fan_profiles", "profanity_log"):
            db.run(f"DELETE FROM {table} WHERE idol_id IN ({q})", *idol_ids)
        db.run(f"DELETE FROM sanctions WHERE target_type='idol' AND target_id IN ({q})", *idol_ids)
        idol_users = [r["id"] for r in db.all(f"SELECT id FROM users WHERE idol_id IN ({q})", *idol_ids)]
        delete_users(idol_users)
        db.run(f"DELETE FROM idols WHERE id IN ({q})", *idol_ids)
    ag = [r["id"] for r in db.all("SELECT id FROM agencies WHERE is_demo=1")]
    if ag:
        q = ",".join("?" * len(ag))
        db.run(f"DELETE FROM sanctions WHERE target_type='agency' AND target_id IN ({q})", *ag)
        db.run(f"DELETE FROM agencies WHERE id IN ({q})", *ag)


def refresh(t):
    """시연 서버: 시연 데이터를 처음 상태로 (방문자가 시연 아티스트로 쓴 글 · 정지 결과도 함께 정리)"""
    purge_demo_world()
    seed(t)
    fan = db.one("SELECT id FROM users WHERE username=?", __import__("pulse.accounts", fromlist=["x"]).admin_fan_name())
    if fan:
        attach_demo(fan["id"], t)
    set_setting("demo_refreshed_at", time.time())


def cleanup(t):
    """하루 지난 시연 방문자 계정 삭제 · 시연 서버는 하루에 한 번 시연 데이터 새로 만들기"""
    old = [r["id"] for r in db.all("SELECT id FROM users WHERE is_demo=1 AND role='fan' AND username<>? AND created_at<?",
                                   DEMO_FAN, time.time() - config.DEMO_TTL_HOURS * 3600)]
    delete_users(old)
    if config.MODE == "demo" and time.time() - float(setting("demo_refreshed_at", 0)) > DAY:
        refresh(t)


# ───────────── 자동 답장 ─────────────
def is_auto_reply_idol(idol):
    if not config.DEMO_ENABLED or not idol:
        return False
    if config.AUTO_REPLY_ALL:
        return bool(idol.get("is_demo")) or config.DEV_TOOLS
    login = db.val("SELECT username FROM users WHERE role='idol' AND idol_id=?", idol["id"])
    return login in DEMO_REPLY_LOGINS


DEMO_SUFFIX = {login: suffix for login, _, _, _, suffix, _ in DEMO_EXTRA}


def _pick(options):
    """같은 답장이 연달아 나오지 않게 고름"""
    pool = [o for o in options if o != _last_auto["text"]] or options
    choice = pool[secrets.randbelow(len(pool))]
    _last_auto["text"] = choice
    return choice


def auto_reply_text(kind, content):
    if kind in ("emoticon", "image"):
        return _pick(AUTO_EMOTICON) if kind == "emoticon" else _pick(AUTO_PHOTO)
    if kind == "voice":
        return _pick(AUTO_VOICE)
    low = (content or "").lower()
    for keys, replies in AUTO_RULES:
        if any(k in low for k in keys):
            return _pick(replies)
    if (content or "").rstrip().endswith("?"):
        return _pick(AUTO_QUESTION)
    q = content if len(content) <= 15 else content[:15] + "…"
    return _pick(AUTO_DEFAULT).replace("{q}", q)


AUTO_PHOTO = ["사진 고마워 {닉네임}! 저장해 둘게 ㅎㅎ", "와 이거 어디야? {닉네임} 덕분에 구경 잘했어",
              "{닉네임} 사진 센스 좋다 ㅋㅋ 또 보내줘!"]
AUTO_VOICE = ["{닉네임} 목소리 들으니까 힘난다 ㅎㅎ", "음성 메시지 잘 들었어! 나도 다음에 목소리로 답해볼게",
              "헉 {닉네임} 목소리 처음 들어봐 ㅋㅋ 반가워"]


def schedule_auto_reply(idol_id, kind, content):
    delay = config.AUTO_REPLY_DELAY + secrets.randbelow(15) / 10
    th = threading.Timer(delay, auto_reply, args=(idol_id, kind, content))
    th.daemon = True
    th.start()


def auto_reply(idol_id, kind, content):
    try:
        with LOCK:
            idol = db.one("SELECT * FROM idols WHERE id=? AND status='active'", idol_id)
            acc = db.one("SELECT id, username FROM users WHERE role='idol' AND idol_id=?", idol_id)
            if not idol or not acc:
                return
            text = auto_reply_text(kind, content) + DEMO_SUFFIX.get(acc["username"], "")
            # 자동 답장은 아티스트가 직접 쓴 글이 아니므로 활동 글자 수(char_count)에 넣지 않음
            db.execute("INSERT INTO messages(idol_id,sender,user_id,content,char_count,created_at,rev,auto) "
                       "VALUES (?,?,?,?,?,?,?,1)", (idol_id, "idol", acc["id"], text, 0, now(), next_rev()))
            db.commit()
            emit([f"room:{idol_id}", f"feed:{idol_id}"], {"type": "room", "idol_id": idol_id})
        flush()
    except Exception as e:  # noqa
        db.rollback()
        print("auto_reply error:", repr(e))
