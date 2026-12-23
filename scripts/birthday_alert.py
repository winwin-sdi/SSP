#!/usr/bin/env python3
"""SSP 창립기념일 축하 메일 발송.

· 회원사 정보는 data/members.json 에서 읽습니다. (수첩 앱과 같은 파일 → 한 곳만 고치면 둘 다 반영)
· 오늘(한국 시간)이 창립기념일인 회원사 대표에게 축하 메일을 보내고, 같은 내용을 관리자에게도 보냅니다.
· 한 건이 실패해도 나머지는 계속 발송하며, 실패가 있으면 관리자에게 알리고 작업을 '실패'로 표시합니다.

환경변수
  GMAIL_USER / GMAIL_APP_PASSWORD  (필수, GitHub Secrets)
  ADMIN_EMAILS   관리자 메일(쉼표 구분)
  APP_URL        메일 하단에 넣을 수첩 주소
  TEST_EMAIL     값이 있으면 '서진시스템' 샘플 메일을 이 주소로만 발송 (테스트)
  DRY_RUN=1      실제 발송 없이 대상과 제목만 출력
"""
import json
import os
import smtplib
import sys
from datetime import datetime, timedelta, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from html import escape
from pathlib import Path

KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "members.json"
APP_URL = os.environ.get("APP_URL", "https://winwin-sdi.github.io/SSP/").strip()
ADMINS = [a.strip() for a in os.environ.get("ADMIN_EMAILS", "").split(",") if a.strip()]
TEST_EMAIL = os.environ.get("TEST_EMAIL", "").strip()
DRY_RUN = os.environ.get("DRY_RUN", "").strip() == "1"
TEST_SAMPLE_COMPANY = "(주)서진시스템"


NAVY = "#1B2A63"   # 회원사 뉴스 메일(send_news_mail.py)과 같은 색·글꼴
FONT = "'Pretendard','Pretendard Variable','Noto Sans KR','Malgun Gothic','Apple SD Gothic Neo',-apple-system,'Segoe UI',Arial,sans-serif"
WEEK = ["월", "화", "수", "목", "금", "토", "일"]


def build_mail(company, name, title, years):
    title_name = f"{name} {title}님"
    c, n = escape(company), escape(title_name)
    app = escape(APP_URL)
    now = datetime.now(KST)
    today_kr = f"{now.year}년 {now.month}월 {now.day}일 ({WEEK[now.weekday()]})"
    p = 'style="margin:0 0 22px 0;font-size:17px;color:#1E2433;line-height:1.9;letter-spacing:-.2px;word-break:keep-all"'
    preheader = f"{company} 창립 {years}주년을 축하드립니다"
    bg = escape(APP_URL.rstrip("/") + "/img/mail-header-bg.jpg")   # 헤더 배경 (웹 앱 상단 카드와 같은 그라데이션 + 벌집 무늬를 구운 이미지, 수첩 사이트에서 불러옴 · 안 보이면 남색 그라데이션만)
    wm = escape(APP_URL.rstrip("/") + "/img/anniv-watermark.png")   # 본문 뒤 연한 인장 (수첩 사이트에 올린 이미지를 불러옴, 안 보이면 흰 배경)
    html = f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light"><title>창립기념일 축하</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@400;600;700;800&display=swap">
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
        <div style="font-size:34px;font-weight:800;color:#FFFFFF;letter-spacing:-.8px;line-height:1.3;margin-top:14px;word-break:keep-all">{c}</div>
        <div style="width:44px;height:2px;line-height:2px;font-size:1px;background:#B08D4C;margin:14px 0 14px 0">&nbsp;</div>
        <div style="font-size:20px;font-weight:700;color:#E3C98E;letter-spacing:-.3px;line-height:1.4">창립 {years}주년을 축하드립니다</div>
        <div style="font-size:13px;color:#9FACD6;margin-top:8px;line-height:1.6">{escape(today_kr)}</div>
      </td>

    </tr></table>  </td></tr></table>
  </td></tr>
  <tr><td height="3" style="height:3px;line-height:3px;font-size:1px;background:#B08D4C">&nbsp;</td></tr>

  <tr><td bgcolor="#FFFFFF" style="padding:32px 36px 8px 36px;background-color:#FFFFFF;background-image:url('{wm}');background-repeat:no-repeat;background-position:center 55%;background-size:260px 260px">
    <p {p}>{n}께,</p>
    <p {p}>창립 <strong style="color:{NAVY}">{years}주년</strong>을 진심으로 축하드립니다.</p>
    <p {p}>삼성SDI의 협력사로 함께해 주셔서 감사합니다.<br>덕분에 SDI와 SSP 회원사 모두가<br>든든했습니다.</p>
    <p {p}>귀사의 다음 걸음은 어떤 모습일지<br>벌써부터 기대됩니다.<br>늘 응원합니다.</p>
  </td></tr>

  <tr><td style="padding:8px 36px 0 36px">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr>
      <td style="padding-top:16px;border-top:2px solid {NAVY}">
        <div style="font-size:19px;font-weight:800;color:{NAVY};letter-spacing:-.3px">제12기 SSP 드림</div>
        <div style="font-size:14px;color:#8A93A6;margin-top:6px">Samsung SDI Partners Association</div>
      </td>
    </tr></table>
  </td></tr>

  <tr><td align="center" style="padding:34px 36px 6px 36px">
    <a href="{app}" style="display:inline-block;background:{NAVY};color:#FFFFFF;font-size:16px;font-weight:700;text-decoration:none;padding:14px 32px;border-radius:999px;letter-spacing:-.2px">제12기 SSP 수첩 열기</a>
  </td></tr>

  <tr><td height="30" style="height:30px;line-height:30px;font-size:1px">&nbsp;</td></tr>

</table>
</td></tr></table>
</body></html>"""
    text = (
        f"{title_name}께,\n\n"
        f"창립 {years}주년을 진심으로 축하드립니다.\n\n"
        "삼성SDI의 협력사로 함께해 주셔서 감사합니다.\n덕분에 SDI와 SSP 회원사 모두가\n든든했습니다.\n\n"
        "귀사의 다음 걸음은 어떤 모습일지\n벌써부터 기대됩니다.\n늘 응원합니다.\n\n"
        f"제12기 SSP 드림\n{APP_URL}\n"
    )
    return html, text


def send_email(smtp, sender, to_list, subject, html, text):
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = f"SSP 협의회 <{sender}>"
    msg["To"] = ", ".join(to_list)
    msg.attach(MIMEText(text, "plain", "utf-8"))
    msg.attach(MIMEText(html, "html", "utf-8"))
    smtp.sendmail(sender, to_list, msg.as_string())


def main():
    now = datetime.now(KST)
    print(f"오늘(KST): {now.month}월 {now.day}일")
    members = json.loads(DATA.read_text(encoding="utf-8"))["members"]

    if TEST_EMAIL:
        sample = next((m for m in members if m["company"] == TEST_SAMPLE_COMPANY), members[0])
        celebs = [dict(sample, email=TEST_EMAIL)]
        admin_to = [TEST_EMAIL]
        print(f"TEST MODE: {TEST_EMAIL} 로 샘플 메일만 발송합니다.")
    else:
        celebs = [m for m in members
                  if m["anniversary_month"] == now.month and m["anniversary_day"] == now.day]
        admin_to = ADMINS

    if not celebs:
        print("오늘 창립기념일인 회원사가 없습니다.")
        return 0
    print("대상:", [m["company"] for m in celebs])

    if DRY_RUN:
        for m in celebs:
            years = now.year - int(m["founded_year"])
            print(f"[DRY_RUN] {m['company']} → {m['email']} (+관리자 {len(admin_to)}명) 창립 {years}주년")
        return 0

    sender = os.environ["GMAIL_USER"]
    password = os.environ["GMAIL_APP_PASSWORD"]
    failures = []
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
        smtp.login(sender, password)
        for m in celebs:
            years = now.year - int(m["founded_year"])
            title = m.get("title") or "대표이사"
            html, text = build_mail(m["company"], m["ceo"], title, years)
            subject = f"[SSP] {m['company']} 창립 {years}주년을 축하드립니다"

            for label, to in (("대표", [m["email"]]), ("관리자", admin_to)):
                if not to:
                    continue
                try:
                    send_email(smtp, sender, to, subject, html, text)
                    print(f"{label} 메일 발송 완료: {m['company']} → {', '.join(to)}")
                except Exception as e:  # noqa: BLE001  한 건 실패가 전체를 막지 않도록
                    failures.append(f"{m['company']} / {label} / {', '.join(to)}: {e}")
                    print(f"[실패] {failures[-1]}", file=sys.stderr)

        if failures and admin_to:
            try:
                body = "아래 창립기념일 축하 메일 발송에 실패했습니다.\n\n" + "\n".join(failures)
                send_email(smtp, sender, admin_to, "[SSP] 창립기념일 메일 발송 실패 알림",
                           "<pre>" + escape(body) + "</pre>", body)
            except Exception as e:  # noqa: BLE001
                print(f"[실패 알림 발송 오류] {e}", file=sys.stderr)

    if failures:
        print(f"발송 실패 {len(failures)}건", file=sys.stderr)
        return 1
    print("모든 메일을 발송했습니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
