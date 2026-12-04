from http.server import BaseHTTPRequestHandler
import json
import os
import smtplib
import re
import html
import time
import random
import urllib.request
import urllib.parse
import urllib.error
import hmac
import hashlib
import base64
from concurrent.futures import ThreadPoolExecutor
import datetime as _dt
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.header import Header
from email.utils import formataddr, formatdate, make_msgid

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
DEFAULT_SMTP_EMAIL = os.environ.get("SMTP_EMAIL", "uldaemo.official@gmail.com")
DEFAULT_SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "").strip()
RESEND_FROM_EMAIL = os.environ.get("RESEND_FROM_EMAIL", "울대모 <noreply@uladaemo.app>").strip()
SESSION_SECRET = (
    os.environ.get("SESSION_SECRET")
    or os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    or os.environ.get("GITHUB_TOKEN")
    or "uldaemo-dev-session-secret-only"
).encode("utf-8")

# 전화번호·SNS 아이디·외부 연락처 탐지 정규식 (서버·클라이언트 공통 보안 기준)
CONTACT_BANNED_KEYWORDS = (
    "카톡", "카카오", "카카오톡", "톡디", "전번", "전화번호", "폰번", "번호", "연락처",
    "오픈채팅", "옵챗", "인스타", "인스타그램", "디엠", "라인", "디스코드",
    "텔레그램", "텔그", "페북", "페이스북", "kakao", "kakaotalk", "open.kakao",
    "insta", "instagram", "discord", "telegram",
)
CONTACT_PHONE_RE = re.compile(r"(?:01[016789]|공일공)[\s.\-]*\d{3,4}[\s.\-]*\d{4}")
CONTACT_EMAIL_RE = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
CONTACT_SNS_HANDLE_RE = re.compile(r"(?:^|\s)@[a-zA-Z0-9_.]{3,30}\b|(?:ig|id|카톡|인스타)\s*[:=]\s*[a-zA-Z0-9_.]{3,30}", re.I)
CONTACT_SOLICIT_RE = re.compile(r"(?:번호|폰|아이디|계정|연락)\s*(?:좀|알려|교환|줘|주실|주세요|뭐|어떻게|보내|남겨)", re.I)
ULSAN_UNIV_EMAIL_RE = re.compile(r"^[a-zA-Z0-9_.+-]+@(?:mail\.)?ulsan\.ac\.kr$", re.I)

# 로그인·OTP 시도 횟수 제한 (학번 + IP 기준 슬라이딩 윈도우, 메모리 기반)
_AUTH_RATE_BUCKETS = {}
_AUTH_RATE_WINDOW_SEC = 600
_AUTH_MAX_SID_IP_FAILS = 5
_AUTH_MAX_IP_FAILS = 20
_OTP_MAX_PER_WINDOW = 5


def _prune_rate_bucket(key: str, now_ts: float):
    arr = _AUTH_RATE_BUCKETS.get(key)
    if not arr:
        return []
    cutoff = now_ts - _AUTH_RATE_WINDOW_SEC
    pruned = [t for t in arr if t > cutoff]
    if pruned:
        _AUTH_RATE_BUCKETS[key] = pruned
    else:
        _AUTH_RATE_BUCKETS.pop(key, None)
    return pruned


def _check_rate_limit(key: str, limit: int):
    now_ts = time.time()
    arr = _prune_rate_bucket(key, now_ts)
    if len(arr) >= limit:
        retry_after = max(1, int(_AUTH_RATE_WINDOW_SEC - (now_ts - arr[0])))
        return False, retry_after
    return True, 0


def _record_rate_hit(key: str):
    now_ts = time.time()
    arr = _prune_rate_bucket(key, now_ts)
    arr.append(now_ts)
    _AUTH_RATE_BUCKETS[key] = arr


def _clear_rate_bucket(key: str):
    _AUTH_RATE_BUCKETS.pop(key, None)


# ---- 시간표 AI 스캔 보호장치 (토큰 낭비·악용 방지) ----
# 한도 값은 Vercel 환경변수로 조정할 수 있고, 기능 전체는 TIMETABLE_SCAN_ENABLED=0 으로 즉시 끌 수 있다.
def _env_int(name: str, default: int) -> int:
    try:
        v = int(str(os.environ.get(name, "")).strip() or default)
        return v if v >= 0 else default
    except Exception:
        return default


_TT_SCAN_DAILY_LIMIT = _env_int("TT_SCAN_DAILY_LIMIT", 3)        # 사용자당 하루 인식 횟수
_TT_SCAN_GLOBAL_DAILY = _env_int("TT_SCAN_GLOBAL_DAILY", 200)    # 전체 하루 인식 횟수
_TT_SCAN_COOLDOWN_SEC = _env_int("TT_SCAN_COOLDOWN_SEC", 30)     # 연속 요청 간 최소 간격
_TT_SCAN_MAX_B64 = 2_000_000                                     # base64 길이 상한 (약 1.5MB)
_TT_SCAN_CACHE_MS = 7 * 24 * 3600 * 1000                         # 같은 이미지 결과 재사용 기간
_TT_SCAN_LOCK_MS = 24 * 3600 * 1000                              # 한도 초과 반복 시 잠금 시간
_TT_SCAN_LIMIT_HITS_LOCK = 5                                     # 한도 초과 후 이 횟수 이상 재시도하면 잠금
_TT_INFLIGHT = set()                                             # 같은 인스턴스에서 동시에 처리 중인 사용자


def _tt_scan_enabled() -> bool:
    return os.environ.get("TIMETABLE_SCAN_ENABLED", "1").strip().lower() not in ("0", "false", "off", "no")


def _kst_day() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(time.time() + 9 * 3600))


def _tt_detect_image(raw_b64: str):
    """base64 이미지의 실제 형식(JPEG/PNG/WebP)을 헤더로 확인한다. 아니면 (None, None)."""
    try:
        blob = base64.b64decode(raw_b64, validate=True)
    except Exception:
        return None, None
    if blob[:3] == b"\xff\xd8\xff":
        return "image/jpeg", blob
    if blob[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png", blob
    if blob[:4] == b"RIFF" and blob[8:12] == b"WEBP":
        return "image/webp", blob
    return None, None


def _tt_scan_remaining_for(user_obj: dict, is_adm: bool):
    """내 프로필 응답용 남은 인식 횟수 (읽기 전용). 관리자는 한도가 없어 None. 값이 없는 기존 가입자는 하루 한도 전체."""
    if is_adm or not isinstance(user_obj, dict):
        return None
    if int(user_obj.get("tt_scan_lock_until") or 0) > int(time.time() * 1000):
        return 0
    if user_obj.get("tt_scan_day") != _kst_day():
        return _TT_SCAN_DAILY_LIMIT
    left_count = _TT_SCAN_DAILY_LIMIT - int(user_obj.get("tt_scan_count") or 0)
    left_attempts = _TT_SCAN_DAILY_LIMIT * 3 - int(user_obj.get("tt_scan_attempts") or 0)
    return max(0, min(left_count, left_attempts))


def _tt_scan_gate(db_obj: dict, actor_id: str, is_adm: bool, img_hash: str):
    """Gemini를 부르기 전 관문. 같은 이미지 캐시 → 잠금 → 쿨다운 → 사용자 한도 → 전체 한도 순으로 검사하고,
    통과하면 호출 횟수를 먼저 기록(예약)한 뒤 저장한다. 값이 없는 기존 가입자는 0으로 읽는다."""
    now_ms = int(time.time() * 1000)
    today = _kst_day()
    actor = (db_obj.get("users") or {}).get(actor_id)
    if not isinstance(actor, dict):
        return {"status": "deny", "code": 401, "message": "유효하지 않은 세션입니다. 다시 로그인해주세요."}

    if actor.get("tt_scan_day") != today:
        actor["tt_scan_day"] = today
        actor["tt_scan_count"] = 0
        actor["tt_scan_attempts"] = 0
        actor["tt_scan_limit_hits"] = 0
    count = int(actor.get("tt_scan_count") or 0)
    attempts = int(actor.get("tt_scan_attempts") or 0)
    remaining_now = None if is_adm else max(0, _TT_SCAN_DAILY_LIMIT - count)

    if not is_adm:
        lock_until = int(actor.get("tt_scan_lock_until") or 0)
        if lock_until > now_ms:
            return {"status": "deny", "code": 429, "retry_after": max(1, (lock_until - now_ms) // 1000), "remaining": 0,
                    "message": "반복 요청으로 AI 시간표 인식이 24시간 동안 제한됐어요. 시간표는 직접 입력할 수 있어요."}

    cache = actor.get("tt_scan_cache")
    if (isinstance(cache, dict) and cache.get("h") == img_hash and isinstance(cache.get("res"), dict)
            and now_ms - int(cache.get("at") or 0) < _TT_SCAN_CACHE_MS):
        return {"status": "cached", "result": cache["res"], "remaining": remaining_now}

    if not is_adm:
        elapsed = now_ms - int(actor.get("tt_scan_last_at") or 0)
        if elapsed < _TT_SCAN_COOLDOWN_SEC * 1000:
            wait_s = max(1, (_TT_SCAN_COOLDOWN_SEC * 1000 - elapsed + 999) // 1000)
            return {"status": "deny", "code": 429, "retry_after": wait_s,
                    "message": f"잠시 후 다시 시도해 주세요. ({wait_s}초 뒤)"}
        if count >= _TT_SCAN_DAILY_LIMIT or attempts >= _TT_SCAN_DAILY_LIMIT * 3:
            hits = int(actor.get("tt_scan_limit_hits") or 0) + 1
            actor["tt_scan_limit_hits"] = hits
            if hits >= _TT_SCAN_LIMIT_HITS_LOCK:
                actor["tt_scan_lock_until"] = now_ms + _TT_SCAN_LOCK_MS
            actor["updated_at"] = now_ms
            save_cloud_db(db_obj, sync_users=True, sync_posts=False)
            return {"status": "deny", "code": 429, "remaining": 0,
                    "message": f"오늘 AI 시간표 인식 {_TT_SCAN_DAILY_LIMIT}회를 모두 썼어요. 직접 입력하거나 내일 다시 시도해 주세요."}

    g = db_obj.get("tt_scan_global")
    if not isinstance(g, dict) or g.get("day") != today:
        g = {"day": today, "count": 0}
        db_obj["tt_scan_global"] = g
    if int(g.get("count") or 0) >= _TT_SCAN_GLOBAL_DAILY:
        return {"status": "deny", "code": 503,
                "message": "오늘 AI 시간표 인식 전체 한도에 도달했어요. 시간표는 직접 입력해 주세요."}

    g["count"] = int(g.get("count") or 0) + 1
    if not is_adm:
        actor["tt_scan_count"] = count + 1
        actor["tt_scan_attempts"] = attempts + 1
        actor["tt_scan_last_at"] = now_ms
    actor["updated_at"] = now_ms
    if not save_cloud_db(db_obj, sync_users=True, sync_posts=False):
        return {"status": "deny", "code": 503, "message": "일시적인 오류예요. 잠시 후 다시 시도해 주세요."}
    return {"status": "ok", "today": today,
            "remaining": None if is_adm else max(0, _TT_SCAN_DAILY_LIMIT - (count + 1))}


def _tt_scan_finish(actor_id: str, today: str, is_adm: bool, refund: bool, cache_entry=None):
    """Gemini 호출이 끝난 뒤 결과를 반영. 6초 가까이 지난 뒤이므로 DB를 새로 읽어 다른 변경을 덮어쓰지 않는다."""
    try:
        db2 = load_cloud_db(force=True)
        u = ((db2 or {}).get("users") or {}).get(actor_id) if isinstance(db2, dict) else None
        if not isinstance(u, dict):
            return
        if cache_entry is not None:
            u["tt_scan_cache"] = cache_entry
        if refund and not is_adm and u.get("tt_scan_day") == today:
            u["tt_scan_count"] = max(0, int(u.get("tt_scan_count") or 0) - 1)
        u["updated_at"] = int(time.time() * 1000)
        save_cloud_db(db2, sync_users=True, sync_posts=False)
    except Exception:
        pass


def _contains_contact_info(text: str) -> bool:
    t = str(text or "")
    tl = t.lower()
    if any(k in tl for k in CONTACT_BANNED_KEYWORDS):
        return True
    if CONTACT_PHONE_RE.search(t) or CONTACT_EMAIL_RE.search(t) or CONTACT_SNS_HANDLE_RE.search(t) or CONTACT_SOLICIT_RE.search(t):
        return True
    return False


def _strip_html_tags(text: str) -> str:
    s = str(text or "")
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(s).strip()


def _is_admin_user(u) -> bool:
    return isinstance(u, dict) and str(u.get("role") or "user").strip().lower() == "admin"


def _make_session_token(student_id: str, role: str = "user") -> str:
    exp = int(time.time()) + 30 * 24 * 3600
    r = "admin" if str(role).lower() == "admin" else "user"
    payload = f"{str(student_id).strip()}|{exp}|{r}"
    sig = hmac.new(SESSION_SECRET, payload.encode("utf-8"), hashlib.sha256).hexdigest()
    raw = f"{payload}|{sig}".encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def _verify_session_token(token: str, expected_sid: str = ""):
    if not token or not isinstance(token, str):
        return None
    try:
        decoded = base64.urlsafe_b64decode(token.encode("ascii")).decode("utf-8")
        parts = decoded.split("|")
        if len(parts) != 4:
            return None
        sid, exp_str, role_flag, sig = parts
        if int(exp_str) < int(time.time()):
            return None
        expected_sig = hmac.new(
            SESSION_SECRET,
            f"{sid}|{exp_str}|{role_flag}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return None
        if expected_sid and str(sid) != str(expected_sid).strip():
            return None
        return {"student_id": sid, "role": "admin" if role_flag in ("1", "admin") else "user"}
    except Exception:
        return None


def _make_otp_token(email: str, otp: str) -> str:
    exp = int(time.time()) + 600
    norm_email = str(email or "").strip().lower()
    payload = f"otp|{norm_email}|{str(otp).strip()}|{exp}"
    sig = hmac.new(SESSION_SECRET, payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(f"{exp}|{sig}".encode("utf-8")).decode("ascii")


def _verify_otp_token(token: str, email: str, otp: str) -> bool:
    if not token or not email or not otp:
        return False
    try:
        decoded = base64.urlsafe_b64decode(str(token).encode("ascii")).decode("utf-8")
        exp_str, sig = decoded.split("|", 1)
        if int(exp_str) < int(time.time()):
            return False
        norm_email = str(email).strip().lower()
        payload = f"otp|{norm_email}|{str(otp).strip()}|{exp_str}"
        expected = hmac.new(SESSION_SECRET, payload.encode("utf-8"), hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, expected)
    except Exception:
        return False


def _mask_uid(uid: str, viewer_id: str = "") -> str:
    s = str(uid or "").strip()
    if not s or s == "AI_BOT":
        return s
    if viewer_id and s == str(viewer_id).strip():
        return s
    digest = hmac.new(SESSION_SECRET, f"pub:{s}".encode("utf-8"), hashlib.sha256).hexdigest()[:10]
    return f"u_{digest}"


def _resolve_uid(raw_id: str, users_dict: dict) -> str:
    s = str(raw_id or "").strip()
    if not s:
        return ""
    if s in (users_dict or {}):
        return s
    if s.startswith("u_"):
        for real_uid in (users_dict or {}).keys():
            if _mask_uid(real_uid) == s:
                return str(real_uid)
    return s


_ULSAN_COLLEGES = (
    "아산아너스칼리지", "미래엔지니어링융합대학", "스마트도시융합대학",
    "경영·공공정책대학", "인문예술대학", "의과대학",
)
# index.html getBroadCollege()와 동일한 순서·패턴 (단과대 접두어가 없는 레거시 학과 문자열용)
_COLLEGE_GUESS_PATTERNS = (
    ("아산아너스칼리지", r"아산아너스|자율전공|자유전공"),
    ("의과대학", r"의과|의예|의학|간호|약학"),
    ("스마트도시융합대학", r"스마트도시|건축|도시|토목|건설|디자인|의류|패션|스포츠|체육"),
    ("경영·공공정책대학", r"경영|경제|회계|공공|행정|법학|사회|복지|경찰|아동"),
    ("인문예술대학", r"인문|글로벌인문|국어|국문|영어|영문|일어|중국|프랑스|스페인|역사|철학|예술|음악|미술"),
    ("미래엔지니어링융합대학", r"미래엔지니어링|모빌리티|기계|조선|항공|에너지|화공|화학공|신소재|첨단소재|반도체|전기|전자|ICT|IT|컴퓨터|소프트웨어|AI|인공지능|산업|데이터|수학|물리|화학|바이오|생명|식품영양|융합"),
)


def _split_college_dept(dept_raw):
    """저장된 department('단과대 · 학과' 또는 레거시 단일 문자열)를 (단과대, 학과명)으로 분리. 모르면 빈 문자열."""
    s = str(dept_raw or "").strip()
    if not s or s == "울산대":
        return "", ""
    if " · " in s:
        head, tail = s.split(" · ", 1)
        head, tail = head.strip(), tail.strip()
        if head in _ULSAN_COLLEGES:
            return head, tail
    for college, pat in _COLLEGE_GUESS_PATTERNS:
        if re.search(pat, s, re.I):
            return college, s
    return "", s


def _profile_flag(user_obj: dict, key: str, default: bool) -> bool:
    """프로필 공개 설정 읽기. 기존 가입자는 값이 없으므로 기본값을 적용 (DB 일괄 변경 없음)."""
    v = (user_obj or {}).get(key)
    return v if isinstance(v, bool) else default


def _post_meet_passed(p: dict, now_kst) -> bool:
    """약속 시각(KST)이 지났는지. 시각을 못 읽으면 종료·마감 상태로 판단한다."""
    import datetime
    md = str(p.get("meet_date") or "").strip()
    mt = str(p.get("meet_time") or "").strip()
    try:
        if md and mt and ":" in mt:
            kst = datetime.timezone(datetime.timedelta(hours=9))
            dt = datetime.datetime.strptime(f"{md} {mt[:5]}", "%Y-%m-%d %H:%M").replace(tzinfo=kst)
            return now_kst >= dt
    except Exception:
        pass
    return str(p.get("status") or "") in ("종료", "마감")


# ---- 매너온도 정책 (2026-12-03 개편) ----
TEMP_CAP = 42.0              # 활동으로 오를 수 있는 상한 (기존에 이미 높은 값은 깎지 않음)
TEMP_REVIEW_GAIN = 0.5       # 실제 만남이 확인된 좋은 후기 1건
TEMP_PAIR_COOLDOWN_DAYS = 7  # 같은 평가자 → 같은 상대는 7일에 한 번만 반영
TEMP_DAILY_GIVE_CAP = 3      # 평가자 1명이 하루(KST)에 온도를 올려줄 수 있는 횟수
TEMP_REPORT_PENALTY = 3.0
# 같은 평가자 → 같은 상대에게 이미 쓴 (후기없음 제외) 후기 수 n에 따른 온도 증가량. n>=3 이면 마지막 값.
REVIEW_TEMP_DECAY = (0.5, 0.25, 0.1, 0.0)
# 평가자 온도 보너스는 룰렛 티켓 정책으로 대체되어 0 (기록용 필드 actor_delta에만 남김)
REVIEW_ACTOR_TEMP_DECAY = (0.0, 0.0, 0.0, 0.0)

# 의심 후기 패턴 감지 임계값 (운영진 화면용, 자동 제재 없음)
SUSPECT_SWAP_DAYS = 30           # 맞교환: 이 기간(일) 안에서
SUSPECT_SWAP_MIN_REVIEWS = 3     # 서로 주고받은 후기 합계가 이 이상
SUSPECT_SWAP_MIN_POSTS = 3       # 서로 다른 번개 수가 이 이상
SUSPECT_SKEW_MIN_PRAISE = 5      # 편중: 받은 칭찬이 이 이상이고
SUSPECT_SKEW_RATIO = 0.6         # 한 사람에게서 받은 비율이 이 이상
SUSPECT_REPEAT_MIN_MEETS = 4     # 반복: 참여 번개가 이 이상이고
SUSPECT_REPEAT_RATIO = 0.7       # 같은 상대와 함께한 비율이 이 이상
ATTEND_TEMP_DAYS = 14        # 연속 출석 14일마다
ATTEND_TEMP_GAIN = 0.3       # 매너온도 +0.3°C (42°C 상한 적용)
ROULETTE_TEMP_GAIN = 0.1     # 룰렛 온도 칸 보상
ROULETTE_TEMP_WEEK_CAP = 0.3 # 룰렛으로 오를 수 있는 온도: 1인당 7일 0.3°C
TEMP_LOG_KEEP = 3000


def _temp_of(u: dict) -> float:
    try:
        return float(u.get("manner_temp") if u.get("manner_temp") is not None else 36.5)
    except Exception:
        return 36.5


def _log_temp_change(db_obj: dict, uid: str, before: float, after: float, reason: str, post_id: int = 0, kind: str = ""):
    """매너온도 변화 기록. 최상위 temp_logs에만 저장하고 본인에게는 자기 기록만 내려준다."""
    logs = db_obj.get("temp_logs")
    if not isinstance(logs, list):
        logs = []
    logs.append({
        "ts": int(time.time() * 1000),
        "uid": str(uid),
        "before": round(before, 2),
        "after": round(after, 2),
        "delta": round(after - before, 2),
        "reason": str(reason)[:60],
        "kind": str(kind)[:24],
        "post_id": int(post_id or 0),
    })
    db_obj["temp_logs"] = logs[-TEMP_LOG_KEEP:]


def _change_temp(db_obj: dict, uid: str, delta: float, reason: str, post_id: int = 0, kind: str = "") -> float:
    """온도 변경 + 기록. 상승은 42°C 상한(이미 넘은 값은 그대로), 하락은 0°C 하한. 실제 변화량을 돌려준다."""
    u = (db_obj.get("users") or {}).get(uid)
    if not isinstance(u, dict) or not delta:
        return 0.0
    before = _temp_of(u)
    if delta > 0:
        if before >= TEMP_CAP:
            return 0.0
        after = min(TEMP_CAP, round(before + delta, 2))
    else:
        after = max(0.0, round(before + delta, 2))
    if after == before:
        return 0.0
    u["manner_temp"] = after
    u["updated_at"] = int(time.time() * 1000)
    _log_temp_change(db_obj, uid, before, after, reason, post_id, kind)
    return round(after - before, 2)


def _post_member_ids(db_obj: dict, post_id: int) -> set:
    post = next((p for p in (db_obj.get("posts") or []) if isinstance(p, dict) and int(p.get("id") or 0) == int(post_id or 0)), None)
    if not post:
        return set()
    ids = {str(post.get("author_id") or "")}
    for a in (db_obj.get("applications") or []):
        if isinstance(a, dict) and int(a.get("post_id") or 0) == int(post_id) and a.get("status") == "승인됨":
            ids.add(str(a.get("applicant_id") or ""))
    ids.discard("")
    return ids


def _arrival_verified(db_obj: dict, post_id: int, uid: str) -> bool:
    ci = ((db_obj.get("arrival_checkins") or {}).get(str(post_id)) or {}).get(str(uid))
    return isinstance(ci, dict) and ci.get("verified") is True


# 신뢰 지표용 후기 키워드 → 화면 라벨 (타인 프로필 시트에 막대로 보여줌)
_PRAISE_LABELS = (
    ("시간 약속을 잘 지켜요", "약속 시간을 잘 지켜요"),
    ("대화가 즐거워요", "대화가 편안해요"),
    ("친절해요", "친절하고 매너가 좋아요"),
    ("배려심이 넘쳐요", "배려심이 있어요"),
)
_RELIABILITY_MIN_MEETS = 5  # 이 횟수 미만이면 약속 이행률 대신 '신규 학우'로 표시


def _compute_public_stats(posts, apps, reviews, users, review_queue):
    """학우별 공개 행동 기록. 학번·후기 원문 없이 집계값만 만든다.
    meets: 약속 시각이 지난 번개에 실제 매칭돼 참여한 횟수 (취소된 번개·혼자 연 번개 제외)
    reliability: (참여 - 확정 노쇼) / 참여, 참여 5회 미만이면 None
    praise: 후기 키워드별 "서로 다른 작성자 수" (후기없음 제외, 같은 사람이 여러 번 줘도 1)
    praise_givers: 후기를 쓴 서로 다른 작성자 수 / met_unique: 함께한 서로 다른 학우 수
    praise_total: 호환용 전체 후기 건수 (UI는 praise_givers 사용). 누가 줬는지는 내려주지 않는다."""
    import datetime
    now_kst = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    approved = {}
    for a in apps:
        if a.get("status") == "승인됨" and a.get("post_id") is not None:
            approved.setdefault(int(a.get("post_id")), []).append(str(a.get("applicant_id") or ""))
    meets = {}
    met_with = {}
    for p in posts:
        pid = p.get("id")
        if pid is None or str(p.get("status") or "") == "취소됨":
            continue
        members = approved.get(int(pid)) or []
        if not members or not _post_meet_passed(p, now_kst):
            continue
        group = {u for u in {str(p.get("author_id") or ""), *members} if u}
        for uid in group:
            meets[uid] = meets.get(uid, 0) + 1
            met_with.setdefault(uid, set()).update(group - {uid})
    praise = {}          # uid -> {keyword: {작성자 집합}}
    praise_total_raw = {}
    praise_givers = {}   # uid -> {작성자 집합}
    for r in reviews:
        if r.get("is_none"):
            continue
        uid = str(r.get("to_id") or "")
        kw = str(r.get("keyword") or "")
        giver = str(r.get("from_id") or "")
        if uid and kw and kw != "후기없음":
            praise.setdefault(uid, {}).setdefault(kw, set()).add(giver)
            praise_givers.setdefault(uid, set()).add(giver)
            praise_total_raw[uid] = praise_total_raw.get(uid, 0) + 1
    queue_noshow = {}
    for q in review_queue or []:
        if isinstance(q, dict) and q.get("report_type") == "noshow" and q.get("status") in ("gps_confirmed", "confirmed"):
            alias = str(q.get("target_alias") or "")
            queue_noshow[alias] = queue_noshow.get(alias, 0) + 1
    out = {}
    for uid, u in (users or {}).items():
        if not isinstance(u, dict):
            continue
        uid = str(uid)
        n_meets = meets.get(uid, 0)
        noshow = max(int(u.get("noshow_count") or 0), queue_noshow.get(_mask_uid(uid), 0))
        reliability = None
        if n_meets >= _RELIABILITY_MIN_MEETS:
            reliability = max(0, min(100, round((n_meets - min(noshow, n_meets)) * 100 / n_meets)))
        bucket = praise.get(uid, {})
        out[uid] = {
            "meets": n_meets,
            "met_unique": len(met_with.get(uid, ())),
            "reliability": reliability,
            "praise_total": praise_total_raw.get(uid, 0),
            "praise_givers": len(praise_givers.get(uid, ())),
            "praise": [[label, len(bucket.get(kw, ()))] for kw, label in _PRAISE_LABELS],
        }
    return out


def _review_ts_ms(r: dict) -> int:
    """후기 작성 시각(ms). id가 ms 타임스탬프면 그것을, 아니면 created_at 날짜(KST 자정)를 쓴다."""
    try:
        rid = int(r.get("id") or 0)
        if rid > 1700000000000:
            return rid
    except Exception:
        pass
    try:
        d = _dt.datetime.strptime(str(r.get("created_at") or "")[:10], "%Y-%m-%d").replace(tzinfo=_KST)
        return int(d.timestamp() * 1000)
    except Exception:
        return 0


def _detect_suspicious_review_patterns(posts, apps, reviews, users):
    """친구끼리 후기·번개를 돌려 온도를 올리는 의심 패턴 탐지 (운영진 전용 표시용, 자동 제재 없음).
    1) swap: 두 학우가 최근 SUSPECT_SWAP_DAYS일 안에 서로 후기를 주고받음 (합계·서로 다른 번개 수 기준)
    2) skew: 받은 칭찬 대부분이 한 사람에게서 옴
    3) repeat: 참여한 번개 대부분을 같은 상대와 함께함
    반환 항목은 학우를 _mask_uid 별칭과 닉네임으로만 표시하며 학번·이메일은 포함하지 않는다."""
    users = users if isinstance(users, dict) else {}
    now_ms = int(time.time() * 1000)
    since_ms = now_ms - SUSPECT_SWAP_DAYS * 24 * 3600 * 1000

    def _is_real(uid):
        u = users.get(uid)
        return isinstance(u, dict) and not u.get("is_test_account") and not _is_admin_user(u)

    def _who(uid):
        return {"alias": _mask_uid(uid), "nickname": str((users.get(uid) or {}).get("nickname") or "학우")}

    valid = [r for r in (reviews or []) if isinstance(r, dict) and not r.get("is_none") and r.get("from_id") and r.get("to_id")]
    out = []

    # 1) 맞교환
    pair_reviews = {}
    for r in valid:
        if _review_ts_ms(r) < since_ms:
            continue
        a, b = str(r["from_id"]), str(r["to_id"])
        if a == b or not (_is_real(a) and _is_real(b)):
            continue
        key = tuple(sorted((a, b)))
        pair_reviews.setdefault(key, []).append((a, b, r.get("post_id")))
    for (a, b), items in pair_reviews.items():
        dirs = {(x, y) for x, y, _ in items}
        post_ids = {pid for _, _, pid in items if pid is not None}
        if len(dirs) < 2 or len(items) < SUSPECT_SWAP_MIN_REVIEWS or len(post_ids) < SUSPECT_SWAP_MIN_POSTS:
            continue
        sev = "높음" if (len(items) >= SUSPECT_SWAP_MIN_REVIEWS * 2 or len(post_ids) >= SUSPECT_SWAP_MIN_POSTS + 2) else (
            "중간" if len(items) > SUSPECT_SWAP_MIN_REVIEWS else "낮음")
        out.append({
            "type": "swap", "label": "맞교환 후기",
            "users": [_who(a), _who(b)],
            "evidence": {"reviews": len(items), "posts": len(post_ids), "days": SUSPECT_SWAP_DAYS},
            "severity": sev,
        })

    # 2) 특정인 편중
    received = {}
    for r in valid:
        to, frm = str(r["to_id"]), str(r["from_id"])
        if to == frm or not _is_real(to):
            continue
        received.setdefault(to, {})
        received[to][frm] = received[to].get(frm, 0) + 1
    for to, givers in received.items():
        total = sum(givers.values())
        if total < SUSPECT_SKEW_MIN_PRAISE:
            continue
        top_giver, top_n = max(givers.items(), key=lambda kv: kv[1])
        ratio = top_n / total
        if ratio < SUSPECT_SKEW_RATIO:
            continue
        sev = "높음" if ratio >= 0.85 else ("중간" if ratio >= 0.72 else "낮음")
        out.append({
            "type": "skew", "label": "특정인 편중 칭찬",
            "users": [_who(to), _who(top_giver)],
            "evidence": {"praise_total": total, "from_top_giver": top_n, "ratio": round(ratio, 2)},
            "severity": sev,
        })

    # 3) 같은 상대와 반복 참여
    approved = {}
    for a in (apps or []):
        if isinstance(a, dict) and a.get("status") == "승인됨" and a.get("post_id") is not None:
            approved.setdefault(int(a["post_id"]), set()).add(str(a.get("applicant_id") or ""))
    meet_groups = []
    for p in (posts or []):
        if not isinstance(p, dict) or p.get("id") is None or str(p.get("status") or "") == "취소됨" or p.get("is_test_room"):
            continue
        members = approved.get(int(p["id"]))
        if not members:
            continue
        meet_groups.append({u for u in (members | {str(p.get("author_id") or "")}) if u})
    per_user_meets = {}
    per_pair_meets = {}
    for g in meet_groups:
        for u in g:
            per_user_meets[u] = per_user_meets.get(u, 0) + 1
            for v in g:
                if v != u:
                    per_pair_meets[(u, v)] = per_pair_meets.get((u, v), 0) + 1
    seen_repeat = set()
    for u, n_meets in per_user_meets.items():
        if n_meets < SUSPECT_REPEAT_MIN_MEETS or not _is_real(u):
            continue
        cands = [(v, c) for (x, v), c in per_pair_meets.items() if x == u and _is_real(v)]
        if not cands:
            continue
        partner, c = max(cands, key=lambda kv: kv[1])
        ratio = c / n_meets
        if ratio < SUSPECT_REPEAT_RATIO:
            continue
        pair_key = tuple(sorted((u, partner)))
        if pair_key in seen_repeat:
            continue
        seen_repeat.add(pair_key)
        sev = "높음" if (ratio >= 0.9 and n_meets >= SUSPECT_REPEAT_MIN_MEETS + 2) else ("중간" if ratio >= 0.8 else "낮음")
        out.append({
            "type": "repeat", "label": "같은 상대와 반복 참여",
            "users": [_who(u), _who(partner)],
            "evidence": {"meets": n_meets, "with_same_partner": c, "ratio": round(ratio, 2)},
            "severity": sev,
        })

    order = {"높음": 0, "중간": 1, "낮음": 2}
    out.sort(key=lambda x: order.get(x["severity"], 3))
    return out


# ---- 공강 메이트 (서버 계산) ----
# 상대의 시간표 원본은 응답에 내려가지 않으므로 겹침은 서버에서만 계산하고, "나와 겹치는 시간대"만 돌려준다.
# 규칙: 월~금, period 1~11(=9시~19시대 한 시간 단위). 그 한 시간에 수업이 조금이라도 걸치면 수업 중.
_TT_DAYS = ("월", "화", "수", "목", "금")
_TT_PERIODS = tuple(range(1, 12))
_KST = _dt.timezone(_dt.timedelta(hours=9))


def _tt_busy_map(u: dict):
    """사용자의 요일별 수업 period 집합. timetable_saved가 아니면 None."""
    if not isinstance(u, dict) or not u.get("timetable_saved"):
        return None
    busy = {d: set() for d in _TT_DAYS}
    blocks = u.get("timetable_blocks")
    if isinstance(blocks, list) and blocks:
        for b in blocks:
            if not isinstance(b, dict) or b.get("day") not in busy:
                continue
            try:
                sm = int(b.get("start_min"))
                em = int(b.get("end_min"))
            except Exception:
                continue
            if em <= sm:
                continue
            for h in range(max(9, sm // 60), min(19, (em - 1) // 60) + 1):
                busy[b["day"]].add(h - 8)
    else:
        tt = u.get("timetable")
        if not isinstance(tt, dict):
            return None
        for d in _TT_DAYS:
            for p in (tt.get(d) or []) if isinstance(tt.get(d), list) else []:
                try:
                    ip = int(p)
                except Exception:
                    continue
                if ip in _TT_PERIODS:
                    busy[d].add(ip)
    return busy


def _tt_format_ranges(periods) -> str:
    ps = sorted(periods)
    if not ps:
        return ""
    ranges = []
    start = end = ps[0]
    for p in ps[1:]:
        if p == end + 1:
            end = p
        else:
            ranges.append((start, end))
            start = end = p
    ranges.append((start, end))
    return ", ".join(f"{8 + s:02d}:00~{9 + e:02d}:00" for s, e in ranges)


def _safe_temp(v) -> float:
    try:
        return float(v) if v is not None else 36.5
    except Exception:
        return 36.5


def _compute_gonggang_mates(db_obj: dict, viewer_id: str, now=None):
    """요청한 본인 기준 공강 메이트 목록. 시간표가 없거나 저장하지 않았으면 빈 목록."""
    try:
        users = (db_obj or {}).get("users") or {}
        vid = str(viewer_id or "").strip()
        me = users.get(vid)
        my_busy = _tt_busy_map(me)
        if my_busy is None:
            return []
        now_kst = (now or _dt.datetime.now(_KST)).astimezone(_KST)
        today = now_kst.date()
        tomorrow = today + _dt.timedelta(days=1)
        wd_names = ("월", "화", "수", "목", "금", "토", "일")
        today_day = wd_names[today.weekday()]
        tm_day = wd_names[tomorrow.weekday()]
        my_free = {d: [p for p in _TT_PERIODS if p not in my_busy[d]] for d in _TT_DAYS}
        my_total_free = sum(len(v) for v in my_free.values())
        my_blocked = {str(x) for x in (me.get("blocked_users") or [])}

        mates = []
        for uid, u in users.items():
            uid_s = str(uid)
            if uid_s == vid or uid_s in my_blocked or not isinstance(u, dict):
                continue
            if u.get("is_suspended") or (not _is_admin_user(u) and int(u.get("report_count") or 0) >= 3):
                continue
            if vid in {str(x) for x in (u.get("blocked_users") or [])}:
                continue
            other_busy = _tt_busy_map(u)
            if other_busy is None:
                continue
            day_overlaps = []
            total = 0
            today_ps, tm_ps = [], []
            for d in _TT_DAYS:
                shared = [p for p in my_free[d] if p not in other_busy[d]]
                if not shared:
                    continue
                total += len(shared)
                day_overlaps.append({"day": d, "periods": shared})
                if d == today_day:
                    today_ps = shared
                if d == tm_day:
                    tm_ps = shared
            if total == 0:
                continue
            if today_ps:
                meet_date, meet_p = today, today_ps[0]
                hl = f"오늘 {_tt_format_ranges(today_ps)} 공강 겹침"
            elif tm_ps:
                meet_date, meet_p = tomorrow, tm_ps[0]
                hl = f"내일 {_tt_format_ranges(tm_ps)} 공강 겹침"
            else:
                first = day_overlaps[0]
                diff = (_TT_DAYS.index(first["day"]) - today.weekday()) % 7 or 7
                meet_date, meet_p = today + _dt.timedelta(days=diff), first["periods"][0]
                hl = f"{first['day']} {_tt_format_ranges(first['periods'])} 공강 겹침"
            mt = u.get("manner_temp")
            mates.append({
                "uid": _mask_uid(uid_s, vid),
                "overlap_hours": total,
                "pct": min(99, round(total / max(1, my_total_free) * 100)),
                "today_hours": len(today_ps),
                "highlight_text": hl,
                "day_overlaps": day_overlaps,
                "best_meet_date": meet_date.isoformat(),
                "best_meet_time": f"{8 + meet_p:02d}:00",
                "_temp": _safe_temp(mt),
            })
        mates.sort(key=lambda m: (-m["today_hours"], -m["overlap_hours"], -m["_temp"]))
        for m in mates:
            m.pop("_temp", None)
        return mates
    except Exception:
        return []


# ---- 채팅 읽음 표시 (사람별) ----
# 메시지의 read_by(읽은 멤버 id 목록)로 "아직 안 읽은 사람 수"를 계산한다.
# read_by가 없는 예전 메시지는 기존 is_read 플래그를 "모두 읽음/아무도 안 읽음"으로 해석한다.
def _room_member_ids(posts, apps, post_id) -> set:
    members = set()
    for p in posts or []:
        if isinstance(p, dict) and int(p.get("id") or 0) == int(post_id):
            members.add(str(p.get("author_id") or ""))
            break
    for a in apps or []:
        if isinstance(a, dict) and int(a.get("post_id") or 0) == int(post_id) and a.get("status") == "승인됨":
            members.add(str(a.get("applicant_id") or ""))
    members.discard("")
    return members


def _msg_readers(m: dict, member_ids: set) -> set:
    sender = str(m.get("sender_id") or "")
    recipients = set(member_ids) - {sender}
    rb = m.get("read_by")
    if isinstance(rb, list):
        return {str(x) for x in rb} & recipients
    return recipients if m.get("is_read") else set()


def _msg_read_fields(m: dict, viewer_id: str, member_ids: set):
    """(뷰어 기준 is_read, 내가 보낸 메시지의 안 읽은 인원 수)"""
    sender = str(m.get("sender_id") or "")
    recipients = set(member_ids) - {sender}
    readers = _msg_readers(m, member_ids)
    unread = len(recipients - readers)
    if str(viewer_id) == sender:
        return (1 if unread == 0 else 0), unread
    return (1 if str(viewer_id) in readers else 0), unread


def _sanitize_db_for_viewer(db_obj: dict, viewer_id: str = "", is_admin: bool = False):
    if not isinstance(db_obj, dict):
        return None
    vid = str(viewer_id or "").strip()
    if not vid:
        return None

    raw_posts = [p for p in (db_obj.get("posts") or []) if isinstance(p, dict) and p.get("id") not in (101, 102, 103)]
    apps = [a for a in (db_obj.get("applications") or []) if isinstance(a, dict)]
    msgs = [m for m in (db_obj.get("messages") or []) if isinstance(m, dict)]
    notifs = [n for n in (db_obj.get("notifications") or []) if isinstance(n, dict)]
    reviews = [r for r in (db_obj.get("reviews") or []) if isinstance(r, dict)]
    polls = [pl for pl in (db_obj.get("polls") or []) if isinstance(pl, dict)]
    talks = [t for t in (db_obj.get("plaza_talks") or []) if isinstance(t, dict)]
    users = db_obj.get("users") or {}

    # 1. 본인이 방장이거나 수락('승인됨')된 모임 ID 및 활성 파트너 ID 계산 (운영진 예외 없음)
    hosted_post_ids = set()
    accepted_post_ids = set()
    active_accepted_post_ids = set()
    pending_host_ids = set()
    approved_counts = {}
    posts_by_id = {}
    for p in raw_posts:
        pid = p.get("id")
        if pid is None:
            continue
        ipid = int(pid)
        posts_by_id[ipid] = p
        if str(p.get("author_id") or "") == vid:
            hosted_post_ids.add(ipid)
            accepted_post_ids.add(ipid)
            if str(p.get("status") or "모집중") == "모집중":
                active_accepted_post_ids.add(ipid)
    for a in apps:
        pid = a.get("post_id")
        if pid is None:
            continue
        ipid = int(pid)
        st_a = str(a.get("status") or "")
        if st_a == "승인됨":
            approved_counts[ipid] = approved_counts.get(ipid, 0) + 1
            if str(a.get("applicant_id") or "") == vid:
                accepted_post_ids.add(ipid)
                p_obj = posts_by_id.get(ipid)
                if p_obj and str(p_obj.get("status") or "모집중") == "모집중":
                    active_accepted_post_ids.add(ipid)
        elif st_a == "대기중" and str(a.get("applicant_id") or "") == vid:
            p_obj = posts_by_id.get(ipid)
            if p_obj:
                pending_host_ids.add(str(p_obj.get("author_id") or ""))

    accepted_partner_ids = {vid}
    for p in raw_posts:
        pid = p.get("id")
        if pid is not None and int(pid) in active_accepted_post_ids:
            accepted_partner_ids.add(str(p.get("author_id") or ""))
    for a in apps:
        pid = a.get("post_id")
        if pid is not None and int(pid) in active_accepted_post_ids and a.get("status") == "승인됨":
            accepted_partner_ids.add(str(a.get("applicant_id") or ""))
    # 신청 대기중(status='대기중')인 번개의 방장은 운영진 예외 없이 항상 비공개 처리
    accepted_partner_ids -= pending_host_ids
    accepted_partner_ids.add(vid)

    def pub_id(uid: str) -> str:
        return _mask_uid(uid, vid)

    def _public_verified_badges(u_obj: dict):
        badges = []
        if str(u_obj.get("email") or "").strip():
            badges.append("학교 인증")
        if int(u_obj.get("report_count") or 0) == 0:
            badges.append("노쇼 ZERO")
        if float(u_obj.get("manner_temp") if u_obj.get("manner_temp") is not None else 36.5) >= 38.0:
            badges.append("따뜻한 매너")
        return badges

    public_stats = _compute_public_stats(raw_posts, apps, reviews, users, db_obj.get("admin_review_queue"))

    # 2. 회원 응답 필터링 (일반 학생·관리자 공통):
    #    - 본인: 본인 프로필 전체(pw_hash 제외, role/report_count/bonus_score/streak_days 포함)
    #    - 타인(신청 대기중 포함 미승인 상태): nickname, avatar, manner_temp, verified_badges, public_stats, bio(한줄 소개), college(단과대)만
    #      (role, report_count, bonus_score, streak_days, department, mbti, keywords, email, gender, student_id 제외)
    #    - 타인(승인됨 파트너): mbti, keywords 추가 공개 + 상대의 공개 설정에 따라 college(기본 ON)·department(기본 OFF)
    #      (학번·학년은 어떤 경우에도 타인에게 내려주지 않음)
    safe_users = {}
    for uid, u in users.items():
        if not isinstance(u, dict):
            continue
        uid_str = str(uid)
        if uid_str == vid:
            su = dict(u)
            su["has_pw"] = bool(u.get("pw_hash"))
            su["role"] = "admin" if _is_admin_user(u) else "user"
            su["verified_badges"] = _public_verified_badges(u)
            su["public_stats"] = public_stats.get(uid_str)
            su["show_college"] = _profile_flag(u, "show_college", True)
            su["show_department"] = _profile_flag(u, "show_department", False)
            su.pop("pw_hash", None)
            su.pop("tt_scan_cache", None)  # 시간표 스캔 결과 캐시는 서버 내부용 (응답 크기 보호)
            su["temp_history"] = [
                {k: lg.get(k) for k in ("ts", "before", "after", "delta", "reason")}
                for lg in (db_obj.get("temp_logs") or [])
                if isinstance(lg, dict) and str(lg.get("uid")) == vid
            ][-20:][::-1]
            _scan_left = _tt_scan_remaining_for(u, _is_admin_user(u))
            if _scan_left is not None:
                su["tt_scan_remaining"] = _scan_left
            safe_users[vid] = su
        else:
            alias = _mask_uid(uid_str, vid)
            su = {
                "nickname": str(u.get("nickname") or "학우"),
                "avatar": str(u.get("avatar") or "🐶"),
                "manner_temp": float(u.get("manner_temp") if u.get("manner_temp") is not None else 36.5),
                "verified_badges": _public_verified_badges(u),
                "public_stats": public_stats.get(uid_str),
                # 한줄 자기소개는 수락 전(블라인드)에도 공개 (최대 60자)
                "bio": str(u.get("bio") or "")[:60],
            }
            _college, _dept_name = _split_college_dept(u.get("department"))
            if _college:
                # 블라인드(수락 전)에는 큰 분류인 단과대까지만 보여준다.
                su["college"] = _college
            if uid_str in accepted_partner_ids:
                # 수락 후에는 상대의 공개 설정을 따른다 (기본: 단과대 ON, 학과 OFF). 단과대를 끈 학우는 수락 후 숨긴다.
                su.pop("college", None)
                if _college and _profile_flag(u, "show_college", True):
                    su["college"] = _college
                if _dept_name and _profile_flag(u, "show_department", False):
                    su["department"] = _dept_name
                su["mbti"] = str(u.get("mbti") or "모름/비공개")
                su["bio"] = str(u.get("bio") or "")
                su["keywords"] = list(u.get("keywords") or [])
            safe_users[alias] = su

    # 3. 번개: 공개 필드만 반환 + 작성자 ID 별칭화 + 수락 인원수(accepted_count) 포함
    safe_posts = []
    for p in raw_posts:
        if (p.get("is_test_room") or str(p.get("title") or "") == "채팅 테스트용 번개 방 ⚡") and str(p.get("author_id") or "") != vid:
            continue
        pid = p.get("id")
        ipid = int(pid) if pid is not None else 0
        safe_posts.append({
            "id": pid,
            "author_id": pub_id(p.get("author_id")),
            "title": str(p.get("title") or ""),
            "category": str(p.get("category") or ""),
            "location": str(p.get("location") or ""),
            "meet_date": str(p.get("meet_date") or ""),
            "meet_time": str(p.get("meet_time") or ""),
            "max_participants": int(p.get("max_participants") or 2),
            "accepted_count": 1 + approved_counts.get(ipid, 0),
            "meeting_style": str(p.get("meeting_style") or ""),
            "status": str(p.get("status") or "모집중"),
            "is_official": bool(p.get("is_official")),
            "is_boosted": bool(p.get("is_boosted")),
            "boosted_at": p.get("boosted_at"),
            "created_at": p.get("created_at"),
            "updated_at": p.get("updated_at"),
        })

    # 4. 신청 내역: 내가 신청한 건과 내가 만든 번개에 들어온 건만 반환
    safe_apps = []
    for a in apps:
        pid = a.get("post_id")
        ipid = int(pid) if pid is not None else 0
        ap_id = str(a.get("applicant_id") or "")
        if ap_id == vid or ipid in hosted_post_ids:
            safe_apps.append({
                "id": a.get("id"),
                "post_id": pid,
                "applicant_id": pub_id(ap_id),
                "status": str(a.get("status") or "대기중"),
                "updated_at": a.get("updated_at"),
            })

    # 5. 채팅: 수락된 참여자(방장 포함)에게만 해당 방 메시지 반환 (관리자 일반 응답에도 타인 방 메시지 미포함)
    safe_msgs = []
    _room_members_cache = {}
    for m in msgs:
        pid = m.get("post_id")
        if pid is None:
            continue
        ipid = int(pid)
        if ipid not in accepted_post_ids:
            continue
        if ipid not in _room_members_cache:
            _room_members_cache[ipid] = _room_member_ids(raw_posts, apps, ipid)
        if vid in [str(u) for u in (m.get("hidden_for") or [])]:
            continue
        is_del_all = bool(m.get("deleted_all"))
        sm = {
            "id": m.get("id"),
            "post_id": pid,
            "sender_id": "AI_BOT" if m.get("sender_id") == "AI_BOT" else pub_id(m.get("sender_id")),
            "text": "" if is_del_all else (_strip_html_tags(m.get("text")) if m.get("sender_id") == "AI_BOT" else str(m.get("text") or "")),
            "created_at": m.get("created_at"),
            "is_read": _msg_read_fields(m, vid, _room_members_cache[ipid])[0],
            "edited": bool(m.get("edited")) and not is_del_all,
            "deleted_all": is_del_all,
            "reactions": {} if is_del_all else ({
                str(emo): [pub_id(u) for u in (arr or [])]
                for emo, arr in (m.get("reactions") or {}).items()
                if isinstance(arr, list)
            } if isinstance(m.get("reactions"), dict) else {}),
        }
        if str(m.get("sender_id") or "") == vid:
            sm["unread_count"] = _msg_read_fields(m, vid, _room_members_cache[ipid])[1]
        if not is_del_all and isinstance(m.get("reply_to"), dict):
            sm["reply_to"] = {
                "id": m["reply_to"].get("id"),
                "sender_label": str(m["reply_to"].get("sender_label") or "")[:24],
                "text_preview": str(m["reply_to"].get("text_preview") or "")[:60],
            }
        if m.get("flagged"):
            sm["flagged"] = True
        if m.get("sender_id") == "AI_BOT":
            sm["kind"] = str(m.get("kind") or "ai_icebreaker")
            if isinstance(m.get("suggestions"), list):
                sm["suggestions"] = [_strip_html_tags(x) for x in m["suggestions"]]
        safe_msgs.append(sm)

    # 6. 알림: 본인 알림만 반환 (관리자 동일 적용)
    safe_notifs = [
        n for n in notifs
        if str(n.get("user_id") or "") == vid
    ]

    # 7. 후기 · 투표 · 광장톡: 타인 학번 별칭화
    safe_reviews = []
    for r in reviews:
        sr = dict(r)
        sr["from_id"] = pub_id(r.get("from_id"))
        sr["to_id"] = pub_id(r.get("to_id"))
        safe_reviews.append(sr)

    safe_polls = []
    for pl in polls:
        sp = dict(pl)
        sp["votes_a"] = [pub_id(u) for u in (pl.get("votes_a") or [])]
        sp["votes_b"] = [pub_id(u) for u in (pl.get("votes_b") or [])]
        if isinstance(pl.get("replies"), list):
            sp["replies"] = [
                {
                    **rep,
                    "author_id": pub_id(rep.get("author_id")),
                    "likes": [pub_id(u) for u in (rep.get("likes") or [])],
                }
                for rep in pl["replies"] if isinstance(rep, dict)
            ]
        safe_polls.append(sp)

    safe_talks = []
    for t in talks:
        st = dict(t)
        st["author_id"] = pub_id(t.get("author_id"))
        st["likes"] = [pub_id(u) for u in (t.get("likes") or [])]
        if isinstance(t.get("replies"), list):
            st["replies"] = [
                {
                    **rep,
                    "author_id": pub_id(rep.get("author_id")),
                    "likes": [pub_id(u) for u in (rep.get("likes") or [])],
                }
                for rep in t["replies"] if isinstance(rep, dict)
            ]
        safe_talks.append(st)

    return {
        "users": safe_users,
        "posts": safe_posts,
        "deleted_post_ids": db_obj.get("deleted_post_ids") or [],
        "applications": safe_apps,
        "messages": safe_msgs,
        "notifications": safe_notifs,
        "reviews": safe_reviews,
        "polls": safe_polls,
        "plaza_talks": safe_talks,
    }


# 404(존재하지 않는 모델)가 확인된 이름은 이 인스턴스가 살아 있는 동안 후보에서 제외한다.
_GEMINI_BAD_MODELS = set()


def _gemini_endpoint_candidates(models):
    key = (GEMINI_API_KEY or "").strip()
    q_key = urllib.parse.quote(key, safe="")
    usable = [m for m in models if m not in _GEMINI_BAD_MODELS] or list(models)
    return [
        (m, f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={q_key}")
        for m in usable
    ]


def _scrub_secret(text: str) -> str:
    s = str(text or "")
    if GEMINI_API_KEY:
        s = s.replace(GEMINI_API_KEY, "***")
    return s


GEMINI_MODEL_CANDIDATES = [
    "gemini-3.8-flash",
    "gemini-3.8-flash-lite",
    "gemini-flash-latest",
    "gemini-flash-lite-latest",
]


def _gemini_one_call(model_name, url, body_obj, timeout_sec):
    try:
        req_body = body_obj
        if "3.8-flash" in model_name and "lite" not in model_name:
            # gemini-3.8-flash 기본 thinking이 7초+ 걸려 Vercel 10초 제한에 걸리므로 가벼운 예산으로 제한
            req_body = json.loads(json.dumps(body_obj))
            gc = req_body.setdefault("generationConfig", {})
            gc["thinkingConfig"] = {"thinkingBudget": 512}
        req = urllib.request.Request(
            url,
            data=json.dumps(req_body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        chunks = [str(p.get("text", "")) for p in parts if isinstance(p, dict) and p.get("text") and not p.get("thought")]
        txt = "\n".join(chunks).strip()
        if txt:
            return txt, ""
        return "", f"{model_name}:empty"
    except urllib.error.HTTPError as he:
        err_body = ""
        try:
            err_body = he.read().decode("utf-8", "ignore").replace("\n", " ")[:120]
        except Exception:
            pass
        if he.code == 404:
            _GEMINI_BAD_MODELS.add(model_name)
        return "", _scrub_secret(f"{model_name} HTTP {he.code}: {err_body}")
    except Exception as ex:
        return "", _scrub_secret(f"{model_name} {str(ex)[:80]}")


def _gemini_race(body_obj, validator=None, timeout_sec=7.5, models=None, prefer_non_lite=False):
    """여러 모델에 동시에 요청하고 유효한 응답을 사용 (Vercel 10초 제한 내 확실히 응답)."""
    from concurrent.futures import as_completed
    cands = _gemini_endpoint_candidates(models or GEMINI_MODEL_CANDIDATES)
    errs = []
    lite_fallback = None
    ex = ThreadPoolExecutor(max_workers=len(cands))
    try:
        fut_to_model = {ex.submit(_gemini_one_call, m, u, body_obj, timeout_sec): m for m, u in cands}
        deadline = time.time() + timeout_sec
        pending_non_lite = sum(1 for m, _ in cands if "lite" not in m)
        try:
            for fut in as_completed(list(fut_to_model.keys()), timeout=max(1.0, deadline - time.time())):
                m_name = fut_to_model[fut]
                is_lite = "lite" in m_name
                if not is_lite:
                    pending_non_lite = max(0, pending_non_lite - 1)
                txt, err = fut.result()
                if txt:
                    val = txt if validator is None else validator(txt)
                    if val is not None:
                        if prefer_non_lite and is_lite and pending_non_lite > 0 and (deadline - time.time()) > 1.2:
                            if lite_fallback is None:
                                lite_fallback = val
                            continue
                        return val, ""
                    errs.append(f"{m_name}:invalid_output")
                else:
                    errs.append(err)
                if lite_fallback is not None and pending_non_lite == 0:
                    return lite_fallback, ""
        except Exception:
            errs.append("race_timeout")
    finally:
        ex.shutdown(wait=False)
    if lite_fallback is not None:
        return lite_fallback, ""
    return None, " | ".join(errs)[:360]


def _call_gemini_text_with_diag(prompt: str):
    if not GEMINI_API_KEY:
        return "", "missing_key"
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.2},
    }
    val, err = _gemini_race(body, timeout_sec=6)
    return (val or ""), err


def call_gemini_api(prompt: str) -> str:
    txt, _ = _call_gemini_text_with_diag(prompt)
    return txt


def _parse_json_loose(txt):
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", str(txt).strip())
    try:
        obj = json.loads(cleaned)
    except Exception:
        m_obj = re.search(r"\{[\s\S]*\}", cleaned)
        if not m_obj:
            return None
        try:
            obj = json.loads(m_obj.group(0))
        except Exception:
            return None
    return obj if isinstance(obj, dict) else None


def _gemini_hedged(body_obj, validator=None, models=None, hedge_after=2.5, timeout_sec=6.5, prefer_non_lite=True):
    """주 모델 1개만 먼저 호출하고, 실패하거나 hedge_after초 안에 답이 없을 때만 다음 모델을 추가로 호출한다.
    (_gemini_race는 모델 전부를 동시에 호출해 이미지 요청 1건이 최대 4배로 과금될 수 있었음)"""
    from concurrent.futures import wait, FIRST_COMPLETED
    cands = _gemini_endpoint_candidates(models or GEMINI_MODEL_CANDIDATES)
    if not cands:
        return None, "no_models"
    errs = []
    ex = ThreadPoolExecutor(max_workers=len(cands))
    pending = {}
    state_idx = [0]
    lite_fallback = None
    deadline = time.time() + timeout_sec

    def _launch():
        i = state_idx[0]
        if i >= len(cands):
            return False
        m, u = cands[i]
        state_idx[0] = i + 1
        pending[ex.submit(_gemini_one_call, m, u, body_obj, max(1.0, deadline - time.time()))] = m
        return True

    try:
        _launch()
        hedge_at = time.time() + hedge_after
        while pending:
            now = time.time()
            if now >= deadline:
                errs.append("timeout")
                break
            wait_for = deadline - now
            if state_idx[0] < len(cands):
                wait_for = min(wait_for, max(0.05, hedge_at - now))
            done, _ = wait(list(pending.keys()), timeout=wait_for, return_when=FIRST_COMPLETED)
            for fut in done:
                m_name = pending.pop(fut)
                txt, err = fut.result()
                if txt:
                    val = txt if validator is None else validator(txt)
                    if val is not None:
                        # 정확도가 더 높은 일반 모델이 아직 진행 중이고 시간이 남아 있으면, lite 결과는 보관만 하고 기다린다
                        non_lite_pending = any("lite" not in n for n in pending.values())
                        if prefer_non_lite and "lite" in m_name and non_lite_pending and (deadline - time.time()) > 1.2:
                            if lite_fallback is None:
                                lite_fallback = val
                            continue
                        return val, ""
                    errs.append(f"{m_name}:invalid_output")
                else:
                    errs.append(err)
                if lite_fallback is None and _launch():  # 실패했으니 다음 모델을 바로 시도 (보관한 결과가 있으면 추가 호출 안 함)
                    hedge_at = time.time() + hedge_after
            if not done and lite_fallback is None and time.time() >= hedge_at:  # 응답이 느리면 다음 모델을 추가로 시도
                if _launch():
                    hedge_at = time.time() + hedge_after
        if lite_fallback is not None:  # 일반 모델이 시간 안에 못 끝났으면 보관해 둔 lite 결과를 사용
            return lite_fallback, ""
        return None, " | ".join(errs)[:360]
    finally:
        ex.shutdown(wait=False)


def call_gemini_vision_json(prompt: str, image_b64: str, mime_type: str = "image/jpeg"):
    if not GEMINI_API_KEY or not image_b64:
        return None, "missing_key"
    body = {
        "contents": [{
            "role": "user",
            "parts": [
                {"text": prompt},
                {"inlineData": {"mimeType": mime_type, "data": image_b64}},
            ],
        }],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.05},
    }
    return _gemini_hedged(
        body,
        validator=_parse_json_loose,
        timeout_sec=6.5,
        models=["gemini-3.8-flash", "gemini-flash-lite-latest", "gemini-flash-latest"],  # 두 번째는 별도 용량의 빠른 lite (주 모델 과부하 503 대비)
    )


def send_smtp_otp(recipient_email: str, otp_code: str, sender_email: str = "", app_password: str = ""):
    plain_body = (
        f"[울대모] 이메일 본인 확인 안내\n\n"
        f"안녕하세요, 울산대학교 캠퍼스 안심 번개 매칭 플랫폼 울대모(https://www.uldaemo.app)입니다.\n"
        f"요청하신 본인 확인 6자리 인증번호는 아래와 같습니다.\n\n"
        f"인증번호: {otp_code}\n\n"
        f"화면에 위 6자리 숫자를 입력해 주세요.\n"
        f"본인이 요청하지 않은 경우 이 메일을 무시하셔도 됩니다."
    )
    html_body = f"""<!DOCTYPE html>
<html lang="ko">
<head><meta charset="UTF-8"><title>울대모 이메일 본인 확인</title></head>
<body style="margin:0; padding:20px 12px; background-color:#F7F9F8; font-family:'Pretendard', -apple-system, BlinkMacSystemFont, sans-serif;">
  <div style="max-width:460px; margin:0 auto; padding:28px 24px; border:1px solid #E5EAE7; border-radius:16px; background-color:#FFFFFF;">
    <div style="font-size:18px; font-weight:800; color:#287D62; margin-bottom:10px;">울대모 이메일 본인 확인 안내</div>
    <p style="font-size:14px; color:#333D4B; line-height:1.6; margin:0 0 18px;">
      안녕하세요! 울산대학교 캠퍼스 안심 번개 매칭 플랫폼 <b>울대모</b>입니다.<br>
      아래 6자리 인증번호를 인증 화면에 입력해 주세요.
    </p>
    <div style="background-color:#EEF8F3; border:1px solid #C5E6D6; border-radius:12px; padding:16px; text-align:center; margin-bottom:18px;">
      <div style="font-size:11px; font-weight:700; color:#287D62; margin-bottom:4px;">본인 확인 인증번호</div>
      <span style="font-size:28px; font-weight:800; letter-spacing:6px; color:#191F28;">{otp_code}</span>
    </div>
    <p style="font-size:12px; color:#6B7684; line-height:1.5; margin:0;">
      본 메일은 울대모(www.uldaemo.app) 본인 확인 요청에 의해 발송되었습니다.<br>
      타인에게 인증번호를 공유하지 마세요.
    </p>
  </div>
</body>
</html>"""

    # 1순위: 무료 도메인 이메일 API (Resend - 월 3,000통 무료, DKIM/SPF 정식 서명으로 스팸함 방지)
    if RESEND_API_KEY and not sender_email:
        try:
            payload = json.dumps({
                "from": RESEND_FROM_EMAIL,
                "to": [recipient_email],
                "subject": "[울대모] 이메일 본인 확인 인증번호 안내",
                "text": plain_body,
                "html": html_body,
            }).encode("utf-8")
            req = urllib.request.Request(
                "https://api.resend.com/emails",
                data=payload,
                headers={
                    "Authorization": f"Bearer {RESEND_API_KEY}",
                    "Content-Type": "application/json",
                    "User-Agent": "uldaemo-mailer/1.0",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=7) as resp:
                if 200 <= resp.status < 300:
                    return True, "공식 도메인 메일로 6자리 인증번호가 발송되었습니다!"
        except Exception:
            pass

    # 2순위: Gmail / Naver SMTP 발송 (RFC-5322 표준 헤더 + Plain/HTML 멀티파트 구성으로 스팸 점수 최소화)
    sender = (sender_email or DEFAULT_SMTP_EMAIL).strip()
    pw = (app_password or DEFAULT_SMTP_PASSWORD).strip().replace(" ", "")
    if not sender or not pw:
        return False, "SMTP 발신 계정이 설정되지 않았습니다."

    domain = sender.split("@")[-1].lower()
    if "naver.com" in domain:
        smtp_host, smtp_port = "smtp.naver.com", 465
    elif "daum.net" in domain or "hanmail.net" in domain:
        smtp_host, smtp_port = "smtp.daum.net", 465
    else:
        smtp_host, smtp_port = "smtp.gmail.com", 465

    msg = MIMEMultipart("alternative")
    msg["Subject"] = Header("[울대모] 이메일 본인 확인 인증번호 안내", "utf-8")
    msg["From"] = formataddr((str(Header("울대모", "utf-8")), sender))
    msg["To"] = recipient_email
    msg["Reply-To"] = sender
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=domain)
    msg["Auto-Submitted"] = "auto-generated"

    # 반드시 text/plain 파트를 먼저 첨부하고 text/html 파트를 뒤에 첨부해야 스팸 필터 감점을 피할 수 있음
    msg.attach(MIMEText(plain_body, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    try:
        with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=8) as server:
            server.login(sender, pw)
            server.sendmail(sender, [recipient_email], msg.as_string())
        return True, "실제 메일함으로 6자리 인증번호가 발송되었습니다!"
    except Exception as e:
        return False, f"SMTP 발송 오류: {str(e)[:80]}"


ULSAN_BASE = "https://www.ulsan.ac.kr"
# (게시판 코드, 표시 이름)
ULSAN_BOARDS = [("MN113", "공지사항"), ("MN119", "중앙동아리"), ("MN224", "봉사활동")]
MEETUP_KEYWORDS = [
    "모집", "동아리", "축제", "페스티벌", "행사", "대회", "해커톤", "공모전", "대외활동",
    "서포터즈", "봉사", "멘토", "스터디", "특강", "캠프", "투어", "체험", "교류", "리크루팅", "설명회", "소모임"
]
EXCLUDE_KEYWORDS = ["사칭", "운영 종료", "입찰", "채용공고", "구매", "계약", "제규정", "등록금", "휴학", "복학"]
IMPORTANT_MEETUP_KEYWORDS = ["축제", "페스티벌", "동아리", "해커톤", "대외활동", "서포터즈", "공모전", "캠퍼스 리크루팅"]
FALLBACK_NOTICES = [
    {
        "id": "MN113-91614",
        "title": "[토스] 마케팅 대외활동 '포리너브릿지' 2기 모집",
        "cat": "행사",
        "date": "2026-11-04",
        "source": "공지사항",
        "link": f"{ULSAN_BASE}/kor/CMS/Board/Board.do?mCode=MN113&mode=view&mgr_seq=35&board_seq=91614",
        "important": True,
        "new": True,
    },
    {
        "id": "MN113-91613",
        "title": "[한림대학교]「2026 AI 활용 전국 대학생 창업 해커톤 대회」 개최 안내",
        "cat": "일반",
        "date": "2026-11-04",
        "source": "공지사항",
        "link": f"{ULSAN_BASE}/kor/CMS/Board/Board.do?mCode=MN113&mode=view&mgr_seq=35&board_seq=91613",
        "important": True,
        "new": True,
    },
    {
        "id": "MN113-91612",
        "title": "[동성케미컬] 울산대 캠퍼스 리크루팅 행사 안내",
        "cat": "행사",
        "date": "2026-11-04",
        "source": "공지사항",
        "link": f"{ULSAN_BASE}/kor/CMS/Board/Board.do?mCode=MN113&mode=view&mgr_seq=35&board_seq=91612",
        "important": True,
        "new": True,
    },
    {
        "id": "MN224-1",
        "title": "초등아동 기초학습 지도 대학생 자원봉사자 모집 안내",
        "cat": "봉사",
        "date": "2026-11-04",
        "source": "봉사활동",
        "link": f"{ULSAN_BASE}/kor/CMS/Board/Board.do?mCode=MN224",
        "important": False,
        "new": True,
    },
    {
        "id": "MN119-1",
        "title": "울산대학교 중앙동아리 신규 부원 상시 모집 및 분과 안내",
        "cat": "동아리",
        "date": "2026-11-02",
        "source": "중앙동아리",
        "link": f"{ULSAN_BASE}/kor/CMS/Board/Board.do?mCode=MN119",
        "important": False,
        "new": False,
    },
]
_NOTICE_CACHE = {"ts": 0, "items": []}


def _fetch_board(code: str, label: str):
    items = []
    try:
        req = urllib.request.Request(
            f"{ULSAN_BASE}/kor/CMS/Board/Board.do?mCode={code}",
            headers={"User-Agent": "Mozilla/5.0"},
        )
        with urllib.request.urlopen(req, timeout=6) as resp:
            page = resp.read().decode("utf-8", "ignore")
        page = re.sub(r"<!--.*?-->", "", page, flags=re.S)
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S):
            m = re.search(r"<a href='(\?[^']*board_seq=(\d+)[^']*)'>(.*?)</a>", row, re.S)
            if not m:
                continue
            href, seq, title = m.group(1), m.group(2), m.group(3)
            title = html.unescape(re.sub(r"\s+", " ", re.sub(r"<.*?>", "", title)).strip())
            if any(bad in title for bad in EXCLUDE_KEYWORDS):
                continue
            cate = re.search(r'<span class="cate">\[(.*?)\]</span>', row)
            cat_str = html.unescape(cate.group(1)) if cate else ""
            # 만남/모집/행사 성격의 공지만 필터링 (중앙동아리·봉사활동 게시판은 기본 포함)
            is_meetup = (
                code in ("MN119", "MN224")
                or cat_str in ("행사", "모집", "동아리", "봉사")
                or any(k in title for k in MEETUP_KEYWORDS)
            )
            if not is_meetup:
                continue
            date = re.search(r'<td class="date">\s*([\d-]+)\s*</td>', row)
            important = (
                cat_str == "행사"
                or code == "MN119"
                or any(k in title for k in IMPORTANT_MEETUP_KEYWORDS)
            )
            items.append({
                "id": f"{code}-{seq}",
                "title": title,
                "cat": cat_str,
                "date": date.group(1) if date else "",
                "source": label,
                "link": f"{ULSAN_BASE}/kor/CMS/Board/Board.do" + html.unescape(href),
                "important": important,
                "new": 'alt="새글"' in row,
            })
    except Exception:
        pass
    return items


STUDENT_KEYWORDS = ["장학", "수강", "계절", "등록", "시험", "성적", "교환", "축제", "동아리", "봉사", "채용", "인턴", "대회", "학식"]


def filter_student_notices(items, max_count=5):
    """학생 관련 핵심 키워드 공지만 엄선, 0건 시 최신순 방어 반환"""
    if not items:
        return []
    filtered = [it for it in items if any(k in it.get("title", "") for k in STUDENT_KEYWORDS)]
    if filtered:
        return filtered[:max_count]
    return items[:max_count]


def get_ulsan_notices():
    """울산대 게시판에서 학생 맞춤형 공지를 병렬로 수집(최대 5건, 5분 캐시)."""
    now = time.time()
    if _NOTICE_CACHE["items"] and now - _NOTICE_CACHE["ts"] < 300:
        return _NOTICE_CACHE["items"]
    results = []
    with ThreadPoolExecutor(max_workers=len(ULSAN_BOARDS)) as ex:
        for part in ex.map(lambda b: _fetch_board(*b), ULSAN_BOARDS):
            results.extend(part)
    seen, items = set(), []
    for it in results:
        key = (it["title"], it["date"])
        if it["id"] not in seen and key not in seen:
            seen.add(it["id"])
            seen.add(key)
            items.append(it)
    items.sort(key=lambda x: (1 if x["important"] else 0, x["date"]), reverse=True)
    selected = filter_student_notices(items if items else FALLBACK_NOTICES, 5)
    _NOTICE_CACHE.update({"ts": now, "items": selected})
    return selected


_CAFETERIA_CACHE = {"ts": 0.0, "data": None}


def get_ulsan_cafeteria_menu():
    """울산대학교 학생식당 (청운학사 무거관 기숙사식당) 실시간 주간 식단표 파싱 (10분 캐시)"""
    now = time.time()
    if _CAFETERIA_CACHE["data"] and now - _CAFETERIA_CACHE["ts"] < 600:
        return _CAFETERIA_CACHE["data"]

    url = f"{ULSAN_BASE}/kor/CMS/DietMenuMgr/list.do?mCode=MN132"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            raw = resp.read()
            html_text = raw.decode("utf-8", "ignore")

        tbody = re.search(r"<tbody>(.*?)</tbody>", html_text, re.DOTALL)
        if tbody:
            days = []
            rows = re.findall(r"<tr[^>]*>(.*?)</tr>", tbody.group(1), re.DOTALL)
            for r in rows:
                day_m = re.search(r'<div class="mon">([^<]+)</div>\s*<div class="date">([^<]+)</div>\s*<div class="day">([^<]+)</div>', r)
                if not day_m:
                    continue
                mon, date, day_name = day_m.groups()
                date_str = f"{mon}.{date}"
                tds = re.findall(r"<td[^>]*>(.*?)</td>", r, re.DOTALL)
                meals = {"breakfast": [], "lunch": [], "dinner": []}
                meal_keys = ["breakfast", "lunch", "dinner"]
                for idx, td in enumerate(tds):
                    if idx >= len(meal_keys):
                        break
                    k = meal_keys[idx]
                    clean = re.sub(r"<[^>]+>", "\n", td)
                    items = [re.sub(r"\s+", " ", l).strip() for l in clean.splitlines() if l.strip() and l.strip() != "-"]
                    meals[k] = items

                days.append({
                    "date": date_str,
                    "day": day_name.strip(),
                    "breakfast": meals["breakfast"],
                    "lunch": meals["lunch"],
                    "dinner": meals["dinner"],
                })

            if days:
                res = {
                    "title": "울산대 학생식당 (청운학사 무거관)",
                    "days": days,
                    "updated_at": time.strftime("%Y-%m-%d %H:%M"),
                }
                _CAFETERIA_CACHE.update({"ts": now, "data": res})
                return res
    except Exception:
        pass

    # fallback cache return or None
    return _CAFETERIA_CACHE.get("data")


_CLOUD_REPO = os.environ.get("ULDAEMO_CLOUD_REPO", "a01095757225-alt/uldaemo")
_CLOUD_ISSUE = int(os.environ.get("ULDAEMO_CLOUD_ISSUE", "1"))
_DB_MEM_CACHE = {"ts": 0.0, "db": None}
LOCAL_TEST_DB_PATH = os.environ.get("ULDAEMO_LOCAL_TEST_DB", "").strip()

# Supabase 연결 설정 (환경변수 전용 — 코드 내 서비스 키 하드코딩 금지)
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_KEY = (
    os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    or os.environ.get("SUPABASE_KEY")
    or ""
).strip()


def _gh_token() -> str:
    return os.environ.get("GITHUB_TOKEN", "").strip()


def _has_supabase() -> bool:
    return bool(not LOCAL_TEST_DB_PATH and SUPABASE_URL and SUPABASE_KEY and SUPABASE_URL.startswith("http"))


def _local_test_load_db():
    if not LOCAL_TEST_DB_PATH:
        return None
    try:
        if os.path.exists(LOCAL_TEST_DB_PATH):
            with open(LOCAL_TEST_DB_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict) and "users" in data:
                    return data
    except Exception:
        pass
    return {
        "users": {},
        "posts": [],
        "deleted_post_ids": [],
        "applications": [],
        "messages": [],
        "notifications": [],
        "reviews": [],
        "polls": [],
        "plaza_talks": [],
    }


def _local_test_save_db(db_obj: dict) -> bool:
    if not LOCAL_TEST_DB_PATH:
        return False
    try:
        with open(LOCAL_TEST_DB_PATH, "w", encoding="utf-8") as f:
            json.dump(db_obj, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False


def _supabase_headers(prefer: str = "") -> dict:
    hdrs = {
        "apikey": SUPABASE_KEY,
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "uldaemo-supabase-client/1.0",
    }
    # Legacy JWT(eyJ...) 키인 경우에만 Authorization: Bearer 헤더 추가 (sb_secret_/sb_publishable_ 키는 apikey 헤더만 사용)
    if SUPABASE_KEY.startswith("eyJ"):
        hdrs["Authorization"] = f"Bearer {SUPABASE_KEY}"
    if prefer:
        hdrs["Prefer"] = prefer
    return hdrs


def _github_load_db():
    try:
        url = f"https://api.github.com/repos/{_CLOUD_REPO}/issues/{_CLOUD_ISSUE}"
        req = urllib.request.Request(
            url,
            headers={
                "Authorization": f"token {_gh_token()}",
                "Accept": "application/vnd.github+json",
                "User-Agent": "uldaemo-cloud-db",
            },
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=6) as resp:
            issue = json.loads(resp.read().decode("utf-8"))
            db_obj = json.loads(issue.get("body") or "{}")
            if isinstance(db_obj, dict) and "users" in db_obj:
                return db_obj
    except Exception:
        pass
    return None


def _github_save_db(db_obj: dict) -> bool:
    try:
        url = f"https://api.github.com/repos/{_CLOUD_REPO}/issues/{_CLOUD_ISSUE}"
        payload = {"body": json.dumps(db_obj, ensure_ascii=False)}
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"token {_gh_token()}",
                "Accept": "application/vnd.github+json",
                "User-Agent": "uldaemo-cloud-db",
                "Content-Type": "application/json",
            },
            method="PATCH",
        )
        with urllib.request.urlopen(req, timeout=7) as resp:
            return resp.status == 200
    except Exception:
        return False


def _supabase_fetch_table(query_path: str):
    url = f"{SUPABASE_URL}/rest/v1/{query_path}"
    req = urllib.request.Request(url, headers=_supabase_headers(), method="GET")
    with urllib.request.urlopen(req, timeout=6) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _supabase_load_db(include_users_table: bool = True):
    if not _has_supabase():
        return None
    try:
        if include_users_table:
            with ThreadPoolExecutor(max_workers=2) as ex:
                f_state = ex.submit(_supabase_fetch_table, "uldaemo_state?id=eq.main&select=data,updated_at")
                f_users = ex.submit(_supabase_fetch_table, "uldaemo_users?select=*")
                state_rows = f_state.result()
                user_rows = f_users.result()
        else:
            state_rows = _supabase_fetch_table("uldaemo_state?id=eq.main&select=data,updated_at")
            user_rows = None

        db_obj = None
        if isinstance(state_rows, list) and len(state_rows) > 0:
            raw_state = state_rows[0].get("data")
            if isinstance(raw_state, dict) and "users" in raw_state:
                db_obj = raw_state

        # 최초 Supabase 연결 시 데이터가 비어 있다면 기존 GitHub DB에서 자동 마이그레이션 수행
        if not db_obj:
            gh_db = _github_load_db()
            if isinstance(gh_db, dict) and "users" in gh_db:
                _supabase_save_db(gh_db)
                return gh_db
            db_obj = {
                "users": {},
                "posts": [],
                "applications": [],
                "messages": [],
                "notifications": [],
                "reviews": [],
                "polls": [],
                "plaza_talks": [],
            }

        # uldaemo_users 테이블의 행(Row) 데이터를 병합 (Table Editor에서 직접 수정·삭제한 값 즉시 반영)
        if isinstance(user_rows, list) and len(user_rows) > 0:
            users_map = db_obj.setdefault("users", {})
            deleted_users_map = db_obj.setdefault("deleted_users_map", {})
            now_ms = int(time.time() * 1000)
            table_sids = {str(r.get("student_id") or "").strip() for r in user_rows if isinstance(r, dict)}
            for existing_sid in list(users_map.keys()):
                if existing_sid not in table_sids and not _is_admin_user(users_map.get(existing_sid)):
                    users_map.pop(existing_sid, None)
                    deleted_users_map[str(existing_sid)] = now_ms
            for row in user_rows:
                if not isinstance(row, dict):
                    continue
                sid = str(row.get("student_id") or "").strip()
                if not sid:
                    continue
                raw_u = row.get("raw_data") if isinstance(row.get("raw_data"), dict) else {}
                base_u = dict(users_map.get(sid) or {})
                base_u.update(raw_u)

                # 관리자가 Supabase Table Editor에서 컬럼 값을 직접 수정했는지 감지 (role 포함)
                col_checks = [
                    ("role", str, "user"),
                    ("email", str, ""),
                    ("joined_at", str, ""),
                    ("is_suspended", bool, False),
                    ("nickname", str, ""),
                    ("department", str, "울산대"),
                    ("mbti", str, ""),
                    ("manner_temp", float, 36.5),
                    ("report_count", int, 0),
                    ("coffee_tickets", int, 0),
                    ("boost_coupons", int, 0),
                    ("extra_post_coupons", int, 0),
                    ("bonus_score", int, 0),
                    ("streak_days", int, 1),
                ]
                admin_edited = False
                for col_key, cast_fn, default_val in col_checks:
                    if row.get(col_key) is not None:
                        try:
                            col_val = cast_fn(row.get(col_key))
                            raw_val = cast_fn(raw_u.get(col_key, default_val))
                            if col_val != raw_val:
                                base_u[col_key] = col_val
                                if col_key == "is_suspended" and col_val is False:
                                    base_u["report_count"] = 0
                                    base_u["reported_by"] = []
                                admin_edited = True
                        except Exception:
                            pass

                if admin_edited:
                    base_u["updated_at"] = now_ms
                users_map[sid] = base_u

        return db_obj
    except Exception:
        return None


def _supabase_save_db(db_obj: dict, deleted_post_ids=None, sync_users: bool = True, sync_posts: bool = True) -> bool:
    if not _has_supabase() or not isinstance(db_obj, dict):
        return False
    now_ms = int(time.time() * 1000)

    def _upsert_state():
        try:
            state_payload = [{"id": "main", "data": db_obj, "updated_at": now_ms}]
            req_state = urllib.request.Request(
                f"{SUPABASE_URL}/rest/v1/uldaemo_state?on_conflict=id",
                data=json.dumps(state_payload, ensure_ascii=False).encode("utf-8"),
                headers=_supabase_headers("resolution=merge-duplicates,return=minimal"),
                method="POST",
            )
            with urllib.request.urlopen(req_state, timeout=6) as resp:
                return 200 <= resp.status < 300
        except Exception:
            return False

    def _upsert_users():
        try:
            users_dict = db_obj.get("users") or {}
            if not isinstance(users_dict, dict) or not users_dict:
                return
            user_rows = []
            for sid, u in users_dict.items():
                if not isinstance(u, dict):
                    continue
                user_rows.append({
                    "student_id": str(sid),
                    "role": "admin" if _is_admin_user(u) else "user",
                    "email": str(u.get("email") or ""),
                    "joined_at": str(u.get("joined_at") or ""),
                    "is_suspended": bool(u.get("is_suspended") or int(u.get("report_count") or 0) >= 3),
                    "nickname": str(u.get("nickname") or ""),
                    "department": str(u.get("department") or "울산대"),
                    "mbti": str(u.get("mbti") or ""),
                    "manner_temp": float(u.get("manner_temp") if u.get("manner_temp") is not None else 36.5),
                    "report_count": int(u.get("report_count") or 0),
                    "coffee_tickets": int(u.get("coffee_tickets") or 0),
                    "boost_coupons": int(u.get("boost_coupons") or 0),
                    "extra_post_coupons": int(u.get("extra_post_coupons") or 0),
                    "bonus_score": int(u.get("bonus_score") or 0),
                    "streak_days": int(u.get("streak_days") or 1),
                    "raw_data": u,
                    "updated_at": int(u.get("updated_at") or now_ms),
                })
            if user_rows:
                try:
                    req_users = urllib.request.Request(
                        f"{SUPABASE_URL}/rest/v1/uldaemo_users?on_conflict=student_id",
                        data=json.dumps(user_rows, ensure_ascii=False).encode("utf-8"),
                        headers=_supabase_headers("resolution=merge-duplicates,return=minimal"),
                        method="POST",
                    )
                    with urllib.request.urlopen(req_users, timeout=6):
                        pass
                except Exception:
                    fallback_rows = [{k: v for k, v in r.items() if k not in ("role", "email", "joined_at", "is_suspended")} for r in user_rows]
                    req_users_fb = urllib.request.Request(
                        f"{SUPABASE_URL}/rest/v1/uldaemo_users?on_conflict=student_id",
                        data=json.dumps(fallback_rows, ensure_ascii=False).encode("utf-8"),
                        headers=_supabase_headers("resolution=merge-duplicates,return=minimal"),
                        method="POST",
                    )
                    with urllib.request.urlopen(req_users_fb, timeout=6):
                        pass
        except Exception:
            pass

    def _upsert_posts():
        try:
            posts_list = db_obj.get("posts") or []
            if isinstance(posts_list, list) and len(posts_list) > 0:
                post_rows = []
                for p in posts_list:
                    if not isinstance(p, dict) or not p.get("id"):
                        continue
                    post_rows.append({
                        "id": int(p.get("id")),
                        "author_id": str(p.get("author_id") or ""),
                        "title": str(p.get("title") or ""),
                        "category": str(p.get("category") or ""),
                        "location": str(p.get("location") or ""),
                        "meet_date": str(p.get("meet_date") or ""),
                        "meet_time": str(p.get("meet_time") or ""),
                        "max_participants": int(p.get("max_participants") or 2),
                        "status": str(p.get("status") or "모집중"),
                        "is_official": bool(p.get("is_official")),
                        "raw_data": p,
                        "updated_at": int(p.get("updated_at") or now_ms),
                    })
                if post_rows:
                    req_posts = urllib.request.Request(
                        f"{SUPABASE_URL}/rest/v1/uldaemo_posts?on_conflict=id",
                        data=json.dumps(post_rows, ensure_ascii=False).encode("utf-8"),
                        headers=_supabase_headers("resolution=merge-duplicates,return=minimal"),
                        method="POST",
                    )
                    with urllib.request.urlopen(req_posts, timeout=6):
                        pass
        except Exception:
            pass

    def _delete_posts():
        try:
            if deleted_post_ids:
                ids_csv = ",".join(str(int(x)) for x in deleted_post_ids if str(x).isdigit())
                if ids_csv:
                    req_del = urllib.request.Request(
                        f"{SUPABASE_URL}/rest/v1/uldaemo_posts?id=in.({ids_csv})",
                        headers=_supabase_headers("return=minimal"),
                        method="DELETE",
                    )
                    with urllib.request.urlopen(req_del, timeout=5):
                        pass
        except Exception:
            pass

    # 모든 테이블 업서트·삭제를 병렬 실행하여 응답 지연(RTT) 대폭 단축
    with ThreadPoolExecutor(max_workers=4) as ex:
        f_state = ex.submit(_upsert_state)
        futs = []
        if sync_users:
            futs.append(ex.submit(_upsert_users))
        if sync_posts:
            futs.append(ex.submit(_upsert_posts))
        if deleted_post_ids:
            futs.append(ex.submit(_delete_posts))
        ok_state = f_state.result()
        for f in futs:
            try:
                f.result()
            except Exception:
                pass

    return ok_state


def load_cloud_db(force: bool = False, include_users_table: bool = True):
    if LOCAL_TEST_DB_PATH:
        return _local_test_load_db()
    now = time.time()
    if not force and _DB_MEM_CACHE["db"] and (now - _DB_MEM_CACHE["ts"] < 2.0):
        return _DB_MEM_CACHE["db"]

    # 1순위: Supabase PostgreSQL DB (설정되어 있으면 오래된 GitHub 스냅샷으로 절대 폴백하지 않음)
    if _has_supabase():
        sb_db = _supabase_load_db(include_users_table=include_users_table)
        if isinstance(sb_db, dict) and "users" in sb_db:
            _DB_MEM_CACHE["db"] = sb_db
            _DB_MEM_CACHE["ts"] = now
            return sb_db
        return _DB_MEM_CACHE["db"]

    # 2순위(Supabase 미설정 환경 전용): GitHub Issue #1 클라우드 스토리지
    gh_db = _github_load_db()
    if isinstance(gh_db, dict) and "users" in gh_db:
        _DB_MEM_CACHE["db"] = gh_db
        _DB_MEM_CACHE["ts"] = now
        return gh_db

    return _DB_MEM_CACHE["db"]


def save_cloud_db(db_obj: dict, deleted_post_ids=None, sync_users: bool = True, sync_posts: bool = True) -> bool:
    if LOCAL_TEST_DB_PATH:
        return _local_test_save_db(db_obj)
    if _has_supabase():
        all_del_ids = db_obj.get("deleted_post_ids") or deleted_post_ids or []
        if _supabase_save_db(db_obj, all_del_ids, sync_users=sync_users, sync_posts=sync_posts):
            _DB_MEM_CACHE["db"] = db_obj
            _DB_MEM_CACHE["ts"] = time.time()
            return True
        return False
    if _github_save_db(db_obj):
        _DB_MEM_CACHE["db"] = db_obj
        _DB_MEM_CACHE["ts"] = time.time()
        return True
    return False


# 보안 강화: 레거시 전체 DB 병합(sync_cloud_db / _merge_list_by_id / _merge_item_dict) 완전 삭제.
# 모든 상태 변경은 session_token 기반 전용 액션 API를 통해서만 서버가 직접 검증 후 저장합니다.


class handler(BaseHTTPRequestHandler):
    def _send_json(self, status_code: int, payload: dict):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self._send_json(200, {"ok": True})

    def do_GET(self):
        # GET 호출 시 Supabase 무료 플랜 7일 절전 방지를 위한 가벼운 Keep-Alive 핑 겸용 동작
        storage_mode = "supabase" if _has_supabase() else "github_fallback"
        if _has_supabase():
            try:
                _supabase_fetch_table("uldaemo_state?id=eq.main&select=id")
            except Exception:
                pass
        self._send_json(200, {
            "status": "ok",
            "service": "uldaemo-vercel-api",
            "storage": storage_mode,
        })

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
            data = json.loads(raw)
        except Exception:
            data = {}

        action = data.get("action", "")
        if action in ("keepalive", "db_status"):
            storage_mode = "supabase" if _has_supabase() else "github_fallback"
            db_obj = load_cloud_db(force=False)
            user_cnt = len((db_obj or {}).get("users") or {}) if isinstance(db_obj, dict) else 0
            post_cnt = len((db_obj or {}).get("posts") or []) if isinstance(db_obj, dict) else 0
            self._send_json(200, {
                "ok": True,
                "storage": storage_mode,
                "users_count": user_cnt,
                "posts_count": post_cnt,
            })
            return

        def _require_auth(allow_suspended: bool = False, include_users_table: bool = False):
            tok = str(data.get("session_token") or "").strip()
            sess = _verify_session_token(tok)
            if not sess:
                self._send_json(401, {"ok": False, "error": "AUTH_REQUIRED", "message": "로그인이 필요합니다."})
                return None, None, False
            db_obj = load_cloud_db(force=True, include_users_table=include_users_table)
            if not isinstance(db_obj, dict):
                self._send_json(503, {"ok": False, "error": "DB_UNAVAILABLE", "message": "데이터베이스에 연결할 수 없습니다."})
                return None, None, False
            uid = str(sess["student_id"]).strip()
            actor = (db_obj.get("users") or {}).get(uid)
            if not isinstance(actor, dict):
                self._send_json(401, {"ok": False, "error": "INVALID_SESSION", "message": "유효하지 않은 세션입니다. 다시 로그인해주세요."})
                return None, None, False
            is_adm = _is_admin_user(actor)
            if not allow_suspended and not is_adm and (actor.get("is_suspended") or int(actor.get("report_count") or 0) >= 3):
                self._send_json(403, {"ok": False, "error": "ACCOUNT_SUSPENDED", "message": "이용이 정지된 계정입니다."})
                return None, None, False
            return db_obj, uid, is_adm

        def _add_notif(db_obj: dict, target_uid: str, message: str, post_id=None):
            if not target_uid or not message:
                return
            notifs = db_obj.setdefault("notifications", [])
            notifs.insert(0, {
                "id": int(time.time() * 1000) + random.randint(1, 999),
                "user_id": str(target_uid),
                "post_id": post_id,
                "message": str(message)[:240],
                "is_read": 0,
                "created_at": time.strftime("%Y-%m-%d %H:%M"),
            })
            db_obj["notifications"] = notifs[:200]

        def _finish_mutation(db_obj: dict, actor_id: str, is_adm: bool, extra=None, deleted_post_ids=None, sync_users=None, sync_posts=None):
            if sync_users is None:
                sync_users = action not in ("apply", "cancel_application", "accept", "reject", "send_message", "react_message", "mark_read", "edit_message", "delete_message", "mark_notifs_read", "mark_notifications_read", "clear_notifications", "plaza_create_poll", "plaza_create_talk", "plaza_like_talk", "plaza_reply", "plaza_delete_reply", "plaza_like_reply")
            if sync_posts is None:
                sync_posts = action in ("create_post", "cancel_post", "close_post", "boost_post", "leave_chat", "delete_account")
            ok = save_cloud_db(db_obj, deleted_post_ids, sync_users=sync_users, sync_posts=sync_posts)
            payload = {
                "ok": ok,
                "storage": "local_test" if LOCAL_TEST_DB_PATH else ("supabase" if _has_supabase() else "github_fallback"),
                "db": _sanitize_db_for_viewer(db_obj, actor_id, is_adm),
            }
            if action in ("update_profile", "block_user", "unblock_user"):
                payload["gonggang_mates"] = _compute_gonggang_mates(db_obj, actor_id)
            if isinstance(extra, dict):
                payload.update(extra)
            self._send_json(200 if ok else 500, payload)

        # 클라이언트 IP 추출 (학번+IP 기반 로그인 시도 횟수 제한용)
        fwd_for = str(self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
        client_ip = fwd_for or str(self.headers.get("X-Real-IP") or "").strip() or str((self.client_address or ("unknown",))[0])

        # ---- 1) 공개 인증 API ----
        if action == "send_otp":
            recipient = str(data.get("email") or "").strip().lower()
            if not CONTACT_EMAIL_RE.match(recipient):
                self._send_json(400, {"ok": False, "message": "올바른 이메일 주소를 입력해주세요."})
                return
            ok_ip, retry_ip = _check_rate_limit(f"otp_ip:{client_ip}", _AUTH_MAX_IP_FAILS)
            ok_em, retry_em = _check_rate_limit(f"otp_em:{client_ip}:{recipient}", _OTP_MAX_PER_WINDOW)
            if not ok_ip or not ok_em:
                self._send_json(429, {
                    "ok": False,
                    "reason": "rate_limited",
                    "retry_after": max(retry_ip, retry_em),
                    "message": "인증번호 요청이 너무 많습니다. 잠시 후 다시 시도해주세요.",
                })
                return
            _record_rate_hit(f"otp_ip:{client_ip}")
            _record_rate_hit(f"otp_em:{client_ip}:{recipient}")
            otp_code = str(random.randint(100000, 999999))
            otp_token = _make_otp_token(recipient, otp_code)
            if LOCAL_TEST_DB_PATH:
                self._send_json(200, {"ok": True, "message": "테스트 모드 OTP 발급 완료", "otp_token": otp_token})
                return
            ok, msg = send_smtp_otp(recipient, otp_code)
            self._send_json(200, {"ok": ok, "message": msg, "otp_token": otp_token if ok else ""})
            return

        if action == "check_sid":
            # 가입 1단계에서 이미 가입된 학번인지 미리 확인 (남용 방지용 IP 단위 호출 제한)
            sid = str(data.get("student_id") or "").strip()
            if not sid or len(sid) < 4 or len(sid) > 20:
                self._send_json(400, {"ok": False, "message": "올바른 학번을 입력해주세요."})
                return
            rl_chk_key = f"sidchk_ip:{client_ip}"
            ok_chk, retry_chk = _check_rate_limit(rl_chk_key, _AUTH_MAX_IP_FAILS)
            if not ok_chk:
                self._send_json(429, {
                    "ok": False,
                    "reason": "rate_limited",
                    "retry_after": retry_chk,
                    "message": "요청이 너무 많습니다. 잠시 후 다시 시도해주세요.",
                })
                return
            _record_rate_hit(rl_chk_key)
            db_obj = load_cloud_db(force=True)
            if not isinstance(db_obj, dict):
                self._send_json(503, {"ok": False, "message": "서버 저장소에 연결할 수 없습니다."})
                return
            exists = isinstance((db_obj.get("users") or {}).get(sid), dict)
            self._send_json(200, {"ok": True, "exists": exists})
            return

        if action == "verify_login":
            sid = str(data.get("student_id") or "").strip()
            pw_hash = str(data.get("pw_hash") or "").strip()
            if not sid:
                self._send_json(400, {"ok": False, "reason": "missing_sid"})
                return
            rl_sid_key = f"login_sid:{client_ip}:{sid}"
            rl_ip_key = f"login_ip:{client_ip}"
            ok_sid, retry_sid = _check_rate_limit(rl_sid_key, _AUTH_MAX_SID_IP_FAILS)
            ok_ip, retry_ip = _check_rate_limit(rl_ip_key, _AUTH_MAX_IP_FAILS)
            if not ok_sid or not ok_ip:
                self._send_json(429, {
                    "ok": False,
                    "reason": "rate_limited",
                    "retry_after": max(retry_sid, retry_ip),
                    "message": "로그인 시도 횟수가 초과되었습니다. 10분 후 다시 시도해주세요.",
                })
                return
            db_obj = load_cloud_db(force=True) or {}
            user = (db_obj.get("users") or {}).get(sid)
            if not isinstance(user, dict):
                _record_rate_hit(rl_sid_key)
                _record_rate_hit(rl_ip_key)
                self._send_json(200, {"ok": False, "reason": "not_found"})
                return
            stored_hash = str(user.get("pw_hash") or "").strip()
            if not stored_hash:
                _record_rate_hit(rl_sid_key)
                _record_rate_hit(rl_ip_key)
                self._send_json(200, {"ok": False, "reason": "no_pw"})
                return
            if not pw_hash:
                _record_rate_hit(rl_sid_key)
                _record_rate_hit(rl_ip_key)
                self._send_json(200, {"ok": False, "reason": "missing_pw"})
                return
            if not hmac.compare_digest(stored_hash, pw_hash):
                _record_rate_hit(rl_sid_key)
                _record_rate_hit(rl_ip_key)
                self._send_json(200, {"ok": False, "reason": "wrong_pw"})
                return
            _clear_rate_bucket(rl_sid_key)
            is_adm = _is_admin_user(user)
            token = _make_session_token(sid, role="admin" if is_adm else "user")
            sanitized = _sanitize_db_for_viewer(db_obj, sid, is_adm)
            self._send_json(200, {
                "ok": True,
                "session_token": token,
                "role": "admin" if is_adm else "user",
                "db": sanitized,
            })
            return

        if action == "signup":
            sid = str(data.get("student_id") or "").strip()
            pw_hash = str(data.get("pw_hash") or "").strip()
            email = str(data.get("email") or "").strip().lower()
            otp_code = str(data.get("otp") or "").strip()
            otp_token = str(data.get("otp_token") or "").strip()
            nick = str(data.get("nickname") or "").strip()[:12]
            dept = str(data.get("department") or "").strip()[:24]
            avatar = str(data.get("avatar") or "🐶").split(" ")[0][:4]
            gender = str(data.get("gender") or "").strip()
            mbti = str(data.get("mbti") or "모름/비공개").strip()[:12]
            if not sid or len(sid) < 4 or len(sid) > 20:
                self._send_json(400, {"ok": False, "message": "올바른 학번을 입력해주세요."})
                return
            if not pw_hash or len(pw_hash) < 32:
                self._send_json(400, {"ok": False, "message": "비밀번호를 올바르게 설정해주세요."})
                return
            if not nick or not dept:
                self._send_json(400, {"ok": False, "message": "닉네임과 학과를 모두 입력해주세요."})
                return
            if not data.get("agree_age19") or not data.get("agree_terms") or not data.get("agree_privacy"):
                self._send_json(400, {"ok": False, "message": "필수 약관 및 만 19세 이상 확인에 동의해주세요."})
                return
            if not _verify_otp_token(otp_token, email, otp_code):
                self._send_json(403, {"ok": False, "message": "이메일 6자리 본인 인증이 유효하지 않거나 만료되었습니다."})
                return
            db_obj = load_cloud_db(force=True)
            if not isinstance(db_obj, dict):
                self._send_json(503, {"ok": False, "message": "서버 저장소에 연결할 수 없습니다."})
                return
            users = db_obj.setdefault("users", {})
            if sid in users:
                self._send_json(409, {"ok": False, "message": "이미 가입된 학번입니다. 로그인을 이용해주세요."})
                return
            now_ms = int(time.time() * 1000)
            joined_str = time.strftime("%Y-%m-%d %H:%M")
            users[sid] = {
                "student_id": sid,
                "role": "user",
                "email": email,
                "joined_at": joined_str,
                "created_at": now_ms,
                "age_19_verified": True,
                "agreed_terms_at": joined_str,
                "pw_hash": pw_hash,
                "nickname": nick,
                "avatar": avatar,
                "gender": gender,
                "department": dept,
                "mbti": mbti,
                "manner_temp": 36.5,
                "report_count": 0,
                "reported_by": [],
                "is_suspended": False,
                "bio": "반갑습니다! 공강 시간에 같이 소통해요.",
                "keywords": ["시간 약속을 잘 지켜요", "친절해요"],
                "coffee_tickets": 0,
                "boost_coupons": 0,
                "extra_post_coupons": 0,
                "bonus_score": 0,
                "streak_days": 1,
                "updated_at": now_ms,
            }
            if isinstance(db_obj.get("deleted_users_map"), dict):
                db_obj["deleted_users_map"].pop(sid, None)
            token = _make_session_token(sid, role="user")
            _finish_mutation(db_obj, sid, False, extra={"session_token": token, "role": "user"})
            return

        if action == "reset_password":
            sid = str(data.get("student_id") or "").strip()
            email = str(data.get("email") or "").strip().lower()
            otp_code = str(data.get("otp") or "").strip()
            otp_token = str(data.get("otp_token") or "").strip()
            new_pw_hash = str(data.get("pw_hash") or "").strip()
            rl_reset_key = f"reset_sid:{client_ip}:{sid}"
            ok_rs, retry_rs = _check_rate_limit(rl_reset_key, _AUTH_MAX_SID_IP_FAILS)
            if not ok_rs:
                self._send_json(429, {
                    "ok": False,
                    "reason": "rate_limited",
                    "retry_after": retry_rs,
                    "message": "비밀번호 설정 시도 횟수가 초과되었습니다. 10분 후 다시 시도해주세요.",
                })
                return
            if not sid or not new_pw_hash or len(new_pw_hash) < 32:
                _record_rate_hit(rl_reset_key)
                self._send_json(400, {"ok": False, "message": "학번과 새 비밀번호를 확인해주세요."})
                return
            if not _verify_otp_token(otp_token, email, otp_code):
                _record_rate_hit(rl_reset_key)
                self._send_json(403, {"ok": False, "message": "이메일 6자리 인증번호가 일치하지 않거나 만료되었습니다."})
                return
            db_obj = load_cloud_db(force=True)
            users_map = (db_obj.get("users") or {}) if isinstance(db_obj, dict) else {}
            user = users_map.get(sid)
            if not isinstance(user, dict):
                _record_rate_hit(rl_reset_key)
                self._send_json(404, {"ok": False, "message": "등록되지 않은 학번입니다."})
                return
            stored_email = str(user.get("email") or "").strip().lower()
            if stored_email:
                if stored_email != email:
                    _record_rate_hit(rl_reset_key)
                    self._send_json(403, {"ok": False, "message": "가입 시 등록한 이메일 주소와 일치하지 않습니다."})
                    return
            else:
                # 이메일 미등록(has_pw=false) 레거시 계정 선점 방지: 울산대 학교 메일(@ulsan.ac.kr) 본인 인증만 허용
                if not ULSAN_UNIV_EMAIL_RE.match(email):
                    _record_rate_hit(rl_reset_key)
                    self._send_json(403, {
                        "ok": False,
                        "message": "등록된 이메일이 없는 계정은 울산대학교 학교 메일(@ulsan.ac.kr) 본인 인증으로만 최초 비밀번호를 설정할 수 있습니다.",
                    })
                    return
                email_taken = any(
                    str(other_sid) != sid and isinstance(other_u, dict) and str(other_u.get("email") or "").strip().lower() == email
                    for other_sid, other_u in users_map.items()
                )
                if email_taken:
                    _record_rate_hit(rl_reset_key)
                    self._send_json(409, {"ok": False, "message": "이미 다른 계정에 등록된 학교 메일입니다."})
                    return
                user["email"] = email
            _clear_rate_bucket(rl_reset_key)
            _clear_rate_bucket(f"login_sid:{client_ip}:{sid}")
            user["pw_hash"] = new_pw_hash
            user["updated_at"] = int(time.time() * 1000)
            is_adm = _is_admin_user(user)
            token = _make_session_token(sid, role="admin" if is_adm else "user")
            _finish_mutation(db_obj, sid, is_adm, extra={"session_token": token, "role": "admin" if is_adm else "user"})
            return

        # ---- 2) 전체 동기화(sync_db) 영구 폐지 ----
        if action == "sync_db":
            self._send_json(410, {
                "ok": False,
                "error": "SYNC_DB_DISABLED",
                "message": "보안을 위해 전체 DB 동기화(sync_db)가 폐지되었습니다. 전용 API를 사용하세요.",
            })
            return

        # ---- 3) 공개 학교 정보 및 상태 점검 API ----
        if action == "health":
            db_probe = "no_config"
            if _has_supabase():
                try:
                    rows = _supabase_fetch_table("uldaemo_users?select=student_id&limit=1")
                    db_probe = f"ok_rows_{len(rows) if isinstance(rows, list) else 'nonlist'}"
                except urllib.error.HTTPError as he:
                    db_probe = f"http_{he.code}"
                except Exception as ex:
                    db_probe = f"err_{type(ex).__name__}"
            self._send_json(200, {
                "ok": True,
                "has_supabase": _has_supabase(),
                "url_ok": bool(SUPABASE_URL.startswith("https://") and ".supabase.co" in SUPABASE_URL),
                "key_prefix": "jwt" if SUPABASE_KEY.startswith("eyJ") else ("sb_secret" if SUPABASE_KEY.startswith("sb_secret_") else "other"),
                "key_len": len(SUPABASE_KEY),
                "db_probe": db_probe,
            })
            return

        if action == "ulsan_notices":
            items = get_ulsan_notices()
            self._send_json(200, {"ok": bool(items), "items": items[:40]})
            return

        if action == "ulsan_cafeteria":
            menu_data = get_ulsan_cafeteria_menu()
            self._send_json(200, {"ok": bool(menu_data), "data": menu_data})
            return

        # ---- 4) 인증 필수 조회 API (비로그인 호출 시 401 거부) ----
        if action == "load_db":
            db_obj, actor_id, is_adm = _require_auth(allow_suspended=True)
            if not db_obj:
                return
            self._send_json(200, {
                "ok": True,
                "storage": "local_test" if LOCAL_TEST_DB_PATH else ("supabase" if _has_supabase() else "github_fallback"),
                "role": "admin" if is_adm else "user",
                "db": _sanitize_db_for_viewer(db_obj, actor_id, is_adm),
                "gonggang_mates": _compute_gonggang_mates(db_obj, actor_id),
            })
            return

        if action == "poll_chat":
            db_obj, actor_id, is_adm = _require_auth(allow_suspended=True, include_users_table=False)
            if not db_obj:
                return
            try:
                post_id = int(data.get("post_id"))
            except Exception:
                self._send_json(400, {"ok": False, "message": "잘못된 대화방 ID입니다."})
                return
            post = next((p for p in (db_obj.get("posts") or []) if isinstance(p, dict) and int(p.get("id") or 0) == post_id), None)
            if not post:
                self._send_json(404, {"ok": False, "message": "대화방을 찾을 수 없습니다."})
                return
            is_member = (str(post.get("author_id")) == actor_id) or any(
                isinstance(a, dict) and int(a.get("post_id") or 0) == post_id and str(a.get("applicant_id")) == actor_id and a.get("status") == "승인됨"
                for a in (db_obj.get("applications") or [])
            )
            if not is_member:
                self._send_json(403, {"ok": False, "message": "수락된 참여자만 이 대화방에 접근할 수 있습니다."})
                return
            room_msgs = []
            _poll_members = _room_member_ids(db_obj.get("posts"), db_obj.get("applications"), post_id)
            for m in (db_obj.get("messages") or []):
                if not isinstance(m, dict) or int(m.get("post_id") or 0) != post_id:
                    continue
                if actor_id in [str(u) for u in (m.get("hidden_for") or [])]:
                    continue
                is_del_all = bool(m.get("deleted_all"))
                sm = {
                    "id": m.get("id"),
                    "post_id": post_id,
                    "sender_id": "AI_BOT" if m.get("sender_id") == "AI_BOT" else _mask_uid(str(m.get("sender_id") or ""), actor_id),
                    "text": "" if is_del_all else (_strip_html_tags(m.get("text")) if m.get("sender_id") == "AI_BOT" else str(m.get("text") or "")),
                    "created_at": m.get("created_at"),
                    "is_read": _msg_read_fields(m, actor_id, _poll_members)[0],
                    "edited": bool(m.get("edited")) and not is_del_all,
                    "deleted_all": is_del_all,
                    "reactions": {} if is_del_all else ({
                        str(emo): [_mask_uid(str(u), actor_id) for u in (arr or [])]
                        for emo, arr in (m.get("reactions") or {}).items()
                        if isinstance(arr, list)
                    } if isinstance(m.get("reactions"), dict) else {}),
                }
                if not is_del_all and isinstance(m.get("reply_to"), dict):
                    sm["reply_to"] = {
                        "id": m["reply_to"].get("id"),
                        "sender_label": str(m["reply_to"].get("sender_label") or "")[:24],
                        "text_preview": str(m["reply_to"].get("text_preview") or "")[:60],
                    }
                if str(m.get("sender_id") or "") == actor_id:
                    sm["unread_count"] = _msg_read_fields(m, actor_id, _poll_members)[1]
                if m.get("sender_id") == "AI_BOT":
                    sm["kind"] = str(m.get("kind") or "ai_icebreaker")
                    if isinstance(m.get("suggestions"), list):
                        sm["suggestions"] = [_strip_html_tags(x) for x in m["suggestions"]]
                room_msgs.append(sm)
            self._send_json(200, {"ok": True, "post_id": post_id, "messages": room_msgs})
            return

        # ---- 5) 동작별 전용 API (모든 actor_id는 session_token에서만 추출) ----
        if action == "create_post":
            db_obj, actor_id, is_adm = _require_auth()
            if not db_obj:
                return
            title = str(data.get("title") or "").strip()[:80]
            category = str(data.get("category") or "").strip()[:30]
            location = str(data.get("location") or "").strip()[:60]
            meet_date = str(data.get("meet_date") or "").strip()
            meet_time = str(data.get("meet_time") or "").strip()
            style = _strip_html_tags(str(data.get("meeting_style") or "")).strip()[:40]
            if style and _contains_contact_info(style):
                self._send_json(400, {"ok": False, "message": "모임 분위기에는 연락처를 적을 수 없어요."})
                return
            try:
                max_p = int(data.get("max_participants") or 3)
            except Exception:
                max_p = 3
            if len(title) < 2 or not category or not location or not meet_date or not meet_time:
                self._send_json(400, {"ok": False, "message": "필수 항목을 모두 입력해주세요."})
                return
            if max_p < 2 or max_p > 30:
                self._send_json(400, {"ok": False, "message": "모집 인원은 2명 이상 30명 이하로 설정해주세요."})
                return
            actor = db_obj["users"][actor_id]
            # 하루 개설 한도 (클라이언트 규칙과 동일): 36.5°C 미만 1회, 45°C 미만 2회, 그 이상 5회 + 추가 개설권. 운영진 제외.
            if not is_adm:
                _t = _temp_of(actor)
                daily_limit = 1 if _t < 36.5 else (2 if _t < 45.0 else 5)
                _today_k = _dt.datetime.now(_KST).strftime("%Y-%m-%d")
                today_cnt = 0
                for _p in (db_obj.get("posts") or []):
                    if not isinstance(_p, dict) or str(_p.get("author_id")) != actor_id or _p.get("status") == "취소됨":
                        continue
                    try:
                        _pid = int(_p.get("id") or 0)
                    except Exception:
                        continue
                    if _pid > 1700000000000 and _dt.datetime.fromtimestamp(_pid / 1000, _KST).strftime("%Y-%m-%d") == _today_k:
                        today_cnt += 1
                extra_cp = max(0, int(actor.get("extra_post_coupons") or 0))
                if today_cnt >= daily_limit + extra_cp:
                    self._send_json(429, {"ok": False, "message": f"오늘은 번개를 최대 {daily_limit}번까지 열 수 있어요. (룰렛에서 추가 개설권을 얻을 수 있어요)"})
                    return
                if today_cnt >= daily_limit and extra_cp > 0:
                    actor["extra_post_coupons"] = extra_cp - 1
            use_boost = False
            if data.get("use_boost") and int(actor.get("boost_coupons") or 0) > 0:
                actor["boost_coupons"] = max(0, int(actor.get("boost_coupons") or 0) - 1)
                use_boost = True
            now_ms = int(time.time() * 1000)
            new_post = {
                "id": now_ms,
                "author_id": actor_id,
                "title": title,
                "category": category,
                "meet_date": meet_date,
                "meet_time": meet_time,
                "location": location,
                "max_participants": max_p,
                "meeting_style": style or "가볍게 소통해요",
                "is_official": bool(is_adm and data.get("is_official")),
                "is_boosted": use_boost,
                "boosted_at": now_ms if use_boost else None,
                "status": "모집중",
                "created_at": now_ms,
                "updated_at": now_ms,
            }
            db_obj.setdefault("posts", []).insert(0, new_post)
            _finish_mutation(db_obj, actor_id, is_adm, extra={"post_id": now_ms})
            return

        if action in ("cancel_post", "close_post", "boost_post"):
            db_obj, actor_id, is_adm = _require_auth()
            if not db_obj:
                return
            try:
                post_id = int(data.get("post_id"))
            except Exception:
                self._send_json(400, {"ok": False, "message": "잘못된 번개 ID입니다."})
                return
            posts = db_obj.get("posts") or []
            post = next((p for p in posts if isinstance(p, dict) and int(p.get("id") or 0) == post_id), None)
            if not post:
                self._send_json(404, {"ok": False, "message": "번개를 찾을 수 없습니다."})
                return
            if str(post.get("author_id")) != actor_id and not is_adm:
                self._send_json(403, {"ok": False, "message": "본인이 만든 번개만 수정/취소할 수 있습니다."})
                return
            now_ms = int(time.time() * 1000)
            deleted_ids = None
            if action == "cancel_post":
                post["status"] = "취소됨"
                post["updated_at"] = now_ms
                for a in (db_obj.get("applications") or []):
                    if isinstance(a, dict) and int(a.get("post_id") or 0) == post_id and str(a.get("applicant_id")) != actor_id:
                        _add_notif(db_obj, a.get("applicant_id"), f"[{post.get('title')}] 번개 모임이 방장에 의해 취소되었어요.", post_id)
                del_list = list(db_obj.get("deleted_post_ids") or [])
                if post_id not in del_list:
                    del_list.append(post_id)
                db_obj["deleted_post_ids"] = del_list[-500:]
                db_obj["posts"] = [p for p in posts if isinstance(p, dict) and int(p.get("id") or 0) != post_id]
                deleted_ids = [post_id]
            elif action == "close_post":
                post["status"] = "매칭완료"
                post["updated_at"] = now_ms
            elif action == "boost_post":
                actor = db_obj["users"][actor_id]
                if int(actor.get("boost_coupons") or 0) <= 0:
                    self._send_json(400, {"ok": False, "message": "보유한 상단 부스트권이 없습니다."})
                    return
                actor["boost_coupons"] = int(actor.get("boost_coupons") or 0) - 1
                post["is_boosted"] = True
                post["boosted_at"] = now_ms
                post["updated_at"] = now_ms
            _finish_mutation(db_obj, actor_id, is_adm, deleted_post_ids=deleted_ids)
            return

        if action == "apply":
            db_obj, actor_id, is_adm = _require_auth()
            if not db_obj:
                return
            try:
                post_id = int(data.get("post_id"))
            except Exception:
                self._send_json(400, {"ok": False, "message": "잘못된 번개 ID입니다."})
                return
            post = next((p for p in (db_obj.get("posts") or []) if isinstance(p, dict) and int(p.get("id") or 0) == post_id), None)
            if not post or post.get("status") != "모집중":
                self._send_json(400, {"ok": False, "message": "모집 중인 번개가 아닙니다."})
                return
            if str(post.get("author_id")) == actor_id:
                self._send_json(400, {"ok": False, "message": "본인이 만든 번개에는 신청할 수 없습니다."})
                return
            apps = db_obj.setdefault("applications", [])
            approved_cnt = sum(1 for a in apps if isinstance(a, dict) and int(a.get("post_id") or 0) == post_id and a.get("status") == "승인됨")
            if 1 + approved_cnt >= int(post.get("max_participants") or 2):
                self._send_json(400, {"ok": False, "message": "정원이 마감된 번개입니다."})
                return
            now_ms = int(time.time() * 1000)
            existing = next((a for a in apps if isinstance(a, dict) and int(a.get("post_id") or 0) == post_id and str(a.get("applicant_id")) == actor_id), None)
            if existing:
                if existing.get("status") in ("취소됨", "나감"):
                    existing["status"] = "대기중"
                    existing["updated_at"] = now_ms
                else:
                    self._send_json(409, {"ok": False, "message": "이미 신청한 번개입니다."})
                    return
            else:
                apps.append({
                    "id": now_ms,
                    "post_id": post_id,
                    "applicant_id": actor_id,
                    "status": "대기중",
                    "updated_at": now_ms,
                })
            nick = db_obj["users"][actor_id].get("nickname") or "학우"
            _add_notif(db_obj, post.get("author_id"), f"[{post.get('title')}] 모임에 {nick}님이 참여를 신청했어요", post_id)
            _finish_mutation(db_obj, actor_id, is_adm)
            return

        if action == "cancel_application":
            db_obj, actor_id, is_adm = _require_auth()
            if not db_obj:
                return
            try:
                post_id = int(data.get("post_id"))
            except Exception:
                self._send_json(400, {"ok": False, "message": "잘못된 번개 ID입니다."})
                return
            app = next((a for a in (db_obj.get("applications") or []) if isinstance(a, dict) and int(a.get("post_id") or 0) == post_id and str(a.get("applicant_id")) == actor_id and a.get("status") == "대기중"), None)
            if not app:
                self._send_json(404, {"ok": False, "message": "취소할 대기 중인 신청을 찾을 수 없습니다."})
                return
            app["status"] = "취소됨"
            app["updated_at"] = int(time.time() * 1000)
            post = next((p for p in (db_obj.get("posts") or []) if isinstance(p, dict) and int(p.get("id") or 0) == post_id), None)
            if post:
                nick = db_obj["users"][actor_id].get("nickname") or "학우"
                _add_notif(db_obj, post.get("author_id"), f"[{post.get('title')}] 모임의 {nick}님이 참여 신청을 취소했어요", post_id)
            _finish_mutation(db_obj, actor_id, is_adm)
            return

        if action in ("accept", "reject"):
            db_obj, actor_id, is_adm = _require_auth()
            if not db_obj:
                return
            try:
                app_id = int(data.get("app_id"))
            except Exception:
                self._send_json(400, {"ok": False, "message": "잘못된 신청 ID입니다."})
                return
            app = next((a for a in (db_obj.get("applications") or []) if isinstance(a, dict) and int(a.get("id") or 0) == app_id), None)
            if not app:
                self._send_json(404, {"ok": False, "message": "신청 내역을 찾을 수 없습니다."})
                return
            post_id = int(app.get("post_id") or 0)
            post = next((p for p in (db_obj.get("posts") or []) if isinstance(p, dict) and int(p.get("id") or 0) == post_id), None)
            if not post or (str(post.get("author_id")) != actor_id and not is_adm):
                self._send_json(403, {"ok": False, "message": "해당 번개의 방장만 수락/거절할 수 있습니다."})
                return
            now_ms = int(time.time() * 1000)
            if action == "accept":
                app["status"] = "승인됨"
                app["updated_at"] = now_ms
                _add_notif(db_obj, app.get("applicant_id"), f"🎉 [{post.get('title')}] 참여 신청이 수락되었어요! 안심 대화방을 확인해 보세요.", post_id)
            else:
                app["status"] = "거절됨"
                app["updated_at"] = now_ms
            _finish_mutation(db_obj, actor_id, is_adm)
            return

        if action == "leave_chat":
            db_obj, actor_id, is_adm = _require_auth()
            if not db_obj:
                return
            try:
                post_id = int(data.get("post_id"))
            except Exception:
                self._send_json(400, {"ok": False, "message": "잘못된 번개 ID입니다."})
                return
            post = next((p for p in (db_obj.get("posts") or []) if isinstance(p, dict) and int(p.get("id") or 0) == post_id), None)
            if not post:
                self._send_json(404, {"ok": False, "message": "대화방을 찾을 수 없습니다."})
                return
            now_ms = int(time.time() * 1000)
            if str(post.get("author_id")) == actor_id:
                post["status"] = "매칭완료"
                post["updated_at"] = now_ms
                for a in (db_obj.get("applications") or []):
                    if isinstance(a, dict) and int(a.get("post_id") or 0) == post_id and a.get("status") == "승인됨":
                        a["status"] = "종료됨"
                        a["updated_at"] = now_ms
            else:
                for a in (db_obj.get("applications") or []):
                    if isinstance(a, dict) and int(a.get("post_id") or 0) == post_id and str(a.get("applicant_id")) == actor_id:
                        a["status"] = "나감"
                        a["updated_at"] = now_ms
            _finish_mutation(db_obj, actor_id, is_adm)
            return

        if action in ("send_message", "react_message", "mark_read", "edit_message", "delete_message"):
            db_obj, actor_id, is_adm = _require_auth()
            if not db_obj:
                return
            try:
                post_id = int(data.get("post_id"))
            except Exception:
                self._send_json(400, {"ok": False, "message": "잘못된 대화방 ID입니다."})
                return
            post = next((p for p in (db_obj.get("posts") or []) if isinstance(p, dict) and int(p.get("id") or 0) == post_id), None)
            if not post:
                self._send_json(404, {"ok": False, "message": "대화방을 찾을 수 없습니다."})
                return
            is_member = (str(post.get("author_id")) == actor_id) or any(
                isinstance(a, dict) and int(a.get("post_id") or 0) == post_id and str(a.get("applicant_id")) == actor_id and a.get("status") == "승인됨"
                for a in (db_obj.get("applications") or [])
            )
            if not is_member:
                self._send_json(403, {"ok": False, "message": "수락된 참여자만 이 대화방에 접근할 수 있습니다."})
                return
            now_ms = int(time.time() * 1000)
            if action == "send_message":
                txt = str(data.get("text") or "").strip()[:500]
                if not txt:
                    self._send_json(400, {"ok": False, "message": "메시지를 입력해주세요."})
                    return
                if _contains_contact_info(txt):
                    self._send_json(400, {"ok": False, "blocked": True, "message": "연락처는 만나서 직접 주고받아요. 지금은 앱 안에서만 이야기해요"})
                    return
                new_msg = {
                    "id": now_ms,
                    "post_id": post_id,
                    "sender_id": actor_id,
                    "text": txt,
                    "created_at": time.strftime("%H:%M"),
                    "is_read": 0,
                    "read_by": [],
                    "reactions": {},
                }
                raw_rt = data.get("reply_to")
                if isinstance(raw_rt, dict) and raw_rt.get("id"):
                    new_msg["reply_to"] = {
                        "id": raw_rt.get("id"),
                        "sender_label": str(raw_rt.get("sender_label") or "")[:24],
                        "text_preview": str(raw_rt.get("text_preview") or "")[:60],
                    }
                db_obj.setdefault("messages", []).append(new_msg)
                _finish_mutation(db_obj, actor_id, is_adm, extra={"message_id": now_ms})
                return
            elif action == "edit_message":
                try:
                    msg_id = int(data.get("message_id"))
                except Exception:
                    self._send_json(400, {"ok": False, "message": "잘못된 메시지 ID입니다."})
                    return
                new_txt = str(data.get("text") or "").strip()[:500]
                if not new_txt:
                    self._send_json(400, {"ok": False, "message": "수정할 내용을 입력해주세요."})
                    return
                if _contains_contact_info(new_txt):
                    self._send_json(400, {"ok": False, "blocked": True, "message": "연락처는 만나서 직접 주고받아요. 지금은 앱 안에서만 이야기해요"})
                    return
                msg = next((m for m in (db_obj.get("messages") or []) if isinstance(m, dict) and int(m.get("id") or 0) == msg_id and int(m.get("post_id") or 0) == post_id), None)
                if not msg or msg.get("deleted_all"):
                    self._send_json(404, {"ok": False, "message": "수정할 메시지를 찾을 수 없습니다."})
                    return
                if str(msg.get("sender_id")) != actor_id:
                    self._send_json(403, {"ok": False, "message": "본인이 보낸 메시지만 수정할 수 있습니다."})
                    return
                msg["text"] = new_txt
                msg["edited"] = True
                msg["updated_at"] = now_ms
                _finish_mutation(db_obj, actor_id, is_adm)
                return
            elif action == "delete_message":
                try:
                    msg_id = int(data.get("message_id"))
                except Exception:
                    self._send_json(400, {"ok": False, "message": "잘못된 메시지 ID입니다."})
                    return
                mode = str(data.get("mode") or "me").strip().lower()
                msg = next((m for m in (db_obj.get("messages") or []) if isinstance(m, dict) and int(m.get("id") or 0) == msg_id and int(m.get("post_id") or 0) == post_id), None)
                if not msg:
                    self._send_json(404, {"ok": False, "message": "삭제할 메시지를 찾을 수 없습니다."})
                    return
                if mode == "all":
                    if str(msg.get("sender_id")) != actor_id:
                        self._send_json(403, {"ok": False, "message": "본인이 보낸 메시지만 전체 삭제할 수 있습니다."})
                        return
                    msg["deleted_all"] = True
                    msg["text"] = ""
                    msg["reactions"] = {}
                    msg.pop("reply_to", None)
                    msg["updated_at"] = now_ms
                else:
                    hidden = [str(u) for u in (msg.get("hidden_for") or [])]
                    if actor_id not in hidden:
                        hidden.append(actor_id)
                    msg["hidden_for"] = hidden
                    msg["updated_at"] = now_ms
                _finish_mutation(db_obj, actor_id, is_adm)
                return
            elif action == "react_message":
                try:
                    msg_id = int(data.get("message_id"))
                except Exception:
                    self._send_json(400, {"ok": False})
                    return
                emoji = str(data.get("emoji") or "").strip()[:4]
                msg = next((m for m in (db_obj.get("messages") or []) if isinstance(m, dict) and int(m.get("id") or 0) == msg_id and int(m.get("post_id") or 0) == post_id), None)
                if msg and emoji:
                    reac = msg.setdefault("reactions", {})
                    lst = list(reac.get(emoji) or [])
                    if actor_id in lst:
                        lst = [x for x in lst if x != actor_id]
                    else:
                        lst.append(actor_id)
                    if lst:
                        reac[emoji] = lst
                    else:
                        reac.pop(emoji, None)
                _finish_mutation(db_obj, actor_id, is_adm)
                return
            else:
                _mr_members = _room_member_ids(db_obj.get("posts"), db_obj.get("applications"), post_id)
                for m in (db_obj.get("messages") or []):
                    if isinstance(m, dict) and int(m.get("post_id") or 0) == post_id and str(m.get("sender_id")) != actor_id and m.get("sender_id") != "AI_BOT":
                        rb = m.get("read_by")
                        if not isinstance(rb, list):
                            if m.get("is_read"):
                                continue  # 예전 방식으로 이미 '모두 읽음' 처리된 메시지
                            rb = []
                        if actor_id not in rb:
                            rb.append(actor_id)
                        m["read_by"] = rb
                        # is_read는 '보낸 사람을 뺀 모든 멤버가 읽음'일 때만 1 (예전 클라이언트 호환)
                        if (_mr_members - {str(m.get("sender_id"))}) <= {str(x) for x in rb}:
                            m["is_read"] = 1
                _finish_mutation(db_obj, actor_id, is_adm)
                return

        if action == "submit_review":
            db_obj, actor_id, is_adm = _require_auth()
            if not db_obj:
                return
            try:
                post_id = int(data.get("post_id"))
            except Exception:
                self._send_json(400, {"ok": False, "message": "잘못된 모임 ID입니다."})
                return
            target_id = _resolve_uid(data.get("target_user_id"), db_obj.get("users") or {})
            if not target_id or target_id == actor_id or target_id not in (db_obj.get("users") or {}):
                self._send_json(400, {"ok": False, "message": "평가 대상을 찾을 수 없습니다."})
                return
            # 후기 작성 자격: 실제 존재하는 번개 + 취소되지 않음 + 평가자·상대 모두 그 번개의 확정 멤버 + 약속 시각 이후
            rv_post = next((p for p in (db_obj.get("posts") or []) if isinstance(p, dict) and int(p.get("id") or 0) == post_id), None)
            if not rv_post:
                self._send_json(404, {"ok": False, "message": "번개 모임을 찾을 수 없어요."})
                return
            if str(rv_post.get("status") or "") == "취소됨":
                self._send_json(400, {"ok": False, "message": "취소된 번개에는 후기를 남길 수 없어요."})
                return
            rv_members = _post_member_ids(db_obj, post_id)
            if actor_id not in rv_members or target_id not in rv_members:
                self._send_json(403, {"ok": False, "message": "같은 번개에 함께 참여한 학우에게만 후기를 남길 수 있어요."})
                return
            # 관리자 테스트 채팅방(is_test_room)은 약속 시각이 2시간 뒤로 잡히므로 시간 검사만 면제
            if not rv_post.get("is_test_room") and not _post_meet_passed(rv_post, _dt.datetime.now(_KST)):
                self._send_json(400, {"ok": False, "message": "약속 시간이 지난 뒤에 후기를 남길 수 있어요."})
                return
            reviews = db_obj.setdefault("reviews", [])
            if any(isinstance(r, dict) and int(r.get("post_id") or 0) == post_id and str(r.get("from_id")) == actor_id and str(r.get("to_id")) == target_id for r in reviews):
                self._send_json(409, {"ok": False, "message": "이미 평가를 완료한 학우입니다."})
                return
            is_none = bool(data.get("is_none"))
            keyword = str(data.get("keyword") or "친절해요").strip()[:40]
            detail = str(data.get("detail") or "").strip()[:150]
            if detail and _contains_contact_info(detail):
                self._send_json(400, {"ok": False, "message": "후기에는 연락처나 SNS 아이디를 적을 수 없습니다."})
                return
            now_ms = int(time.time() * 1000)
            # 온도 반영 조건 판정 (후기 자체는 조건과 관계없이 저장)
            temp_gain = 0.0
            temp_reason = ""
            decayed = False
            if not is_none:
                if not (_arrival_verified(db_obj, post_id, actor_id) and _arrival_verified(db_obj, post_id, target_id)):
                    temp_reason = "no_arrival"
                else:
                    week_ago = now_ms - TEMP_PAIR_COOLDOWN_DAYS * 24 * 3600 * 1000
                    today_kst = _dt.datetime.now(_KST).strftime("%Y-%m-%d")
                    pair_recent = any(
                        isinstance(r, dict) and r.get("temp_applied") and str(r.get("from_id")) == actor_id
                        and str(r.get("to_id")) == target_id and int(r.get("id") or 0) >= week_ago
                        for r in reviews
                    )
                    given_today = sum(
                        1 for r in reviews
                        if isinstance(r, dict) and r.get("temp_applied") and str(r.get("from_id")) == actor_id
                        and _dt.datetime.fromtimestamp(int(r.get("id") or 0) / 1000, _KST).strftime("%Y-%m-%d") == today_kst
                    )
                    if pair_recent:
                        temp_reason = "pair_cooldown"
                    elif given_today >= TEMP_DAILY_GIVE_CAP:
                        temp_reason = "daily_cap"
                    else:
                        # 같은 상대에게 (번개와 무관하게 전체 기간) 이미 쓴 후기 수에 따라 증가량 감쇠
                        prior_n = sum(
                            1 for r in reviews
                            if isinstance(r, dict) and str(r.get("from_id")) == actor_id and str(r.get("to_id")) == target_id and not r.get("is_none")
                        )
                        temp_gain = REVIEW_TEMP_DECAY[min(prior_n, len(REVIEW_TEMP_DECAY) - 1)]
                        decayed = prior_n > 0
                        if temp_gain <= 0:
                            temp_reason = "pair_decay"
            review_row = {
                "id": now_ms,
                "post_id": post_id,
                "from_id": actor_id,
                "to_id": target_id,
                "keyword": "후기없음" if is_none else keyword,
                "detail": "" if is_none else detail,
                "is_none": is_none,
                "created_at": time.strftime("%Y-%m-%d"),
                "temp_applied": False,
                "temp_delta": 0.0,
                "actor_delta": 0.0,
            }
            reviews.append(review_row)
            outcome = {"temp_applied": False, "temp_reason": temp_reason, "reward": "", "partner_delta": 0.0, "actor_delta": 0.0, "decayed": decayed}
            if not is_none:
                partner = db_obj["users"][target_id]
                actor = db_obj["users"][actor_id]
                kws = list(partner.get("keywords") or [])
                if keyword and keyword not in kws:
                    kws.append(keyword)
                partner["keywords"] = kws
                partner["updated_at"] = now_ms
                applied = _change_temp(db_obj, target_id, temp_gain, f"만남 후기 [{keyword}]", post_id, "review") if temp_gain else 0.0
                review_row["temp_delta"] = applied
                if temp_gain > 0:
                    # 평가자는 온도 대신 리워드 룰렛 티켓 +1 (상대가 이미 42°C여도 정상 평가였으므로 지급)
                    review_row["temp_applied"] = True
                    actor["coffee_tickets"] = int(actor.get("coffee_tickets") or 0) + 1
                    actor["updated_at"] = now_ms
                    outcome.update({"temp_applied": True, "temp_delta": applied, "partner_delta": applied, "reward": "ticket"})
                if applied:
                    _add_notif(db_obj, target_id, f"{actor.get('nickname') or '학우'}님이 [{keyword}] 매너 후기를 남겨 매너온도가 {applied}°C 올랐어요", post_id)
                else:
                    _add_notif(db_obj, target_id, f"{actor.get('nickname') or '학우'}님이 [{keyword}] 매너 후기를 남겼어요", post_id)
            _finish_mutation(db_obj, actor_id, is_adm, extra=outcome)
            return

        if action == "checkin_arrival":
            db_obj, actor_id, is_adm = _require_auth()
            if not db_obj:
                return
            try:
                post_id = int(data.get("post_id"))
            except Exception:
                self._send_json(400, {"ok": False, "message": "올바른 번개 ID가 필요합니다."})
                return
            post = next((p for p in (db_obj.get("posts") or []) if isinstance(p, dict) and int(p.get("id") or 0) == post_id), None)
            if not post:
                self._send_json(404, {"ok": False, "message": "번개 모임을 찾을 수 없습니다."})
                return
            is_member = (str(post.get("author_id")) == actor_id) or any(
                isinstance(a, dict) and int(a.get("post_id") or 0) == post_id and str(a.get("applicant_id")) == actor_id and a.get("status") == "승인됨"
                for a in (db_obj.get("applications") or [])
            )
            if not is_member:
                self._send_json(403, {"ok": False, "message": "참여 중인 대화방에서만 도착 인증할 수 있어요."})
                return
            raw_ver = data.get("gps_verified")
            now_ms = int(time.time() * 1000)
            # 사생활 보호: 정확한 좌표는 저장하지 않고 약속 장소 반경 내 여부(True/False/None)만 기록
            checkins_map = db_obj.setdefault("arrival_checkins", {})
            post_ci = checkins_map.setdefault(str(post_id), {})
            prev = post_ci.get(actor_id) if isinstance(post_ci.get(actor_id), dict) else {}
            if prev.get("verified") is True:
                verified_val = True
            elif raw_ver is True:
                verified_val = True
            elif raw_ver is False:
                verified_val = False
            else:
                verified_val = None
            post_ci[actor_id] = {
                "verified": verified_val,
                "ts": now_ms,
            }
            _finish_mutation(
                db_obj,
                actor_id,
                is_adm,
                extra={"gps_verified": verified_val},
                sync_users=False,
                sync_posts=False,
            )
            return

        if action == "report":
            db_obj, actor_id, is_adm = _require_auth()
            if not db_obj:
                return
            target_id = _resolve_uid(data.get("target_user_id"), db_obj.get("users") or {})
            if not target_id or target_id == actor_id:
                self._send_json(400, {"ok": False, "message": "본인 계정은 신고할 수 없습니다."})
                return
            target = (db_obj.get("users") or {}).get(target_id)
            actor = (db_obj.get("users") or {}).get(actor_id) or {}
            if not isinstance(target, dict):
                self._send_json(404, {"ok": False, "message": "신고 대상을 찾을 수 없습니다."})
                return
            if _is_admin_user(target):
                self._send_json(403, {"ok": False, "message": "운영진 계정은 신고 대상에서 제외됩니다."})
                return

            now_ms = int(time.time() * 1000)
            # 허위 신고 상습자 및 일일 과다 신고 방지
            if not is_adm and int(actor.get("false_report_count") or 0) >= 3:
                self._send_json(403, {"ok": False, "message": "허위 신고가 3회 이상 누적되어 신고 기능이 제한되었어요."})
                return
            day_ago_ms = now_ms - 24 * 3600 * 1000
            daily_ts = [int(x) for x in (actor.get("report_daily_ts") or []) if int(x) > day_ago_ms]
            if not is_adm and len(daily_ts) >= 3:
                self._send_json(429, {"ok": False, "message": "하루 최대 3건까지만 신고할 수 있어요."})
                return

            report_type = str(data.get("report_type") or "chat_abuse").strip().lower()
            if report_type not in ("noshow", "chat_abuse", "chat_contact", "post_spam"):
                report_type = "chat_abuse"
            reason_detail = str(data.get("reason_detail") or "").strip()[:150]
            try:
                post_id = int(data.get("post_id")) if data.get("post_id") else 0
            except Exception:
                post_id = 0
            try:
                talk_id = int(data.get("talk_id")) if data.get("talk_id") else 0
            except Exception:
                talk_id = 0
            auto_block = bool(data.get("auto_block", True))

            rep_by = [str(x) for x in (target.get("reported_by") or [])]
            if actor_id in rep_by:
                self._send_json(409, {"ok": False, "message": "이미 신고가 확정된 학우에게는 중복 신고할 수 없어요."})
                return

            review_queue = db_obj.setdefault("admin_review_queue", [])
            dup_key = f"{actor_id}:{target_id}:{post_id}:{report_type}"
            if any(isinstance(q, dict) and q.get("dup_key") == dup_key for q in review_queue):
                self._send_json(409, {"ok": False, "message": "이미 동일한 건으로 신고가 접수되었어요."})
                return

            penalty_box = {"delta": 0.0}

            def _apply_penalty():
                if actor_id not in rep_by:
                    rep_by.append(actor_id)
                target["reported_by"] = rep_by
                target["report_count"] = len(rep_by)
                if report_type == "noshow":
                    target["noshow_count"] = int(target.get("noshow_count") or 0) + 1
                # 온도 감점은 같은 번개에 확정 참여한 학우끼리의 신고에만 적용 (광장·게시글 신고는 신고 누적만)
                same_meet = bool(post_id) and {actor_id, target_id} <= _post_member_ids(db_obj, post_id)
                penalty_applied = 0.0
                if same_meet:
                    penalty_applied = _change_temp(db_obj, target_id, -TEMP_REPORT_PENALTY, "노쇼 신고 확정" if report_type == "noshow" else "비매너 신고 확정", post_id, "report")
                penalty_box["delta"] = penalty_applied
                if target["report_count"] >= 3:
                    target["is_suspended"] = True
                target["updated_at"] = now_ms

            def _auto_block_target():
                if auto_block and isinstance(actor, dict):
                    bl = [str(x) for x in (actor.get("blocked_users") or [])]
                    if target_id not in bl:
                        bl.append(target_id)
                        actor["blocked_users"] = bl
                        actor["updated_at"] = now_ms

            # ---------- 1) 노쇼(불참) 신고 검증 파이프라인 ----------
            if report_type == "noshow":
                post = next((p for p in (db_obj.get("posts") or []) if isinstance(p, dict) and int(p.get("id") or 0) == post_id), None)
                if not post:
                    self._send_json(400, {"ok": False, "message": "노쇼 신고는 매칭된 번개 모임에서만 접수할 수 있어요."})
                    return
                participants = {str(post.get("author_id") or "")}
                for a in (db_obj.get("applications") or []):
                    if isinstance(a, dict) and int(a.get("post_id") or 0) == post_id and a.get("status") == "승인됨":
                        participants.add(str(a.get("applicant_id") or ""))
                if actor_id not in participants or target_id not in participants:
                    self._send_json(403, {"ok": False, "message": "실제로 함께 매칭된 참여자만 노쇼 신고할 수 있어요."})
                    return

                # 약속 시각 검증 (KST 기준 약속 시각 5분 전 이전이면 노쇼 신고 불가)
                try:
                    import datetime
                    kst = datetime.timezone(datetime.timedelta(hours=9))
                    md = str(post.get("meet_date") or "").strip()
                    mt = str(post.get("meet_time") or "").strip()
                    if md and mt and ":" in mt:
                        meet_dt = datetime.datetime.strptime(f"{md} {mt[:5]}", "%Y-%m-%d %H:%M").replace(tzinfo=kst)
                        if datetime.datetime.now(kst) < (meet_dt - datetime.timedelta(minutes=5)):
                            self._send_json(400, {"ok": False, "message": "약속 시간이 지난 뒤에만 노쇼 신고를 할 수 있어요."})
                            return
                except Exception:
                    pass

                post_ci = (db_obj.get("arrival_checkins") or {}).get(str(post_id)) or {}
                rep_ver = (post_ci.get(actor_id) or {}).get("verified") if isinstance(post_ci.get(actor_id), dict) else None
                tgt_ver = (post_ci.get(target_id) or {}).get("verified") if isinstance(post_ci.get(target_id), dict) else None

                # Case A: 피신고자가 약속 장소 반경 내 GPS 현장 도착 인증을 완료한 경우 -> 거짓 신고 자동 기각
                if tgt_ver is True:
                    actor["false_report_count"] = int(actor.get("false_report_count") or 0) + 1
                    actor["updated_at"] = now_ms
                    review_queue.append({
                        "id": now_ms,
                        "dup_key": dup_key,
                        "post_id": post_id,
                        "report_type": "noshow",
                        "target_alias": _mask_uid(target_id),
                        "reporter_alias": _mask_uid(actor_id),
                        "flag_reason": "noshow_rejected_target_arrived",
                        "reason_detail": reason_detail,
                        "flagged_at": now_ms,
                        "status": "auto_rejected",
                    })
                    db_obj["admin_review_queue"] = review_queue[-200:]
                    _finish_mutation(db_obj, actor_id, is_adm, extra={
                        "outcome": "rejected_target_arrived",
                        "message": "상대 학우의 약속 장소 현장 도착 인증 기록이 확인되어 노쇼 신고가 자동 기각되었어요.",
                    })
                    return

                # Case B: 신고자가 GPS 측정 결과 약속 장소 반경 밖인 경우 -> 신고 자격 미달
                if rep_ver is False:
                    self._send_json(400, {"ok": False, "message": "약속 장소 반경 내에서 도착 체크인한 기록이 없어 노쇼 신고를 접수할 수 없어요."})
                    return

                daily_ts.append(now_ms)
                actor["report_daily_ts"] = daily_ts
                _auto_block_target()

                # Case C: 신고자 현장 인증 O & 피신고자 미인증 -> 즉시 노쇼 확정
                if rep_ver is True:
                    _apply_penalty()
                    review_queue.append({
                        "id": now_ms,
                        "dup_key": dup_key,
                        "post_id": post_id,
                        "report_type": "noshow",
                        "target_alias": _mask_uid(target_id),
                        "reporter_alias": _mask_uid(actor_id),
                        "flag_reason": "noshow_gps_confirmed",
                        "reason_detail": reason_detail,
                        "flagged_at": now_ms,
                        "status": "gps_confirmed",
                    })
                    db_obj["admin_review_queue"] = review_queue[-200:]
                    _finish_mutation(db_obj, actor_id, is_adm, extra={
                        "outcome": "confirmed",
                        "report_count": target["report_count"],
                        "message": "약속 장소 현장 도착 인증이 확인되어 노쇼 신고가 확정 반영되었어요 (-3.0°C).",
                    })
                    return

                # Case D: 양쪽 다 GPS 미인증 -> 3인 이상 다수결 또는 서로 다른 2명 이상 독립 누적 시 확정, 첫 1회는 유예
                same_post_noshow_reporters = {
                    str(q.get("reporter_alias") or "")
                    for q in review_queue
                    if isinstance(q, dict) and int(q.get("post_id") or 0) == post_id and q.get("report_type") == "noshow" and q.get("target_alias") == _mask_uid(target_id)
                }
                pending_noshow = [str(x) for x in (target.get("pending_noshow_reporters") or [])]
                if actor_id not in pending_noshow:
                    pending_noshow.append(actor_id)
                target["pending_noshow_reporters"] = pending_noshow

                if (len(participants) >= 3 and len(same_post_noshow_reporters) >= 1) or len(pending_noshow) >= 2:
                    _apply_penalty()
                    review_queue.append({
                        "id": now_ms,
                        "dup_key": dup_key,
                        "post_id": post_id,
                        "report_type": "noshow",
                        "target_alias": _mask_uid(target_id),
                        "reporter_alias": _mask_uid(actor_id),
                        "flag_reason": "noshow_accumulated_confirmed",
                        "reason_detail": reason_detail,
                        "flagged_at": now_ms,
                        "status": "confirmed",
                    })
                    db_obj["admin_review_queue"] = review_queue[-200:]
                    _finish_mutation(db_obj, actor_id, is_adm, extra={
                        "outcome": "confirmed_accumulated",
                        "report_count": target["report_count"],
                        "message": "서로 다른 학우의 노쇼 신고가 누적 확인되어 매너온도 차감이 확정되었어요 (-3.0°C).",
                    })
                    return

                review_queue.append({
                    "id": now_ms,
                    "dup_key": dup_key,
                    "post_id": post_id,
                    "report_type": "noshow",
                    "target_id_ref": target_id,
                    "reporter_id_ref": actor_id,
                    "target_alias": _mask_uid(target_id),
                    "reporter_alias": _mask_uid(actor_id),
                    "flag_reason": "noshow_grace_pending",
                    "reason_detail": reason_detail,
                    "flagged_at": now_ms,
                    "status": "pending",
                })
                db_obj["admin_review_queue"] = review_queue[-200:]
                _finish_mutation(db_obj, actor_id, is_adm, extra={
                    "outcome": "grace_recorded",
                    "message": "GPS 미인증 1:1 만남으로 억울한 피해를 막기 위해 즉시 감점은 유예되고 주의 기록으로 접수되었어요. 다른 학우의 추가 신고나 운영진 검토 시 반영됩니다.",
                })
                return

            # ---------- 2) 채팅·게시글 신고: 증거 스냅샷 수집 + AI 1차 판독 ----------
            evidence_lines = []
            target_sent_texts = []
            if report_type in ("chat_abuse", "chat_contact") and post_id:
                room_msgs = [
                    m for m in (db_obj.get("messages") or [])
                    if isinstance(m, dict) and int(m.get("post_id") or 0) == post_id and not m.get("deleted_all") and str(m.get("sender_id") or "") != "AI_BOT"
                ]
                target_msgs = [m for m in room_msgs if str(m.get("sender_id") or "") == target_id]
                if not target_msgs:
                    self._send_json(400, {"ok": False, "message": "해당 대화방에서 상대 학우가 보낸 메시지가 없어 신고할 수 없어요."})
                    return
                for m in room_msgs[-8:]:
                    role_lbl = "피신고자" if str(m.get("sender_id") or "") == target_id else "신고자/참여자"
                    m_txt = str(m.get("text") or "").strip()[:160]
                    if m_txt:
                        evidence_lines.append(f"[{role_lbl}] {m_txt}")
                        if role_lbl == "피신고자":
                            target_sent_texts.append(m_txt)
            elif talk_id:
                talk = next((t for t in (db_obj.get("plaza_talks") or []) if isinstance(t, dict) and int(t.get("id") or 0) == talk_id), None)
                if talk and str(talk.get("text") or "").strip():
                    t_txt = str(talk.get("text") or "").strip()[:200]
                    evidence_lines.append(f"[피신고자 광장 글] {t_txt}")
                    target_sent_texts.append(t_txt)
            elif post_id:
                post = next((p for p in (db_obj.get("posts") or []) if isinstance(p, dict) and int(p.get("id") or 0) == post_id), None)
                if post:
                    p_txt = f"{post.get('title') or ''} / {post.get('location') or ''} / {post.get('meeting_style') or ''}".strip()[:200]
                    evidence_lines.append(f"[피신고자 번개 글] {p_txt}")
                    target_sent_texts.append(p_txt)

            daily_ts.append(now_ms)
            actor["report_daily_ts"] = daily_ts
            _auto_block_target()

            # 1차 자동 판독: 규칙 기반 연락처 탐지 + Gemini AI 문맥 판독
            ai_verdict = "보류"
            ai_reason = "운영진 검토 대기"
            if target_sent_texts and any(_contains_contact_info(t) for t in target_sent_texts):
                ai_verdict = "위반"
                ai_reason = "외부 연락처·SNS 패턴 자동 감지"
            elif evidence_lines:
                snapshot_text = "\n".join(evidence_lines)
                judge_prompt = (
                    "너는 대학교 캠퍼스 번개 매칭 앱(울대모)의 엄격하고 공정한 신고 판독관이다.\n"
                    "아래 증거 스냅샷에서 '피신고자'가 실제로 명백한 욕설/비하/성희롱/혐오발언/협박/스팸·불법광고/외부연락처(카톡·인스타·전화번호) 우회 유도를 했는지 판별해라.\n"
                    "규칙:\n"
                    "- 피신고자의 명백한 정책 위반이 증거에 직접 드러날 때만 첫 단어를 '위반'으로 답해라.\n"
                    "- 일상 대화이거나, 문맥이 모호하거나, 피신고자의 잘못이 분명하지 않으면 반드시 첫 단어를 '보류'로 답해라 (억울한 제재 방지).\n"
                    "- 형식: '위반 | 짧은 사유' 또는 '보류 | 짧은 사유' 한 줄로만 답해라.\n\n"
                    f"신고 유형: {report_type}\n"
                    f"신고자 설명: {reason_detail or '(없음)'}\n"
                    f"증거 스냅샷:\n{snapshot_text}"
                )
                ai_reply, _ = _call_gemini_text_with_diag(judge_prompt)
                clean_rep = str(ai_reply or "").strip()
                if clean_rep.startswith("위반"):
                    ai_verdict = "위반"
                    ai_reason = clean_rep.split("|", 1)[-1].strip()[:80] if "|" in clean_rep else "AI 정책 위반 감지"
                elif clean_rep:
                    ai_verdict = "보류"
                    ai_reason = clean_rep.split("|", 1)[-1].strip()[:80] if "|" in clean_rep else "명백한 위반 근거 부족"

            if ai_verdict == "위반":
                _apply_penalty()
                review_queue.append({
                    "id": now_ms,
                    "dup_key": dup_key,
                    "post_id": post_id,
                    "talk_id": talk_id,
                    "report_type": report_type,
                    "target_alias": _mask_uid(target_id),
                    "reporter_alias": _mask_uid(actor_id),
                    "flag_reason": f"{report_type}: {ai_reason}",
                    "reason_detail": reason_detail,
                    "evidence_snapshot": evidence_lines[:8],
                    "ai_verdict": ai_verdict,
                    "flagged_at": now_ms,
                    "status": "ai_confirmed",
                })
                db_obj["admin_review_queue"] = review_queue[-200:]
                _finish_mutation(db_obj, actor_id, is_adm, extra={
                    "outcome": "ai_confirmed",
                    "report_count": target["report_count"],
                    "ai_reason": ai_reason,
                    "message": f"증거 스냅샷 AI 판독 결과 위반({ai_reason})이 확인되어 즉시 반영되었어요" + (f" ({penalty_box['delta']}°C)." if penalty_box["delta"] else " (같은 번개 참여자가 아니어서 온도 차감 없이 신고 누적만 반영)."),
                })
                return

            # 위반이 명백하지 않으면 즉시 감점하지 않고 운영진 검토 큐로 보류
            review_queue.append({
                "id": now_ms,
                "dup_key": dup_key,
                "post_id": post_id,
                "talk_id": talk_id,
                "report_type": report_type,
                "target_id_ref": target_id,
                "reporter_id_ref": actor_id,
                "target_alias": _mask_uid(target_id),
                "reporter_alias": _mask_uid(actor_id),
                "flag_reason": f"{report_type}: {ai_reason}",
                "reason_detail": reason_detail,
                "evidence_snapshot": evidence_lines[:8],
                "ai_verdict": ai_verdict,
                "flagged_at": now_ms,
                "status": "pending",
            })
            db_obj["admin_review_queue"] = review_queue[-200:]
            _finish_mutation(db_obj, actor_id, is_adm, extra={
                "outcome": "queued_review",
                "message": "신고와 증거 스냅샷이 접수되었어요. 억울한 제재를 막기 위해 운영진 검토 후 반영되며, 상대 학우는 자동 차단되었습니다.",
            })
            return

        if action in ("block_user", "unblock_user"):
            db_obj, actor_id, is_adm = _require_auth()
            if not db_obj:
                return
            target_id = _resolve_uid(data.get("target_user_id"), db_obj.get("users") or {})
            if not target_id or target_id == actor_id:
                self._send_json(400, {"ok": False, "message": "잘못된 대상입니다."})
                return
            actor = db_obj["users"][actor_id]
            bl = [str(x) for x in (actor.get("blocked_users") or [])]
            if action == "block_user":
                if _is_admin_user((db_obj.get("users") or {}).get(target_id)):
                    self._send_json(403, {"ok": False, "message": "운영진 계정은 차단할 수 없습니다."})
                    return
                if target_id not in bl:
                    bl.append(target_id)
            else:
                bl = [x for x in bl if x != target_id]
            actor["blocked_users"] = bl
            actor["updated_at"] = int(time.time() * 1000)
            _finish_mutation(db_obj, actor_id, is_adm)
            return

        if action == "checkin":
            db_obj, actor_id, is_adm = _require_auth()
            if not db_obj:
                return
            actor = db_obj["users"][actor_id]
            _now_k = _dt.datetime.now(_KST)
            today = _now_k.strftime("%Y-%m-%d")
            yesterday = (_now_k - _dt.timedelta(days=1)).strftime("%Y-%m-%d")
            if actor.get("last_checkin") == today:
                self._send_json(200, {"ok": True, "already": True, "db": _sanitize_db_for_viewer(db_obj, actor_id, is_adm)})
                return
            # 연속 출석(attend_streak): 어제 출석했으면 +1, 하루라도 건너뛰면 1부터 다시 시작
            # (기존 streak_days는 누적값 그대로 유지해 기존 가입자 데이터와 충돌하지 않음)
            prev_last = str(actor.get("last_checkin") or "")
            prev_att = int(actor.get("attend_streak") or 0)
            actor["attend_streak"] = (prev_att + 1) if (prev_last == yesterday and prev_att > 0) else 1
            attend_temp = 0.0
            if actor["attend_streak"] % ATTEND_TEMP_DAYS == 0:
                attend_temp = _change_temp(db_obj, actor_id, ATTEND_TEMP_GAIN, f"{ATTEND_TEMP_DAYS}일 연속 출석", 0, "attendance")
            actor["last_checkin"] = today
            actor["streak_days"] = int(actor.get("streak_days") or 0) + 1
            actor["coffee_tickets"] = int(actor.get("coffee_tickets") or 0) + 1
            actor["bonus_score"] = int(actor.get("bonus_score") or 0) + 5
            actor["updated_at"] = int(time.time() * 1000)
            _finish_mutation(db_obj, actor_id, is_adm, extra={"streak_days": actor["streak_days"], "tickets": actor["coffee_tickets"], "attend_streak": actor["attend_streak"], "attend_temp": attend_temp})
            return

        if action == "spin_reward_roulette":
            db_obj, actor_id, is_adm = _require_auth()
            if not db_obj:
                return
            actor = db_obj["users"][actor_id]
            if int(actor.get("coffee_tickets") or 0) <= 0:
                self._send_json(400, {"ok": False, "message": "보유한 룰렛 티켓이 없습니다."})
                return
            actor["coffee_tickets"] = int(actor.get("coffee_tickets") or 0) - 1
            # 칸별 당첨 가중치(합 100): 온도 칸은 희귀(6%), 티켓 환급 기대값은 1장 미만
            now_ms_r = int(time.time() * 1000)
            week_ago_r = now_ms_r - 7 * 24 * 3600 * 1000
            temp_week = sum(
                float(lg.get("delta") or 0) for lg in (db_obj.get("temp_logs") or [])
                if isinstance(lg, dict) and lg.get("kind") == "roulette" and str(lg.get("uid")) == actor_id and int(lg.get("ts") or 0) >= week_ago_r
            )
            weights = [22, 20, 6, 8, 14, 30]
            if temp_week >= ROULETTE_TEMP_WEEK_CAP - 1e-9 or _temp_of(actor) >= TEMP_CAP:
                weights[2] = 0  # 주간 상한 도달 또는 42°C 도달 시 온도 칸은 제외하고 다시 추첨
            win_idx = random.choices(range(6), weights=weights, k=1)[0]
            if win_idx == 0:
                actor["boost_coupons"] = int(actor.get("boost_coupons") or 0) + 1
            elif win_idx == 1:
                actor["extra_post_coupons"] = int(actor.get("extra_post_coupons") or 0) + 1
            elif win_idx == 2:
                _change_temp(db_obj, actor_id, ROULETTE_TEMP_GAIN, "룰렛 보너스", 0, "roulette")
            elif win_idx == 3:
                actor["coffee_tickets"] = int(actor.get("coffee_tickets") or 0) + 2
            elif win_idx == 4:
                actor["boost_coupons"] = int(actor.get("boost_coupons") or 0) + 1
                actor["bonus_score"] = int(actor.get("bonus_score") or 0) + 10
            else:
                actor["coffee_tickets"] = int(actor.get("coffee_tickets") or 0) + 1
            actor["updated_at"] = int(time.time() * 1000)
            _finish_mutation(db_obj, actor_id, is_adm, extra={"win_idx": win_idx})
            return

        if action == "update_profile":
            db_obj, actor_id, is_adm = _require_auth()
            if not db_obj:
                return
            # 타인의 프로필 ID 수정 시도 차단
            req_target = str(data.get("target_user_id") or data.get("student_id") or "").strip()
            if req_target and req_target != actor_id and not is_adm:
                self._send_json(403, {"ok": False, "message": "본인 프로필만 수정할 수 있습니다."})
                return
            actor = db_obj["users"][actor_id]
            if "nickname" in data and str(data["nickname"]).strip():
                actor["nickname"] = str(data["nickname"]).strip()[:12]
            if "department" in data and str(data["department"]).strip():
                actor["department"] = str(data["department"]).strip()[:24]
            if "avatar" in data and str(data["avatar"]).strip():
                actor["avatar"] = str(data["avatar"]).split(" ")[0][:4]
            for _vis_key in ("show_college", "show_department"):
                if _vis_key in data and isinstance(data[_vis_key], bool):
                    actor[_vis_key] = data[_vis_key]
            if "mbti" in data:
                actor["mbti"] = str(data["mbti"] or "모름/비공개").strip()[:12]
            if "bio" in data:
                actor["bio"] = str(data["bio"] or "").strip()[:80]
            if "fav_cats" in data and isinstance(data["fav_cats"], list):
                actor["fav_cats"] = [str(x)[:20] for x in data["fav_cats"][:12]]
            if "fav_muted" in data and isinstance(data["fav_muted"], list):
                actor["fav_muted"] = [str(x)[:20] for x in data["fav_muted"][:12]]
            if "timetable" in data:
                actor["timetable"] = data["timetable"] if isinstance(data["timetable"], dict) else {}
                actor["timetable_saved"] = bool(actor["timetable"])
            if "timetable_blocks" in data and isinstance(data["timetable_blocks"], list):
                clean_blks = []
                for b in data["timetable_blocks"][:80]:
                    if not isinstance(b, dict):
                        continue
                    bd = str(b.get("day") or "").strip()[:1]
                    if bd not in ("월", "화", "수", "목", "금"):
                        continue
                    try:
                        sm = int(b.get("start_min"))
                        em = int(b.get("end_min"))
                    except Exception:
                        continue
                    sm = max(540, min(1170, (sm // 30) * 30))
                    em = max(sm + 30, min(1200, ((em + 29) // 30) * 30))
                    clean_blks.append({"day": bd, "name": str(b.get("name") or "").strip()[:60], "start_min": sm, "end_min": em})
                actor["timetable_blocks"] = clean_blks
            if "timetable_names" in data and isinstance(data["timetable_names"], dict):
                actor["timetable_names"] = {
                    str(k)[:12]: str(v or "").strip()[:60]
                    for k, v in data["timetable_names"].items()
                    if str(v or "").strip()
                }
            if "pw_hash" in data and isinstance(data["pw_hash"], str) and len(data["pw_hash"].strip()) >= 32:
                actor["pw_hash"] = data["pw_hash"].strip()
            actor["updated_at"] = int(time.time() * 1000)
            _finish_mutation(db_obj, actor_id, is_adm)
            return

        if action == "hide_past_posts":
            # 지난 번개를 '내 기록'에서만 숨긴다. 번개·신청·후기·채팅 원본은 그대로 두어
            # 다른 참여자의 기록과 매너온도 집계에 영향을 주지 않는다.
            db_obj, actor_id, is_adm = _require_auth(allow_suspended=True)
            if not db_obj:
                return
            actor = db_obj["users"][actor_id]
            now_kst = _dt.datetime.now(_KST)
            posts = [p for p in (db_obj.get("posts") or []) if isinstance(p, dict)]
            apps = [a for a in (db_obj.get("applications") or []) if isinstance(a, dict)]
            my_post_ids = set()
            for p in posts:
                try:
                    pid = int(p.get("id"))
                except Exception:
                    continue
                if str(p.get("author_id")) == actor_id:
                    my_post_ids.add(pid)
            for a in apps:
                if str(a.get("applicant_id")) == actor_id and a.get("status") in ("승인됨", "나감", "거절됨", "대기중", "취소됨"):
                    try:
                        my_post_ids.add(int(a.get("post_id")))
                    except Exception:
                        pass
            post_by_id = {}
            for p in posts:
                try:
                    post_by_id[int(p.get("id"))] = p
                except Exception:
                    pass

            def _is_past(p):
                if str(p.get("status") or "모집중") != "모집중":
                    return True
                return _post_meet_passed(p, now_kst - _dt.timedelta(hours=1))

            if data.get("all"):
                targets = [pid for pid in my_post_ids if pid in post_by_id and _is_past(post_by_id[pid])]
            else:
                raw_ids = data.get("post_ids")
                if not isinstance(raw_ids, list):
                    self._send_json(400, {"ok": False, "message": "삭제할 번개를 선택해주세요."})
                    return
                targets = []
                for x in raw_ids[:200]:
                    try:
                        pid = int(x)
                    except Exception:
                        continue
                    p = post_by_id.get(pid)
                    # 내가 만들었거나 참여한 번개 중 이미 지난(종료·마감·취소) 것만 숨길 수 있다
                    if p is not None and pid in my_post_ids and _is_past(p):
                        targets.append(pid)
            if not targets:
                self._send_json(400, {"ok": False, "message": "삭제할 수 있는 지난 번개가 없어요."})
                return
            hidden = []
            for x in (actor.get("hidden_post_ids") or []):
                try:
                    hidden.append(int(x))
                except Exception:
                    pass
            for pid in targets:
                if pid not in hidden:
                    hidden.append(pid)
            actor["hidden_post_ids"] = hidden[-500:]
            actor["updated_at"] = int(time.time() * 1000)
            _finish_mutation(db_obj, actor_id, is_adm, extra={"hidden_count": len(targets)})
            return

        if action == "mark_notifications_read":
            db_obj, actor_id, is_adm = _require_auth()
            if not db_obj:
                return
            for n in (db_obj.get("notifications") or []):
                if isinstance(n, dict) and str(n.get("user_id")) == actor_id:
                    n["is_read"] = 1
            _finish_mutation(db_obj, actor_id, is_adm)
            return

        if action == "clear_notifications":
            # 알림 비우기: 서버에 저장된 내 알림을 실제로 삭제한다 (화면에서만 지우면 다음 동기화 때 되살아남)
            db_obj, actor_id, is_adm = _require_auth()
            if not db_obj:
                return
            db_obj["notifications"] = [
                n for n in (db_obj.get("notifications") or [])
                if isinstance(n, dict) and str(n.get("user_id")) != actor_id
            ]
            _finish_mutation(db_obj, actor_id, is_adm)
            return

        if action in ("plaza_vote", "plaza_create_poll", "plaza_delete_poll", "plaza_create_talk", "plaza_like_talk", "plaza_reply", "plaza_delete_reply", "plaza_like_reply"):
            db_obj, actor_id, is_adm = _require_auth()
            if not db_obj:
                return
            now_ms = int(time.time() * 1000)
            if action == "plaza_vote":
                poll_id = data.get("poll_id")
                side = str(data.get("side") or "").upper()
                poll = next((p for p in (db_obj.get("polls") or []) if isinstance(p, dict) and str(p.get("id")) == str(poll_id)), None)
                if not poll and str(poll_id).isdigit() and 501 <= int(poll_id) <= 512:
                    meta = data.get("poll_meta") if isinstance(data.get("poll_meta"), dict) else {}
                    q_meta = str(meta.get("question") or "").strip()[:120]
                    a_meta = str(meta.get("opt_a") or "").strip()[:60]
                    b_meta = str(meta.get("opt_b") or "").strip()[:60]
                    if q_meta and a_meta and b_meta:
                        poll = {
                            "id": int(poll_id),
                            "tag": str(meta.get("tag") or "밸런스").strip()[:24],
                            "question": q_meta,
                            "opt_a": a_meta,
                            "opt_b": b_meta,
                            "votes_a": [],
                            "votes_b": [],
                            "replies": [],
                        }
                        db_obj.setdefault("polls", []).append(poll)
                if poll and side in ("A", "B"):
                    prev_voted = (actor_id in [str(u) for u in (poll.get("votes_a") or [])]) or (actor_id in [str(u) for u in (poll.get("votes_b") or [])])
                    poll["votes_a"] = [u for u in (poll.get("votes_a") or []) if str(u) != actor_id]
                    poll["votes_b"] = [u for u in (poll.get("votes_b") or []) if str(u) != actor_id]
                    poll["votes_a" if side == "A" else "votes_b"].append(actor_id)
                    if not prev_voted:
                        me_u = (db_obj.get("users") or {}).get(actor_id)
                        if isinstance(me_u, dict):
                            me_u["bonus_score"] = int(me_u.get("bonus_score") or 0) + 2
            elif action == "plaza_create_poll":
                q = str(data.get("question") or "").strip()[:100]
                a = str(data.get("opt_a") or "").strip()[:40]
                b = str(data.get("opt_b") or "").strip()[:40]
                tag = str(data.get("tag") or "밸런스").strip()[:20] or "밸런스"
                if len(q) < 3 or not a or not b:
                    self._send_json(400, {"ok": False, "message": "질문과 A, B 선택지를 모두 입력해주세요."})
                    return
                if _contains_contact_info(q) or _contains_contact_info(a) or _contains_contact_info(b) or _contains_contact_info(tag):
                    self._send_json(400, {"ok": False, "message": "외부 연락처나 SNS 아이디는 올릴 수 없어요."})
                    return
                db_obj.setdefault("polls", []).insert(0, {
                    "id": now_ms, "tag": tag, "question": q, "opt_a": a, "opt_b": b,
                    "votes_a": [], "votes_b": [], "replies": [], "author_id": actor_id,
                })
                db_obj["polls"] = db_obj["polls"][:50]
            elif action == "plaza_delete_poll":
                poll_id = data.get("poll_id")
                polls_arr = db_obj.get("polls") or []
                target = next((p for p in polls_arr if isinstance(p, dict) and str(p.get("id")) == str(poll_id)), None)
                if not target:
                    self._send_json(404, {"ok": False, "message": "삭제할 투표를 찾을 수 없어요."})
                    return
                if str(poll_id).isdigit() and 501 <= int(poll_id) <= 512 and not is_adm:
                    self._send_json(403, {"ok": False, "message": "기본 제공 밸런스 투표는 삭제할 수 없어요."})
                    return
                owner_id = str(target.get("author_id") or "")
                if owner_id != actor_id and not is_adm:
                    self._send_json(403, {"ok": False, "message": "본인이 만든 밸런스 투표만 삭제할 수 있어요."})
                    return
                db_obj["polls"] = [p for p in polls_arr if not (isinstance(p, dict) and str(p.get("id")) == str(poll_id))]
            elif action == "plaza_create_talk":
                txt = str(data.get("text") or "").strip()[:120]
                if not txt:
                    self._send_json(400, {"ok": False, "message": "내용을 입력해주세요."})
                    return
                if _contains_contact_info(txt):
                    self._send_json(400, {"ok": False, "message": "외부 연락처나 SNS 아이디는 올릴 수 없어요."})
                    return
                db_obj.setdefault("plaza_talks", []).insert(0, {
                    "id": now_ms, "created_ts": now_ms, "author_id": actor_id,
                    "text": txt, "created_at": time.strftime("%m/%d %H:%M"), "likes": [], "replies": [],
                })
                db_obj["plaza_talks"] = db_obj["plaza_talks"][:100]
            elif action == "plaza_like_talk":
                talk_id = data.get("talk_id")
                talk = next((t for t in (db_obj.get("plaza_talks") or []) if isinstance(t, dict) and str(t.get("id")) == str(talk_id)), None)
                if talk:
                    likes = [str(u) for u in (talk.get("likes") or [])]
                    if actor_id in likes:
                        likes = [u for u in likes if u != actor_id]
                    else:
                        likes.append(actor_id)
                    talk["likes"] = likes
            elif action == "plaza_reply":
                kind = str(data.get("kind") or "t")
                target_id = data.get("target_id")
                txt = str(data.get("text") or "").strip()[:200]
                if not txt or _contains_contact_info(txt):
                    self._send_json(400, {"ok": False, "message": "답글 내용을 확인해주세요. (연락처·SNS 아이디 입력 불가)"})
                    return
                arr = db_obj.setdefault("polls" if kind == "p" else "plaza_talks", [])
                item = next((x for x in arr if isinstance(x, dict) and str(x.get("id")) == str(target_id)), None)
                if not item and kind == "p" and str(target_id).isdigit() and 501 <= int(target_id) <= 512:
                    meta = data.get("poll_meta") if isinstance(data.get("poll_meta"), dict) else {}
                    q_meta = str(meta.get("question") or "").strip()[:120]
                    a_meta = str(meta.get("opt_a") or "").strip()[:60]
                    b_meta = str(meta.get("opt_b") or "").strip()[:60]
                    if q_meta and a_meta and b_meta:
                        item = {
                            "id": int(target_id),
                            "tag": str(meta.get("tag") or "밸런스").strip()[:24],
                            "question": q_meta,
                            "opt_a": a_meta,
                            "opt_b": b_meta,
                            "votes_a": [],
                            "votes_b": [],
                            "replies": [],
                        }
                        arr.append(item)
                if not item:
                    self._send_json(404, {"ok": False, "message": "대상을 찾을 수 없습니다."})
                    return
                reps = item.setdefault("replies", [])
                last_rid = max((int(r.get("id") or 0) for r in reps if isinstance(r, dict)), default=0)
                new_rid = max(now_ms, last_rid + 1)
                raw_pid = data.get("parent_id")
                parent_id = None
                if raw_pid is not None and str(raw_pid).strip() != "":
                    try:
                        pid_num = int(raw_pid)
                        if any(isinstance(r, dict) and int(r.get("id") or 0) == pid_num for r in reps):
                            parent_id = pid_num
                    except Exception:
                        parent_id = None
                new_rep = {
                    "id": new_rid,
                    "author_id": actor_id,
                    "text": txt,
                    "created_at": time.strftime("%m/%d %H:%M"),
                    "deleted": False,
                    "likes": [],
                }
                if parent_id is not None:
                    new_rep["parent_id"] = parent_id
                reps.append(new_rep)
                item["updated_at"] = now_ms
            elif action == "plaza_like_reply":
                kind = str(data.get("kind") or "t")
                target_id = data.get("target_id")
                reply_id = data.get("reply_id")
                arr = db_obj.get("polls" if kind == "p" else "plaza_talks") or []
                item = next((x for x in arr if isinstance(x, dict) and str(x.get("id")) == str(target_id)), None)
                if item:
                    for rep in (item.get("replies") or []):
                        if isinstance(rep, dict) and str(rep.get("id")) == str(reply_id):
                            likes = [str(u) for u in (rep.get("likes") or [])]
                            if actor_id in likes:
                                likes = [u for u in likes if u != actor_id]
                            else:
                                likes.append(actor_id)
                            rep["likes"] = likes
                            item["updated_at"] = now_ms
                            break
            elif action == "plaza_delete_reply":
                kind = str(data.get("kind") or "t")
                target_id = data.get("target_id")
                reply_id = data.get("reply_id")
                arr = db_obj.get("polls" if kind == "p" else "plaza_talks") or []
                item = next((x for x in arr if isinstance(x, dict) and str(x.get("id")) == str(target_id)), None)
                if item:
                    for rep in (item.get("replies") or []):
                        if isinstance(rep, dict) and str(rep.get("id")) == str(reply_id):
                            if str(rep.get("author_id")) == actor_id or is_adm:
                                rep["deleted"] = True
                            else:
                                self._send_json(403, {"ok": False, "message": "본인 답글만 삭제할 수 있습니다."})
                                return
            _finish_mutation(db_obj, actor_id, is_adm)
            return

        if action == "delete_account":
            db_obj, actor_id, is_adm = _require_auth(allow_suspended=True)
            if not db_obj:
                return
            if is_adm:
                self._send_json(403, {"ok": False, "message": "운영진 계정은 삭제할 수 없습니다."})
                return
            now_ms = int(time.time() * 1000)
            db_obj.setdefault("users", {}).pop(actor_id, None)
            db_obj.setdefault("deleted_users_map", {})[actor_id] = now_ms
            user_post_ids = [
                p.get("id") for p in (db_obj.get("posts") or [])
                if isinstance(p, dict) and str(p.get("author_id")) == actor_id and p.get("id")
            ]
            db_obj["posts"] = [p for p in (db_obj.get("posts") or []) if isinstance(p, dict) and str(p.get("author_id")) != actor_id]
            db_obj["applications"] = [a for a in (db_obj.get("applications") or []) if isinstance(a, dict) and str(a.get("applicant_id")) != actor_id and a.get("post_id") not in user_post_ids]
            db_obj["messages"] = [m for m in (db_obj.get("messages") or []) if isinstance(m, dict) and str(m.get("sender_id")) != actor_id and m.get("post_id") not in user_post_ids]
            db_obj["notifications"] = [n for n in (db_obj.get("notifications") or []) if isinstance(n, dict) and str(n.get("user_id")) != actor_id]
            db_obj["plaza_talks"] = [t for t in (db_obj.get("plaza_talks") or []) if isinstance(t, dict) and str(t.get("author_id")) != actor_id]
            if _has_supabase():
                try:
                    req_del_u = urllib.request.Request(
                        f"{SUPABASE_URL}/rest/v1/uldaemo_users?student_id=eq.{urllib.parse.quote(actor_id)}",
                        headers=_supabase_headers("return=minimal"),
                        method="DELETE",
                    )
                    with urllib.request.urlopen(req_del_u, timeout=5):
                        pass
                except Exception:
                    pass
            save_cloud_db(db_obj, user_post_ids)
            self._send_json(200, {"ok": True})
            return

        if action == "admin_dashboard_summary":
            db_obj, actor_id, is_adm = _require_auth()
            if not db_obj:
                return
            if not is_adm:
                self._send_json(403, {"ok": False, "message": "운영진 권한(role=admin)이 필요합니다."})
                return
            users_map = db_obj.get("users") or {}
            admin_users = []
            for uid_k, u in users_map.items():
                if not isinstance(u, dict):
                    continue
                # 이메일·성별·MBTI·소개는 관리자 목록에도 포함하지 않음 (개인정보 최소화 원칙)
                admin_users.append({
                    "alias": _mask_uid(str(uid_k), actor_id),
                    "nickname": str(u.get("nickname") or "학우"),
                    "role": "admin" if _is_admin_user(u) else "user",
                    "manner_temp": float(u.get("manner_temp") if u.get("manner_temp") is not None else 36.5),
                    "report_count": int(u.get("report_count") or 0),
                    "is_suspended": bool(u.get("is_suspended")),
                    "has_pw": bool(u.get("pw_hash")),
                    "joined_at": str(u.get("joined_at") or ""),
                })
            # 신고 또는 연락처 플래그가 있는 대화방만 집계
            flagged_by_post = {}
            for m in (db_obj.get("messages") or []):
                if isinstance(m, dict) and (m.get("flagged") or _contains_contact_info(m.get("text"))):
                    pid_i = int(m.get("post_id") or 0)
                    flagged_by_post[pid_i] = flagged_by_post.get(pid_i, 0) + 1
            reported_uids = {
                str(uid_k) for uid_k, u in users_map.items()
                if isinstance(u, dict) and int(u.get("report_count") or 0) > 0
            }
            reported_rooms = []
            for p in (db_obj.get("posts") or []):
                if not isinstance(p, dict) or p.get("id") is None:
                    continue
                pid_i = int(p.get("id"))
                participants = {str(p.get("author_id") or "")}
                for a in (db_obj.get("applications") or []):
                    if isinstance(a, dict) and int(a.get("post_id") or 0) == pid_i and a.get("status") == "승인됨":
                        participants.add(str(a.get("applicant_id") or ""))
                has_rep_user = bool(participants & reported_uids)
                flg_cnt = flagged_by_post.get(pid_i, 0)
                if has_rep_user or flg_cnt > 0 or bool(p.get("reported")):
                    reported_rooms.append({
                        "post_id": pid_i,
                        "title": str(p.get("title") or ""),
                        "status": str(p.get("status") or ""),
                        "has_reported_participant": has_rep_user,
                        "flagged_message_count": flg_cnt,
                    })
            review_queue = [
                {
                    "message_id": item.get("message_id"),
                    "post_id": item.get("post_id"),
                    "flag_reason": str(item.get("flag_reason") or "contact_pattern"),
                    "flagged_at": item.get("flagged_at"),
                    "status": str(item.get("status") or "pending"),
                }
                for item in (db_obj.get("admin_review_queue") or [])
                if isinstance(item, dict)
            ]
            audit_logs = (db_obj.get("admin_audit_logs") or [])[-30:]
            self._send_json(200, {
                "ok": True,
                "users": admin_users,
                "suspicious_patterns": _detect_suspicious_review_patterns(db_obj.get("posts"), db_obj.get("applications"), db_obj.get("reviews"), users_map),
                "reported_rooms": reported_rooms,
                "review_queue": review_queue,
                "audit_logs": audit_logs,
            })
            return

        if action == "admin_reported_room_messages":
            db_obj, actor_id, is_adm = _require_auth()
            if not db_obj:
                return
            if not is_adm:
                self._send_json(403, {"ok": False, "message": "운영진 권한(role=admin)이 필요합니다."})
                return
            try:
                post_id = int(data.get("post_id"))
            except Exception:
                self._send_json(400, {"ok": False, "message": "올바른 대화방 ID를 입력해주세요."})
                return
            reason = str(data.get("reason") or "신고 검토").strip()[:100]
            post = next((p for p in (db_obj.get("posts") or []) if isinstance(p, dict) and int(p.get("id") or 0) == post_id), None)
            if not post:
                self._send_json(404, {"ok": False, "message": "대화방을 찾을 수 없습니다."})
                return
            users_map = db_obj.get("users") or {}
            participants = {str(post.get("author_id") or "")}
            for a in (db_obj.get("applications") or []):
                if isinstance(a, dict) and int(a.get("post_id") or 0) == post_id and a.get("status") == "승인됨":
                    participants.add(str(a.get("applicant_id") or ""))
            has_rep_user = any(
                isinstance(users_map.get(u), dict) and int(users_map[u].get("report_count") or 0) > 0
                for u in participants
            )
            room_msgs = [
                m for m in (db_obj.get("messages") or [])
                if isinstance(m, dict) and int(m.get("post_id") or 0) == post_id
            ]
            has_flagged = any(bool(m.get("flagged")) or _contains_contact_info(m.get("text")) for m in room_msgs)
            if not (has_rep_user or has_flagged or bool(post.get("reported"))):
                self._send_json(403, {"ok": False, "message": "신고 또는 연락처 감지 기록이 있는 대화방만 열람할 수 있습니다."})
                return
            # 접근 감사 로그 영구 기록 (메시지 본문·이메일 등 개인정보 미기록)
            now_ms = int(time.time() * 1000)
            audit_entry = {
                "id": now_ms,
                "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                "admin_alias": _mask_uid(actor_id),
                "action": "view_reported_room",
                "post_id": post_id,
                "reason": reason,
            }
            db_obj.setdefault("admin_audit_logs", []).append(audit_entry)
            db_obj["admin_audit_logs"] = db_obj["admin_audit_logs"][-200:]
            save_cloud_db(db_obj)
            sanitized_room_msgs = [
                {
                    "id": m.get("id"),
                    "post_id": post_id,
                    "sender_alias": "AI_BOT" if m.get("sender_id") == "AI_BOT" else _mask_uid(str(m.get("sender_id") or ""), actor_id),
                    "text": _strip_html_tags(m.get("text")) if m.get("sender_id") == "AI_BOT" else str(m.get("text") or ""),
                    "created_at": m.get("created_at"),
                    "flagged": bool(m.get("flagged") or _contains_contact_info(m.get("text"))),
                }
                for m in room_msgs
            ]
            self._send_json(200, {
                "ok": True,
                "post_id": post_id,
                "audit_logged": True,
                "messages": sanitized_room_msgs,
            })
            return

        if action == "admin_action":
            db_obj, actor_id, is_adm = _require_auth()
            if not db_obj:
                return
            if not is_adm:
                self._send_json(403, {"ok": False, "message": "운영진 권한(role=admin)이 필요합니다."})
                return
            sub = str(data.get("sub_action") or "").strip()
            target_id = _resolve_uid(data.get("target_user_id"), db_obj.get("users") or {})
            target = (db_obj.get("users") or {}).get(target_id)
            now_ms = int(time.time() * 1000)
            if sub == "suspend_user" and isinstance(target, dict) and not _is_admin_user(target):
                target["is_suspended"] = True
                target["updated_at"] = now_ms
            elif sub == "unsuspend_user" and isinstance(target, dict):
                target["is_suspended"] = False
                target["report_count"] = 0
                target["reported_by"] = []
                target["updated_at"] = now_ms
            elif sub == "resolve_review_item":
                msg_id = data.get("message_id")
                for item in (db_obj.get("admin_review_queue") or []):
                    if isinstance(item, dict) and str(item.get("message_id")) == str(msg_id):
                        item["status"] = "resolved"
                        item["resolved_at"] = now_ms
            elif sub == "create_test_chat_room":
                import datetime
                kst = datetime.timezone(datetime.timedelta(hours=9))
                meet_dt = datetime.datetime.now(kst) + datetime.timedelta(hours=2)
                test_uid = "TEST_MATE_01"
                users_map = db_obj.setdefault("users", {})
                if not isinstance(users_map.get(test_uid), dict):
                    users_map[test_uid] = {
                        "student_id": test_uid,
                        "nickname": "테스트 메이트",
                        "avatar": "🐻",
                        "department": "IT융합학부",
                        "mbti": "ENFP",
                        "manner_temp": 37.8,
                        "is_verified": True,
                        "is_test_account": True,
                        "created_at": now_ms,
                        "updated_at": now_ms,
                    }
                for old_p in db_obj.get("posts") or []:
                    if isinstance(old_p, dict) and (old_p.get("is_test_room") or str(old_p.get("title") or "") == "채팅 테스트용 번개 방 ⚡"):
                        old_p["status"] = "마감됨"
                        old_p["max_participants"] = 2
                        old_p["is_test_room"] = True
                test_post = {
                    "id": now_ms,
                    "author_id": actor_id,
                    "title": str(data.get("title") or "채팅 테스트용 번개 방 ⚡")[:40],
                    "category": "🍚 밥약",
                    "meet_date": meet_dt.strftime("%Y-%m-%d"),
                    "meet_time": meet_dt.strftime("%H:%M"),
                    "location": "제2학생회관(22호관)",
                    "max_participants": 2,
                    "meeting_style": "가볍게 소통해요",
                    "is_official": False,
                    "is_boosted": False,
                    "boosted_at": None,
                    "is_test_room": True,
                    "status": "마감됨",
                    "created_at": now_ms,
                    "updated_at": now_ms,
                }
                db_obj.setdefault("posts", []).insert(0, test_post)
                db_obj.setdefault("applications", []).append({
                    "id": now_ms + 1,
                    "post_id": now_ms,
                    "applicant_id": test_uid,
                    "status": "승인됨",
                    "updated_at": now_ms,
                })
                db_obj.setdefault("messages", []).append({
                    "id": now_ms + 2,
                    "post_id": now_ms,
                    "sender_id": test_uid,
                    "text": "안녕하세요! 채팅 테스트 방이에요. 메시지 전송, 답장, 공감 리액션, 도착했어요 체크인, 연락처 차단 등을 편하게 테스트해보세요 😊",
                    "created_at": datetime.datetime.now(kst).strftime("%H:%M"),
                    "is_read": 0,
                    "reactions": {},
                })
                db_obj.setdefault("admin_audit_logs", []).append({
                    "id": now_ms,
                    "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "admin_alias": _mask_uid(actor_id),
                    "action": "admin_create_test_chat_room",
                    "target_alias": test_uid,
                })
                db_obj["admin_audit_logs"] = db_obj["admin_audit_logs"][-200:]
                _finish_mutation(db_obj, actor_id, is_adm, extra={"post_id": now_ms}, sync_users=True, sync_posts=True)
                return
            else:
                self._send_json(400, {"ok": False, "message": "지원하지 않는 관리자 동작입니다."})
                return
            db_obj.setdefault("admin_audit_logs", []).append({
                "id": now_ms,
                "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                "admin_alias": _mask_uid(actor_id),
                "action": f"admin_{sub}",
                "target_alias": _mask_uid(target_id) if target_id else "",
            })
            db_obj["admin_audit_logs"] = db_obj["admin_audit_logs"][-200:]
            _finish_mutation(db_obj, actor_id, is_adm)
            return

        if action == "ai_police":
            text = str(data.get("text", "")).strip()
            prompt = (
                "다음 메시지에 심한 욕설, 성적 발언, 또는 '카톡', '전번', '번호', '라인', '인스타' 등 "
                f"사적인 연락처를 요구하는 내용이 있다면 '경고', 평범한 대화라면 '통과'라고만 대답해. 메시지: {text}"
            )
            reply, diag = _call_gemini_text_with_diag(prompt)
            blocked = "경고" in reply
            res_body = {"ok": True, "blocked": blocked, "reply": reply}
            if not reply and diag:
                res_body["diag"] = diag[:380]
            self._send_json(200, res_body)
            return

        if action == "parse_timetable_image":
            db_obj, actor_id, is_adm = _require_auth()
            if not db_obj:
                return
            if not _tt_scan_enabled():
                self._send_json(503, {"ok": False, "message": "AI 시간표 인식은 지금 점검 중이에요. 시간표는 직접 입력해 주세요."})
                return
            if not GEMINI_API_KEY:
                self._send_json(503, {"ok": False, "message": "AI 시간표 인식 기능이 아직 준비되지 않았어요."})
                return
            raw_img = str(data.get("image_base64") or "").strip()
            if "," in raw_img and raw_img.startswith("data:"):
                raw_img = raw_img.split(",", 1)[1]
            raw_img = re.sub(r"\s+", "", raw_img)
            if not raw_img or len(raw_img) > _TT_SCAN_MAX_B64:
                self._send_json(400, {"ok": False, "message": "이미지 크기를 확인해주세요. (최대 1.5MB 이하)"})
                return
            # 클라이언트가 보낸 mime_type은 믿지 않고 파일 헤더로 실제 형식을 확인
            mime, img_blob = _tt_detect_image(raw_img)
            if not mime:
                self._send_json(400, {"ok": False, "message": "JPG, PNG, WebP 이미지만 올릴 수 있어요."})
                return
            if actor_id in _TT_INFLIGHT:
                self._send_json(429, {"ok": False, "message": "이전 시간표를 아직 분석 중이에요. 잠시만 기다려 주세요."})
                return
            scan_hash = hashlib.sha256(img_blob).hexdigest()
            gate = _tt_scan_gate(db_obj, actor_id, is_adm, scan_hash)
            if gate["status"] == "cached":
                self._send_json(200, dict(gate["result"], ok=True, cached=True, scan_remaining=gate["remaining"]))
                return
            if gate["status"] == "deny":
                deny_body = {"ok": False, "message": gate["message"]}
                if gate.get("retry_after"):
                    deny_body["retry_after"] = gate["retry_after"]
                if gate.get("remaining") is not None:
                    deny_body["scan_remaining"] = gate["remaining"]
                self._send_json(gate["code"], deny_body)
                return
            scan_day = gate["today"]
            scan_remaining = gate["remaining"]

            tt_prompt = (
                "너는 한국 대학교 에브리타임(Everytime) 시간표 스크린샷을 30분 단위로 정밀 판독하는 시각 OCR 전문가야.\n"
                "첨부된 시간표 이미지에서 월, 화, 수, 목, 금 5개 요일 열을 왼쪽부터 오른쪽까지 하나도 빠짐없이 스캔해서 모든 수업 블록을 JSON으로 반환해줘.\n\n"
                "[에브리타임 시각 격자 정밀 판독 규칙 — 매우 중요!]\n"
                "1) 왼쪽 시간축 숫자 9, 10, 11, 12, 1, 2, 3, 4, 5, 6, 7은 각각 1시간 높이의 가로 행(칸)이며 24시간제로 09:00, 10:00, 11:00, 12:00, 13:00, 14:00, 15:00, 16:00, 17:00, 18:00, 19:00이야.\n"
                "   - 오후 숫자 1=13:00, 2=14:00, 3=15:00, 4=16:00, 5=17:00, 6=18:00, 7=19:00이며, 7행의 바닥선은 20:00이야.\n"
                "2) 각 색깔 블록마다 반드시 [맨 윗변]과 [맨 아랫변] 사이의 세로 칸 수(span_hours: 0.5, 1.0, 1.5, 2.0, 2.5, 3.0 등)를 가로 격자선과 직접 대조해서 먼저 세어줘!\n"
                "   - 1칸 높이(약 80~100%): span_hours: 1.0 (예: 9행 안에서 끝나고 10행으로 안 넘어감 -> start: \"09:00\", end: \"10:00\")\n"
                "   - 1칸 반 높이(다음 칸 절반 50%): span_hours: 1.5 (예: 4행~5행 절반 -> start: \"16:00\", end: \"17:30\")\n"
                "   - 2칸 높이(가로선 1개를 뚫고 다음 칸의 80~100%까지 내려옴): span_hours: 2.0 (예: 9행~10행 바닥 -> start: \"09:00\", end: \"11:00\" / 12행~1행 바닥 -> start: \"12:00\", end: \"14:00\" / 6행~7행 바닥 -> start: \"18:00\", end: \"20:00\")\n"
                "   - 3칸 높이(가로선 2개를 뚫고 3번째 칸 80~100%까지 내려옴): span_hours: 3.0 (예: 2행~4행 바닥 -> start: \"14:00\", end: \"17:00\")\n"
                "3) [치명적 실수 방지] 같은 과목명이 다른 요일에도 있을 때, 요일마다 수업 길이가 다를 수 있어! (예: 목요일은 2칸(2시간)인데 금요일은 1칸(1시간)이거나, 화요일은 2칸(2시간)인데 수요일은 1칸(1시간)인 경우가 매우 흔함!)\n"
                "   -> 절대 다른 요일의 길이를 복사하지 말고, 매 블록의 색깔 박스 아랫변이 실제로 몇 번째 가로선 아래까지 내려오는지 독립적으로 확인해서 span_hours와 end를 계산해!\n"
                "4) 과목명은 강의실 번호(5-106, 7-613, 19호관 등)만 빼고 줄이지 말고 전체 이름을 그대로 적어줘.\n"
                "5) 반드시 아래 JSON 스키마만 출력해:\n"
                "{\n"
                "  \"courses\": [\n"
                "    {\"day\": \"화\", \"name\": \"기초확률\", \"start\": \"12:00\", \"span_hours\": 2.0, \"end\": \"14:00\"},\n"
                "    {\"day\": \"수\", \"name\": \"기초확률\", \"start\": \"11:00\", \"span_hours\": 1.0, \"end\": \"12:00\"},\n"
                "    {\"day\": \"목\", \"name\": \"미적분학II\", \"start\": \"09:00\", \"span_hours\": 2.0, \"end\": \"11:00\"},\n"
                "    {\"day\": \"금\", \"name\": \"미적분학II\", \"start\": \"09:00\", \"span_hours\": 1.0, \"end\": \"10:00\"}\n"
                "  ]\n"
                "}\n"
                "6) 시간표가 전혀 보이지 않으면 {\"courses\": []}를 반환해."
            )
            _TT_INFLIGHT.add(actor_id)
            try:
                parsed, err_detail = call_gemini_vision_json(tt_prompt, raw_img, mime)
            finally:
                _TT_INFLIGHT.discard(actor_id)
            if not isinstance(parsed, dict):
                # 서버·네트워크 오류로 아예 못 읽은 경우에만 사용자 횟수를 돌려준다 (이미지 문제로 인한 실패는 차감 유지)
                scan_refunded = "invalid_output" not in err_detail
                _tt_scan_finish(actor_id, scan_day, is_adm, refund=scan_refunded)
                hint_msg = "시간표 사진을 읽지 못했어요. 글자가 잘 보이는 캡처로 다시 시도해 주세요."
                if "401" in err_detail or "403" in err_detail or "API_KEY_INVALID" in err_detail or "API key not valid" in err_detail:
                    hint_msg = "Gemini API 키 인증에 실패했어요. Vercel의 GEMINI_API_KEY 값을 다시 확인해 주세요."
                elif "429" in err_detail or "RESOURCE_EXHAUSTED" in err_detail:
                    hint_msg = "AI 요청 한도를 잠시 초과했어요. 1분 뒤 다시 시도해 주세요."
                elif "503" in err_detail or "UNAVAILABLE" in err_detail or "high demand" in err_detail:
                    hint_msg = "AI 서버가 지금 많이 붐벼요. 잠시 후 다시 시도해 주세요." + (" (인식 횟수는 차감되지 않았어요)" if scan_refunded and not is_adm else "")
                self._send_json(502, {"ok": False, "message": hint_msg, "detail": err_detail[:360]})
                return

            def _parse_hhmm_to_min(val, is_end=False):
                s = str(val or "").strip()
                m = re.match(r"^(\d{1,2})(?::(\d{1,2}))?$", s)
                if not m:
                    return None
                hh = int(m.group(1))
                mm = int(m.group(2) or 0)
                if 1 <= hh <= 7:
                    hh += 12
                elif hh == 8 and is_end:
                    hh = 20
                total = hh * 60 + mm
                # 30분 단위로 반올림 스냅 (예: 09:50 -> 10:00, 17:25 -> 17:30)
                snapped = int(round(total / 30.0)) * 30
                return max(540, min(1200, snapped))

            valid_days = ("월", "화", "수", "목", "금")
            clean_tt = {d: [] for d in valid_days}
            clean_names = {}
            clean_blocks = []
            courses_list = parsed.get("courses") if isinstance(parsed.get("courses"), list) else None
            if courses_list is not None:
                day_sets = {d: set() for d in valid_days}
                for item in courses_list[:80]:
                    if not isinstance(item, dict):
                        continue
                    d = str(item.get("day") or "").strip()[:1]
                    if d not in day_sets:
                        continue
                    sm = _parse_hhmm_to_min(item.get("start"), False)
                    em = _parse_hhmm_to_min(item.get("end"), True)
                    if sm is None and item.get("start_hour") is not None:
                        sm = _parse_hhmm_to_min(item.get("start_hour"), False)
                    if em is None and item.get("end_hour") is not None:
                        em_h = _parse_hhmm_to_min(item.get("end_hour"), False)
                        em = (em_h + 60) if em_h is not None else None
                    if sm is None:
                        continue
                    span_h = item.get("span_hours")
                    if span_h is not None:
                        try:
                            sp_min = int(round(float(span_h) * 2.0)) * 30
                            if 30 <= sp_min <= 360:
                                em = min(1200, sm + sp_min)
                        except Exception:
                            pass
                    if em is None or em <= sm:
                        em = min(1200, sm + 60)
                    nm = str(item.get("name") or "").strip()[:60]
                    clean_blocks.append({"day": d, "name": nm, "start_min": sm, "end_min": em})
                    # 호환성용 1시간 교시(1~11) 배열도 함께 동기화
                    first_h = sm // 60
                    last_h = (em - 1) // 60
                    for h in range(max(9, first_h), min(19, last_h) + 1):
                        p_idx = h - 8
                        if 1 <= p_idx <= 11:
                            day_sets[d].add(p_idx)
                            if nm:
                                clean_names[f"{d}_{p_idx}"] = nm
                total_slots = len(clean_blocks)
                for d in valid_days:
                    clean_tt[d] = sorted(day_sets[d])
            else:
                raw_tt = parsed.get("timetable") if isinstance(parsed.get("timetable"), dict) else {}
                raw_names = parsed.get("timetable_names") if isinstance(parsed.get("timetable_names"), dict) else {}
                total_slots = 0
                for d in valid_days:
                    arr = raw_tt.get(d) if isinstance(raw_tt.get(d), list) else []
                    periods = sorted({int(p) for p in arr if str(p).isdigit() and 1 <= int(p) <= 11})
                    clean_tt[d] = periods
                    total_slots += len(periods)
                    for p in periods:
                        k = f"{d}_{p}"
                        nm = str(raw_names.get(k) or "").strip()[:60]
                        if nm:
                            clean_names[k] = nm

            scan_result = {
                "timetable": clean_tt,
                "timetable_names": clean_names,
                "timetable_blocks": clean_blocks,
                "count": total_slots,
            }
            # 수업이 하나라도 인식된 결과만 같은 이미지 재요청용으로 저장 (빈 결과는 저장하지 않음)
            _tt_scan_finish(
                actor_id, scan_day, is_adm, refund=False,
                cache_entry=({"h": scan_hash, "at": int(time.time() * 1000), "res": scan_result} if total_slots > 0 else None),
            )
            self._send_json(200, dict(scan_result, ok=True, scan_remaining=scan_remaining))
            return

        if action == "ai_icebreaker":
            title = str(data.get("title", "")).strip()
            location = str(data.get("location", "울산대학교")).strip()
            category = str(data.get("category", "🍚 밥약")).strip()
            style = str(data.get("meeting_style", "간단한 스몰토크 환영")).strip()
            recent_msgs = data.get("recent_messages") or []
            prev_hints = data.get("prev_hints") or []

            recent_ctx = ""
            if isinstance(recent_msgs, list) and len(recent_msgs) > 0:
                lines = [str(x).strip()[:120] for x in recent_msgs[-4:] if str(x).strip()]
                if lines:
                    recent_ctx = "\n최근 대화 흐름:\n" + "\n".join(f"- {l}" for l in lines)
            avoid_ctx = ""
            if isinstance(prev_hints, list) and len(prev_hints) > 0:
                avoid_ctx = "\n직전에 추천했던 문구(중복 금지): " + " / ".join(str(x).strip()[:80] for x in prev_hints[-3:])

            if recent_ctx:
                prompt = (
                    f"너는 울산대학교 학생들의 캠퍼스 번개 채팅을 돕는 친절한 AI 매니저야.\n"
                    f"모임 제목: '{title or category}', 장소: '{location}', 카테고리: '{category}', 분위기: '{style}'."
                    f"{recent_ctx}{avoid_ctx}\n"
                    "위 대화 흐름에 이어서 어색하지 않게 건넬 수 있는 자연스럽고 센스 있는 대학생 말투의 다음 대화 소재/질문 2개를 추천해줘.\n"
                    "규칙: 따옴표·번호·불릿 없이 한 줄에 1문장씩, 총 2줄로만 답해줘. (각 문장 35자 이내, 연락처 요구 금지)"
                )
            else:
                prompt = (
                    f"너는 울산대학교 학생들의 캠퍼스 번개 채팅을 돕는 친절한 AI 매니저야.\n"
                    f"모임 제목: '{title or category}', 장소: '{location}', 카테고리: '{category}', 분위기: '{style}'."
                    f"{avoid_ctx}\n"
                    "처음 만난 학우에게 가볍게 건넬 수 있는 자연스러운 대학생 말투의 첫 인사·대화 주제 2개를 추천해줘.\n"
                    "규칙: 따옴표·번호·불릿 없이 한 줄에 1문장씩, 총 2줄로만 답해줘. (각 문장 35자 이내, 연락처 요구 금지)"
                )

            raw_reply = call_gemini_api(prompt)
            suggestions = []
            if raw_reply:
                for line in raw_reply.splitlines():
                    clean = re.sub(r'^[\s\d.\-•*\'"]+|[\s\'"]+$', "", line).strip()
                    if len(clean) >= 6:
                        suggestions.append(clean)
                    if len(suggestions) >= 2:
                        break

            if len(suggestions) < 2:
                cat_lower = category.lower()
                if "밥" in cat_lower or "식사" in cat_lower:
                    pool = [
                        f"오늘 {location} 메뉴 보셨어요? 선호하시는 메뉴 있으세요?",
                        "혹시 못 드시는 음식이나 매운 거 괜찮으신지 여쭤봐도 될까요?",
                        "방금 수업 끝났어요! 오늘 공강은 몇 시간 정도 있으세요?",
                        "바보사거리 쪽 자주 가시는 최애 맛집 있으신가요?",
                    ]
                elif "카공" in cat_lower or "커피" in cat_lower or "카페" in cat_lower:
                    pool = [
                        f"오늘 {location}에서 어떤 과제나 공부 하실 예정이세요?",
                        "조용히 각자 집중하는 편이세요, 아니면 가끔 수다도 괜찮으세요?",
                        "혹시 선호하시는 카페나 자주 드시는 음료 메뉴 있으세요?",
                        "노트북 콘센트 있는 자리 쪽으로 잡을까요?",
                    ]
                elif "운동" in cat_lower or "헬스" in cat_lower or "러닝" in cat_lower:
                    pool = [
                        f"{location}에서 가볍게 러닝이나 스트레칭 위주로 하실 건가요?",
                        "평소 운동 루틴이나 페이스는 어느 정도 편하세요?",
                        "혼자 하면 심심한데 같이 하게 돼서 좋네요! 도착하시면 알려주세요",
                    ]
                elif "산책" in cat_lower:
                    pool = [
                        "날씨 딱 좋은데 음료 하나 테이크아웃해서 가볍게 걸을까요?",
                        "오늘 공강은 몇 시간 남으셨어요? 편하게 걸으면서 얘기해요!",
                    ]
                elif "게임" in cat_lower:
                    pool = [
                        "주로 어떤 게임 즐겨 하세요? 편하게 맞춰서 같이 해요!",
                        "오늘 스트레스 풀 겸 가볍게 한 판 해봐요! 평소 포지션이 어떻게 되세요?",
                    ]
                else:
                    pool = [
                        f"{location}에서 뵙게 돼서 반가워요! 오늘 시간표는 여유 있으신가요?",
                        "이번 학기 전공 수업 들으시는 건 좀 어떠세요?",
                        "MBTI가 어떻게 되세요? 어색해하지 마시고 편하게 얘기해요!",
                    ]
                prev_set = set(str(x) for x in prev_hints)
                fresh = [x for x in pool if x not in prev_set and x not in suggestions]
                random.shuffle(fresh)
                for item in fresh:
                    suggestions.append(item)
                    if len(suggestions) >= 2:
                        break
                while len(suggestions) < 2 and pool:
                    suggestions.append(pool[len(suggestions) % len(pool)])

            self._send_json(200, {"ok": True, "reply": suggestions[0], "suggestions": suggestions[:2]})
            return

        self._send_json(400, {"ok": False, "message": "Unknown action"})
