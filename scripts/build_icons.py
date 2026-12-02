"""울대모 전용 SVG 아이콘 원본.

실행:  python scripts/build_icons.py
결과:  js/icons.js (앱에서 쓰는 인라인 SVG 모음)
       assets/svg/<그룹>/<이름>.svg (Figma 등에 가져다 쓰는 낱개 파일)

색 규칙 (울대모 4색 디자인 시스템):
  A 초록 #287D62 · B 민트 #DDF0E7 · D 진초록 #1F6A52 · W 흰색 · C 차콜 #191F28
  아이콘의 A/B/D는 아래 PALETTE의 아이콘별 색이 기본값이고, CSS 변수(--ic-a/--ic-b/--ic-d)로 바꿀 수 있어
  초록 칩 위에서는 흰색 계열로 반전됩니다. 아바타·뱃지는 고정 색입니다.
"""
import json
import re
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

A = "var(--ic-a,#287D62)"
B = "var(--ic-b,#DDF0E7)"
D = "var(--ic-d,#1F6A52)"
W = "var(--ic-w,#FFFFFF)"
C = "#191F28"

# 파일로 내보낼 때는 CSS 변수 대신 실제 색을 씁니다.
FILE_COLORS = {A: "#287D62", B: "#DDF0E7", D: "#1F6A52", W: "#FFFFFF"}

S = 'stroke-linecap="round" stroke-linejoin="round"'

ICONS = {}


def icon(group, name, body, vb=48):
    ICONS[name] = {"group": group, "vb": vb, "body": " ".join(body.split())}


# ---------- 1. 카테고리 (48) ----------
icon("category", "cat-meal", f'''
  <path d="M30 5l9 15" stroke="{D}" stroke-width="2.6" {S}/>
  <path d="M35 4l6 16" stroke="{D}" stroke-width="2.6" {S}/>
  <path d="M10 25c0-7.5 6.3-12.5 14-12.5S38 17.5 38 25z" fill="{B}"/>
  <ellipse cx="18" cy="19" rx="1.6" ry="1.1" fill="{W}"/><ellipse cx="25" cy="16.5" rx="1.6" ry="1.1" fill="{W}"/><ellipse cx="30" cy="20.5" rx="1.6" ry="1.1" fill="{W}"/>
  <path d="M6 24h36a18 15 0 0 1-36 0z" fill="{A}"/>
  <path d="M16 41h16" stroke="{D}" stroke-width="3" {S}/>''')

icon("category", "cat-cafe", f'''
  <path d="M17 6c-2 2.5 2 4.5 0 7M24 6c-2 2.5 2 4.5 0 7" stroke="{D}" stroke-width="2.2" fill="none" {S}/>
  <path d="M33 22h3a5 5 0 0 1 0 10h-3" stroke="{A}" stroke-width="3" fill="none" {S}/>
  <path d="M9 17h26v15a9 9 0 0 1-9 9h-8a9 9 0 0 1-9-9z" fill="{B}"/>
  <path d="M9 22h26v6H9z" fill="{A}"/>
  <path d="M6 43h32" stroke="{D}" stroke-width="2.6" {S}/>''')

icon("category", "cat-sports", f'''
  <circle cx="24" cy="24" r="17" fill="{A}"/>
  <path d="M7 24h34M24 7v34" stroke="{B}" stroke-width="2.4"/>
  <path d="M12 12c6 5 6 19 0 24M36 12c-6 5-6 19 0 24" stroke="{B}" stroke-width="2.4" fill="none"/>''')

icon("category", "cat-game", f'''
  <path d="M15 14h18c6 0 10 5 10.5 12l.5 6c.4 4.5-4.8 7-8 3.8L32 32H16l-4 3.8C8.8 39 3.6 36.5 4 32l.5-6C5 19 9 14 15 14z" fill="{A}"/>
  <path d="M14 21v8M10 25h8" stroke="{W}" stroke-width="2.8" {S}/>
  <circle cx="32" cy="22.5" r="2.4" fill="{B}"/><circle cx="37" cy="27.5" r="2.4" fill="{B}"/>''')

icon("category", "cat-drink", f'''
  <path d="M7 15h18v22a4 4 0 0 1-4 4H11a4 4 0 0 1-4-4z" fill="{A}"/>
  <path d="M25 20h3a4 4 0 0 1 4 4v5a4 4 0 0 1-4 4h-3" stroke="{A}" stroke-width="3" fill="none"/>
  <path d="M6 15c0-3.5 2.5-6 6-6 1.3-2 3.5-3 6-2.5 2.5-1.4 6-.5 7 2.5 2 .5 3 2.5 2.5 4.5V15z" fill="{B}"/>
  <path d="M12 21v14M19 21v14" stroke="{D}" stroke-width="2" opacity=".55" {S}/>
  <path d="M37 9l2-4M41 14l4-1.5M39 20l4 1" stroke="{D}" stroke-width="2.4" {S}/>''')

icon("category", "cat-walk", f'''
  <path d="M24 42c0-12 2-21 12-32-13 2-20 9-21 20" stroke="{D}" stroke-width="2.6" fill="none" {S}/>
  <path d="M36 10c2 12-4 21-14 22-1-11 4-19 14-22z" fill="{A}"/>
  <path d="M33 14c-4 4-7 9-9 15" stroke="{B}" stroke-width="2" fill="none" {S}/>
  <path d="M8 26c8-2 13 2 14 8-7 1.5-12-1.5-14-8z" fill="{B}"/>''')

icon("category", "cat-taxi", f'''
  <rect x="17" y="6" width="14" height="6" rx="2" fill="{B}"/>
  <path d="M12 12h24l4.5 11H7.5z" fill="{A}"/>
  <path d="M15 15h18l2.5 7h-23z" fill="{B}"/>
  <rect x="5" y="22" width="38" height="13" rx="5" fill="{A}"/>
  <circle cx="13" cy="28.5" r="2.6" fill="{W}"/><circle cx="35" cy="28.5" r="2.6" fill="{W}"/>
  <rect x="8" y="34" width="8" height="7" rx="2.5" fill="{D}"/><rect x="32" y="34" width="8" height="7" rx="2.5" fill="{D}"/>''')

icon("category", "cat-study", f'''
  <rect x="8" y="31" width="32" height="9" rx="2.5" fill="{D}"/>
  <rect x="11" y="21" width="28" height="9" rx="2.5" fill="{A}"/>
  <rect x="7" y="11" width="30" height="9" rx="2.5" fill="{B}"/>
  <path d="M30 34v3M33 24v3M12 14h14" stroke="{W}" stroke-width="2.2" {S}/>
  <path d="M38 6l1.5 3 3 1.5-3 1.5L38 15l-1.5-3-3-1.5 3-1.5z" fill="{A}"/>''')

icon("category", "cat-karaoke", f'''
  <path d="M22 24l-12 15a3 3 0 0 0 4 4l15-12" fill="{A}"/>
  <circle cx="30" cy="17" r="11" fill="{B}"/>
  <path d="M23 13h14M22 18h16M24 23h12" stroke="{A}" stroke-width="1.8" opacity=".55"/>
  <path d="M10 8l1.5 3 3 1.5-3 1.5L10 17l-1.5-3-3-1.5 3-1.5z" fill="{A}"/>
  <path d="M40 34c1.8 1.6 2.8 3.8 2.8 6M43.5 30.5c2.8 2.6 4 5.8 4 9.5" stroke="{D}" stroke-width="2.2" fill="none" {S}/>''')

icon("category", "cat-board", f'''
  <rect x="5" y="15" width="22" height="22" rx="6" fill="{A}" transform="rotate(-10 16 26)"/>
  <circle cx="11.5" cy="21" r="2.2" fill="{W}"/><circle cx="16" cy="26" r="2.2" fill="{W}"/><circle cx="20.5" cy="31" r="2.2" fill="{W}"/>
  <rect x="23" y="9" width="20" height="20" rx="5.5" fill="{B}" transform="rotate(12 33 19)"/>
  <circle cx="29" cy="14.5" r="2" fill="{A}"/><circle cx="37" cy="23" r="2" fill="{A}"/>''')

icon("category", "cat-etc", f'''
  <path d="M8 12a6 6 0 0 1 6-6h20a6 6 0 0 1 6 6v14a6 6 0 0 1-6 6H22l-8 7v-7a6 6 0 0 1-6-6z" fill="{A}"/>
  <circle cx="16" cy="19" r="2.4" fill="{W}"/><circle cx="24" cy="19" r="2.4" fill="{W}"/><circle cx="32" cy="19" r="2.4" fill="{W}"/>
  <path d="M30 36h6l5 4v-4a4 4 0 0 0 3-4v-6" stroke="{B}" stroke-width="3" fill="none" {S}/>''')

# ---------- 2. 룰렛 · 음식 / 리워드 / 광장 (48) ----------
icon("roulette", "food-rice", ICONS["cat-meal"]["body"])
icon("roulette", "food-curry", f'''
  <ellipse cx="24" cy="30" rx="20" ry="11" fill="{B}"/>
  <path d="M7 29c0-7 5.5-12 12.5-12S31 22 31 29c0 3-5 5-12 5S7 32 7 29z" fill="{W}" stroke="{A}" stroke-width="1.6"/>
  <path d="M24 34c2-7 6-12 12-12 4 0 6.5 3 6.5 7 0 3.5-5 6-11 6-3 0-5.5-.4-7.5-1z" fill="{A}"/>
  <circle cx="34" cy="27" r="2" fill="{W}"/><circle cx="38.5" cy="30.5" r="1.6" fill="{B}"/><rect x="29" y="29" width="3.4" height="3.4" rx="1" fill="{D}"/>
  <ellipse cx="14" cy="24" rx="1.4" ry="1" fill="{B}"/><ellipse cx="20" cy="22" rx="1.4" ry="1" fill="{B}"/>''')
icon("roulette", "food-pasta", f'''
  <ellipse cx="24" cy="31" rx="20" ry="10" fill="{B}"/>
  <path d="M11 29c2-8 7-12 13-12s11 4 13 12" fill="{A}"/>
  <path d="M15 26c3-5 6-6 9-3s6 2 9-2M14 30c4-3 7-3 10 0s7 2 10-1" stroke="{B}" stroke-width="2" fill="none" {S}/>
  <path d="M28 5l-2 18M33 6l-5 17" stroke="{D}" stroke-width="2.4" {S}/>''')
icon("roulette", "food-soup", f'''
  <path d="M16 7c-2 2.5 2 4.5 0 7M24 6c-2 2.5 2 4.5 0 7M32 7c-2 2.5 2 4.5 0 7" stroke="{D}" stroke-width="2.2" fill="none" {S}/>
  <ellipse cx="24" cy="22" rx="18" ry="4" fill="{B}"/>
  <path d="M6 22h36a18 16 0 0 1-36 0z" fill="{A}"/>
  <circle cx="18" cy="21.5" r="1.6" fill="{W}"/><circle cx="29" cy="22" r="1.3" fill="{D}"/>
  <path d="M15 41h18" stroke="{D}" stroke-width="3" {S}/>''')
icon("roulette", "food-noodle", f'''
  <path d="M27 4l7 17M34 4l3 17" stroke="{D}" stroke-width="2.6" {S}/>
  <path d="M13 22c2-4 4-4 6 0s4 4 6 0 4-4 6 0" stroke="{B}" stroke-width="2.6" fill="none" {S}/>
  <path d="M6 23h36a18 15 0 0 1-36 0z" fill="{A}"/>
  <path d="M14 30h20" stroke="{B}" stroke-width="2" opacity=".6" {S}/>
  <path d="M16 41h16" stroke="{D}" stroke-width="3" {S}/>''')
icon("roulette", "food-sandwich", f'''
  <path d="M6 34L24 8l18 26z" fill="{B}"/>
  <path d="M9 30l30 0" stroke="{A}" stroke-width="4" {S}/>
  <path d="M12 25h24" stroke="{D}" stroke-width="2.6" {S}/>
  <path d="M6 34h36v4a3 3 0 0 1-3 3H9a3 3 0 0 1-3-3z" fill="{A}"/>''')
icon("roulette", "food-chicken", f'''
  <path d="M30 6c7 0 12 5 12 12 0 8-7 12-14 11l-6 6-5-5 6-6C22 15 23 6 30 6z" fill="{A}"/>
  <path d="M33 12c3 1 4 3 4 6" stroke="{B}" stroke-width="2.4" fill="none" {S}/>
  <path d="M17 30l-6 6" stroke="{B}" stroke-width="5" {S}/>
  <circle cx="8" cy="36.5" r="3.3" fill="{B}"/><circle cx="11.5" cy="40" r="3.3" fill="{B}"/>''')
icon("roulette", "food-coffee", ICONS["cat-cafe"]["body"])
icon("roulette", "food-tteok", f'''
  <ellipse cx="24" cy="31" rx="20" ry="10" fill="{B}"/>
  <path d="M8 29c3-7 9-10 16-10s13 3 16 10c-4 4-10 5.5-16 5.5S12 33 8 29z" fill="{A}"/>
  <rect x="13" y="22" width="11" height="5" rx="2.5" fill="{W}" transform="rotate(-20 18 24)"/>
  <rect x="24" y="24" width="11" height="5" rx="2.5" fill="{W}" transform="rotate(15 29 26)"/>
  <rect x="17" y="28" width="10" height="4.5" rx="2.2" fill="{W}"/>''')
icon("roulette", "food-gimbap", f'''
  <circle cx="16" cy="28" r="11" fill="{D}"/><circle cx="16" cy="28" r="8" fill="{W}"/>
  <circle cx="14" cy="26" r="2" fill="{A}"/><circle cx="18.5" cy="29.5" r="2" fill="{B}"/><circle cx="13.5" cy="31" r="1.6" fill="{A}"/>
  <circle cx="33" cy="20" r="10" fill="{D}"/><circle cx="33" cy="20" r="7.2" fill="{W}"/>
  <circle cx="31" cy="18.5" r="1.8" fill="{A}"/><circle cx="35" cy="21.5" r="1.8" fill="{B}"/>''')
icon("roulette", "food-pizza", f'''
  <path d="M24 42L7 12c10-5 24-5 34 0z" fill="{B}"/>
  <path d="M7 12c10-5 24-5 34 0l-2.5 4.5c-9-4-20-4-29 0z" fill="{A}"/>
  <circle cx="20" cy="22" r="2.6" fill="{A}"/><circle cx="29" cy="25" r="2.3" fill="{A}"/><circle cx="24" cy="32" r="2.2" fill="{A}"/>''')
icon("roulette", "food-sushi", f'''
  <rect x="7" y="24" width="34" height="14" rx="7" fill="{W}" stroke="{B}" stroke-width="2"/>
  <path d="M6 24c4-8 12-11 18-11s14 3 18 11c-6 3-12 3.5-18 3.5S12 27 6 24z" fill="{A}"/>
  <path d="M14 18l3 5M22 15l2 6M30 16l-1 6" stroke="{B}" stroke-width="2" {S}/>
  <rect x="20" y="24" width="8" height="14" fill="{D}"/>''')
icon("roulette", "food-spicy", f'''
  <path d="M30 12c-2 9-8 20-22 28 14 2 26-6 28-20 .5-4-2-7-6-8z" fill="{A}"/>
  <path d="M30 12c1-3 3-5 6-5" stroke="{D}" stroke-width="2.8" fill="none" {S}/>
  <path d="M33 13c3 1 5 3 5 6" stroke="{B}" stroke-width="2.4" fill="none" {S}/>
  <path d="M25 22c-2 5-5 9-9 12" stroke="{B}" stroke-width="2" fill="none" {S}/>''')
icon("roulette", "food-cutlet", f'''
  <ellipse cx="24" cy="31" rx="20" ry="10" fill="{B}"/>
  <path d="M9 27c0-6 7-10 15-10s15 4 15 10-7 8-15 8-15-2-15-8z" fill="{A}"/>
  <path d="M16 22l-3 9M23 20l-3 13M30 20l-3 13M36 23l-2 8" stroke="{D}" stroke-width="2" {S}/>
  <path d="M37 13c2 1 3 3 2.5 5" stroke="{D}" stroke-width="2.4" fill="none" {S}/>''')
icon("roulette", "food-dish", f'''
  <path d="M7 32a17 17 0 0 1 34 0z" fill="{A}"/>
  <circle cx="24" cy="13" r="3" fill="{D}"/>
  <path d="M14 26c2-4 5-6 9-7" stroke="{B}" stroke-width="2.4" fill="none" {S}/>
  <rect x="4" y="32" width="40" height="5" rx="2.5" fill="{B}"/>''')

icon("roulette", "rw-boost", f'''<circle cx="24" cy="24" r="19" fill="{B}"/>
  <path d="M27 6L12 27h11l-3 15 16-22H25z" fill="{A}"/>''')
icon("roulette", "rw-extra", f'''<rect x="6" y="6" width="36" height="36" rx="11" fill="{A}"/>
  <path d="M24 15v18M15 24h18" stroke="{W}" stroke-width="4" {S}/>''')
icon("roulette", "rw-temp", f'''<path d="M19 9a5 5 0 0 1 10 0v18a9 9 0 1 1-10 0z" fill="{B}"/>
  <path d="M24 16v16" stroke="{A}" stroke-width="4" {S}/><circle cx="24" cy="34" r="5" fill="{A}"/>
  <path d="M34 12h5M34 18h4M34 24h5" stroke="{D}" stroke-width="2.2" {S}/>''')
icon("roulette", "rw-ticket", f'''<path d="M6 14a3 3 0 0 1 3-3h30a3 3 0 0 1 3 3v6a4 4 0 0 0 0 8v6a3 3 0 0 1-3 3H9a3 3 0 0 1-3-3v-6a4 4 0 0 0 0-8z" fill="{A}"/>
  <path d="M30 13v22" stroke="{B}" stroke-width="2.2" stroke-dasharray="3 3"/>
  <path d="M17 19l1.8 3.6 4 .6-2.9 2.8.7 4L17 28l-3.6 2 .7-4-2.9-2.8 4-.6z" fill="{W}"/>''')
icon("roulette", "rw-rocket", f'''<path d="M30 6c6 0 12 6 12 12L28 32l-12-12z" fill="{A}"/>
  <circle cx="31" cy="17" r="3.5" fill="{W}"/>
  <path d="M16 20l-7 1-4 6 9 1M28 32l-1 7-6 4-1-9" fill="{B}"/>
  <path d="M14 34c-3 0-6 3-7 7 4-1 7-4 7-7z" fill="{D}"/>''')
icon("roulette", "rw-gift", f'''<rect x="6" y="18" width="36" height="9" rx="3" fill="{A}"/>
  <rect x="9" y="27" width="30" height="15" rx="3" fill="{B}"/>
  <path d="M24 18v24" stroke="{D}" stroke-width="4"/>
  <path d="M24 18c-3-6-12-8-12-2 0 3 6 2 12 2zM24 18c3-6 12-8 12-2 0 3-6 2-12 2z" fill="{D}"/>''')

icon("plaza", "pl-roulette", f'''<circle cx="24" cy="25" r="18" fill="{A}"/>
  <path d="M24 25L24 7A18 18 0 0 1 39.6 16zM24 25l-15.6 9A18 18 0 0 1 8.4 16z" fill="{B}"/>
  <path d="M24 25l0 18A18 18 0 0 1 8.4 34z" fill="{D}"/>
  <circle cx="24" cy="25" r="5" fill="{W}"/>
  <path d="M20 3h8l-4 6z" fill="{C}"/>''')
icon("plaza", "pl-balance", f'''<path d="M24 7v33M14 41h20" stroke="{D}" stroke-width="3" {S}/>
  <path d="M8 13h32" stroke="{A}" stroke-width="3" {S}/>
  <path d="M10 14l-6 13h12z" fill="{B}"/><path d="M38 14l-6 13h12z" fill="{B}"/>
  <path d="M3 27a7 4 0 0 0 14 0zM31 27a7 4 0 0 0 14 0z" fill="{A}"/>
  <circle cx="24" cy="9" r="3.5" fill="{A}"/>''')
icon("plaza", "pl-stamp", f'''<rect x="6" y="9" width="36" height="33" rx="7" fill="{B}"/>
  <path d="M6 16a7 7 0 0 1 7-7h22a7 7 0 0 1 7 7v4H6z" fill="{A}"/>
  <path d="M15 5v8M33 5v8" stroke="{D}" stroke-width="3" {S}/>
  <circle cx="24" cy="31" r="7.5" fill="{A}"/><path d="M20.5 31l2.5 2.5 4.5-5" stroke="{W}" stroke-width="2.6" fill="none" {S}/>''')

# ---------- 3. 인증 뱃지 (64, 고정 색) ----------
def badge(name, glyph):
    icon("badge", name, f'''
      <path d="M22 44l-6 16 8-4 4 7 4-14zM42 44l6 16-8-4-4 7-4-14z" fill="#1F6A52"/>
      <circle cx="32" cy="28" r="24" fill="#E0A000"/>
      <circle cx="32" cy="28" r="20.5" fill="#287D62"/>
      <circle cx="32" cy="28" r="20.5" fill="none" stroke="#FFFFFF" stroke-opacity=".25" stroke-width="1.5" stroke-dasharray="2 3"/>
      {glyph}''', vb=64)


badge("badge-warm", '<path d="M32 40s-11-6.5-11-14a6 6 0 0 1 11-3.3A6 6 0 0 1 43 26c0 7.5-11 14-11 14z" fill="#FFFFFF"/><path d="M27 25.5a3 3 0 0 1 3-2.5" stroke="#F5B8B8" stroke-width="2" fill="none" stroke-linecap="round"/>')
badge("badge-verified", '<path d="M32 15l11 4v8c0 7-4.6 12-11 14.5C25.6 39 21 34 21 27v-8z" fill="#FFFFFF"/><path d="M27 28l3.5 3.5L37.5 24" stroke="#287D62" stroke-width="3" fill="none" stroke-linecap="round" stroke-linejoin="round"/>')
badge("badge-talk", '<path d="M19 21a4 4 0 0 1 4-4h13a4 4 0 0 1 4 4v8a4 4 0 0 1-4 4h-7l-5 4v-4h-1a4 4 0 0 1-4-4z" fill="#FFFFFF"/><circle cx="25" cy="25" r="1.7" fill="#287D62"/><circle cx="29.5" cy="25" r="1.7" fill="#287D62"/><circle cx="34" cy="25" r="1.7" fill="#287D62"/><path d="M42 24h1a3 3 0 0 1 3 3v6a3 3 0 0 1-3 3v3l-4-3h-5" stroke="#DDF0E7" stroke-width="2.2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>')
badge("badge-time", '<circle cx="32" cy="28" r="12" fill="#FFFFFF"/><path d="M32 21v7l5 3" stroke="#287D62" stroke-width="3" fill="none" stroke-linecap="round" stroke-linejoin="round"/><circle cx="32" cy="28" r="1.8" fill="#191F28"/>')

# ---------- 4. 빈 화면 · 결과 그림 (96) ----------
def illo(name, body):
    icon("illustration", name, f'<circle cx="48" cy="50" r="40" fill="{B}" opacity=".7"/>{body}', vb=96)


illo("il-meetup", f'''
  <rect x="22" y="24" width="52" height="48" rx="12" fill="{W}"/>
  <path d="M22 36a12 12 0 0 1 12-12h28a12 12 0 0 1 12 12v2H22z" fill="{A}"/>
  <path d="M35 18v12M61 18v12" stroke="{D}" stroke-width="4" {S}/>
  <path d="M51 42L40 57h8l-2 11 12-16h-8z" fill="{A}"/>
  <path d="M80 18l2 4 4 2-4 2-2 4-2-4-4-2 4-2zM14 60l1.5 3 3 1.5-3 1.5L14 69l-1.5-3-3-1.5 3-1.5z" fill="{A}"/>''')
illo("il-search", f'''
  <path d="M40 66s-16-14-16-27a16 16 0 0 1 32 0c0 13-16 27-16 27z" fill="{A}"/>
  <circle cx="40" cy="39" r="6" fill="{W}"/>
  <circle cx="60" cy="56" r="13" fill="{W}" stroke="{D}" stroke-width="5"/>
  <path d="M69.5 65.5L79 75" stroke="{D}" stroke-width="6" {S}/>
  <path d="M55 52a6 6 0 0 1 6-3" stroke="{B}" stroke-width="3" fill="none" {S}/>''')
illo("il-bell", f'''
  <path d="M48 20a17 17 0 0 0-17 17v12l-6 9h46l-6-9V37a17 17 0 0 0-17-17z" fill="{A}"/>
  <path d="M41 62a7 7 0 0 0 14 0z" fill="{D}"/>
  <path d="M38 34a10 10 0 0 1 8-7" stroke="{B}" stroke-width="3" fill="none" {S}/>
  <path d="M66 18h9l-9 10h9M76 33h6l-6 7h6" stroke="{D}" stroke-width="3" fill="none" {S}/>''')
illo("il-review", f'''
  <rect x="18" y="30" width="60" height="40" rx="9" fill="{W}"/>
  <path d="M18 34l30 20 30-20" stroke="{B}" stroke-width="4" fill="none" {S}/>
  <path d="M48 46s-12-7-12-15a6.5 6.5 0 0 1 12-3.6A6.5 6.5 0 0 1 60 31c0 8-12 15-12 15z" fill="{A}"/>
  <path d="M74 20l2 4 4 2-4 2-2 4-2-4-4-2 4-2z" fill="{A}"/>''')
illo("il-done", f'''
  <path d="M48 10l6 12 13-5-4 13 13 6-13 6 4 13-13-5-6 12-6-12-13 5 4-13-13-6 13-6-4-13 13 5z" fill="{W}"/>
  <path d="M53 22L33 52h13l-4 22 22-32H51z" fill="{A}" stroke="{W}" stroke-width="2" stroke-linejoin="round"/>
  <circle cx="20" cy="26" r="3" fill="{A}"/><circle cx="78" cy="70" r="3.5" fill="{D}"/><rect x="74" y="20" width="6" height="6" rx="1.5" fill="{D}" transform="rotate(20 77 23)"/>''')
illo("il-offline", f'''
  <path d="M30 66a14 14 0 0 1-1-28 19 19 0 0 1 37-3 13 13 0 0 1 2 31z" fill="{W}"/>
  <path d="M30 66a14 14 0 0 1-1-28 19 19 0 0 1 37-3 13 13 0 0 1 2 31z" fill="none" stroke="{A}" stroke-width="4" stroke-linejoin="round"/>
  <path d="M40 48l16 12M56 48L40 60" stroke="{D}" stroke-width="4.5" {S}/>
  <path d="M24 20l48 56" stroke="{A}" stroke-width="4" {S} opacity=".35"/>''')
illo("il-chat", f'''
  <path d="M16 30a10 10 0 0 1 10-10h28a10 10 0 0 1 10 10v14a10 10 0 0 1-10 10H36l-11 9v-9a10 10 0 0 1-9-10z" fill="{A}"/>
  <circle cx="30" cy="37" r="3" fill="{W}"/><circle cx="40" cy="37" r="3" fill="{W}"/><circle cx="50" cy="37" r="3" fill="{W}"/>
  <path d="M56 58h10l9 7v-7a8 8 0 0 0 5-7V42a8 8 0 0 0-8-8" fill="{W}"/>''')

# ---------- 5. 프로필 아바타 (48, 고정 색) ----------
EYE = "#191F28"


def avatar(name, body):
    icon("avatar", name, body)


avatar("av-dog", f'''
  <path d="M8 14c3-6 10-5 12-1l-3 16c-6 1-11-6-9-15z" fill="#A87147"/>
  <path d="M40 14c-3-6-10-5-12-1l3 16c6 1 11-6 9-15z" fill="#A87147"/>
  <ellipse cx="24" cy="27" rx="15" ry="15" fill="#E8C29A"/>
  <ellipse cx="24" cy="33" rx="8.5" ry="6.5" fill="#FFF6EC"/>
  <circle cx="18" cy="24" r="2.2" fill="{EYE}"/><circle cx="30" cy="24" r="2.2" fill="{EYE}"/>
  <ellipse cx="24" cy="30.5" rx="3" ry="2.2" fill="{EYE}"/>
  <path d="M24 32.5v2.5M21.5 35c1.4 1.3 3.6 1.3 5 0" stroke="{EYE}" stroke-width="1.6" fill="none" stroke-linecap="round"/>
  <path d="M22.6 36.2h2.8v2.2a1.4 1.4 0 0 1-2.8 0z" fill="#F08A93"/>
  <circle cx="14" cy="30" r="2.2" fill="#F5B8B8" opacity=".8"/><circle cx="34" cy="30" r="2.2" fill="#F5B8B8" opacity=".8"/>''')
avatar("av-cat", f'''
  <path d="M10 22L11 6l11 8zM38 22L37 6l-11 8z" fill="#AEB4BC"/>
  <path d="M12.5 17l.6-7 5.4 4zM35.5 17l-.6-7-5.4 4z" fill="#F6C9CF"/>
  <ellipse cx="24" cy="27" rx="16" ry="14.5" fill="#C9CED5"/>
  <path d="M18 14c1 3 0 5-1 6M24 13v6M30 14c-1 3 0 5 1 6" stroke="#A3AAB3" stroke-width="2" stroke-linecap="round" fill="none"/>
  <ellipse cx="18" cy="26" rx="2.2" ry="2.6" fill="{EYE}"/><ellipse cx="30" cy="26" rx="2.2" ry="2.6" fill="{EYE}"/>
  <path d="M22.5 30.5h3L24 32.3z" fill="#F08A93"/>
  <path d="M24 32.3c-.8 1.8-3 2.2-4 1M24 32.3c.8 1.8 3 2.2 4 1" stroke="{EYE}" stroke-width="1.5" fill="none" stroke-linecap="round"/>
  <path d="M6 28l8 1M6 33l8-1.5M42 28l-8 1M42 33l-8-1.5" stroke="{EYE}" stroke-width="1.2" stroke-linecap="round" opacity=".55"/>''')
avatar("av-fox", f'''
  <path d="M8 20L9 4l13 10zM40 20L39 4L26 14z" fill="#E8893B"/>
  <path d="M10.5 13l.5-6 5 4zM37.5 13l-.5-6-5 4z" fill="#3A2A20"/>
  <path d="M24 42C13 42 6 34 6 24c0-6 4-10 9-10h18c5 0 9 4 9 10 0 10-7 18-18 18z" fill="#F2A65A"/>
  <path d="M24 42c-7 0-13-4-15-11 4 0 9 2 15 6 6-4 11-6 15-6-2 7-8 11-15 11z" fill="#FFF6EC"/>
  <ellipse cx="17" cy="25" rx="2.1" ry="2.6" fill="{EYE}"/><ellipse cx="31" cy="25" rx="2.1" ry="2.6" fill="{EYE}"/>
  <ellipse cx="24" cy="34" rx="2.6" ry="1.9" fill="{EYE}"/>''')
avatar("av-bear", f'''
  <circle cx="11" cy="13" r="6.5" fill="#9C7150"/><circle cx="37" cy="13" r="6.5" fill="#9C7150"/>
  <circle cx="11" cy="13" r="3.2" fill="#D9B48F"/><circle cx="37" cy="13" r="3.2" fill="#D9B48F"/>
  <circle cx="24" cy="27" r="16" fill="#B5885F"/>
  <ellipse cx="24" cy="32" rx="8" ry="6.5" fill="#E9D2B6"/>
  <circle cx="17.5" cy="24" r="2.2" fill="{EYE}"/><circle cx="30.5" cy="24" r="2.2" fill="{EYE}"/>
  <ellipse cx="24" cy="29.5" rx="3" ry="2.1" fill="{EYE}"/>
  <path d="M24 31.5v2M21.5 34c1.4 1.2 3.6 1.2 5 0" stroke="{EYE}" stroke-width="1.6" fill="none" stroke-linecap="round"/>
  <circle cx="13.5" cy="30" r="2.2" fill="#F5B8B8" opacity=".7"/><circle cx="34.5" cy="30" r="2.2" fill="#F5B8B8" opacity=".7"/>''')
avatar("av-rabbit", f'''
  <ellipse cx="17" cy="11" rx="4.5" ry="10" fill="#F4F0EB" transform="rotate(-10 17 11)"/>
  <ellipse cx="31" cy="11" rx="4.5" ry="10" fill="#F4F0EB" transform="rotate(10 31 11)"/>
  <ellipse cx="17" cy="11.5" rx="2.2" ry="7" fill="#F6C9CF" transform="rotate(-10 17 11)"/>
  <ellipse cx="31" cy="11.5" rx="2.2" ry="7" fill="#F6C9CF" transform="rotate(10 31 11)"/>
  <ellipse cx="24" cy="30" rx="15" ry="13" fill="#FBF9F6" stroke="#E7E1DA" stroke-width="1.2"/>
  <circle cx="18.5" cy="28" r="2.2" fill="{EYE}"/><circle cx="29.5" cy="28" r="2.2" fill="{EYE}"/>
  <path d="M22.6 32h2.8L24 33.6z" fill="#F08A93"/>
  <path d="M24 33.6v1.6M24 35.2c-1 1.2-2.6 1.2-3.4.4M24 35.2c1 1.2 2.6 1.2 3.4.4" stroke="{EYE}" stroke-width="1.4" fill="none" stroke-linecap="round"/>
  <circle cx="14" cy="33" r="2.2" fill="#F5B8B8" opacity=".8"/><circle cx="34" cy="33" r="2.2" fill="#F5B8B8" opacity=".8"/>''')
avatar("av-hamster", f'''
  <circle cx="12" cy="14" r="5" fill="#E2B57A"/><circle cx="36" cy="14" r="5" fill="#E2B57A"/>
  <circle cx="12" cy="14" r="2.6" fill="#F6C9CF"/><circle cx="36" cy="14" r="2.6" fill="#F6C9CF"/>
  <ellipse cx="24" cy="28" rx="17" ry="15" fill="#F3CF98"/>
  <path d="M24 43c-8 0-14-4-15-10 3-3 7-2 9 0 2-2 4-2 6-2s4 0 6 2c2-2 6-3 9 0-1 6-7 10-15 10z" fill="#FFF8EE"/>
  <circle cx="17.5" cy="25" r="2.2" fill="{EYE}"/><circle cx="30.5" cy="25" r="2.2" fill="{EYE}"/>
  <ellipse cx="24" cy="30" rx="2" ry="1.5" fill="#F08A93"/>
  <path d="M24 31.5v1.5M22 34.5c1 .8 3 .8 4 0" stroke="{EYE}" stroke-width="1.4" fill="none" stroke-linecap="round"/>
  <circle cx="12.5" cy="31" r="3" fill="#F5B8B8" opacity=".75"/><circle cx="35.5" cy="31" r="3" fill="#F5B8B8" opacity=".75"/>''')


# 아이콘별 기본 색 (a 메인 · b 연한 면 · d 진한 선). 초록 일색을 피하려고 아이콘마다 색을 입힌다.
# CSS 변수(--ic-a/b/d)의 기본값만 바꾸므로, 초록 칩 위 흰색 반전 같은 기존 덮어쓰기는 그대로 동작한다.
PINK = ("#EE6C8F", "#FFD6E0", "#C24668")
BROWN = ("#A8744F", "#EBD7C6", "#7C5233")
ORANGE = ("#F07B2E", "#FFD9BD", "#C65A14")
PURPLE = ("#6D5BE8", "#D9D3FF", "#4B3CC0")
AMBER = ("#E0A000", "#FBE6A5", "#A67A00")
GREEN = ("#287D62", "#CBEBDC", "#1F6A52")
YELLOW = ("#F2B705", "#FFF0A8", "#B88A00")
BLUE = ("#3182F6", "#CFE2FD", "#1F5FC4")
MAGENTA = ("#B455E0", "#EBD2F8", "#8A32B8")
RED = ("#F04452", "#FFD0D4", "#C42B38")
GRAY = ("#6B7684", "#DDE2E8", "#4E5968")
PALETTE = {
    "cat-meal": PINK, "cat-cafe": BROWN, "cat-sports": ORANGE, "cat-game": PURPLE, "cat-drink": AMBER,
    "cat-walk": GREEN, "cat-taxi": YELLOW, "cat-study": BLUE, "cat-karaoke": MAGENTA, "cat-board": RED, "cat-etc": GRAY,
    "food-rice": PINK, "food-curry": AMBER, "food-pasta": ORANGE, "food-soup": RED, "food-noodle": AMBER,
    "food-sandwich": BROWN, "food-chicken": ORANGE, "food-coffee": BROWN, "food-tteok": RED, "food-gimbap": GREEN,
    "food-pizza": ORANGE, "food-sushi": PINK, "food-spicy": RED, "food-cutlet": AMBER, "food-dish": BLUE,
    "rw-boost": ORANGE, "rw-extra": BLUE, "rw-temp": RED, "rw-ticket": PURPLE, "rw-rocket": BLUE, "rw-gift": RED,
    "pl-roulette": ORANGE, "pl-balance": BLUE, "pl-stamp": RED,
    "il-meetup": ORANGE, "il-search": BLUE, "il-bell": AMBER, "il-review": PINK, "il-done": GREEN,
    "il-offline": GRAY, "il-chat": BLUE,
}


def colored(name, body):
    a, b, d = PALETTE.get(name, ("#287D62", "#DDF0E7", "#1F6A52"))
    return body.replace(A, f"var(--ic-a,{a})").replace(B, f"var(--ic-b,{b})").replace(D, f"var(--ic-d,{d})")


def build():
    js_icons = {k: {"vb": v["vb"], "body": colored(k, v["body"])} for k, v in ICONS.items()}
    js = f"""// 울대모 전용 SVG 아이콘 (자동 생성 파일 · 직접 고치지 말고 scripts/build_icons.py를 수정 후 다시 실행)
const UICONS = {json.dumps(js_icons, ensure_ascii=False, separators=(",", ":"))};

// 아바타 이모지 → SVG 이름 (가입 시 고르는 6종)
const UAVATAR_MAP = {{"🐶":"av-dog","🐱":"av-cat","🦊":"av-fox","🐻":"av-bear","🐰":"av-rabbit","🐹":"av-hamster"}};

// 카테고리 이름 → 아이콘
const UCAT_ICON = {{"밥약":"cat-meal","카공":"cat-cafe","운동":"cat-sports","게임":"cat-game","술/번개":"cat-drink","산책":"cat-walk","택시/카풀":"cat-taxi","스터디":"cat-study","코노/노래방":"cat-karaoke","보드게임":"cat-board","기타":"cat-etc"}};

function uIcon(name, size, cls) {{
  const ic = UICONS[name];
  if (!ic) return "";
  const s = size || 24;
  const label = cls && cls.indexOf("u-ic-labelled") >= 0;
  return '<svg class="u-ic ' + (cls || "") + '" width="' + s + '" height="' + s + '" viewBox="0 0 ' + ic.vb + ' ' + ic.vb + '" fill="none" xmlns="http://www.w3.org/2000/svg"' + (label ? '' : ' aria-hidden="true" focusable="false"') + '>' + ic.body + '</svg>';
}}

function uCatIconName(catStr) {{
  const s = String(catStr || "").replace(/^[^\\w가-힣]+/, "").trim();
  if (UCAT_ICON[s]) return UCAT_ICON[s];
  for (const k in UCAT_ICON) {{ if (s.indexOf(k) >= 0 || k.indexOf(s) >= 0 && s) return UCAT_ICON[k]; }}
  return "cat-etc";
}}

function uCatIcon(catStr, size) {{ return uIcon(uCatIconName(catStr), size || 18, "u-ic-cat"); }}

function uAvatarName(av) {{
  const e = String(av || "").trim().split(" ")[0];
  return UAVATAR_MAP[e] || null;
}}

// 화면 어디에 있든 아바타 이모지(🐶🐱🦊🐻🐰🐹)만 SVG 아바타로 바꿉니다. 입력칸·선택 상자 안은 건드리지 않습니다.
(function () {{
  const keys = Object.keys(UAVATAR_MAP);
  const re = new RegExp("(" + keys.join("|") + ")", "u");
  const SKIP = {{ SCRIPT: 1, STYLE: 1, TEXTAREA: 1, OPTION: 1, SELECT: 1, INPUT: 1, TITLE: 1, NOSCRIPT: 1 }};
  function swapIn(root) {{
    if (!root || !document.createTreeWalker) return;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {{
      acceptNode(n) {{
        const p = n.parentNode;
        if (!p || p.nodeType !== 1 || SKIP[p.nodeName] || p.namespaceURI !== "http://www.w3.org/1999/xhtml") return NodeFilter.FILTER_REJECT;
        if (p.isContentEditable || (p.closest && p.closest("[data-no-svg-avatar]"))) return NodeFilter.FILTER_REJECT;
        return re.test(n.nodeValue) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT;
      }}
    }});
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    nodes.forEach(n => {{
      const parts = n.nodeValue.split(re);
      if (parts.length < 2) return;
      const frag = document.createDocumentFragment();
      parts.forEach(part => {{
        if (!part) return;
        if (UAVATAR_MAP[part]) {{
          const span = document.createElement("span");
          span.className = "u-av";
          span.setAttribute("role", "img");
          span.setAttribute("aria-label", "프로필 동물");
          span.innerHTML = uIcon(UAVATAR_MAP[part], 48, "u-av-svg");
          frag.appendChild(span);
        }} else {{
          frag.appendChild(document.createTextNode(part));
        }}
      }});
      n.parentNode.replaceChild(frag, n);
    }});
  }}
  let queued = false;
  function schedule() {{
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => {{ queued = false; swapIn(document.body); }});
  }}
  function start() {{
    swapIn(document.body);
    try {{ new MutationObserver(schedule).observe(document.body, {{ childList: true, subtree: true, characterData: true }}); }} catch (e) {{}}
  }}
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
  window.uSwapAvatars = swapIn;
}})();
"""
    with open(os.path.join(ROOT, "js", "icons.js"), "w", encoding="utf-8", newline="\n") as f:
        f.write(js)

    out = os.path.join(ROOT, "assets", "svg")
    for name, v in ICONS.items():
        body = re.sub(r"var\(--ic-[a-z],(#[0-9A-Fa-f]{6})\)", r"\1", colored(name, v["body"]))
        body = body.replace(W, "#FFFFFF")
        folder = os.path.join(out, v["group"])
        os.makedirs(folder, exist_ok=True)
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{v["vb"]}" height="{v["vb"]}" viewBox="0 0 {v["vb"]} {v["vb"]}" fill="none">{body}</svg>\n'
        with open(os.path.join(folder, f"{name}.svg"), "w", encoding="utf-8", newline="\n") as f:
            f.write(svg)

    # 한눈에 보는 미리보기
    groups = {}
    for name, v in ICONS.items():
        groups.setdefault(v["group"], []).append(name)
    cells = []
    for g, names in groups.items():
        cells.append(f'<h2>{g} ({len(names)})</h2><div class="grid">')
        for n in names:
            cells.append(f'<figure><img src="{g}/{n}.svg" alt="{n}"><figcaption>{n}</figcaption></figure>')
        cells.append("</div>")
    html = ("<!doctype html><meta charset='utf-8'><title>울대모 아이콘</title>"
            "<style>body{font-family:system-ui,sans-serif;background:#F7F9F8;color:#191F28;margin:24px}"
            ".grid{display:flex;flex-wrap:wrap;gap:12px}figure{margin:0;width:112px;background:#fff;border-radius:16px;padding:12px;text-align:center}"
            "img{width:64px;height:64px}figcaption{font-size:11px;color:#6B7684;margin-top:6px}</style>"
            "<h1>울대모 전용 SVG</h1>" + "".join(cells))
    with open(os.path.join(out, "preview.html"), "w", encoding="utf-8", newline="\n") as f:
        f.write(html)
    print(f"icons: {len(ICONS)} -> js/icons.js, assets/svg/")


if __name__ == "__main__":
    build()
