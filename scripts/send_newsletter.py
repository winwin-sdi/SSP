#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SSP 수첩 · 월간 '회원사 소식지' 초안 만들기·발송

흐름
  1) 매월 23일 아침, 지난 한 달(전월 23일 ~ 이번 달 22일)에 월별 보관함(data/news_archive)에 쌓인 회원사 기사 중
     규칙 점수(data/newsletter_rules.json)로 10건 안팎을 고릅니다. (순위·등수 표시 없이 최신 날짜순)
  2) 공지·일정(data/notices.json), 대표자 변경(members.json 비교), 다음 달 창립기념일을 함께 담습니다.
  3) '초안'을 내부 검토자(NEWSLETTER_DRAFT_TO, 없으면 NEWS_MAIL_TO)에게만 보냅니다.
     · 본문 맨 위에 '초안' 안내, 맨 아래에 선정 근거·탈락 후보(내부용)가 붙습니다.
     · 회원사에게 보낼 '깨끗한 파일'(안내·내부 정보 없음)이 HTML 첨부파일로 함께 갑니다.
  4) 회원사 발송은 이 프로그램이 하지 않습니다. 검토자가 첨부 파일을 열어 내용을 복사해 회사 메일로 직접 보냅니다.

환경 변수
  GMAIL_USER, GMAIL_APP_PASSWORD, NEWSLETTER_DRAFT_TO / NEWS_MAIL_TO(수신자, Secret)
  ISSUE=YYYY-MM  (선택) 발행월을 직접 지정      TEST_EMAIL=주소  (선택) 이 주소 한 곳에만 발송
  DRY_RUN=1      (선택) 발송 없이 선정 결과만 출력하고 OUT_DIR 에 미리보기 파일 저장
  EVENT_NAME     schedule 이면 같은 달에 이미 초안을 보냈을 때 건너뜀 (예비 시각 중복 방지)
"""
import hashlib
import json
import os
import re
import smtplib
import sys
from datetime import date, datetime, timedelta, timezone
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email import encoders
from html import escape
from pathlib import Path

from news_dedupe import is_dup
import send_news_mail as snm          # 일반 뉴스 메일과 같은 주제 분류·기사 식별 방식을 씁니다

KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
ARCHIVE = DATA / "news_archive"
RULES = DATA / "newsletter_rules.json"
SENT = DATA / "newsletter_sent.json"
MEMBERS = DATA / "members.json"
NOTICES = DATA / "notices.json"

APP_URL = os.environ.get("APP_URL", "https://winwin-sdi.github.io/SSP/").strip()
TEST_EMAIL = os.environ.get("TEST_EMAIL", "").strip()
DRY_RUN = os.environ.get("DRY_RUN", "").strip() == "1"
OUT_DIR = Path(os.environ.get("OUT_DIR", "")) if os.environ.get("OUT_DIR") else None
WEEK = ["월", "화", "수", "목", "금", "토", "일"]

NAVY, GOLD = "#1B2A63", "#B08D4C"
FONT = "'Pretendard','Pretendard Variable','Noto Sans KR','Malgun Gothic','Apple SD Gothic Neo',-apple-system,'Segoe UI',Arial,sans-serif"


# ───────────────────────── 데이터 읽기 ─────────────────────────
def jload(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return default


def issue_window(now):
    """발행월과 기사 기간. 예) 12월호 = 11/23 ~ 12/22 (아직 안 지난 날은 오늘까지)"""
    ym = os.environ.get("ISSUE", "").strip() or now.strftime("%Y-%m")
    y, m = int(ym[:4]), int(ym[5:7])
    py, pm = (y, m - 1) if m > 1 else (y - 1, 12)
    start, end = date(py, pm, 23), date(y, m, 22)
    today = now.date()
    if end > today:
        end = today
    return ym, y, m, start, end


def load_archive(start, end):
    months, d = [], date(start.year, start.month, 1)
    while d <= end:
        months.append(d.strftime("%Y-%m"))
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    items = []
    for ym in months:
        items += jload(ARCHIVE / (ym + ".json"), {}).get("items", [])
    s, e = start.isoformat(), end.isoformat()
    return [x for x in items if s <= x.get("date", "") <= e and str(x.get("link", "")).startswith("http")]


# ───────────────────────── 점수·선정 ─────────────────────────
def trust_points(source, rules):
    s = (source or "").lower()
    if any(w.lower() in s for w in rules.get("source_low", [])):
        return 0
    if any(w.lower() in s for w in rules.get("source_major", [])):
        return 2
    return 1


def bad_title(title):
    t = title.strip()
    return len(t) < 14 or t.count("?") >= 2 or (t.count("…") + t.count("...")) >= 3 or t.startswith("[포토]")


def cluster(items):
    """같은 사건을 다룬 기사를 묶습니다. 묶음마다 (대표 기사, 보도 건수)."""
    out = []
    for it in sorted(items, key=lambda x: x.get("date", ""), reverse=True):
        for c in out:
            if is_dup(it, c["rep"]):
                c["all"].append(it)
                break
        else:
            out.append({"rep": it, "all": [it]})
    return out


def score_cluster(c, rules):
    # 대표 기사는 언론사 신뢰도가 높은 것으로
    rep = max(c["all"], key=lambda x: (trust_points(x.get("source"), rules), x.get("date", "")))
    title = rep.get("title", "").lower()
    reasons, total = [], 0
    for g in rules.get("groups", []):
        if any(w.lower() in title for w in g.get("words", [])):
            reasons.append((g["name"], g["points"]))
            total += g["points"]
    tp = trust_points(rep.get("source"), rules)
    if tp:
        reasons.append(("언론사", tp))
        total += tp
    extra = min(len(c["all"]) - 1, rules.get("multi_report_max", 2)) * rules.get("multi_report_bonus", 1)
    if extra:
        reasons.append(("여러 곳 보도 %d건" % len(c["all"]), extra))
        total += extra
    if bad_title(rep.get("title", "")):
        pen = rules.get("bad_title_penalty", 1)
        reasons.append(("제목 품질", -pen))
        total -= pen
    return {"item": rep, "score": total, "reasons": reasons, "n": len(c["all"])}


def select(items, rules):
    # 회원사에게 보내는 소식지이므로 부정적 어감의 제목은 후보에서 뺍니다 (단어는 newsletter_rules.json 의 exclude_words)
    ex = [w.lower() for w in rules.get("exclude_words", [])]
    items = [x for x in items if not any(w in x.get("title", "").lower() for w in ex)]
    scored = [score_cluster(c, rules) for c in cluster(items)]
    scored.sort(key=lambda s: (s["score"], s["item"].get("date", "")), reverse=True)
    mn, mx, per = rules.get("min_score", 3), rules.get("max_items", 10), rules.get("per_company_max", 3)
    cands = [s for s in scored if s["score"] >= mn]
    chosen, cnt = [], {}
    # 1) 회사마다 최고점 1건을 먼저 후보로 → 점수 높은 순으로 최대 mx건
    best = {}
    for s in cands:
        best.setdefault(s["item"]["company"], s)
    for s in sorted(best.values(), key=lambda s: (s["score"], s["item"].get("date", "")), reverse=True)[:mx]:
        chosen.append(s)
        cnt[s["item"]["company"]] = 1
    # 2) 자리가 남으면 나머지를 점수순으로 (회사당 한도)
    for s in cands:
        if len(chosen) >= mx:
            break
        if s in chosen or cnt.get(s["item"]["company"], 0) >= per:
            continue
        chosen.append(s)
        cnt[s["item"]["company"]] = cnt.get(s["item"]["company"], 0) + 1
    rejected = [s for s in scored if s not in chosen][: rules.get("rejected_show", 5)]
    chosen.sort(key=lambda s: (s["item"].get("date", ""), s["item"].get("company", "")), reverse=True)   # 화면은 최신 날짜순 (점수·순위 표시 없음)
    return chosen, rejected, scored


def item_hash(it):
    return hashlib.sha1(snm.key_of(it).encode("utf-8")).hexdigest()[:16]


# ───────────────────────── 공지·대표자·기념일 ─────────────────────────
def pick_notices(start, end):
    arr = jload(NOTICES, {}).get("notices", [])
    s, e_limit = start.isoformat(), (end + timedelta(days=30)).isoformat()
    out = []
    for n in arr:
        d = str(n.get("date", ""))[:10]
        e = str(n.get("end", "") or d)[:10]
        if d and e >= s and d <= e_limit:
            out.append(n)
    out.sort(key=lambda n: (0 if n.get("pin") else 1, str(n.get("date", ""))), reverse=False)
    return out


def ceo_map(members):
    return {m["id"]: (m.get("ceo") or "").strip() for m in members}


def ceo_changes(members, sent, ym):
    """직전 발행 때 저장해 둔 대표자와 지금 members.json 을 비교합니다. 비교할 이전 기록이 없으면 None."""
    prev = [(k, v) for k, v in sent.get("issues", {}).items() if k < ym and v.get("ceo")]
    if not prev:
        return None
    base = sorted(prev)[-1][1]["ceo"]
    out = []
    for m in members:
        old, new = base.get(m["id"]), (m.get("ceo") or "").strip()
        if old is not None and new and old != new:
            out.append({"company": m["company"], "division": m.get("division", ""), "old": old, "new": new})
    return out


def anniversaries(members, y, m):
    ny, nm = (y, m + 1) if m < 12 else (y + 1, 1)
    out = []
    for x in members:
        if x.get("anniversary_month") == nm and x.get("anniversary_day"):
            d = date(ny, nm, x["anniversary_day"])
            out.append({"company": x["company"], "division": x.get("division", ""), "date": d,
                        "years": (ny - x["founded_year"]) if x.get("founded_year") else None})
    out.sort(key=lambda a: a["date"])
    return nm, out


# ───────────────────────── HTML 조각 ─────────────────────────
def chip(text, style="soft"):
    if style == "navy":
        c, bg = "#FFFFFF", NAVY
    else:
        c, bg = "#2B4399", "#EEF2FF"
    return (f'<span style="display:inline-block;font-size:11px;font-weight:700;color:{c};background:{bg};'
            f'border-radius:10px;padding:2px 9px;margin-right:4px">{escape(text)}</span>')


def card(chips, title_html, body=None, meta=None, link=None):
    h = (f'<tr><td style="padding:0 32px 10px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
         f'style="border:1px solid #DDE2EE;border-radius:12px;background:#FFFFFF"><tr><td style="padding:15px 18px">'
         f'<div style="line-height:1.4">{chips}</div>'
         f'<div style="font-size:15px;font-weight:700;color:#1B2230;line-height:1.5;margin-top:7px;letter-spacing:-.2px">{title_html}</div>')
    if body:
        h += f'<div style="font-size:14px;color:#3B4458;line-height:1.7;margin-top:5px">{body}</div>'
    if meta:
        h += f'<div style="font-size:13px;color:#6B7488;line-height:1.6;margin-top:6px">{meta}</div>'
    if link:
        h += f'<div style="margin-top:8px"><a href="{escape(link)}" style="font-size:13px;font-weight:700;color:{NAVY};text-decoration:none">자세히 보기 →</a></div>'
    return h + "</td></tr></table></td></tr>\n"


def sec_head(sid, title):
    return (f'<tr><td id="{sid}" style="padding:30px 32px 12px"><a name="{sid}"></a><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr>'
            f'<td width="4" style="width:4px;background:{NAVY};border-radius:2px;font-size:1px;line-height:1px">&nbsp;</td>'
            f'<td style="padding-left:10px;font-size:18px;font-weight:800;color:{NAVY};letter-spacing:-.3px;line-height:1.3">{escape(title)}</td>'
            f'<td align="right" style="white-space:nowrap">{top_btn()}</td></tr></table></td></tr>\n')


def top_btn():
    return ('<a href="#top" style="display:inline-block;font-size:12px;font-weight:700;color:#2B4399;background:#EEF2FF;'
            'border:1px solid #DDE2F5;border-radius:999px;padding:5px 12px;text-decoration:none;line-height:1.2">&uarr; 목차</a>')


def empty_row(text):
    return f'<tr><td style="padding:0 32px 10px;font-size:14px;color:#6B7488;line-height:1.7">{escape(text)}</td></tr>\n'


def tab_menu(active_first="sec-notice", have=("sec-notice", "sec-news", "sec-ceo", "sec-anniv"), labels=None):
    labels = labels or {"sec-notice": "공지·일정", "sec-news": "회원사 소식", "sec-ceo": "대표자 변경", "sec-anniv": "창립기념일"}
    cells = ""
    for i, sid in enumerate(("sec-notice", "sec-news", "sec-ceo", "sec-anniv")):
        on = i == 0
        st = (f"background:{NAVY};background-image:linear-gradient(155deg,#1B2A63 0%,#2B4399 100%);color:#FFFFFF" if on
              else "background:#F1F3F8;color:#6B7488")
        cells += (f'<td width="25%" align="center" style="width:25%"><a href="#{sid}" style="display:block;{st};font-size:13px;font-weight:700;'
                  f'text-decoration:none;border-radius:9px;padding:10px 2px;line-height:1.3">{escape(labels[sid])}</a></td>')
    return ('<tr><td style="padding:20px 32px 0"><table role="presentation" width="100%" cellpadding="0" cellspacing="4" border="0" '
            f'style="background:#F1F3F8;border:1px solid #DDE2EE;border-radius:12px"><tr>{cells}</tr></table></td></tr>\n')


def build_html(ctx, draft):
    """ctx: 소식지 내용. draft=True 면 초안 안내와 내부 검토 정보를 붙입니다."""
    bg = escape(APP_URL.rstrip("/") + "/img/mail-header-bg.jpg")
    parts = []
    parts.append(f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light"><title>SSP 회원사 소식지 {escape(ctx['label'])}</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css">
</head>
<body style="margin:0;padding:0;background:#EEF0F4;font-family:{FONT}">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#EEF0F4"><tr><td align="center" style="padding:14px 12px 28px">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0" style="width:100%;max-width:600px;background:#FFFFFF;border-radius:14px;overflow:hidden">
""")
    if draft:
        parts.append('<tr><td style="background:#FFF4CC;border-bottom:1px solid #F0DE99;padding:11px 20px;font-size:13px;color:#7A5B00;line-height:1.5">'
                     '<b>[초안 · 내부 검토용]</b> 발송 전 기사 선정을 확인해 주세요. 회원사에게 보낼 깨끗한 파일은 <b>첨부된 HTML 파일</b>입니다. '
                     '이 메일 본문 아래쪽의 &lsquo;내부 검토 정보&rsquo;는 회원사용 파일에는 없습니다.</td></tr>\n')
    parts.append(f"""<tr><td id="top" bgcolor="#1B2A63" style="background:#1B2A63;background-image:linear-gradient(155deg,#0F1941 0%,#1B2A63 52%,#2B4399 100%);padding:0"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr><td background="{bg}" style="padding:30px 28px 30px 32px;background-image:url('{bg}');background-repeat:no-repeat;background-position:center;background-size:cover">
 <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr>
  <td valign="middle" style="padding-right:12px">
   <div style="font-size:11px;letter-spacing:2px;color:#E3C98E;font-weight:700;line-height:1.5">SAMSUNG SDI<br>PARTNERS ASSOCIATION</div>
   <div style="font-size:32px;font-weight:800;color:#FFFFFF;letter-spacing:-.8px;line-height:1.2;margin-top:10px">회원사 소식지</div>
   <div style="font-size:14px;color:#C9D2F0;margin-top:12px;line-height:1.6">{escape(ctx['label'])}</div>
   <div style="font-size:13px;color:#9FACD6;margin-top:2px;line-height:1.6">{escape(ctx['range'])} 소식</div>
  </td>
 </tr></table>
</td></tr></table></td></tr>
<tr><td height="3" style="height:3px;line-height:3px;font-size:1px;background:{GOLD}">&nbsp;</td></tr>
<tr><td style="padding:26px 32px 0;font-size:15px;color:#3B4458;line-height:1.75">안녕하세요, SSP 사무국입니다.<br>지난 한 달간 회원사의 공지와 소식을 한곳에 모았습니다.</td></tr>
""")
    parts.append(tab_menu())

    # 공지·일정
    parts.append(sec_head("sec-notice", "회원사 공지·일정"))
    if ctx["notices"]:
        for n in ctx["notices"]:
            chips = (chip("고정", "navy") if n.get("pin") else "") + chip(n.get("type") or "공지")
            body = escape(n.get("body", "")).replace("\n", "<br>") if n.get("body") else None
            meta = None
            if (n.get("type") == "일정") or n.get("time") or n.get("place"):
                try:
                    d = date.fromisoformat(str(n["date"])[:10])
                    ds = f"{d.year}년 {d.month}월 {d.day}일({WEEK[d.weekday()]})"
                except Exception:
                    ds = str(n.get("date", ""))
                meta = escape(" ".join(x for x in (ds, n.get("time", "")) if x) + (" · " + n["place"] if n.get("place") else ""))
            else:
                meta = escape(str(n.get("date", ""))[:10])
            link = n.get("link") if str(n.get("link", "")).startswith("http") else None
            parts.append(card(chips, escape(n.get("title", "")), body, meta, link))
    else:
        parts.append(empty_row("이번 달 등록된 공지·일정이 없습니다."))

    # 회원사 소식
    parts.append(sec_head("sec-news", "이달의 회원사 소식"))
    if ctx["picked"]:
        for s in ctx["picked"]:
            it = s["item"]
            md = it["date"][5:].replace("-", ".").lstrip("0")
            title = f'<a href="{escape(it["link"])}" style="color:#1B2230;text-decoration:none">{escape(it["title"])}</a>'
            parts.append(card(chip(snm.category_of(it["title"])), title, None,
                              escape(f'{it["company"]} · {it.get("source", "")} · {md}')))
    else:
        parts.append(empty_row("이번 달 선정된 기사가 없습니다."))

    # 대표자 변경
    parts.append(sec_head("sec-ceo", "회원사 대표자 변경"))
    if ctx["ceo"]:
        for c in ctx["ceo"]:
            parts.append(card(chip(c["division"]) if c["division"] else "", escape(c["company"]), None,
                              escape(f'{c["old"]} → {c["new"]}')))
    else:
        parts.append(empty_row("이번 달 대표자 변경 소식은 없습니다."))

    # 창립기념일
    parts.append(sec_head("sec-anniv", f"{ctx['anniv_month']}월 창립기념일"))
    if ctx["anniv"]:
        for a in ctx["anniv"]:
            d = a["date"]
            meta = ("창립 %d주년" % a["years"] if a["years"] else "창립기념일") + (" · " + a["division"] if a["division"] else "")
            parts.append(card(chip(f"{d.month}월 {d.day}일({WEEK[d.weekday()]})"), escape(a["company"]), None, escape(meta)))
    else:
        parts.append(empty_row("다음 달 창립기념일을 맞는 회원사가 없습니다."))

    parts.append(f'<tr><td style="padding:18px 32px 0" align="right">{top_btn()}</td></tr>\n')
    parts.append(f'<tr><td style="padding:22px 32px 8px" align="center"><a href="{escape(APP_URL)}" style="display:inline-block;background:{NAVY};color:#FFFFFF;'
                 f'font-size:15px;font-weight:700;text-decoration:none;border-radius:999px;padding:13px 30px">SSP 수첩에서 회원사 뉴스 더 보기</a></td></tr>\n')
    parts.append('<tr><td style="padding:22px 32px 28px;font-size:12px;color:#8A93A8;line-height:1.7;border-top:1px solid #EEF0F6">'
                 ' · 기사는 제목과 링크만 제공하며, 저작권은 각 언론사에 있습니다.<br>'
                 ' · 소식지 수신 관련 문의: SSP 사무국<br>'
                 ' · 이 메일은 SSP 회원사에 월 1회 발송됩니다.</td></tr>\n')

    if draft:
        parts.append(internal_block(ctx))
    parts.append("</table></td></tr></table>\n</body></html>")
    return "".join(parts)


def internal_block(ctx):
    h = ['<tr><td style="padding:0"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#FFF9E6;border-top:2px dashed #E3C98E">'
         '<tr><td style="padding:22px 32px 26px;font-size:13px;color:#5A4A1A;line-height:1.7">'
         '<div style="font-size:15px;font-weight:800;color:#7A5B00;margin-bottom:8px">내부 검토 정보 <span style="font-weight:600;font-size:12px">(회원사용 첨부 파일에는 없습니다)</span></div>']
    h.append(f'<div>· 제안 메일 제목: <b>{escape(ctx["subject"])}</b></div>')
    h.append(f'<div>· 보낼 때: 첨부 HTML 파일을 브라우저로 열어 내용을 복사한 뒤 회사 메일 본문에 붙여 넣어 주세요. 수신자는 숨은참조(BCC)를 권장합니다.</div>')
    h.append(f'<div>· 기사 후보 {ctx["n_pool"]}건(같은 사건 묶음 {ctx["n_scored"]}건) 중 {len(ctx["picked"])}건 선정 · 기준점수 {ctx["min_score"]}점</div>')
    h.append('<div style="margin-top:12px;font-weight:700;color:#7A5B00">선정 근거 (점수는 선정용이며 회원사에게는 표시되지 않음)</div>')
    for s in ctx["picked"]:
        why = ", ".join(f"{n} {p:+d}" for n, p in s["reasons"])
        h.append(f'<div style="margin-top:4px">· <b>{s["score"]}점</b> [{escape(s["item"]["company"])}] {escape(s["item"]["title"][:48])}<br>'
                 f'<span style="color:#8A7A4A">&nbsp;&nbsp;{escape(why)}</span></div>')
    if ctx["rejected"]:
        h.append('<div style="margin-top:12px;font-weight:700;color:#7A5B00">탈락 후보 (바꿔 넣고 싶으면 알려 주세요)</div>')
        for s in ctx["rejected"]:
            why = ", ".join(f"{n} {p:+d}" for n, p in s["reasons"]) or "해당 규칙 없음"
            h.append(f'<div style="margin-top:4px">· <b>{s["score"]}점</b> [{escape(s["item"]["company"])}] {escape(s["item"]["title"][:48])}<br>'
                     f'<span style="color:#8A7A4A">&nbsp;&nbsp;{escape(why)}</span></div>')
    if ctx["ceo"] is None or ctx.get("ceo_none"):
        pass
    h.append('<div style="margin-top:12px;font-weight:700;color:#7A5B00">대표자 변경 점검</div>')
    if ctx.get("ceo_base_missing"):
        h.append('<div>· 비교할 이전 발행 기록이 없어 이번에는 대표자 변경을 표시하지 못했습니다. 이번 발행 시점의 대표자가 기록되어 다음 호부터 비교됩니다.</div>')
    if ctx["ceo_hints"]:
        h.append('<div>· 이번 기간 뉴스에 대표 선임·취임 기사가 있습니다. members.json 의 대표자 정보가 최신인지 확인해 주세요.</div>')
        for it in ctx["ceo_hints"][:6]:
            h.append(f'<div style="margin-left:10px">- [{escape(it["company"])}] {escape(it["title"][:52])}</div>')
    h.append("</td></tr></table></td></tr>\n")
    return "".join(h)


# ───────────────────────── 메인 ─────────────────────────
def main():
    now = datetime.now(KST)
    ym, y, m, start, end = issue_window(now)
    rules = jload(RULES, {})
    sent = jload(SENT, {})
    sent.setdefault("issues", {})

    if (os.environ.get("EVENT_NAME", "") == "schedule" and not DRY_RUN and not TEST_EMAIL
            and sent["issues"].get(ym, {}).get("draft_at")):
        print(f"{ym}호 초안은 이미 보냈습니다. 예비 시각 실행이므로 건너뜁니다.")
        return 0

    pool_all = load_archive(start, end)
    # 앞선 호에서 이미 소개한 기사는 제외 (이번 달 초안을 다시 만드는 경우 이번 달 기록은 무시)
    used = set()
    for k, v in sent["issues"].items():
        if k != ym:
            used |= set(v.get("hashes", []))
    pool = [x for x in pool_all if item_hash(x) not in used]

    chosen, rejected, scored = select(pool, rules)
    members = jload(MEMBERS, {}).get("members", [])
    ceo = ceo_changes(members, sent, ym)
    anniv_month, anniv = anniversaries(members, y, m)
    hints = [x for x in pool_all if re.search(r"대표(이사)?\s*선임|새 수장|신임 대표|대표.*취임", x.get("title", ""))]

    label = f"{y}년 {m}월호"
    subject = f"[{m}월호] SSP 회원사 소식지 – 이달의 회원사 소식 {len(chosen)}건"
    ctx = {
        "label": label, "range": f"{start.month}.{start.day} ~ {end.month}.{end.day}",
        "notices": pick_notices(start, end), "picked": chosen,
        "ceo": ceo or [], "ceo_base_missing": ceo is None, "ceo_hints": hints,
        "anniv_month": anniv_month, "anniv": anniv,
        "rejected": rejected, "n_pool": len(pool), "n_scored": len(scored),
        "min_score": rules.get("min_score", 3), "subject": subject,
    }
    clean_html = build_html(ctx, draft=False)
    draft_html = build_html(ctx, draft=True)

    print(f"{label} · 기간 {start}~{end} · 후보 {len(pool)}건(보관함 {len(pool_all)}건) → 선정 {len(chosen)}건 · 공지 {len(ctx['notices'])} · 대표자 변경 "
          f"{'비교 기록 없음' if ceo is None else len(ceo)} · {anniv_month}월 기념일 {len(anniv)}")
    for s in chosen:
        print(f"  [선정 {s['score']}점] {s['item']['company']} | {s['item']['title'][:50]} | " + ", ".join(f"{n}{p:+d}" for n, p in s["reasons"]))
    for s in rejected:
        print(f"  [탈락 {s['score']}점] {s['item']['company']} | {s['item']['title'][:50]}")

    if OUT_DIR:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        (OUT_DIR / "newsletter_draft.html").write_text(draft_html, encoding="utf-8")
        (OUT_DIR / "newsletter_clean.html").write_text(clean_html, encoding="utf-8")
        print("미리보기 파일을 저장했습니다:", OUT_DIR)
    if DRY_RUN:
        return 0

    to_raw = TEST_EMAIL or os.environ.get("NEWSLETTER_DRAFT_TO", "") or os.environ.get("NEWS_MAIL_TO", "")
    to = [a.strip() for a in to_raw.replace(";", ",").split(",") if a.strip()]
    if not to:
        print("초안 수신자(NEWSLETTER_DRAFT_TO 또는 NEWS_MAIL_TO)가 설정되지 않아 메일을 보내지 않습니다.")
        return 0

    sender, password = os.environ["GMAIL_USER"], os.environ["GMAIL_APP_PASSWORD"]
    msg = MIMEMultipart("mixed")
    msg["Subject"] = f"[초안]{subject}"
    msg["From"] = f"SSP 협의회 <{sender}>"
    msg["To"] = sender
    alt = MIMEMultipart("alternative")
    plain = [f"[초안] {label} SSP 회원사 소식지 ({ctx['range']})", ""]
    plain += [f"· [{s['item']['company']}] {s['item']['title']} ({s['item'].get('source', '')})\n  {s['item']['link']}" for s in chosen]
    plain += ["", "회원사용 깨끗한 파일은 첨부된 HTML 입니다. HTML 메일이 보이지 않으면 첨부 파일을 브라우저로 열어 주세요."]
    alt.attach(MIMEText("\n".join(plain), "plain", "utf-8"))
    alt.attach(MIMEText(draft_html, "html", "utf-8"))
    msg.attach(alt)
    att = MIMEBase("text", "html", charset="utf-8")
    att.set_payload(clean_html.encode("utf-8"))
    encoders.encode_base64(att)
    att.add_header("Content-Disposition", "attachment", filename=("utf-8", "", f"SSP_회원사소식지_{ym}.html"))
    msg.attach(att)
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
            smtp.login(sender, password)
            smtp.sendmail(sender, to, msg.as_string())
    except Exception as e:  # noqa: BLE001
        print(f"[실패] 초안 메일 발송 오류: {e}", file=sys.stderr)
        return 1
    print(f"초안 메일을 발송했습니다. (수신자 {len(to)}명{' · 테스트' if TEST_EMAIL else ''})")

    if not TEST_EMAIL:
        sent["issues"][ym] = {
            "draft_at": now.strftime("%Y-%m-%d %H:%M"),
            "hashes": [item_hash(s["item"]) for s in chosen],
            "ceo": ceo_map(members),
        }
        SENT.write_text(json.dumps(sent, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
