# Pulse — 잠수 없는 아이돌 프라이빗 메시지

## 실행
- 바탕화면 **Pulse 실행** 또는 폴더의 **실행.bat** 더블클릭 → 서버가 켜지고 브라우저가 자동으로 열림
- 검은 창을 닫으면 서버 종료
- 휴대폰: 같은 와이파이에서 `http://<PC IP>:8000` 접속 → 브라우저 메뉴 "홈 화면에 추가"하면 앱처럼 사용

## 시연
- 바탕화면 **Pulse 시연** 또는 **시연.bat** → 시연 팬 계정으로 '중순' 채팅방이 바로 열림
- 채팅 목록에 **중순(정상 작동 방)** 과 **중순 (정지 시연) 방** 두 개가 있음
- 중순 방에서 메시지를 보내면 중순이 1~3초 뒤 자동으로 답장 (인사·밥·응원·잘자·신곡 등 키워드 반응)
- 로그인 화면 오른쪽 위 **둘러보기**로도 같은 시연 계정으로 입장

## 기본 계정
| 역할 | 아이디 | 비밀번호 |
|---|---|---|
| 관리자 | eunyool100208@gmail.com | admin1234 (구글 로그인으로도 관리자 진입) |
| 아이돌 | harin / seojun / yuna / gio | 1234 |
| 팬 | 회원가입 또는 소셜 로그인 | |

## 핵심 정책 (관리자 > 정책에서 변경 가능)
- 아티스트가 **7일 동안 100자(공백 제외)** 이상 쓰지 않으면 → 영구 정지 + 구독자 전액 환불
- 소속사가 있으면 → 소속사 + 소속 아티스트 전원 정지, 전원 환불
- 가입 후 첫 7일은 유예, 이모티콘은 글자 수에 포함 안 됨

## 메시지 기능
- `{닉네임}` 자동 치환: 팬마다 자기 닉네임으로 보임
- 구독 N일째 표시, 팬 답장 글자 수 20자에서 하루 +2자 (최대 100자)
- 아티스트 메시지 1개당 팬 답장 3회
- 이모티콘 직접 제작(펜·글자·하트·사진) 후 채팅 전송

## 관리자
- 대시보드(잠수 감시·제재 타임라인·구독 현황), 아티스트 등록/정지, 소속사 전체 정지, 회원, 정책 변경, 시간 이동 테스트
- **빠른 계정 전환**: 관리자 화면에서 팬 화면/아티스트 계정으로 바로 전환, 상단 검은 바에서 언제든 관리자로 복귀
- 프로필 설정(사진·이름·상태메시지·비밀번호 변경)은 팬/아티스트/관리자 모두 가능

## 테스트 (CI)
```
python -m unittest discover -s tests -v
```
GitHub에 올리면 `.github/workflows/ci.yml`이 자동으로 테스트를 실행합니다.

## 인터넷에 올리기 (Render 무료 호스팅)
1. https://render.com 에서 **GitHub로 가입** → 저장소 `idol-bubble` 접근 허용
2. https://render.com/deploy?repo=https://github.com/EunYool10/idol-bubble 접속 (저장소의 `render.yaml` 사용)
3. `ADMIN_PASSWORD`에 관리자 비밀번호 입력 → **Deploy**
4. 몇 분 뒤 `https://pulse-xxxx.onrender.com` 주소가 생김. 이후 깃허브에 push하면 자동 재배포

- 무료 요금제는 15분 동안 접속이 없으면 잠들고(첫 접속 30초 정도 걸림), 재시작·재배포 시 데이터가 초기화됨(시연 데이터는 자동 생성)
- 호스팅된 사이트에서는 시연 화면의 '관리자'가 비밀번호 없이 열리지 않음 → 관리자 계정으로 로그인
- 구글 로그인: Render 환경변수 `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` 입력 + 구글 콘솔 리디렉션 URI에 `https://<주소>/auth/google/callback` 추가

## 소셜 로그인 켜기
`config.example.json` → `config.json`으로 복사하고 키 입력. 각 개발자 콘솔에 Redirect URI 등록:
- 카카오: `http://localhost:8000/auth/kakao/callback` (developers.kakao.com)
- 네이버: `http://localhost:8000/auth/naver/callback` (developers.naver.com)
- 구글: `http://localhost:8000/auth/google/callback` (console.cloud.google.com)

키가 없으면 테스트 계정으로 로그인됩니다. 운영 배포 시 `DEV_MODE=0`으로 실행하세요(시간 이동/초기화/테스트 로그인 비활성).
