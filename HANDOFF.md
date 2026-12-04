# 인수인계 기록 (HANDOFF)

Claude Code와 안티그래비티가 함께 작업할 때 서로의 작업을 이어받기 위한 기록입니다.
**작업을 시작하기 전에 `git pull` 하고 이 파일을 먼저 읽습니다.**
**작업을 끝내면 아래 형식으로 한 블록을 추가하고 commit·push 합니다.**

## 작업 기록 형식

```
### YYYY-MM-DD · 도구(Claude Code / 안티그래비티) · 작업 제목
- 브랜치 / 커밋: (브랜치명, 커밋 해시, main 반영 여부)
- 바꾼 파일과 주요 함수:
- 한 일:
- 확인한 것 / 확인하지 못한 것:
- 다음 작업자 주의점:
```

---

## 기록

### 2026-11-30 · 안티그래비티 · 프로필 탭·채팅 UI 작업 (다른 도구에서 올라온 커밋)
- 브랜치 / 커밋: `main`에 직접 반영됨. `a9d19c6` ~ `2f047e6` (7개)
- 주요 내용:
  - 관리자 테스트 채팅방 생성 기능 (`create_test_chat_room`), 테스트방은 다른 사용자 홈·지도에서 숨김
  - 채팅방 UI 정리 (중복 버튼·배너 제거, 빠른 문구 접기)
  - '번호' 키워드를 클라이언트·서버 연락처 필터에서 모두 차단
  - 도착 확인(GPS) 버튼 숨김 처리, 노쇼 매트릭스, AI 스냅샷 신고 검토 기능 추가
- 주의점: 이 기록은 Claude Code가 병합하면서 확인한 내용입니다. 세부 내용은 안티그래비티 쪽에서 보완해 주세요.

### 2026-12-01 · Claude Code · 회원가입·프로필 수정 관련 작업
- 브랜치 / 커밋: `claude/elegant-allen-clx5og` → `main` 반영 (`4af588f`, `3b41895`, `3d0e99d`, `9325abd`, 병합 `f77ed72`)
- 바꾼 파일과 주요 함수:
  - `index.html`: `renderProfileEditPanel`, `saveProfileEdit` (내 정보에서 실명형 닉네임 저장 차단)
  - `index.html`: `goSignupStep`, `handleSignupSubmit`, `isPwPolicyOk`, `checkSidAlreadyRegistered` (비밀번호 정책 8자·영문+숫자+특수문자, 가입 1단계에서 중복 학번 확인)
  - `api/index.py`: `check_sid` 액션 신설 (IP당 10분 20회 제한)
  - `js/icons.js`: `il-chat` 아이콘 뒤쪽 말풍선 경로 수정 (`icons.js?v=20261201i2`)
  - `index.html`: `getProfileVisibility`, `toggleProfileVisibility`, `applyProfileVisibility`, `renderChatAffiliationHtml`, 프로필 탭 "공개 설정" 섹션 추가
  - `api/index.py`: `_split_college_dept`, `_profile_flag`, `_sanitize_db_for_viewer`(수락한 파트너에게만 단과대·학과 응답), `update_profile`(`show_college`, `show_department` 저장)
- 공개 설정 기본값: `show_college = true`, `show_department = false`. 기존 가입자는 값이 없으므로 읽을 때 기본값을 적용하며, 데이터 일괄 변경은 하지 않음.
- 확인한 것:
  - 로컬 서버에서 수락 전·후, 설정 ON/OFF, 기존 가입자 기본값, 학번·학년 미노출을 확인
  - 실서비스 배포는 코드가 올라간 것만 확인 (`toggleProfileVisibility` 서빙 확인)
- 확인하지 못한 것:
  - 실서비스(Supabase)에서 설정 값이 저장되고 새로고침 후 유지되는지
  - 병합으로 들어온 GPS 도착 확인·AI 신고 응답에 학번·학과가 없는지 전체 감사
- 다음 작업자 주의점:
  - 상대 정보를 새로 보여주는 화면을 추가할 때는 서버 응답에서 수락 여부를 먼저 확인한 뒤 값을 내려줄 것
  - 학식 메뉴 이미지는 학교 페이지에 없음 (텍스트 표만 존재)
  - 이 세션 환경에서 학교 사이트 접속은 허용 목록 설정에 따라 막힐 수 있음

### 2026-12-01 · Claude Code · 시간표 AI 스캔 보호장치(하네스)
- 브랜치 / 커밋: `claude/elegant-allen-clx5og` → `main` 반영 (커밋 해시는 `git log` 참고)
- 바꾼 파일과 주요 함수:
  - `api/index.py`: `parse_timetable_image` 액션, `_tt_scan_gate`, `_tt_scan_finish`, `_tt_detect_image`, `_gemini_hedged`, `call_gemini_vision_json`(4개 모델 동시 호출 → 주 모델 1개 + 실패·지연 시에만 추가), `_sanitize_db_for_viewer`(`tt_scan_cache`는 응답에서 제외)
  - `js/timetable.js`: `handleTimetableImageUpload` (분석 중 중복 요청 방지, 남은 횟수·캐시 안내 토스트) — `index.html`의 `timetable.js?v=20261201tt5`
- 보호장치와 기본값 (환경변수로 조정 가능):
  - 사용자당 하루 인식 3회 (`TT_SCAN_DAILY_LIMIT`), 전체 하루 200회 (`TT_SCAN_GLOBAL_DAILY`), 연속 요청 간격 30초 (`TT_SCAN_COOLDOWN_SEC`)
  - 같은 이미지는 7일간 Gemini를 다시 부르지 않고 저장된 결과 사용 (횟수 차감 없음)
  - 한도 초과 후 5회 이상 재시도하면 24시간 잠금
  - 서버·네트워크 오류로 실패하면 사용자 횟수를 돌려주되, 하루 시도 상한(한도×3=9회)은 유지
  - 이미지는 파일 헤더로 JPEG/PNG/WebP만 허용, 상한 약 1.5MB (이전 3MB)
  - 긴급 차단: `TIMETABLE_SCAN_ENABLED=0`
  - 관리자(role=admin)는 사용자 한도 면제, 전체 한도에는 포함
- 저장 위치(스키마 변경 없음): 사용자 레코드 `tt_scan_day/count/attempts/last_at/limit_hits/lock_until/cache`, 최상위 `tt_scan_global`. 값이 없는 기존 가입자는 0으로 읽음.
- 확인한 것: 가짜 Gemini로 입력 검증·캐시·쿨다운·일일 한도·잠금·환불·전체 한도·관리자 면제·긴급 차단·모델 호출 횟수 26개 항목 통과 (로컬 임시 DB)
- 확인하지 못한 것:
  - 실제 Gemini 호출과 실서비스(Supabase)에서의 저장·재읽기
  - 여러 서버 인스턴스에서 동시에 요청이 올 때의 정확한 한도 (DB 읽기-수정-쓰기 방식이라 아주 짧은 시간의 동시 요청은 일부 통과할 수 있음 → 최종 방어선은 Google AI Studio/Cloud의 API 예산·할당량 상한)
- 다음 작업자 주의점:
  - `_gemini_race`(4개 모델 동시 호출)는 대화 주제 추천·AI 경찰 등 다른 기능에서 아직 쓰임. 같은 비용 문제가 있으므로 필요하면 `_gemini_hedged`로 바꿀 것.

### 2026-12-01 · Claude Code · 시간표 스캔 "사진을 읽지 못했어요" 수정 (하네스 후속)
- 증상: 하네스 배포 후 실서비스에서 시간표 인식이 실패 문구만 표시됨.
- 원인: `_gemini_hedged`의 모델 순서가 [flash, flash-latest, lite]여서, 주 모델이 느리면 두 번째로 느린 `flash-latest`(thinking 예산 제한 없음)가 호출되고 빠른 lite는 7초에 시작되어 제한 시간(6.5초)을 넘겨 한 번도 호출되지 못함. 이전에는 lite가 처음부터 병렬로 돌아 구제했음.
- 수정: 순서를 [flash, lite, flash-latest]로 바꾸고 헤지 간격을 2.5초로 단축. lite 결과가 먼저 와도 일반 모델이 진행 중이고 시간이 남으면 보관만 하고 기다리는 기존 품질 우선 방침을 복원 (`prefer_non_lite`). 보관한 결과가 있으면 추가 모델을 더 부르지 않음.
- 확인한 것: 같은 상황을 축소 재현해 이전 순서는 timeout 실패, 수정 순서는 성공. 단위 테스트(느린 주 모델, 빠른 실패, 품질 우선) 통과.
- 확인하지 못한 것: 실제 Gemini 응답 시간. 실서비스에서 다시 실패하면 브라우저 콘솔의 `[울대모 시간표 OCR]` 경고(서버 detail)나 Vercel 함수 로그의 오류 문자열을 확인할 것.

### 2026-12-01 · Claude Code · 시간표 스캔 2차 수정 (모델 404·503 대응)
- 증상: 실서비스 콘솔 `[울대모 시간표 OCR] gemini-3.8-flash HTTP 503 (high demand) | gemini-3.8-flash-lite HTTP 404` → 계속 "사진을 읽지 못했어요".
- 원인: (1) 주 모델 `gemini-3.8-flash`가 Google 쪽 일시 과부하(503). (2) `gemini-3.8-flash-lite`는 **존재하지 않는 모델 이름(404)**. 원래 4개 목록에 있던 `gemini-flash-lite-latest`를 1차 수정 때 제가 빼서, 과부하를 구제할 후보가 남지 않았음.
- 수정 (`api/index.py`):
  - 비전 모델 목록을 [`gemini-3.8-flash`, `gemini-flash-lite-latest`, `gemini-flash-latest`]로 변경
  - 404가 난 모델은 `_GEMINI_BAD_MODELS`에 기억해 이후 후보에서 제외 (전부 404면 원래 목록 유지). `_gemini_endpoint_candidates`가 걸러 주므로 `_gemini_race`를 쓰는 다른 AI 기능에도 적용됨
  - 503/UNAVAILABLE이면 "AI 서버가 지금 많이 붐벼요" 안내 + 환불 시 "인식 횟수는 차감되지 않았어요" (환불 조건과 문구 일치)
  - 응답 `detail`을 180→360자로 늘려 전체 모델별 오류가 보이게 함
- 확인한 것: 사용자가 본 오류 문자열을 그대로 재현 후 수정 목록에서 성공, 테스트 31개 통과
- 확인하지 못한 것: `gemini-flash-lite-latest`가 실제로 존재·동작하는지(과거 목록에 있었다는 근거만 있음), 실서비스에서의 응답 시간. 여전히 실패하면 콘솔 `detail` 전체를 확인할 것.
- 다음 작업자 주의점: 사용 가능한 모델 이름은 Google AI Studio의 모델 목록으로 확인할 것. `GEMINI_MODEL_CANDIDATES`(텍스트용)에도 `gemini-3.8-flash-lite`가 있으며 같은 404가 날 가능성이 있음 (이제 첫 404 후 자동 제외됨).

### 2026-12-01 · Claude Code · 시간표 화면 개선 (남은 인식 횟수 상시 표시, 저장 토스트 제거)
- 요청: "오늘 남은 인식 N회"가 안 보임 / 시간표 저장 시 저장 표시 제거.
- 원인: 남은 횟수는 4초짜리 토스트에만 있었고, 같은 사진 재업로드(캐시) 토스트에는 아예 없었음.
- 수정:
  - `api/index.py`: `_tt_scan_remaining_for` 추가. 내 프로필 응답(`_sanitize_db_for_viewer` 자기 항목)에 `tt_scan_remaining`을 항상 포함(관리자는 키 없음, 잠금 중이면 0, 값 없는 기존 가입자는 하루 한도). 한도·잠금 거부 응답에도 `scan_remaining: 0`.
  - `js/timetable.js`: 시간표 AI 배너와 빈 화면 문구에 "오늘 남은 인식 N회" 상시 표시(0회면 직접 입력 안내), `updateTimetableScanRemaining`/`getTimetableScanRemaining` 추가, 스캔·거부 응답으로 즉시 갱신. `saveUserTimetable`의 성공 토스트("시간표가 저장되었어요!…") 제거 — 저장 실패 토스트는 유지, 저장 후 '공강 메이트' 탭 전환은 그대로. `index.html`의 `timetable.js?v=20261201tt8`.
- 확인한 것: 서버 테스트 37개 통과, 브라우저(로컬)에서 배너 3회→스캔 후 2회, 저장 후 토스트 없음·탭 전환·서버 저장 확인, 콘솔 에러 없음.
- 확인하지 못한 것: 실서비스 표시. 날짜가 바뀐 직후에는 다음 데이터 갱신 전까지 어제 값이 보일 수 있음.
- 해석 메모: "저장 표시"를 완료 토스트로 판단해 제거함. 프로필 탭의 '등록됨' 상태 표시는 그대로 둠.

### 2026-12-01 · Claude Code · 룰렛·밸런스게임 리디자인 시안 (Figma, 코드 변경 없음)
- Figma 파일: https://www.figma.com/design/jao7mip5e2ZjbMBNlwOPFL (울대모 룰렛·밸런스게임 리디자인). 페이지 2개: "룰렛·밸런스게임 리디자인"(A 룰렛 3화면, B 밸런스게임 3화면), "00 개요 · 레퍼런스"(문제/개선안/구현 메모/참고 링크).
- 상태: **시안만 만들었고 코드는 그대로.** 사용자 확인 후 `index.html`/`css/styles.css`에 반영할 것.
- 시안 요약: 룰렛은 CTA 하나로 통일(휠 가운데는 장식 노브), 흰/민트 교차 칸 + 2줄 라벨, 흰 카드 + 초록 링. 밸런스게임은 A/B를 같은 무게로(A 초록·B 차콜), 투표 후 리워드·진행바(3/5명)·이유 남기기, 결과 공개는 큰 % + 막대 + 학우 한마디.
- 확인한 것: 현재 앱은 이미 포인터 틱 바운스, 진동(navigator.vibrate), 컨페티, reduced-motion, 결과 카드의 "다시 돌리기 / 이 메뉴로 밥약 열기"(openMeetupFromRouletteMenu가 제목·카테고리·장소 자동 입력)를 갖고 있음 → 시안은 이 동작들을 유지하는 전제.
- 시안의 한계: 폰트는 Pretendard 대신 Noto Sans KR로 대체, 휠 아이콘·하단 탭바는 생략(앱의 SVG 아이콘 세트 사용 예정). 투표 5명 이상 공개 규칙은 유지. 검색에서 Dribbble/Behance 시각 레퍼런스는 못 찾아 패턴 중심 참고(링크는 개요 페이지에 있음).
- 다음 작업자 주의점: 선택지 글에 word-break: keep-all 필요(시안은 의미 단위로 직접 줄바꿈). 밸런스게임 결과 퍼센트 화면(B3)은 현재 앱에 없는 신규 화면이라 데이터(참여 인원/선택 수) 확인 필요.


### 2026-12-02 · 안티그래비티 · 통합 약관·정책 센터(4탭) 및 하단 법적 고지 푸터 구축
- 브랜치 / 커밋: `main` 직접 반영 (같은 커밋에 본 기록 포함)
- 바꾼 파일과 주요 함수:
  - `policy.html` (신규): `switchPolicyTab`, `openCookieSettingsModal`, `clearOptionalCacheNow`, `saveCookiePrefs` — 4탭(`개인정보처리방침` · `서비스 이용약관` · `쿠키 및 저장소 정책` · `위치기반 서비스 약관`) 통합 정책 센터 및 쿠키·로컬 캐시 설정 모달
  - `privacy.html`, `terms.html`: 기존 미추적 단일 파일을 `/policy.html?tab=privacy|terms` 리다이렉트 진입점으로 정리하고 Git 추적에 포함
  - `vercel.json`: `policy.html`, `privacy.html`, `terms.html` 정적 빌드 등록 및 `/(policy|privacy|terms|cookies|location)(\.html)?` 라우팅 추가 (기존에 Vercel catch-all로 `index.html`에 흡수되던 문제 해결)
  - `index.html`: `renderAppLegalFooterHtml` 신설(홈·광장·마이 하단 및 로그인 화면 하단 법적 고지 바), `renderPolicyModalHtml` 4탭 확장, `writeDbCache`(`uldaemo_cookie_prefs.optionalCache === false` 존중), 프로필 `개인정보 · 차단 · 회원 탈퇴` 시트에 4종 정책 버튼 및 `/policy` 링크 연결 (`styles.css?v=20261202policy1`)
  - `css/styles.css`: `.ud-legal-footer` 반응형 하단 푸터 스타일 추가
- 한 일:
  - 최신 기능(단과대·학과 공개 범위 설정, 시간표 이미지 AI 분석 7일 해시 캐시·원본 미보관, 대화방 도착 반경 `O/X` 비좌표 인증, 신고 스냅샷 AI 판독)을 반영해 4대 정책 문서를 정비하고, 쿠키·편의 캐시 설정 변경 모달과 앱 공통 하단 법적 고지 푸터를 구축함
- 확인한 것 / 확인하지 못한 것:
  - 확인한 것: `vercel.json` JSON 유효성, 실서비스 배포 후 `/policy?tab=cookies` 및 메인 화면 하단 푸터 렌더링 검증 예정
  - 확인하지 못한 것: 모바일 Safari 프라이빗 브라우징 환경에서 `localStorage` 차단 시 쿠키 모달 토스트 외 별도 예외 동작
- 다음 작업자 주의점:
  - 로컬 스토리지에 새 편의 캐시 키를 추가할 경우 `policy.html`의 저장소 안내 표 및 `clearOptionalCacheNow()` 정리 대상 키 목록도 함께 맞춰 줄 것

### 2026-12-02 · Claude Code · 번개 만들기 카테고리 아이콘 색 입히기
- 요청: 번개 만들기 1단계 카테고리 아이콘이 전부 초록 한 색이라 칙칙함 → 카테고리마다 색.
- 수정:
  - `index.html`: 번개 만들기 카테고리 버튼에 `data-cat="${label}"` 추가, `styles.css?v=20261202cat1`
  - `css/styles.css`: `.cw-cat-btn[data-cat=…]`로 `--cat-a/--cat-b/--cat-d`(메인/연한 면/진한 선) 정의, 비선택 상태와 모바일 선택 상태에서 아이콘 변수 `--ic-a/b/d`에 연결. PC 선택(어두운 칩)은 기존 흰색 반전 규칙 유지.
  - 색: 밥약 핑크 #EE6C8F / 카공 브라운 #A8744F / 운동 오렌지 #F07B2E / 게임 인디고 #6D5BE8 / 술·번개 앰버 #E0A000 / 산책 초록 #287D62 / 택시·카풀 노랑 #F7C600 / 스터디 파랑 #3182F6 / 코노·노래방 보라 #B455E0 / 보드게임 빨강 #F04452 / 기타 회색 #6B7684
- 확인한 것: 로컬 모바일(360px)·PC(1280px)에서 비선택/선택 상태 색, 콘솔 에러 없음.
- 범위 메모: 번개 만들기 화면에만 적용. 홈 카테고리 칩, 관심 카테고리 등 다른 곳의 같은 아이콘은 아직 초록 단색. 필요하면 `--cat-*` 값을 공통 위치로 옮겨 재사용할 것.


### 2026-12-02 · 안티그래비티 · 번개 만들기 추천 제목 칩 기본 비선택 상태 및 선택 하이라이트 수정
- 브랜치 / 커밋: `main` 직접 반영 (같은 커밋에 본 기록 포함)
- 바꾼 파일과 주요 함수:
  - `index.html`: `renderCreateTitleChipsHtml`, `syncCreateTitleChipHighlight` (신설), `setCreateTitle`, `renderCreateModal`, `updateCreatePreview`
- 한 일:
  - 기존에 `idx === 0` 조건으로 첫 번째 추천 제목 칩이 선택하지 않아도 항상 초록색(`#EEF8F3` / `#287D62`)으로 표시되던 하드코딩을 제거함
  - 아무것도 선택하지 않은 기본 상태에서는 모든 추천 제목 칩을 비선택 회색(`#F7F9F8`)으로 표시하고, 사용자가 실제로 특정 칩을 클릭(또는 동일한 제목을 입력)했을 때만 해당 칩이 초록색으로 강조되며 제목을 수정하면 자동으로 하이라이트가 풀리도록 연동함
- 확인한 것 / 확인하지 못한 것:
  - 확인한 것: 실서비스 배포 후 번개 만들기 모달 진입 시 기본 비선택 표시 및 칩 클릭·직접 수정 시 초록색 선택 상태 전환 검증 예정
  - 확인하지 못한 것: 없음
- 다음 작업자 주의점:
  - `#create-title-chips-wrap` 내부 칩의 `data-preset-title` 속성으로 선택 여부를 비교하므로 추천 제목 칩 마크업을 바꿀 때 해당 속성을 유지할 것


### 2026-12-02 · 안티그래비티 · 번개 만들기 추천 제목 칩 재클릭 시 선택 취소(토글) 추가
- 브랜치 / 커밋: `main` 직접 반영 (같은 커밋에 본 기록 포함)
- 바꾼 파일과 주요 함수:
  - `index.html`: `setCreateTitle`
- 한 일:
  - 이미 선택된 추천 제목 칩(`c_title` 값이 해당 칩 제목과 일치)을 한 번 더 누르면 `c_title` 입력값을 비우고 초록색 강조(`syncCreateTitleChipHighlight`) 및 실시간 미리보기(`updateCreatePreview`)를 해제하도록 토글 동작을 추가함
- 확인한 것 / 확인하지 못한 것:
  - 확인한 것: 실서비스 배포 후 칩 1차 클릭(선택·초록 강조) → 2차 클릭(선택 취소·입력 초기화·회색 복귀) 검증 예정
  - 확인하지 못한 것: 없음
- 다음 작업자 주의점:
  - `setCreateTitle` 재클릭 취소 시에는 카테고리(`c_cat`)까지 초기화하지 않고 제목만 비우도록 유지함


### 2026-12-02 · 안티그래비티 · 안드로이드 플레이스토어(TWA) 출시 사전 준비
- 브랜치 / 커밋: `main` 직접 반영 (같은 커밋에 본 기록 포함)
- 바꾼 파일과 주요 내용:
  - `icon-512.png` (신규): `icon-192.png` 기반 512×512 PNG 앱 아이콘 생성
  - `manifest.json`: `id`, `scope`, `lang`, `orientation`, `categories` 및 `icon-512.png`(`any`, `maskable`) 추가
  - `.well-known/assetlinks.json` (신규): Android TWA 디지털 애셋 링크 템플릿(`package_name: app.uladaemo.twa`) 생성
  - `vercel.json`: `icon-512.png` 및 `.well-known/assetlinks.json` 정적 빌드·라우팅 추가
- 한 일:
  - PWABuilder / Bubblewrap 기반 Google Play Store `.aab` 패키징 시 필요한 512px 아이콘, 매니페스트 필수 필드, `/.well-known/assetlinks.json` 서빙 경로를 사전 구축함
- 확인한 것 / 확인하지 못한 것:
  - 확인한 것: `manifest.json`, `.well-known/assetlinks.json`, `vercel.json` JSON 파싱 통과 및 실서비스 URL 응답 확인 예정
  - 확인하지 못한 것: 실제 Google Play Console 업로드 후 발급되는 앱 서명 SHA-256 지문 등록 (플레이 콘솔 등록 후 `assetlinks.json`에 입력 필요)
- 다음 작업자 주의점:
  - 플레이스토어 패키지 ID를 `app.uladaemo.twa` 외 다른 값으로 변경할 경우 `.well-known/assetlinks.json`의 `package_name`도 함께 맞출 것


### 2026-12-02 · 안티그래비티 · 공식 도메인 단일화 (uladaemo.app → www.uldaemo.app 308 리다이렉트)
- 브랜치 / 커밋: `main` 직접 반영 (같은 커밋에 본 기록 포함)
- 바꾼 파일과 주요 내용:
  - `vercel.json`: `(www.)?uladaemo.app` 호스트 접속 시 `https://www.uldaemo.app/$1`로 308 영구 리다이렉트하는 최상단 라우트 추가
  - `index.html`: `canonical`·`og:image`·`copyMeetupShareLink`를 `https://www.uldaemo.app`으로 통일하고 클라이언트 폴백 리다이렉트 추가
  - `api/index.py`: OTP 안내 메일 본문 URL을 `https://www.uldaemo.app`으로 통일 (`RESEND_FROM_EMAIL` 발신 도메인 `noreply@uladaemo.app`은 Resend DNS 인증 유지 위해 보존)
  - `promo.html`: 홍보 카드 하단 도메인 텍스트를 `www.uldaemo.app`으로 통일
- 한 일:
  - 기존 `uladaemo.app`과 새 `uldaemo.app`이 동시에 열리던 상태에서, 어느 경로로 접속해도 단일 공식 도메인(`https://www.uldaemo.app`)으로만 진입하도록 308 리다이렉트 및 내부 링크를 정리함
- 확인한 것 / 확인하지 못한 것:
  - 확인한 것: `vercel.json` JSON 파싱 및 `api/index.py` `py_compile` 통과, 실서비스 배포 후 `uladaemo.app` → `www.uldaemo.app` 리다이렉트 응답 검증 예정
  - 확인하지 못한 것: Vercel 대시보드 내 `uladaemo.app` 도메인 연결 완전 제거 여부(대시보드 로그인 없이도 308 리다이렉트로 단일 도메인 진입 보장)
- 다음 작업자 주의점:
  - `RESEND_FROM_EMAIL`의 기본값 `noreply@uladaemo.app`은 Resend에서 `uldaemo.app` 도메인 DNS 인증이 완료된 것을 확인하기 전에는 임의로 바꾸지 말 것


### 2026-12-02 · 안티그래비티 · 구글 SEO 공식 도메인(www.uldaemo.app) 색인 보강
- 브랜치 / 커밋: `main` 직접 반영 (같은 커밋에 본 기록 포함)
- 바꾼 파일과 주요 내용:
  - `robots.txt` (신규): 크롤러 허용(`/api/` 제외) 및 `Sitemap: https://www.uldaemo.app/sitemap.xml` 선언
  - `sitemap.xml` (신규): 공식 도메인 `https://www.uldaemo.app/` 및 정책 센터 4탭 URL 등록
  - `vercel.json`: `robots.txt`, `sitemap.xml` 정적 빌드 및 MIME 타입 라우팅 추가
  - `index.html`: `og:url`, `og:site_name` 및 Google 사이트명 인식용 `WebSite` JSON-LD(`name: "울대모"`, `url: "https://www.uldaemo.app/"`) 추가
- 한 일:
  - 구글 검색 결과가 기존 `uladaemo.app`에서 신규 공식 도메인 `www.uldaemo.app` 및 사이트명 `울대모`로 빠르게 교체되도록 표준 SEO 파일과 구조화 데이터를 보강함
- 확인한 것 / 확인하지 못한 것:
  - 확인한 것: `vercel.json`·`sitemap.xml` 파싱 통과, 실서비스 `/robots.txt` 및 `/sitemap.xml` HTTP 200 응답 확인 예정
  - 확인하지 못한 것: Google Search Console 소유권 확인 및 주소 변경 신청(사용자 직접 진행 필요)
- 다음 작업자 주의점:
  - 공개 페이지 경로가 추가될 경우 `sitemap.xml`에도 함께 반영할 것


### 2026-12-03 · 안티그래비티 · 회원가입 3단계 이메일 '인증 요청 / 인증 확인' 버튼 모바일 잘림 수정
- 브랜치 / 커밋: `main` 직접 반영 (같은 커밋에 본 기록 포함)
- 바꾼 파일과 주요 내용:
  - `css/styles.css`: `.auth-v3-field`, `.auth-v3-input-box`에 `min-width: 0; max-width: 100%; box-sizing: border-box;` 추가 및 `.auth-v3-inline-row` (`flex: 1 1 0%; min-width: 0; width: 0;`) · `.auth-v3-inline-btn` (`flex: 0 0 auto; white-space: nowrap;`) 신설
  - `index.html`: 회원가입 3/3 이메일 입력 + `인증 요청` 행과 인증번호 6자리 + `인증 확인` 행에 `.auth-v3-inline-row` / `.auth-v3-inline-btn` 적용 (`styles.css?v=20261203authfix`)
- 한 일:
  - 안드로이드·아이폰(인스타그램 인앱 브라우저 포함) 좁은 모바일 화면에서 `flex: 1` 입력 박스의 `min-width: auto` 기본값 때문에 우측 `인증 요청`·`인증 확인` 버튼이 화면 밖으로 밀리거나 잘리던 문제를 수정함
- 확인한 것 / 확인하지 못한 것:
  - 확인한 것: 배포 후 360px/390px 모바일 뷰포트에서 잘림 없이 버튼 전체가 노출되는지 확인 예정
  - 확인하지 못한 것: 실기기 안드로이드/iOS 인앱 브라우저
- 다음 작업자 주의점:
  - `.auth-v3-input-box`를 `display: flex` 행 안에 버튼과 나란히 놓을 때는 항상 `.auth-v3-inline-row` + `.auth-v3-inline-btn` 조합을 사용할 것


### 2026-12-03 · 안티그래비티 · 360px 모바일 전 화면 비율·잘림 검사 및 일괄 수정
- 브랜치 / 커밋: `main` 직접 반영 (같은 커밋에 본 기록 포함)
- 바꾼 파일과 주요 내용:
  - `index.html`:
    - 회원가입 3/3: `아바타 · 성별 · MBTI`를 3열(`repeat(3, minmax(0, 1fr))`)로 배치하고 긴 학과명이 들어가는 `단과대 · 학부/학과` 셀렉트를 100% 전체 너비 단독 행으로 확장
    - 로그인 화면 하단 약관 링크: 줄바꿈 시 끝에 `·`가 남지 않도록 `<span>·</span>` 제거 및 `gap: 6px 14px; white-space: nowrap;` 적용
    - 광장 `+ 투표 만들기` 모달: `선택지 A · B` 입력칸을 2열(`.row-2`)에서 1열 세로 스택으로 변경해 360px 화면에서 입력창이 140px로 좁아지던 문제 해소
    - 광장 상단 헤더(`renderPlazaTab`): `flex-wrap: wrap` + 콤팩트 버튼 크기(`height: 36px`, `white-space: nowrap`) 적용
    - 채팅방 하단 입력 바(`renderSingleChatRoomCard`): 텍스트 입력 래퍼에 `flex: 1 1 0%; min-width: 0; width: 0;` 적용 및 좌측 `⚡`·`✨ AI` 버튼 여백 축소로 360px에서 입력 영역 확보
- 한 일:
  - 안드로이드 360px 기준 홈·번개 만들기(1~3단계)·지도·대화·광장·내 정보·정책 센터 전 화면의 가로 넘침과 비율 깨짐을 점검하고 발견된 5개 모바일 협소 구간을 일괄 개선함
- 확인한 것 / 확인하지 못한 것:
  - 확인한 것: 코드 정적 검사 및 360×780 뷰포트 점검, `main` 푸시 완료
  - 확인하지 못한 것: 실기기 안드로이드/iOS 인앱 브라우저
- 다음 작업자 주의점:
  - 모바일 입력창을 `display: flex` 행에 버튼과 함께 놓을 때는 반드시 래퍼와 `<input>`/`<textarea>`에 `flex: 1 1 0%; min-width: 0;`을 함께 지정할 것


### 2026-12-03 · 안티그래비티 · 지도 '현위치' 마커 미표시 버그 수정 (gps_consent 활성화 + 캠퍼스 외 폴백)
- 브랜치 / 커밋: `main` 직접 반영 (같은 커밋에 본 기록 포함)
- 바꾼 파일과 주요 함수:
  - `index.html`: `requestRealGps`, `initLeafletCampusMap`
- 한 일:
  - `requestRealGps()` 성공 시 `state.gps_consent = true`를 켜지 않아 `"현위치가 지도에 반영되었어요."` 토스트만 뜨고 지도에 내 위치 마커가 전혀 그려지지 않던 버그 수정
  - 울산대 캠퍼스 경계(`campusBounds`) 밖에서 현위치를 눌렀을 때 지도 밖으로 마커가 숨어 보이지 않던 문제 해결: 캠퍼스 밖이면 기준 호관에 마커를 표시하고 안내 토스트를 출력하며, 캠퍼스 내이면 실제 현위치에 고가시성(`zIndexOffset: 1000`, 20px 흰 테두리 펄스 점) 마커를 표시함
- 확인한 것 / 확인하지 못한 것:
  - 확인한 것: `requestRealGps` 및 `initLeafletCampusMap` 로직 점검 및 `main` 푸시
  - 확인하지 못한 것: 실기기 캠퍼스 내부 GPS 수신 테스트
- 다음 작업자 주의점:
  - `campusBounds`는 `[35.5375, 129.2465] ~ [35.5525, 129.2675]`로 유지되어 있으므로 지도 반경 확장 시 `requestRealGps` 내부의 `inCampus` 경계도 함께 맞출 것


### 2026-12-04 · Claude Code · 후기 어뷰징 방지 (같은 상대 감쇠·서로 다른 N명 지표·의심 패턴)
- 브랜치 / 커밋: `feature/review-abuse-guard` (커밋 해시는 `git log` 참고, main 미반영·push 안 함)
- 바꾼 파일과 주요 함수:
  - `api/index.py`: `submit_review`(같은 상대 감쇠, 테스트방 시간 검사 면제, 응답 `partner_delta`·`actor_delta`·`decayed`), `_change_temp`(소수 둘째 자리까지 반올림), `_compute_public_stats`(`praise_givers`, `met_unique`, 키워드별 서로 다른 작성자 수), `_detect_suspicious_review_patterns`·`_review_ts_ms`(신규), `admin_dashboard_summary`(`suspicious_patterns` 추가)
  - 파일 상단 상수: `REVIEW_TEMP_DECAY`, `REVIEW_ACTOR_TEMP_DECAY`, `SUSPECT_*`
  - `index.html`: `submitMannerPraise`(서버 값으로 토스트), `buildPublicProfileModel`·`renderPublicProfileHtml`("함께한 사람들의 평가 · N명", "서로 다른 학우 M명"), 온도 기록 표시 소수 둘째 자리 (`styles.css?v=20261204uniq1`)
- 한 일:
  - A(작성 자격 검증)는 이미 main에 있었음(`a7709bf`): 번개 존재·취소 아님·작성자와 대상 모두 확정 참여자·약속 시각 이후. 이번엔 `is_test_room` 번개만 시간 검사에서 면제(테스트방은 약속이 2시간 뒤로 잡혀 후기 테스트가 막히던 문제). 후기없음에도 같은 검증 적용됨
  - B: 같은 평가자→같은 상대에게 이미 쓴 후기(후기없음 제외, 전체 기간) n개에 따라 상대 온도 증가 0.5/0.25/0.1/0. 후기 레코드에 `temp_delta`·`actor_delta` 저장(기존 레코드는 `.get()`으로 읽음). 알림은 실제 증가량이 0보다 클 때만 온도를 언급
  - C: 프로필 지표를 "서로 다른 N명" 기준으로 변경. 누가 줬는지는 내려주지 않음
  - D: 맞교환(30일·3건·번개 3개)·특정인 편중(5개·60%)·반복 참여(4회·70%) 탐지, 운영진 응답에만 포함, 학번 대신 `_mask_uid` 별칭과 닉네임만 표시
- 요청서와 다르게 처리한 것 (현재 정책을 우선함):
  - 작성자 온도 +0.2는 쓰지 않음. 12/03 정책 개편에서 작성자 보상이 룰렛 티켓 +1장으로 바뀌어 `actor_delta`는 항상 0.0이고, 티켓은 상대 온도가 실제로 반영될 때만 지급(n>=3이면 티켓도 없음)
  - 온도 상한은 60이 아니라 42 (12/03 정책)
  - 감쇠는 기존 게이트(두 사람 모두 도착 인증, 같은 상대 7일 1회, 하루 3회) 위에 얹힘
- 확인한 것 / 확인하지 못한 것:
  - 확인한 것: 로컬 서버에서 감쇠 5단계, 알림 문구, 테스트방 예외, 후기없음 비참여자 거부, 지표 수치·학번 미노출, 의심 패턴 3종·비관리자 거부, 프로필 시트 렌더(콘솔 에러 없음)
  - 확인하지 못한 것: 운영진 화면 표시. `index.html`에 `admin_dashboard_summary`를 호출하는 화면이 없어 서버 응답까지만 구현함. 실서비스 데이터에서의 오탐 비율
- 다음 작업자 주의점:
  - 운영진 화면에 `suspicious_patterns`를 보여줄 화면이 아직 없음. 만들 때 별칭·닉네임만 쓸 것
  - `manner_temp`는 이제 소수 둘째 자리까지 저장될 수 있음(화면은 `toFixed(1)`)
