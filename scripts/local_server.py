"""로컬 테스트 서버. 임시 JSON DB와 시드 계정만 쓰며 실서버(Supabase)에는 접속하지 않습니다."""
import os
import sys
import json
import hashlib
import tempfile
import mimetypes
from http.server import HTTPServer, BaseHTTPRequestHandler

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
tmp_fd, tmp_db_path = tempfile.mkstemp(prefix="uldaemo_browser_qa_", suffix=".json")
os.close(tmp_fd)
os.environ["ULDAEMO_LOCAL_TEST_DB"] = tmp_db_path
os.environ["SESSION_SECRET"] = "local-browser-qa-secret-only"

sys.path.insert(0, os.path.join(ROOT_DIR, "api"))
import index as api_mod


def sha256_pw(sid, pw):
    return hashlib.sha256(f"uldaemo-user::{sid}::{pw}".encode("utf-8")).hexdigest()


seed_db = {
    "users": {
        "20240001": {
            "student_id": "20240001", "role": "user", "email": "minji@test.local",
            "pw_hash": sha256_pw("20240001", "test1234"), "nickname": "민지",
            "avatar": "🐶", "gender": "여성", "department": "경영학과", "mbti": "ENFP",
            "bio": "공강 밥약 환영!", "manner_temp": 37.2, "report_count": 0, "reported_by": [],
            "keywords": ["친절해요"], "coffee_tickets": 1, "boost_coupons": 1, "streak_days": 3,
        },
        "20240002": {
            "student_id": "20240002", "role": "user", "email": "junho@test.local",
            "pw_hash": sha256_pw("20240002", "test5678"), "nickname": "준호",
            "avatar": "🐱", "gender": "남성", "department": "컴퓨터공학과", "mbti": "INTJ",
            "bio": "아산도서관 카공해요", "manner_temp": 38.5, "report_count": 0, "reported_by": [],
            "keywords": ["시간 약속을 잘 지켜요"], "coffee_tickets": 0, "boost_coupons": 0, "streak_days": 5,
        },
    },
    "posts": [
        {
            "id": 91001, "author_id": "20240002", "title": "아산도서관 3층 조용히 카공해요",
            "category": "☕ 카공", "location": "16호관 아산도서관",
            "meet_date": "2026-12-01", "meet_time": "15:00",
            "max_participants": 3, "meeting_style": "조용히 각자 집중", "status": "모집중",
        }
    ],
    "deleted_post_ids": [],
    "applications": [],
    "messages": [],
    "notifications": [],
    "reviews": [],
    "polls": [],
    "plaza_talks": [],
}
import datetime as _dt

_today = _dt.date.today()
_tomorrow = _today + _dt.timedelta(days=1)


def _extra_user(sid, nick, avatar, dept, temp):
    return {
        "student_id": sid, "role": "user", "email": f"{sid}@test.local",
        "pw_hash": sha256_pw(sid, "test0000"), "nickname": nick, "avatar": avatar,
        "gender": "비공개", "department": dept, "mbti": "", "bio": "",
        "manner_temp": temp, "report_count": 0, "reported_by": [], "keywords": [],
    }


seed_db["users"].update({
    "20240003": _extra_user("20240003", "여우", "🦊", "디자인학부", 38.2),
    "20240004": _extra_user("20240004", "토끼", "🐰", "체육학부", 41.0),
    "20240005": _extra_user("20240005", "펭귄", "🐧", "IT융합학부", 36.2),
    "20240006": _extra_user("20240006", "고양이", "🐱", "경영학부", 39.1),
})
seed_db["posts"] = [{**seed_db["posts"][0], "meet_date": _today.isoformat()}] + [
    {"id": 91002, "author_id": "20240003", "title": "학식 같이 먹어요, 혼밥 탈출!", "category": "🍚 밥약",
     "location": "제2학생회관 1식당", "meet_date": _today.isoformat(), "meet_time": "12:30",
     "max_participants": 4, "meeting_style": "가볍게 밥만", "status": "모집중"},
    {"id": 91003, "author_id": "20240004", "title": "공강에 배드민턴 한 게임", "category": "🏃 운동",
     "location": "체육관", "meet_date": _tomorrow.isoformat(), "meet_time": "15:00",
     "max_participants": 4, "meeting_style": "텐션 높게", "status": "모집중"},
    {"id": 91004, "author_id": "20240005", "title": "롤 칼바람 5명 모아요", "category": "🎮 게임",
     "location": "온라인", "meet_date": _today.isoformat(), "meet_time": "21:00",
     "max_participants": 5, "meeting_style": "스몰토크 환영", "status": "모집중"},
    {"id": 91005, "author_id": "20240006", "title": "토익 스터디 주 2회", "category": "📚 스터디",
     "location": "인문관", "meet_date": _tomorrow.isoformat(), "meet_time": "18:00",
     "max_participants": 5, "meeting_style": "조용히 각자 집중", "status": "모집중"},
    {"id": 91006, "author_id": "20240001", "title": "종강 기념 가볍게 한잔", "category": "🍻 술/번개",
     "location": "무거동", "meet_date": _tomorrow.isoformat(), "meet_time": "19:30",
     "max_participants": 6, "meeting_style": "가볍게 밥만", "status": "모집중"},
]
seed_db["applications"] = [
    {"id": 1, "post_id": 91002, "applicant_id": "20240001", "status": "승인됨", "updated_at": 0},
    {"id": 2, "post_id": 91006, "applicant_id": "20240002", "status": "대기중", "message": "시간 딱 맞아요!", "updated_at": 0},
]
seed_db["messages"] = [
    {"id": 1, "post_id": 91002, "sender_id": "20240003", "text": "다들 몇 시쯤 도착하세요?", "created_at": f"{_today} 12:05", "is_read": False},
    {"id": 2, "post_id": 91002, "sender_id": "20240001", "text": "저는 12시 25분쯤이요!", "created_at": f"{_today} 12:06", "is_read": True},
    {"id": 3, "post_id": 91002, "sender_id": "20240003", "text": "좋아요 입구 앞에서 봬요", "created_at": f"{_today} 12:08", "is_read": False},
]

with open(tmp_db_path, "w", encoding="utf-8") as f:
    json.dump(seed_db, f, ensure_ascii=False)


class LocalDevHandler(api_mod.handler):
    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/index":
            return super().do_GET()
        rel = "index.html" if path in ("", "/") else path.lstrip("/")
        full = os.path.normpath(os.path.join(ROOT_DIR, rel))
        if not full.startswith(ROOT_DIR + os.sep) or os.path.relpath(full, ROOT_DIR).startswith(".") or not os.path.isfile(full):
            self.send_response(404)
            self.end_headers()
            return
        ctype, _ = mimetypes.guess_type(full)
        with open(full, "rb") as f:
            content = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype or "application/octet-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)


if __name__ == "__main__":
    httpd = HTTPServer(("127.0.0.1", 8765), LocalDevHandler)
    print("LOCAL_QA_SERVER_READY http://127.0.0.1:8765", flush=True)
    httpd.serve_forever()
