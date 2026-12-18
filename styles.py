"""강아지 쇼츠 겉모습 스타일 6종 (12/18 사장님: 영상들이 너무 비슷해 보이지 않게 글꼴 · 자막 · 색감 · 효과를 다르게).
영상마다 하나를 고르고 최근 3편에 쓴 스타일은 피함. 강제로 고르려면 환경변수 SHORTS_STYLE=<키>.
ASS 색은 &HAABBGGRR (AA=투명도 00 불투명). 글꼴은 전부 fonts/ 의 OFL 무료 글꼴."""
import json
import os
import random

from settings import BASE

# 효과음 (전부 ffmpeg 합성음이라 저작권 걱정 없음)
SFX = {
    "whoosh": ("anoisesrc=d=0.42:c=pink:a=0.5:r=44100,highpass=f=500,lowpass=f=6000,"
               "afade=t=in:d=0.22:curve=exp,afade=t=out:st=0.22:d=0.2,volume=0.30"),
    "soft_swish": ("anoisesrc=d=0.5:c=brown:a=0.5:r=44100,highpass=f=300,lowpass=f=2500,"
                   "afade=t=in:d=0.25,afade=t=out:st=0.25:d=0.25,volume=0.22"),
    "pop": "aevalsrc='0.45*sin(2*PI*(420+2600*t)*t)*exp(-28*t)':s=44100:d=0.16",
    "boing": "aevalsrc='0.38*sin(2*PI*(760-520*t)*t)*exp(-8*t)':s=44100:d=0.35",
    "tick": ("anoisesrc=d=0.12:c=white:a=0.5:r=44100,highpass=f=2500,"
             "afade=t=out:st=0.02:d=0.1,volume=0.35"),
    "chime": "aevalsrc='0.22*sin(2*PI*1046*t)*exp(-5*t)+0.16*sin(2*PI*1568*t)*exp(-6*t)':s=44100:d=0.9",
    "boom": "aevalsrc='0.5*sin(2*PI*(110-60*t)*t)*exp(-6*t)':s=44100:d=0.5",
}

# 자막 등장 효과 ({y} = 자막 세로 위치)
CAP_ANIM = {
    "pop": "\\pos(540,{y})\\fad(60,40)\\fscx82\\fscy82\\t(0,140,\\fscx100\\fscy100)",
    "stamp": "\\pos(540,{y})\\fad(0,40)\\fscx140\\fscy140\\t(0,110,\\fscx100\\fscy100)",
    "bounce": "\\pos(540,{y})\\fad(40,40)\\fscx55\\fscy55\\t(0,130,\\fscx116\\fscy116)\\t(130,230,\\fscx100\\fscy100)",
    "slide": "\\move(540,{y2},540,{y},0,160)\\fad(120,60)",
    "soft": "\\move(540,{y2},540,{y},0,320)\\fad(240,120)",
}

STYLES = {
    # 1. 지금까지의 기본: 금색 단어 하이라이트 · 따뜻한 영화 톤 · 매끄러운 전환 + 휙
    "cinema_gold": dict(
        name="시네마 골드", font="Pretendard-ExtraBold.otf", font_name="Pretendard ExtraBold",
        cap=dict(size=100, hi="&H0055D7FF", base="&H00FFFFFF", line="&H00000000", back="&HA0000000",
                 bs=1, outline=8, shadow=5, y=1080, anim="pop", chars=11, words=3),
        title=dict(size=70, color="&H00FFFFFF", line="&H64000000", bs=1, outline=3, accent="&H0055D7FF", shade=True,
                   pop=True),
        look=("eq=brightness=0.01:saturation=1.12:contrast=1.06,curves=all='0/0.02 0.25/0.21 0.5/0.5 0.75/0.79 1/0.98',"
              "colorbalance=rs=-0.03:bs=0.04:rh=0.04:bh=-0.03,unsharp=5:5:0.45:5:5:0,vignette=PI/6"),
        transitions=["smoothleft", "fade", "smoothup", "zoomin", "smoothright"], xfade=0.35,
        cut_sfx="whoosh", title_sfx="pop", punch=1.08),
    # 2. 팝 스티커: 굵은 블랙한산스 · 두꺼운 검은 테두리 + 그림자 · 쨍한 색 · 쾅 찍히는 자막 · 빠른 밀기 + 뽁
    "pop_sticker": dict(
        name="팝 스티커", font="BlackHanSans-Regular.ttf", font_name="Black Han Sans",
        cap=dict(size=112, hi="&H0000E5FF", base="&H00FFFFFF", line="&H00000000", back="&H00000000",
                 bs=1, outline=11, shadow=9, y=1150, anim="stamp", chars=9, words=2),
        title=dict(size=78, color="&H00FFFFFF", line="&H00000000", bs=1, outline=7, accent="&H0000E5FF", shade=False,
                   pop=True),
        look="eq=brightness=0.03:saturation=1.32:contrast=1.10,unsharp=5:5:0.6:5:5:0",
        transitions=["slideup", "zoomin", "slideleft", "slidedown", "slideright"], xfade=0.22,
        cut_sfx="pop", title_sfx="boom", punch=1.12),
    # 3. 말랑 파스텔: 주아체 · 흰 글자 + 분홍 테두리 · 통통 튀는 자막 · 파스텔 톤 · 동그랗게 열리는 전환 + 뿅
    "pastel_jelly": dict(
        name="말랑 파스텔", font="Jua-Regular.ttf", font_name="Jua",
        cap=dict(size=108, hi="&H0080F0FF", base="&H00FFFFFF", line="&H00B469FF", back="&H60B469FF",
                 bs=1, outline=9, shadow=3, y=1120, anim="bounce", chars=9, words=3),
        title=dict(size=76, color="&H00FFFFFF", line="&H00B469FF", bs=1, outline=6, accent="&H00B469FF", shade=False,
                   pop=True),
        look=("eq=brightness=0.05:saturation=0.95:contrast=0.94,curves=all='0/0.08 0.5/0.55 1/0.97',"
              "colorbalance=rs=0.04:bs=0.03:rh=0.03,unsharp=5:5:0.3:5:5:0"),
        transitions=["circleopen", "fade", "radial", "circleclose"], xfade=0.4,
        cut_sfx="boing", title_sfx="pop", punch=1.08),
    # 4. 정보 카드: 도현체 · 반투명 검은 상자 안 자막 · 청록 하이라이트 · 제목 띠 · 깔끔한 톤 · 옆으로 넘기기 + 틱
    "info_card": dict(
        name="정보 카드", font="DoHyeon-Regular.ttf", font_name="Do Hyeon",
        cap=dict(size=96, hi="&H00FFE14D", base="&H00FFFFFF", line="&H50141414", back="&H00000000",
                 bs=3, outline=16, shadow=0, y=1360, anim="slide", chars=12, words=3),
        title=dict(size=66, color="&H00FFFFFF", line="&H00A08C1A", bs=3, outline=18, accent="&H00FFE14D", shade=False,
                   pop=False),
        look="eq=brightness=0.02:saturation=1.05:contrast=1.04,colorbalance=bs=0.03:bh=0.02,unsharp=5:5:0.55:5:5:0",
        transitions=["slideleft", "slideleft", "wipeleft"], xfade=0.3,
        cut_sfx="tick", title_sfx="tick", punch=1.06),
    # 5. 손글씨 일기: 개구체 · 크림색 글씨 + 갈색 테두리 · 살며시 떠오르는 자막 · 따뜻한 필름 톤 · 디졸브 + 사락
    "handwritten_diary": dict(
        name="손글씨 일기", font="Gaegu-Bold.ttf", font_name="Gaegu",
        cap=dict(size=118, hi="&H004FA8FF", base="&H00E0F4FF", line="&H00203A5A", back="&H80000000",
                 bs=1, outline=6, shadow=4, y=1100, anim="soft", chars=11, words=3),
        title=dict(size=84, color="&H00E0F4FF", line="&H00203A5A", bs=1, outline=5, accent="&H004FA8FF", shade=True,
                   pop=False),
        look=("eq=brightness=0.02:saturation=0.9:contrast=0.97,curves=all='0/0.06 0.5/0.52 1/0.95',"
              "colorbalance=rs=0.06:gs=0.02:bs=-0.05:rm=0.04:bm=-0.04,vignette=PI/5"),
        transitions=["dissolve", "fade", "dissolve"], xfade=0.5,
        cut_sfx="soft_swish", title_sfx="chime", punch=0),
    # 6. 감성 시네마: 고운바탕(명조) · 작고 단정한 아래쪽 자막 · 위아래 검은 띠 · 틸 & 오렌지 톤 · 천천히 어둡게 넘김
    "mood_cinema": dict(
        name="감성 시네마", font="GowunBatang-Bold.ttf", font_name="Gowun Batang",
        cap=dict(size=78, hi="&H00A8DCF5", base="&H00FFFFFF", line="&H00000000", back="&H90000000",
                 bs=1, outline=3, shadow=3, y=1560, anim="soft", chars=14, words=4),
        title=dict(size=64, color="&H00FFFFFF", line="&H00000000", bs=1, outline=2, accent="&H00A8DCF5", shade=False,
                   pop=False),
        look=("eq=saturation=0.85:contrast=1.08,colorbalance=rs=-0.06:gs=-0.01:bs=0.07:rh=0.07:gh=0.02:bh=-0.06,"
              "curves=all='0/0.03 0.5/0.48 1/0.96',vignette=PI/4.5"),
        letterbox=170, transitions=["fadeblack", "fade"], xfade=0.6,
        cut_sfx="soft_swish", title_sfx="chime", punch=0),
}
DEFAULT = "cinema_gold"
RECENT = 3  # 최근 이만큼의 영상에 쓴 스타일은 피함


def pick_style() -> str:
    forced = os.environ.get("SHORTS_STYLE", "")
    if forced in STYLES:
        return forced
    try:
        history = json.loads((BASE / "history.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        history = []
    recent = {h.get("style") for h in history[-RECENT:]}
    return random.choice([k for k in STYLES if k not in recent] or list(STYLES))
