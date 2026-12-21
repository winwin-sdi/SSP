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


def build_mail(company, name, title, years):
    title_name = f"{name} {title}님"
    c, n, t = escape(company), escape(title_name), escape(title)
    app = escape(APP_URL)
    html = f"""<div style="font-family:sans-serif;max-width:520px;margin:0 auto">
  <div style="background:linear-gradient(160deg,#0a1628,#1428A0);border-radius:16px;padding:20px 20px;text-align:center;margin-bottom:12px">
    <div style="font-size:11px;letter-spacing:3px;color:rgba(255,255,255,.55);margin-bottom:10px;font-weight:500;white-space:nowrap">SAMSUNG SDI PARTNERS ASSOCIATION</div>
    <div style="width:40px;height:1px;background:rgba(255,255,255,.3);margin:0 auto 14px"></div>
    <div style="font-size:26px;font-weight:900;color:#fff;margin-bottom:8px;letter-spacing:-1px;line-height:1.3">창립 {years}주년을<br>축하드립니다</div>
    <div style="font-size:13px;color:rgba(255,255,255,.65);margin-top:8px;letter-spacing:.5px">{c}</div>
  </div>
  <div style="background:#fff;border-radius:12px;padding:32px 28px;margin-bottom:12px;border:1px solid #e2e8f0">
    <p style="margin:0 0 20px 0;font-size:15px;font-weight:700;color:#1e293b">{n},</p>
    <p style="margin:0 0 18px 0;font-size:15px;color:#334155;line-height:1.9">안녕하십니까. SSP(삼성SDI 파트너사 협의회)입니다.</p>
    <p style="margin:0 0 18px 0;font-size:15px;color:#334155;line-height:1.9">오늘 귀사의 창립 <strong style="color:#1428A0">{years}주년</strong>을 진심으로 축하드립니다.</p>
    <p style="margin:0 0 18px 0;font-size:15px;color:#334155;line-height:1.9">그동안 삼성SDI와 함께 동반성장의 길을 걸어오신 {t}님의 노고에 깊이 감사드립니다.</p>
    <p style="margin:0 0 18px 0;font-size:15px;color:#334155;line-height:1.9">앞으로도 공존공영의 정신으로 더욱 굳건한 파트너십을 이어가기를 기대합니다.</p>
    <p style="margin:0;font-size:15px;color:#334155;line-height:1.9">귀사의 무궁한 발전을 기원합니다.</p>
  </div>
  <div style="background:#eff6ff;border-radius:12px;padding:20px 24px;text-align:center;border:1px solid #bfdbfe">
    <div style="font-size:16px;color:#1428A0;font-weight:800;margin-bottom:6px">제12기 SSP 드림</div>
    <div style="font-size:12px;color:#64748b;letter-spacing:.5px">Samsung SDI Partners Association</div>
    <div style="margin-top:10px"><a href="{app}" style="font-size:12px;color:#1428A0;text-decoration:underline">{app}</a></div>
  </div>
</div>"""
    text = (
        f"{title_name},\n\n안녕하십니까. SSP(삼성SDI 파트너사 협의회)입니다.\n\n"
        f"오늘 귀사의 창립 {years}주년을 진심으로 축하드립니다.\n\n"
        f"그동안 삼성SDI와 함께 동반성장의 길을 걸어오신 {title}님의 노고에 깊이 감사드립니다.\n\n"
        "앞으로도 공존공영의 정신으로 더욱 굳건한 파트너십을 이어가기를 기대합니다.\n\n"
        f"귀사의 무궁한 발전을 기원합니다.\n\n제12기 SSP 드림\n{APP_URL}\n"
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
