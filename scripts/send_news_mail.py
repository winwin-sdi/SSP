#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SSP 수첩 · 회원사 뉴스 메일링

· data/news.json(fetch_news.py 가 만든 파일)에서 '아직 메일로 보내지 않은 새 기사'만 골라
  지정한 수신자에게 한 통의 요약 메일로 보냅니다. 새 기사가 없으면 메일을 보내지 않습니다.
· 수신자 주소는 공개 저장소에 적지 않고 GitHub Secret(NEWS_MAIL_TO)에서만 읽습니다.
  수신자끼리 서로의 주소가 보이지 않도록 숨은참조(BCC)로 발송합니다.
· 이미 보낸 기사는 data/news_sent.json 에 기록합니다. (기사 제목 키만 저장, 주소 정보 없음)
· 외부 패키지 없이 파이썬 기본 라이브러리만 사용합니다.

환경변수
  GMAIL_USER / GMAIL_APP_PASSWORD   (필수, 생일 메일과 같은 GitHub Secrets)
  NEWS_MAIL_TO     수신자 메일(쉼표 구분, GitHub Secret)
  APP_URL          메일 하단에 넣을 수첩 주소
  TEST_EMAIL       값이 있으면 이 주소로만 최근 기사 샘플을 보냄 (발송 기록은 남기지 않음)
  DRY_RUN=1        실제 발송 없이 대상 기사와 수신자 수만 출력
"""
import hashlib
import json
import os
import re
import smtplib
import sys
from datetime import datetime, timedelta, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from html import escape
from pathlib import Path

from news_dedupe import is_dup

KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent.parent
NEWS_WEB = ROOT / "data" / "news.json"             # 웹(회원사용)
NEWS_INTERNAL = ROOT / "data" / "news_internal.json"   # 메일용(내부용, 경쟁사 기사 포함) · fetch_news.py 가 같은 작업 안에서 만듦
NEWS = NEWS_INTERNAL if NEWS_INTERNAL.exists() else NEWS_WEB
SENT = ROOT / "data" / "news_sent.json"

APP_URL = os.environ.get("APP_URL", "https://winwin-sdi.github.io/SSP/").strip()
RECIPIENTS = [a.strip() for a in os.environ.get("NEWS_MAIL_TO", "").replace(";", ",").split(",") if a.strip()]
TEST_EMAIL = os.environ.get("TEST_EMAIL", "").strip()
DRY_RUN = os.environ.get("DRY_RUN", "").strip() == "1"

TEST_DAYS = 7       # 테스트 발송 때만 최근 며칠 이내 기사로 샘플을 만듦


def recent_days(test_mode, now=None):
    """메일에 담을 기사의 최대 경과 일수.
    평일 아침 메일 기준으로 '직전 메일 이후' 기사만 보냅니다: 화~금은 어제 날짜부터, 월요일은 금요일(주말 포함)부터."""
    if test_mode:
        return TEST_DAYS
    now = now or datetime.now(KST)
    return 4 if now.weekday() == 0 else 3   # 화~금은 3일치, 월요일은 4일치 (구글 뉴스가 늦게 잡은 기사도 놓치지 않도록. 이미 보낸 기사는 기록으로 걸러져 중복 없음)
MAX_ITEMS = 999     # 사실상 상한 없음(중복만 제외하고 전부 발송). 줄이고 싶으면 숫자만 낮추면 됨 (넘으면 나머지는 다음 메일에서 이어서 발송)
KEEP_SENT = 600     # 발송 기록 보관 개수


def key_of(item):
    """기사 식별 키 (제목 앞부분 기준 · fetch_news.py 의 중복 제거와 같은 방식)"""
    return re.sub(r"\W+", "", item.get("title", ""))[:40]


def sent_id(item):
    """발송 기록에 저장하는 값. 제목 원문(경쟁사 기사 포함)이 저장소에 남지 않도록 해시로 저장합니다."""
    return hashlib.sha1(key_of(item).encode("utf-8")).hexdigest()[:16]


def load_sent():
    if SENT.exists():
        try:
            return list(json.loads(SENT.read_text(encoding="utf-8")).get("keys", []))
        except Exception:  # 기록 파일이 깨져도 계속 진행
            return []
    return []


def load_last_mail():
    """마지막으로 (테스트가 아닌) 메일을 보낸 날짜(KST, YYYY-MM-DD). 없으면 빈 문자열."""
    if SENT.exists():
        try:
            return str(json.loads(SENT.read_text(encoding="utf-8")).get("last_mail", ""))
        except Exception:
            return ""
    return ""


def pick_items(news_items, sent_keys, test_mode):
    since = (datetime.now(KST) - timedelta(days=recent_days(test_mode))).strftime("%Y-%m-%d")
    done = set(sent_keys)
    picked = []
    seen = []
    for it in news_items:
        if not str(it.get("link", "")).startswith("http"):
            continue
        if it.get("date", "") < since:
            continue
        if not test_mode and (sent_id(it) in done or key_of(it) in done):   # 예전 기록(제목 키)도 인식
            seen.append(it)                    # 이미 보낸 기사도 비교 대상 (다른 언론사의 같은 소식 재발송 방지)
            continue
        dup = any(is_dup(it, s) for s in seen)  # 같은 사건의 중복 기사는 한 건만
        seen.append(it)                         # 뺀 기사도 비교 대상에 남김
        if dup:
            continue
        picked.append(it)
    return picked


def cap_items(picked, limit=None):
    """한 통에 담을 수를 넘으면, 회사별로 번갈아 가며(회사마다 최신 기사 1건씩 먼저) 고릅니다.
    한 회사 기사가 몰려 다른 회사 소식이 밀리지 않게 하기 위함입니다. 못 담은 기사는 발송 기록에 남기지 않아 다음 메일에서 이어서 보냅니다."""
    limit = limit or MAX_ITEMS
    if len(picked) <= limit:
        return picked
    queues = {}
    for it in picked:                       # picked 는 최신순
        queues.setdefault(it["company"], []).append(it)
    out = []
    while len(out) < limit and any(queues.values()):
        for q in queues.values():
            if q and len(out) < limit:
                out.append(q.pop(0))
    return out


NAVY = "#1B2A63"
GOLD = "#B08D4C"
FONT = "'Pretendard','Pretendard Variable','Noto Sans KR','Malgun Gothic','Apple SD Gothic Neo',-apple-system,'Segoe UI',Arial,sans-serif"
WEEK = ["월", "화", "수", "목", "금", "토", "일"]


def make_subject(count=0, now=None, delayed=False):
    """메일 제목: [12/23(수)] SSP 회원사 Daily News 새 뉴스 8건 / 새 뉴스가 없습니다. / 뉴스 수집 지연"""
    now = now or datetime.now(KST)
    head = f"[{now.month}/{now.day}({WEEK[now.weekday()]})] SSP 회원사 Daily News"
    if delayed:
        return f"{head} 뉴스 수집 지연 안내"
    return f"{head} 새 뉴스 {count}건" if count else f"{head} 새 뉴스가 없습니다."


FILTER_FILE = ROOT / "data" / "news_filter.json"
DEFAULT_CATEGORIES = [
    {"label": "사회공헌", "words": ["기탁", "기부", "후원", "나눔", "성금", "봉사", "김장"]},
    {"label": "수상·인증", "words": ["수상", "선정", "인증", "표창", "훈장", "수출의 탑", "장관상", "우수기업"]},
    {"label": "인사", "words": ["선임", "취임", "신임", "사임", "퇴임", "승진", "임원 인사", "새 수장"]},
    {"label": "인물·인터뷰", "words": ["인터뷰", "who is", "만났습니다", "대표이사"]},
    {"label": "채용", "words": ["채용", "인재 모집"]},
    {"label": "자금·지분", "words": ["유상증자", "무상증자", "증자", "전환사채", "교환사채", "주식병합", "액면병합", "주총", "정관", "지분", "최대주주", "담보", "빚", "상환", "희석", "cb ", "eb "]},
    {"label": "시장·정책", "words": ["정책", "규제", "관세", "보조금", "공급망", "eu", "우대", "fta", "무역", "전망"]},
    {"label": "실적·경영", "words": ["실적", "영업이익", "영업익", "매출", "흑자", "적자", "분기", "순이익", "영업손실", "외형", "시총", "시가총액", "턴어라운드"]},
    {"label": "제휴·협력", "words": ["협약", "mou", "제휴", "합작", "jv", "인수", "맞교환", "동맹", "협력", "손잡"]},
    {"label": "투자·생산", "words": ["신규 투자", "투자 유치", "투자 확대", "억 투자", "투자한다", "선제 투자", "증설", "신공장", "착공", "준공", "양산", "공장", "설비", "베팅", "출하", "가동", "증산", "생산"]},
    {"label": "기술·신사업", "words": ["신사업", "진출", "개발", "신제품", "특허", "기술", "로봇", "전고체", "출시", "상용화", "확대", "라인업", "주목"]},
    {"label": "시장·수출", "words": ["시장", "수출"]},
]


def _load_categories():
    try:
        cats = json.loads(FILTER_FILE.read_text(encoding="utf-8")).get("categories")
        if isinstance(cats, list) and cats:
            return cats
    except Exception:
        pass
    return DEFAULT_CATEGORIES


_CATS = None


def category_of(title):
    """기사 제목으로 주제 표시를 정함 (위에서부터 처음 맞는 것). 어디에도 안 맞으면 '일반'."""
    global _CATS
    if _CATS is None:
        _CATS = _load_categories()
    low = title.lower()
    for c in _CATS:
        if any(w.lower() in low for w in c.get("words", [])):
            return c.get("label", "일반")
    return "일반"


def _chip(text, color, bg):
    return (f'<span style="display:inline-block;font-size:12px;font-weight:700;color:{color};background:{bg};'
            f'border-radius:999px;padding:1px 8px;margin-right:6px;letter-spacing:0">{escape(text)}</span>')


def build_mail(items, updated, more=0, delayed=False):
    app = escape(APP_URL)
    bg = escape(APP_URL.rstrip("/") + "/img/mail-header-bg.jpg")   # 헤더 배경 (웹 앱 상단 카드와 같은 그라데이션 + 벌집 무늬를 구운 이미지, 수첩 사이트에서 불러옴 · 안 보이면 남색 그라데이션만)
    by_company = {}
    for it in items:
        by_company.setdefault(it["company"], []).append(it)

    now = datetime.now(KST)
    today = now.strftime("%Y-%m-%d")
    today_kr = f"{now.year}년 {now.month}월 {now.day}일 ({WEEK[now.weekday()]})"

    blocks, text_lines = [], []
    for company, arr in by_company.items():
        rows = []
        for n, it in enumerate(arr):
            t, s = escape(it["title"]), escape(it.get("source", ""))
            md = it["date"][5:].replace("-", ".").lstrip("0")
            line = "" if n == 0 else "border-top:1px solid #EEF0F5;"
            # 모든 기사에 주제 표시(남색) 1개, 웹에는 없는 기사(경쟁사 언급·계약·거래·부정·지배구조)는 추가 표시(금색)
            cat = category_of(it["title"])
            chip = _chip(cat, "#1B2A63", "#E8ECF8")
            for tg in [x for x in it.get("tag", "").split(" · ") if x]:
                chip += _chip(tg, "#8A6A2E", "#F6EEDC")
            labels = [cat] + [x for x in it.get("tag", "").split(" · ") if x]
            rows.append(
                f'<tr><td style="padding:14px 0;{line}">'
                f'<a href="{escape(it["link"])}" style="font-size:17px;font-weight:600;color:#1E2433;'
                f'text-decoration:none;line-height:1.55;letter-spacing:-.2px">{t}</a>'
                f'<div style="font-size:14px;color:#8A93A6;margin-top:6px;letter-spacing:0">'
                f'{chip}{s}<span style="color:#C9CFDB"> &nbsp;|&nbsp; </span>{escape(md)}</div>'
                f'</td></tr>'
            )
            text_lines.append(f"· [{company}] ({', '.join(labels)}) {it['title']} ({it.get('source', '')}, {it['date']})\n  {it['link']}")
        blocks.append(
            f'<tr><td style="padding:26px 36px 0 36px">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">'
            f'<tr><td style="padding-bottom:10px;border-bottom:2px solid {NAVY}">'
            f'<span style="font-size:19px;font-weight:800;color:{NAVY};letter-spacing:-.3px">{escape(company)}</span>'
            f'</td></tr>'
            + "".join(rows)
            + "</table></td></tr>"
        )

    if more > 0:
        blocks.append(
            '<tr><td style="padding:22px 36px 0 36px;font-size:14px;color:#6B7488;line-height:1.6">'
            f'이 밖에 새 기사 {more}건이 더 있습니다. 다음 메일에서 이어서 전해 드립니다.</td></tr>'
        )
        text_lines.append(f"\n이 밖에 새 기사 {more}건이 더 있습니다. 다음 메일에서 이어서 전해 드립니다.")
    if not items:
        blocks.append(
            '<tr><td align="center" style="padding:44px 36px 10px 36px;font-size:18px;font-weight:700;color:#1E2433;letter-spacing:-.3px">'
            + ('오늘은 뉴스 수집이 원활하지 않아 새 기사를 확인하지 못했습니다.<br>'
               '<span style="font-size:15px;font-weight:500;color:#6B7488">잠시 후 SSP 수첩에서 최신 뉴스를 확인해 주세요.</span>'
               if delayed else '오늘은 새 뉴스가 없습니다.')
            + '</td></tr>'
        )
        text_lines.append("오늘은 뉴스 수집이 원활하지 않아 새 기사를 확인하지 못했습니다. SSP 수첩에서 확인해 주세요." if delayed
                          else "오늘은 새 뉴스가 없습니다.")
    preheader = f"{today_kr} · " + (f"회원사 새 기사 {len(items)}건" if items else
                                    ("뉴스 수집 지연 안내" if delayed else "오늘은 새 뉴스가 없습니다."))
    html = f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light"><title>회원사 뉴스</title>\n<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css">\n<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@400;600;700;800&display=swap">
<style>@import url("https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css");</style></head>
<body style="margin:0;padding:0;background:#EEF0F4;font-family:{FONT}">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:#EEF0F4;font-size:1px">{escape(preheader)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#EEF0F4" style="background:#EEF0F4">
<tr><td align="center" style="padding:28px 12px">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0" style="width:100%;max-width:600px;background:#FFFFFF;border-radius:14px;overflow:hidden;font-family:{FONT}">

  <tr><td bgcolor="#1B2A63" style="background:#1B2A63;background-image:linear-gradient(155deg,#0F1941 0%,#1B2A63 52%,#2B4399 100%);padding:0"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr><td background="{bg}" style="padding:30px 28px 30px 32px;background-image:url('{bg}');background-repeat:no-repeat;background-position:center;background-size:cover">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr>
      <td valign="middle" style="padding-right:12px">
        <div style="font-size:11px;letter-spacing:2px;color:#E3C98E;font-weight:700;line-height:1.5">SAMSUNG SDI<br>PARTNERS ASSOCIATION</div>
        <div style="font-size:32px;font-weight:800;color:#FFFFFF;letter-spacing:-.8px;line-height:1.2;margin-top:10px">회원사 뉴스</div>
        <div style="font-size:14px;color:#C9D2F0;margin-top:12px;line-height:1.6">{escape(today_kr)}</div>
        <div style="font-size:13px;color:#9FACD6;margin-top:2px;line-height:1.6">뉴스 업데이트 {escape(updated)}</div>
      </td>
      <td valign="middle" width="240" style="width:240px">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr>
          <td width="108" align="left" bgcolor="#2B3F87" style="width:108px;background:#2B3F87;border:1px solid #4A5FA6;border-left:3px solid #8FA3FF;border-radius:14px;padding:14px 14px">
            <div style="font-size:13px;color:#C9D2F0;font-weight:600">새 기사</div>
            <div style="font-size:30px;font-weight:800;color:#FFFFFF;line-height:1.2;margin-top:4px">{len(items)}<span style="font-size:13px;font-weight:600;color:#C9D2F0">건</span></div>
          </td>
          <td width="16" style="width:16px;font-size:1px;line-height:1px">&nbsp;</td>
          <td width="108" align="left" bgcolor="#2B3F87" style="width:108px;background:#2B3F87;border:1px solid #4A5FA6;border-left:3px solid #5FD4B0;border-radius:14px;padding:14px 14px">
            <div style="font-size:13px;color:#C9D2F0;font-weight:600">회원사</div>
            <div style="font-size:30px;font-weight:800;color:#FFFFFF;line-height:1.2;margin-top:4px">{len(by_company)}<span style="font-size:13px;font-weight:600;color:#C9D2F0">개사</span></div>
          </td>
        </tr></table>
      </td>
    </tr></table>  </td></tr></table>
  </td></tr>
  <tr><td height="3" style="height:3px;line-height:3px;font-size:1px;background:#B08D4C">&nbsp;</td></tr>

  {''.join(blocks)}

  <tr><td align="center" style="padding:34px 36px 6px 36px">
    <a href="{app}" style="display:inline-block;background:{NAVY};color:#FFFFFF;font-size:16px;font-weight:700;text-decoration:none;padding:14px 32px;border-radius:999px;letter-spacing:-.2px">제12기 SSP 수첩 열기</a>
  </td></tr>

  <tr><td height="30" style="height:30px;line-height:30px;font-size:1px">&nbsp;</td></tr>

</table>
</td></tr></table>
</body></html>"""
    text = (f"[SSP] 회원사 뉴스 {today} · 새 기사 {len(items)}건\n\n" + "\n".join(text_lines)
            + f"\n\n제12기 SSP 수첩: {APP_URL}\n뉴스 업데이트: {updated}\n")
    return html, text


def send(smtp, sender, bcc_list, subject, html, text):
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = f"SSP 협의회 <{sender}>"
    msg["To"] = sender                      # 받는 사람 칸에는 발신 계정만 표시 (수신자는 숨은참조)
    msg.attach(MIMEText(text, "plain", "utf-8"))
    msg.attach(MIMEText(html, "html", "utf-8"))
    smtp.sendmail(sender, bcc_list, msg.as_string())


def main():
    if not NEWS.exists():
        print("data/news.json 이 없어 메일을 보내지 않습니다.")
        return 0
    data = json.loads(NEWS.read_text(encoding="utf-8"))
    news_items = data.get("items", [])
    updated = data.get("updated", "")

    test_mode = bool(TEST_EMAIL)
    today_kst = datetime.now(KST).strftime("%Y-%m-%d")
    # 아침 메일은 예비 시각에도 예약돼 있습니다. 예약 실행인데 오늘 이미 보냈다면 건너뜁니다. (수동 실행은 항상 진행)
    if os.environ.get("EVENT_NAME", "") in ("schedule", "repository_dispatch") and not test_mode and not DRY_RUN and load_last_mail() == today_kst:
        print(f"오늘({today_kst}) 이미 뉴스 메일을 보냈습니다. 예비 시각 실행이므로 건너뜁니다.")
        return 0
    to = [TEST_EMAIL] if test_mode else RECIPIENTS
    if not to:
        print("수신자(NEWS_MAIL_TO)가 설정되지 않아 메일을 보내지 않습니다.")
        return 0

    sent_keys = load_sent()
    all_new = pick_items(news_items, sent_keys, test_mode)
    items = cap_items(all_new)
    more = len(all_new) - len(items)         # 이번 메일에 못 담은 새 기사 수
    if test_mode:
        items = items[:8]
        more = 0
        print(f"TEST MODE: {TEST_EMAIL} 로 최근 기사 {len(items)}건 샘플만 발송합니다.")
    collect_failed = (NEWS.parent / ".fetch_failed").exists()
    delayed = False
    if not items and collect_failed and not DRY_RUN:
        # 수집이 전부 실패한 것이므로 "새 뉴스 없음" 메일을 보내면 오해를 줌
        if os.environ.get("FINAL_SLOT", "") == "1":
            # 아침 마지막 예비 시각: 메일이 아예 안 나가는 일이 없도록, 수집이 지연됐다는 안내라도 반드시 발송
            delayed = True
            print("마지막 예비 시각인데도 수집이 실패해 '수집 지연' 안내 메일을 보냅니다.")
        else:
            print("이번 회차 뉴스 수집이 전부 실패해 메일을 보내지 않습니다. (다음 예비 시각에 다시 시도)")
            return 0
    if not items and not delayed:
        print("새로 보낼 기사가 없습니다. → '새 뉴스가 없습니다' 안내 메일을 보냅니다.")

    subject = make_subject(len(items), delayed=delayed)
    print(f"대상 기사 {len(items)}건 → 수신자 {len(to)}명")
    if DRY_RUN:
        for it in items:
            print(f"[DRY_RUN] {it['company']} · {it['title']}")
        return 0

    html, text = build_mail(items, updated, more, delayed)
    sender = os.environ["GMAIL_USER"]
    password = os.environ["GMAIL_APP_PASSWORD"]
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
            smtp.login(sender, password)
            send(smtp, sender, to, subject, html, text)
    except Exception as e:  # noqa: BLE001
        print(f"[실패] 뉴스 메일 발송 오류: {e}", file=sys.stderr)
        return 1
    print("뉴스 메일을 발송했습니다.")

    if not test_mode:   # 성공했을 때만 '보낸 기사'와 '오늘 발송 완료'를 기록 (실패하면 다음 실행 때 다시 시도)
        keys = (sent_keys + [sent_id(i) for i in items])[-KEEP_SENT:]
        SENT.write_text(json.dumps({"keys": keys, "last_mail": today_kst}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
