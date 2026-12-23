"""욕설 · 성적 표현 가리기 (한/영 전환 없이 친 욕설 포함)"""
import re

_SEP = r"[\s0-9_.,!?~*^'\"`-]*"   # 글자 사이 끼워 넣는 우회 문자 (공백·숫자·기호)
BAD_WORDS = [
    # 욕설
    "씨발", "시발", "씨빨", "씨바", "씨팔", "시팔", "쓰발", "ㅅㅂ", "ㅆㅂ", "ㅅㅂㄹㅁ", "ㅂㅅ", "ㅄ", "ㅈㄴ", "ㅈㄹ",
    "병신", "븅신", "빙신", "개새끼", "개새기", "개색기", "개색히", "개세끼", "새끼", "쓰레기", "왜사냐", "닥쳐", "꺼져",
    "뒤져", "뒤질래", "좆", "좃같", "존나", "존니",
    "지랄", "염병", "엠창", "썅", "쌍년", "개년", "미친년", "미친놈", "미친새끼", "느금마", "니애미", "니미럴", "애미뒤",
    "엿같", "개같은", "개소리", "ㅈ같", "좆같", "ㅈㄹ하", "ㅁㅊ", "ㄲㅈ", "fuck", "shit", "bitch", "asshole", "motherfucker", "dick",
    # 성적 표현
    "섹스", "쎅스", "섹스해", "야동", "야사", "성기", "강간", "자위", "딸딸이", "꼴려", "꼴린", "따먹", "떡치", "애무",
    "오르가즘", "porn", "sex", "pussy", "nude",
    # 성적 비하 · 성매매
    "창녀", "창년", "창놈", "걸레년", "매춘", "원조교제", "몸팔", "섹파", "후장", "발정", "보빨", "보슬", "젖탱", "똥꼬충",
    # 기타 욕설 · 비하
    "씹새", "씹년", "씹창", "씹할", "씹덕", "좆밥", "호로새끼", "호로자식", "니애비", "느금애비", "느금", "찐따", "애자", "병신새끼",
    # 혐오 표현
    "한남충", "김치녀", "된장녀", "맘충", "틀딱", "급식충", "급식새끼", "짱깨", "쪽바리", "흑형",
]
# '보지마', '자지 않아' 같은 일상 표현은 제외
_SPECIAL = [r"보" + _SEP + r"지(?!\s*(마|말|않|도|못|만|는|를|요|그|면|\?))",
            r"자" + _SEP + r"지(?!\s*(마|말|않|도|못|만|는|를|요|그|면|\?))"]
BAD_RE = re.compile("|".join([_SEP.join(re.escape(c) for c in w) for w in sorted(BAD_WORDS, key=len, reverse=True)]
                             + _SPECIAL), re.IGNORECASE)


# ── 한/영 전환 안 하고 친 욕설 잡기 (예: TLQKF → 씨발, tlqkf → 시발) ──
_KEY = {"q": "ㅂ", "w": "ㅈ", "e": "ㄷ", "r": "ㄱ", "t": "ㅅ", "y": "ㅛ", "u": "ㅕ", "i": "ㅑ", "o": "ㅐ", "p": "ㅔ",
        "a": "ㅁ", "s": "ㄴ", "d": "ㅇ", "f": "ㄹ", "g": "ㅎ", "h": "ㅗ", "j": "ㅓ", "k": "ㅏ", "l": "ㅣ",
        "z": "ㅋ", "x": "ㅌ", "c": "ㅊ", "v": "ㅍ", "b": "ㅠ", "n": "ㅜ", "m": "ㅡ",
        "Q": "ㅃ", "W": "ㅉ", "E": "ㄸ", "R": "ㄲ", "T": "ㅆ", "O": "ㅒ", "P": "ㅖ"}
_CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
_JUNG = ["ㅏ", "ㅐ", "ㅑ", "ㅒ", "ㅓ", "ㅔ", "ㅕ", "ㅖ", "ㅗ", "ㅘ", "ㅙ", "ㅚ", "ㅛ", "ㅜ", "ㅝ", "ㅞ", "ㅟ", "ㅠ", "ㅡ", "ㅢ", "ㅣ"]
_JONG = ["", "ㄱ", "ㄲ", "ㄳ", "ㄴ", "ㄵ", "ㄶ", "ㄷ", "ㄹ", "ㄺ", "ㄻ", "ㄼ", "ㄽ", "ㄾ", "ㄿ", "ㅀ", "ㅁ", "ㅂ", "ㅄ",
         "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ"]
_VCOMB = {("ㅗ", "ㅏ"): "ㅘ", ("ㅗ", "ㅐ"): "ㅙ", ("ㅗ", "ㅣ"): "ㅚ", ("ㅜ", "ㅓ"): "ㅝ", ("ㅜ", "ㅔ"): "ㅞ",
          ("ㅜ", "ㅣ"): "ㅟ", ("ㅡ", "ㅣ"): "ㅢ"}
_CCOMB = {("ㄱ", "ㅅ"): "ㄳ", ("ㄴ", "ㅈ"): "ㄵ", ("ㄴ", "ㅎ"): "ㄶ", ("ㄹ", "ㄱ"): "ㄺ", ("ㄹ", "ㅁ"): "ㄻ", ("ㄹ", "ㅂ"): "ㄼ",
          ("ㄹ", "ㅅ"): "ㄽ", ("ㄹ", "ㅌ"): "ㄾ", ("ㄹ", "ㅍ"): "ㄿ", ("ㄹ", "ㅎ"): "ㅀ", ("ㅂ", "ㅅ"): "ㅄ"}
_CSPLIT = {v: k for k, v in _CCOMB.items()}


def _compose(jamos):
    """두벌식 자모 나열 → 한글 음절 조합"""
    out, cho, jung, jong = [], None, None, ""

    def flush():
        nonlocal cho, jung, jong
        if cho and jung:
            out.append(chr(0xAC00 + (_CHO.index(cho) * 21 + _JUNG.index(jung)) * 28 + _JONG.index(jong)))
        else:
            out.extend(x for x in (cho, jung) if x)
        cho, jung, jong = None, None, ""

    for j in jamos:
        if j not in _JUNG and j not in _CHO and j not in _JONG:
            flush()
            out.append(j)
            continue
        if j in _JUNG:
            if cho and jung and jong:            # 받침이 다음 글자 초성으로 넘어감
                if jong in _CSPLIT:
                    a, b = _CSPLIT[jong]
                    jong = a
                    flush()
                    cho = b
                else:
                    nxt = jong
                    jong = ""
                    flush()
                    cho = nxt if nxt in _CHO else None
                jung = j
            elif cho and jung and (jung, j) in _VCOMB:
                jung = _VCOMB[(jung, j)]
            elif cho and not jung:
                jung = j
            else:
                flush()
                out.append(j)
        else:
            if cho and jung:
                if not jong and j in _JONG:
                    jong = j
                elif jong and (jong, j) in _CCOMB:
                    jong = _CCOMB[(jong, j)]
                else:
                    flush()
                    cho = j
            else:
                flush()
                cho = j
    flush()
    return "".join(out)


def eng_to_kor(word, shift=True):
    return _compose([_KEY.get(c if shift else c.lower(), _KEY.get(c.lower(), c)) for c in word])


def mask_bad(text):
    """욕설·성적 표현을 같은 길이의 *로 가림 (한/영 전환 안 하고 친 욕설 포함)"""
    if not text:
        return text
    text = BAD_RE.sub(lambda m: "*" * len(re.sub(r"\s", "", m.group(0))), text)

    if not re.search(r"[A-Za-z]", text):
        return text
    segs = [(m.start(), m.end(), m.group(0)) for m in re.finditer(r"[A-Za-z]+|[^A-Za-z]+", text)]
    hide = set()
    for shift in (True, False):
        kor, spans = "", []
        for a, b, seg in segs:
            k = eng_to_kor(seg, shift) if seg[0].isascii() and seg[0].isalpha() else seg
            spans.append((len(kor), len(kor) + len(k), a, b, seg[0].isascii() and seg[0].isalpha()))
            kor += k
        for m in BAD_RE.finditer(kor):
            for ks, ke, a, b, is_eng in spans:
                if is_eng and ks < m.end() and ke > m.start():
                    hide.add((a, b))
    if not hide:
        return text
    out = list(text)
    for a, b in hide:
        out[a:b] = "*" * (b - a)
    return "".join(out)


def has_bad(text):
    return bool(text) and mask_bad(text) != text
