@agents.md

## 작업 환경 (안티그래비티에서 이전, 2026-11-30)
- 작업 폴더는 `C:\vs code\uldaemo`. 상위 `C:\vs code`의 git 저장소는 옛 사본이므로 커밋·push하지 않는다.
- 로컬 확인: `.claude/launch.json`의 `uldaemo-local` (`python scripts/local_server.py`, http://127.0.0.1:8765). 임시 DB와 시드 계정만 사용한다.
- 배포: 사용자가 앱 수정이나 배포를 요청하면 Claude가 직접 `main`에 커밋하고 `git push origin main`까지 한다(2026-11-30 사용자 지시). Vercel이 자동 배포하며, 배포 후 https://www.uladaemo.app 에서 반영을 확인한다. Vercel 커넥터는 연결되어 있지 않으므로 필요로 하지 않는다. 강제 push는 하지 않고, 작업과 무관한 미커밋 변경은 커밋에 넣지 않는다.
- push 전 확인: `python -m py_compile api/index.py`, 로컬 화면과 콘솔 에러 점검. Node.js는 설치되어 있지 않다.
- 정적 파일을 새로 추가하면 `vercel.json`의 `builds`와 `routes`에도 등록한다. `js/`·`css/`를 고치면 `index.html`의 `?v=` 값을 올린다.
- DB는 Supabase 프로젝트 `uladaemo` (`jugvfcyiocrrebldrjfh`). 실데이터 변경·삭제는 먼저 확인받는다.
- 비밀 키는 Vercel 환경변수에만 둔다. 코드·커밋·채팅에 적지 않는다.
