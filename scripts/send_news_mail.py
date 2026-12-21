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


def build_mail(items, updated):
    app = escape(APP_URL)
    by_company = {}
    for it in items:
        by_company.setdefault(it["company"], []).append(it)

    blocks, text_lines = [], []
    for company, arr in by_company.items():
        rows = []
        for it in arr:
            t, s = escape(it["title"]), escape(it.get("source", ""))
            md = it["date"][5:].replace("-", ".").lstrip("0")
            rows.append(
                f'<div style="padding:9px 0;border-top:1px solid #eef1f6">'
                f'<a href="{escape(it["link"])}" style="font-size:14px;font-weight:600;color:#1e293b;text-decoration:none;line-height:1.5">{t}</a>'
                f'<div style="font-size:12px;color:#94a3b8;margin-top:2px">{s} · {escape(md)}</div></div>'
            )
            text_lines.append(f"· [{company}] {it['title']} ({it.get('source', '')}, {it['date']})\n  {it['link']}")
        blocks.append(
            f'<div style="background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:12px 18px;margin-bottom:10px">'
            f'<div style="font-size:13px;font-weight:800;color:#1428A0;padding-bottom:6px">{escape(company)}</div>'
            + "".join(rows)
            + "</div>"
        )

    today = datetime.now(KST).strftime("%Y-%m-%d")
    html = f"""<div style="font-family:sans-serif;max-width:560px;margin:0 auto">
  <div style="background:linear-gradient(160deg,#0a1628,#1428A0);border-radius:16px;padding:20px;text-align:center;margin-bottom:12px">
    <div style="font-size:11px;letter-spacing:3px;color:rgba(255,255,255,.55);margin-bottom:8px;font-weight:500">SAMSUNG SDI PARTNERS ASSOCIATION</div>
    <div style="font-size:22px;font-weight:900;color:#fff;letter-spacing:-.5px">회원사 뉴스</div>
    <div style="font-size:12px;color:rgba(255,255,255,.65);margin-top:6px">{escape(today)} · 새 기사 {len(items)}건</div>
  </div>
  {''.join(blocks)}
  <div style="text-align:center;padding:14px 8px 4px;font-size:12px;color:#64748b;line-height:1.7">
    제12기 SSP 수첩에서도 볼 수 있습니다 · <a href="{app}" style="color:#1428A0">{app}</a><br>
    뉴스 수집 시각 {escape(updated)} · 기사 제목과 링크만 모아 보내드립니다.<br>
    수신을 원치 않으시면 담당자에게 알려주세요.
  </div>
</div>"""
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
