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
