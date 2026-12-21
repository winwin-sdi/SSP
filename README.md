# 제12기 SSP 수첩

삼성SDI 파트너사 협의회(SSP) 회원사 수첩 웹앱 + 창립기념일 축하 메일 자동 발송.

## 폴더 구조

```
index.html                       화면 뼈대
css/app.css                      디자인 (색·글자 크기·레이아웃 토큰, 다크모드 포함)
js/app.js                        앱 동작 (설정은 맨 위 CONFIG)
data/members.json                ★ 회원사·회장단 정보 (단일 원본 — 앱과 생일 메일이 같이 사용)
data/rules.json                  회칙
data/notices.json                공지·일정 (더보기 탭)
img/photos/ · img/logos/         대표 사진 · 회사 로고 (파일명 = 회원사 id)
manifest.webmanifest             홈 화면 설치 정보
scripts/birthday_alert.py        창립기념일 메일 발송 스크립트
.github/workflows/birthday-alert.yml   매일 06:00(KST) 자동 실행
tools/                           관리용 스크립트 (아래 참고)
_backup/                         수정 전 원본 (배포하지 마세요)
```

## 회원사 정보 고치는 방법

`data/members.json` 하나만 고치면 **앱과 생일 메일이 모두 반영**됩니다.

| 항목 | 설명 |
|---|---|
| `id` | 회원사 고유번호 (`m01`…). 사진·로고 파일명과 즐겨찾기 연결에 쓰이므로 바꾸지 마세요 |
| `division` | `소재극판` / `셀조립` / `모듈팩` |
| `company`, `ceo`, `title` | 회사명, 대표 이름, 직함 (메일에도 이 직함이 사용됨) |
| `role` | SSP 임원직: 회장 / 부회장 / 총무 / 감사 / 분과장 (없으면 항목 삭제) |
| `tel`, `email`, `website`, `products` | 연락처·홈페이지·주거래 품목 |
| `founded_year`, `anniversary_month`, `anniversary_day` | 설립연도, 창립기념일 월·일 (숫자) |
| `photo`, `logo` | 이미지 경로 (없으면 이니셜로 표시) |
| `region` | (선택) 지역을 직접 지정. 전화번호가 070·010 등이라 지역을 알 수 없을 때 사용 (예: `"region": "인천"`). 없으면 전화 지역번호로 자동 판단 |
| `staff[]` | 업무담당자: `kind`(SSP업무/SDI영업), `name`, `position`, `dept`, `tel`, `email` |

- 회사를 **추가**할 때는 마지막 번호 다음 `id`(예: `m51`)를 쓰고, 사진은 `img/photos/m51.jpg`, 로고는 `img/logos/m51.png`로 넣습니다.
- 회장단(`leaders`)은 회사명(`company`)이 `members`와 **똑같아야** 상세 화면으로 연결됩니다.
- 수정 후 JSON 문법(쉼표, 따옴표)이 틀리면 앱이 열리지 않으니, 저장 후 미리보기로 꼭 확인하세요.

## 공지·일정 올리기

`data/notices.json` 의 `notices` 배열에 추가하면 **홈 화면(가까운 일정 2건 + 최근 공지 1건)** 과 **더보기 탭(전체)** 에 표시됩니다. 비어 있으면 홈에는 아무것도 나오지 않습니다.

```json
{ "notices": [
  { "type": "일정", "date": "2027-03-10", "time": "14:00", "endTime": "17:00", "place": "서울 더플라자", "title": "제12기 정기총회", "body": "참석 회신 부탁드립니다.", "link": "https://..." },
  { "type": "일정", "date": "2027-05-20", "end": "2027-05-21", "place": "제주", "title": "봄 워크숍(1박 2일)" },
  { "type": "공지", "date": "2027-02-01", "title": "분기 회비 납부 안내", "body": "…", "pin": true }
] }
```

| 항목 | 설명 |
|---|---|
| `type` | `일정` 또는 `공지` (생략하면 `time`·`place`가 있으면 일정, 아니면 공지) |
| `date` | `YYYY-MM-DD` (일정은 필수) |
| `end` | 여러 날 일정의 마지막 날 (선택) |
| `time` / `endTime` | `HH:MM` (선택, 없으면 종일 일정) |
| `place` · `body` · `link` | 장소 · 본문 · 자세히 보기 주소(https만) (선택) |
| `pin` | `true`면 공지를 맨 위에 고정 (선택) |

일정은 **"캘린더에 추가"** 버튼으로 휴대폰 캘린더에 저장할 수 있고(하루 전 알림 포함), 지난 일정은 자동으로 "지난 일정"으로 내려갑니다.

## 회원사 주소(선택)

`members.json` 의 회원사에 `"address": "경기 안성시 ..."` 를 넣으면 상세 화면의 **지도·길찾기**가 회사명 대신 주소로 검색합니다. 없으면 회사명으로 검색합니다.
## 배포 순서

1. 수정이 끝나면 버전 갱신 (열려 있는 앱이 약 30초 안에 자동 새로고침됩니다)
   ```powershell
   powershell -ExecutionPolicy Bypass -File tools\bump-version.ps1
   ```
2. `_backup`, `.claude` 를 **제외한** 전체 파일을 저장소에 올립니다 (`.gitignore` 에 이미 제외 설정됨).
3. 생일 메일은 `.github/workflows` 와 `scripts`, `data` 가 함께 올라가야 동작합니다.

## 미리보기 (내 PC에서 확인)

```powershell
powershell -ExecutionPolicy Bypass -File tools\serve.ps1
```
브라우저에서 `http://localhost:8080/` 를 엽니다. (`index.html` 을 더블클릭해서 열면 데이터를 읽지 못하므로 이 서버를 사용하세요.)

## 접속 PIN

```powershell
powershell -ExecutionPolicy Bypass -File tools\set-pin.ps1 -Pin 123456      # 설정 (숫자 4~8자리)
powershell -ExecutionPolicy Bypass -File tools\set-pin.ps1 -Disable         # 해제
```
- 코드에는 PIN 원문이 아닌 **해시값**만 저장되고, 한 번 입력하면 그 기기에서는 다시 묻지 않습니다. PIN을 바꾸면 모든 기기에서 다시 입력합니다.
- **한계**: 정적 웹사이트의 PIN 화면은 우연한 접근을 막는 용도입니다. `data/members.json` 주소를 직접 열면 내용이 보일 수 있으므로, 연락처 보호가 중요하면 저장소/GitHub Pages를 **비공개(접근 제한)** 로 운영하세요.

## 생일 메일 점검

GitHub → Actions → **Birthday Alert** → *Run workflow*
- `dry_run = true` : 메일을 보내지 않고 오늘 발송 대상만 로그로 확인
- `test_email = 내주소` : 샘플 메일 양식을 내 주소로만 발송
- 일부 메일이 실패하면 나머지는 계속 발송하고, 관리자에게 실패 알림 메일이 가며 작업이 '실패'로 표시됩니다.
- 필요한 Secrets: `GMAIL_USER`, `GMAIL_APP_PASSWORD` (기존과 동일). 관리자 주소·수첩 주소는 yml 의 `env` 에서 수정합니다.

## 회원사 뉴스 (자동 수집)

- `.github/workflows/news-update.yml` 이 매일 17:00, 평일 08:00(한국 시간)에 `scripts/fetch_news.py` 를 실행해 구글 뉴스에서 회원사 기사를 찾고, 결과를 `data/news.json` 에 저장합니다. 홈 화면 "회원사 뉴스"에 최신 5건(더 보기 시 20건)이 표시됩니다. 제목·언론사·날짜·링크만 저장합니다.
- **제외 규칙**은 `data/news_filter.json` 에서 고칩니다.
  - `competitors`: 이 단어(LG에너지솔루션, SK온 등)가 제목에 있으면 제외
  - `deal_words`: 납품·수주·공급계약·거래 등이 제목에 있으면 제외
- 회사별 검색어를 바꾸려면 `members.json` 의 해당 회원사에 `"news_query": "\"회사명\" 배터리"` 를 추가하고, 뉴스가 필요 없으면 `"news": false` 를 추가합니다.
- 처음 한 번은 GitHub → Actions → **News Update** → Run workflow 로 직접 실행해 보세요. 저장소 Settings → Actions → General → Workflow permissions 가 **Read and write** 여야 결과가 자동 저장됩니다.
- 가입이나 키 발급은 필요 없습니다(구글 뉴스 RSS 사용). 수집은 GitHub 서버에서 실행되므로 사내망 접속과 무관합니다.

## 회원사 뉴스 메일링 (선택)
수집한 새 기사를 **지정한 사람에게만** 메일로 보냅니다. 평일(월~금) 아침 8시(한국 시간) 수집 직후 한 통의 요약 메일로 발송하며, 새 기사가 없으면 보내지 않습니다.

1. GitHub 저장소 → Settings → Secrets and variables → Actions → **New repository secret**
   - Name: NEWS_MAIL_TO
   - Secret: 받을 사람 메일 주소를 쉼표로 구분해 입력 (예: @samsung.com,b@samsung.com)
   - 생일 메일에서 쓰는 GMAIL_USER, GMAIL_APP_PASSWORD 는 그대로 사용합니다.
2. 수신자는 숨은참조로 발송되어 서로의 주소가 보이지 않습니다. 주소는 저장소 파일에 적지 않습니다.
3. 받는 사람을 바꾸려면 NEWS_MAIL_TO 값만 수정하면 됩니다. 비우면 발송이 중지됩니다.
4. 테스트: Actions → News Update → **Run workflow**
   - 	est_email 에 주소를 넣으면 그 한 곳으로만 샘플 메일이 갑니다. (실제 수신자에게는 가지 않고 발송 기록도 남기지 않음)
   - dry_run 을 true 로 하면 발송 없이 보낼 기사 목록만 로그에 나옵니다.
   - send_mail 을 true 로 하면 지금 바로 새 기사를 수신자에게 보냅니다.
5. 이미 보낸 기사는 data/news_sent.json 에 기록되어 다시 보내지 않습니다. (자동 생성 파일이므로 업로드하지 마세요)
