# -*- coding: utf-8 -*-
"""
기사 중복 판정 (fetch_news.py · send_news_mail.py 가 함께 사용)

같은 사건을 언론사마다 제목만 다르게 쓴 기사를 한 건으로 묶습니다.
  · 링크가 같거나 제목 앞부분(40자)이 같으면 중복
  · 같은 회원사이고 날짜가 5일 이내이며
      - 제목이 75% 이상 비슷하거나
      - 제목 속 핵심 단어(인명·숫자·고유명사 등)가 하나라도 겹치면 중복
  · 다른 회원사끼리는 제목이 80% 이상 비슷할 때만 중복 (같은 기사가 두 회사에 걸린 경우)
"""
import re
from datetime import datetime
from difflib import SequenceMatcher

NEAR_DAYS = 5

# 겹쳐도 같은 사건이라고 보기 어려운 흔한 단어
STOP = {
    "대표이사", "신임", "영업이익", "영업익", "매출", "실적", "올해", "내년", "전망", "발표", "추진", "진행",
    "계획", "확대", "투자", "사업", "기업", "회사", "국내", "글로벌", "시장", "이차전지", "배터리", "반도체",
    "분기", "단독", "포토", "주목", "관련", "이후", "통해", "위해", "대한", "에서", "으로",
}


def _short(name):
    return re.sub(r"\((주|유)\)|주식회사|㈜", "", name or "").strip().lower()


def _norm(title):
    return re.sub(r"\W+", "", title or "").lower()


def _tokens(item):
    nm = re.sub(r"\W+", "", _short(item.get("company", "")))
    out = set()
    for t in re.findall(r"[0-9A-Za-z가-힣]+", item.get("title", "").lower()):
        t = re.sub(r"^제(?=\d)", "", t)                    # 제63회 → 63회
        has_digit = bool(re.search(r"\d", t))
        if has_digit:
            t = re.sub(r"(원|불)$", "", t)                 # 700억원 = 700억, 1000만불 = 1000만
            if re.fullmatch(r"\d+(년|월|일|회|분기|%)?", t) or re.fullmatch(r"\d+(년|월|일|회)", t):
                continue                                   # 날짜·회차 숫자는 제외
        if len(t) < 3 or t in STOP:
            continue
        if nm and (t == nm or (len(nm) >= 3 and (t.startswith(nm[:3]) or nm.startswith(t[:3])))):
            continue                                       # 회사 이름은 제외 (천보 → 천보신소재 같은 별개 이름은 유지)
        out.add(t if has_digit else t[:3])                 # 한글은 앞 3글자로 어미 변화(선임/선임을) 흡수
    return out


def _days(a, b):
    try:
        da = datetime.strptime(a.get("date", ""), "%Y-%m-%d")
        db = datetime.strptime(b.get("date", ""), "%Y-%m-%d")
        return abs((da - db).days)
    except Exception:
        return 999


def is_dup(a, b):
    if a.get("link") and a.get("link") == b.get("link"):
        return True
    ta, tb = _norm(a.get("title")), _norm(b.get("title"))
    if not ta or not tb:
        return False
    if ta[:40] == tb[:40]:
        return True
    ratio = SequenceMatcher(None, ta, tb).ratio()
    if a.get("company") != b.get("company"):
        return ratio >= 0.8
    if _days(a, b) > NEAR_DAYS:
        return False
    return ratio >= 0.75 or bool(_tokens(a) & _tokens(b))
