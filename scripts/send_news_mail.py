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

KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent.parent
NEWS = ROOT / "data" / "news.json"
SENT = ROOT / "data" / "news_sent.json"

APP_URL = os.environ.get("APP_URL", "https://winwin-sdi.github.io/SSP/").strip()
RECIPIENTS = [a.strip() for a in os.environ.get("NEWS_MAIL_TO", "").replace(";", ",").split(",") if a.strip()]
TEST_EMAIL = os.environ.get("TEST_EMAIL", "").strip()
DRY_RUN = os.environ.get("DRY_RUN", "").strip() == "1"

RECENT_DAYS = 7     # 처음 보낼 때나 기록이 없을 때, 최근 며칠 이내 기사만
MAX_ITEMS = 30      # 한 통에 담을 최대 기사 수
KEEP_SENT = 600     # 발송 기록 보관 개수


def key_of(item):
    """기사 식별 키 (제목 앞부분 기준 · fetch_news.py 의 중복 제거와 같은 방식)"""
    return re.sub(r"\W+", "", item.get("title", ""))[:40]


def load_sent():
    if SENT.exists():
        try:
            return list(json.loads(SENT.read_text(encoding="utf-8")).get("keys", []))
        except Exception:  # 기록 파일이 깨져도 계속 진행
            return []
    return []


def pick_items(news_items, sent_keys, test_mode):
    since = (datetime.now(KST) - timedelta(days=RECENT_DAYS)).strftime("%Y-%m-%d")
    done = set(sent_keys)
    picked = []
    for it in news_items:
        if not str(it.get("link", "")).startswith("http"):
            continue
        if it.get("date", "") < since:
            continue
        if not test_mode and key_of(it) in done:
            continue
        picked.append(it)
    return picked[:MAX_ITEMS]


NAVY = "#1B2A63"
GOLD = "#B08D4C"
FONT = "'Malgun Gothic','Apple SD Gothic Neo','Noto Sans KR',-apple-system,'Segoe UI',Arial,sans-serif"
WEEK = ["월", "화", "수", "목", "금", "토", "일"]


def build_mail(items, updated):
    app = escape(APP_URL)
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
            rows.append(
                f'<tr><td style="padding:14px 0;{line}">'
                f'<a href="{escape(it["link"])}" style="font-size:15px;font-weight:600;color:#1E2433;'
                f'text-decoration:none;line-height:1.55;letter-spacing:-.2px">{t}</a>'
                f'<div style="font-size:12px;color:#8A93A6;margin-top:5px;letter-spacing:0">'
                f'{s}<span style="color:#C9CFDB"> &nbsp;|&nbsp; </span>{escape(md)}</div>'
                f'</td></tr>'
            )
            text_lines.append(f"· [{company}] {it['title']} ({it.get('source', '')}, {it['date']})\n  {it['link']}")
        blocks.append(
            f'<tr><td style="padding:26px 36px 0 36px">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">'
            f'<tr><td style="padding-bottom:10px;border-bottom:2px solid {NAVY}">'
            f'<span style="font-size:16px;font-weight:800;color:{NAVY};letter-spacing:-.3px">{escape(company)}</span>'
            f'<span style="font-size:12px;font-weight:600;color:{GOLD};padding-left:8px">{len(arr)}</span>'
            f'</td></tr>'
            + "".join(rows)
            + "</table></td></tr>"
        )

    preheader = f"{today_kr} · 회원사 새 기사 {len(items)}건"
    html = f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light"><title>회원사 뉴스</title></head>
<body style="margin:0;padding:0;background:#EEF0F4;font-family:{FONT}">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:#EEF0F4;font-size:1px">{escape(preheader)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#EEF0F4" style="background:#EEF0F4">
<tr><td align="center" style="padding:28px 12px">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0" style="width:100%;max-width:600px;background:#FFFFFF;border-radius:14px;overflow:hidden;font-family:{FONT}">

  <tr><td bgcolor="{NAVY}" style="background:{NAVY};background-image:linear-gradient(160deg,#141F4D,#27408F);padding:38px 36px 32px 36px;text-align:center">
    <div style="font-size:11px;letter-spacing:3.5px;color:{GOLD};font-weight:700">SAMSUNG SDI PARTNERS ASSOCIATION</div>
    <div style="width:28px;height:1px;background:{GOLD};margin:14px auto 16px auto;line-height:1px;font-size:1px">&nbsp;</div>
    <div style="font-size:28px;font-weight:800;color:#FFFFFF;letter-spacing:-.8px;line-height:1.2">회원사 뉴스</div>
    <div style="font-size:13px;color:#B9C3E6;margin-top:10px;letter-spacing:.2px">{escape(today_kr)}</div>
  </td></tr>
  <tr><td height="3" style="height:3px;line-height:3px;font-size:1px;background:{GOLD}">&nbsp;</td></tr>

  <tr><td style="padding:24px 36px 0 36px">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#F6F7FA" style="background:#F6F7FA;border-radius:10px">
    <tr>
      <td align="center" width="50%" style="padding:14px 8px;border-right:1px solid #E3E6EE">
        <div style="font-size:22px;font-weight:800;color:{NAVY};line-height:1.2">{len(items)}</div>
        <div style="font-size:11px;color:#8A93A6;margin-top:3px;letter-spacing:.5px">새 기사</div>
      </td>
      <td align="center" width="50%" style="padding:14px 8px">
        <div style="font-size:22px;font-weight:800;color:{NAVY};line-height:1.2">{len(by_company)}</div>
        <div style="font-size:11px;color:#8A93A6;margin-top:3px;letter-spacing:.5px">회원사</div>
      </td>
    </tr></table>
  </td></tr>

  {''.join(blocks)}

  <tr><td align="center" style="padding:34px 36px 6px 36px">
    <a href="{app}" style="display:inline-block;background:{NAVY};color:#FFFFFF;font-size:14px;font-weight:700;text-decoration:none;padding:13px 30px;border-radius:999px;letter-spacing:-.2px">제12기 SSP 수첩 열기</a>
  </td></tr>

  <tr><td style="padding:26px 36px 30px 36px">
    <div style="height:1px;background:#E8EBF1;line-height:1px;font-size:1px">&nbsp;</div>
    <div style="font-size:11.5px;color:#9AA2B4;line-height:1.8;text-align:center;padding-top:16px">
      뉴스 수집 {escape(updated)} · 기사 제목과 링크만 모아 보내드립니다.<br>
      수신을 원치 않으시면 담당자에게 알려주세요.<br>
      <span style="color:{GOLD};letter-spacing:1px;font-weight:700">SSP 협의회</span>
    </div>
  </td></tr>

</table>
</td></tr></table>
</body></html>"""
    text = (f"[SSP] 회원사 뉴스 {today} · 새 기사 {len(items)}건\n\n" + "\n".join(text_lines)
            + f"\n\n제12기 SSP 수첩: {APP_URL}\n수신을 원치 않으시면 담당자에게 알려주세요.\n")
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
    to = [TEST_EMAIL] if test_mode else RECIPIENTS
    if not to:
        print("수신자(NEWS_MAIL_TO)가 설정되지 않아 메일을 보내지 않습니다.")
        return 0

    sent_keys = load_sent()
    items = pick_items(news_items, sent_keys, test_mode)
    if test_mode:
        items = items[:8]
        print(f"TEST MODE: {TEST_EMAIL} 로 최근 기사 {len(items)}건 샘플만 발송합니다.")
    if not items:
        print("새로 보낼 기사가 없습니다.")
        return 0

    subject = f"[SSP] 회원사 뉴스 {datetime.now(KST).strftime('%m.%d')} · 새 기사 {len(items)}건"
    print(f"대상 기사 {len(items)}건 → 수신자 {len(to)}명")
    if DRY_RUN:
        for it in items:
            print(f"[DRY_RUN] {it['company']} · {it['title']}")
        return 0

    html, text = build_mail(items, updated)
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

    if not test_mode:   # 성공했을 때만 '보낸 기사'로 기록 (실패하면 다음 실행 때 다시 시도)
        keys = (sent_keys + [key_of(i) for i in items])[-KEEP_SENT:]
        SENT.write_text(json.dumps({"keys": keys}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
