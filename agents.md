# AGENTS.md (울대모 - 캠퍼스 안심 번개 매칭 플랫폼)

이 문서는 AI 에이전트가 본 프로젝트를 이해하고 코드를 작성할 때 반드시 준수해야 하는 가이드라인 및 아키텍처 규칙입니다.

## 1. Project Context (프로젝트 정체성)
- **목적:** 울산대학교 학우들이 공강, 방과 후에 밥약, 카공, 운동, 게임 등을 함께할 학우를 안전하게 찾는 **'캠퍼스 안심 번개 매칭 플랫폼 (울대모)'**입니다.
- **핵심 기능:** 
  - 실시간 **매너온도 (`36.5°C ~`)** 및 완전 검증 보증 타이틀인 **공식 안심 인증 뱃지 (4종)** 시스템
  - 단계별 승인 로직 및 방장 수락 전까지 익명 보장 (블라인드 프로필)
  - 카톡·인스타 DM형 인앱(In-App) 실시간 안심 채팅 (외부 연락처 교환 차단, 연속 말풍선 그룹핑, 공감 리액션, 번개 원터치 퀵 문구)
  - 노쇼 방지 및 누적 3회 신고 시 계정 자동 정지 (단, 운영진 계정 `20261275`는 보호)
  - 학번 + 비밀번호(`SHA-256` 해시) 로그인 및 30일 자동 로그인
  - 울산대학교 캠퍼스 지도(Leaflet) 및 실시간 공지사항·학식 연동

## 2. Stack & Environment (기술 스택)
- **Frontend:** Vanilla HTML5 / CSS3 / JavaScript SPA ([`index.html`](index.html), [`sw.js`](sw.js))
- **Backend API:** Python 3.12 Serverless Function ([`api/index.py`](api/index.py) — 외부 패키지 의존성 없이 Python 표준 라이브러리만 사용)
- **Deployment:** GitHub (`main` 브랜치) 연동 Vercel 자동 배포 (`https://www.uladaemo.app`, [`vercel.json`](vercel.json))
- **Design System:** 4-Color Non-AI Modern Editorial (`#287D62` Forest Green, `#EEF8F3` Soft Mint, `#FFFFFF`/`#F7F9F8` White/Light Gray, `#191F28`/`#6B7684` Charcoal)

## 3. Architecture & Structure (아키텍처 구조)
현재 프로덕션 앱은 레거시 Streamlit(`buddy.py`)을 완전히 대체하여 [`index.html`](index.html)과 [`api/index.py`](api/index.py) 구조로 동작합니다. (레거시 프로토타입 파일들은 `archive/` 폴더에 분리 보관됨)
- **[`index.html`](index.html) 주요 섹션:**
  1. **데이터 & 클라우드 동기화:** `loadDB()`, `mergeCloudDBIntoLocal()`, `syncToCloud()`, `pullFromCloud()`
  2. **매너온도 & 공식 인증 뱃지:** `getUserStatsAndBadges()`, `renderVerifiedBadgePills()`, `submitMannerPraise()`, `reportNoShow()`
  3. **인증 및 비밀번호 보안:** `renderAuthScreen()`, `handleLoginSubmit()`, `handleSignupSubmit()`, `openPwResetFlow()`
  4. **탭별 렌더링:** `renderHomeTab()`, `renderPlazaTab()`, `renderMapTab()`, `renderChatTab()`, `renderProfileTab()`
- **[`api/index.py`](api/index.py) 주요 엔드포인트 (`POST /api/index`):**
  - `load_db` / `sync_db`: 클라우드 DB 병합 및 동기화
  - `ulsan_notices` / `ulsan_cafeteria`: 울산대 공지사항 및 학생식당 주간 식단표 실시간 파싱
  - `send_otp`: 가입 및 비밀번호 설정용 6자리 이메일 인증번호 발송
  - `ai_police` / `ai_icebreaker`: 안심 채팅 보호 및 대화 주제 추천

## 4. Boundaries & Hard Rules (절대 금지 사항)
1. **임의의 무거운 외부 패키지 추가 금지:** [`api/index.py`](api/index.py)는 Vercel Serverless 환경에서 빠르게 동작하도록 Python 표준 라이브러리 구성을 유지하세요.
2. **DB 스키마 호환성 유지:** `users`, `posts`, `applications`, `reviews`, `messages`, `notifications`, `polls`, `plaza_talks` 데이터 구조를 변경할 때는 기존 가입 학우 데이터와 충돌하지 않도록 방어 코드를 함께 작성하세요.
3. **사용자 사생활 보호:** 앱의 본질이 '사생활 보호'이므로, 채팅창이나 화면 어디에도 사용자의 실제 연락처나 이메일 주소를 타인에게 평문으로 노출해서는 안 됩니다.

## 5. Autonomous Execution Principle (자율 실행 원칙)
- **중간 선택 질문 금지:** 사용자가 피드백이나 개선을 요청했을 때 "어떻게 진행할까요?", "A안 vs B안 중 고르세요" 같은 중간 선택 질문을 일절 하지 않습니다.
- **즉시 최선책 실행:** 가장 표준적이고 완성도 높은 최선의 방식(Best Practice)을 AI가 직접 판단하여 즉시 코드를 수정, 검증, 배포까지 완결한 뒤 결과만 간결하게 보고합니다.
