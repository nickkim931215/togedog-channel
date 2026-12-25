"""투게독 채널 완전 자동: 주제 선정 → 대본 → 영상 → 예약 업로드 → 기록. (GitHub Actions)
캄모니(youtube-auto) 코드를 복사해 고친 것 — 캄모니와 저장소 · 비밀값 · 시각 모두 따로.

  python autopilot.py --schedule        # 예약 대기열 채우기 (06:30 / 12:30 / 21:00 KST) — 자동 실행은 이것
  python autopilot.py --plan            # 만들 회차 수만 출력
  python autopilot.py --no-upload       # 업로드 없이 1편 시험 제작
  python autopilot.py --category behavior --topic "..."   # 카테고리 · 주제 지정
"""
import argparse
import json
import os
import random
import re
import traceback
from datetime import datetime, timedelta, timezone

from office import report
from settings import BASE

KST = timezone(timedelta(hours=9))
CHANNEL = "투게독"
HISTORY = BASE / "history.json"
APP_URL = "https://togedog.app"
PROFILE = ("투게독(TogeDog) — 강아지에 대한 모든 것을 알려 주는 지식 쇼츠 채널. 견종의 역사 · 원래 하던 일 · 생김새의 이유, "
           "강아지 몸과 감각의 과학, 역사 속 강아지 이야기, 건강 · 훈련 상식을 정확하고 재미있게. 말투는 다정하고 친근한 존댓말. "
           "수의학적 진단·치료를 단정하지 않고, 위험한 음식 등 안전 정보는 정확하게. 정치·종교·자극적인 내용 금지.")

# 12/26 사장님: "당연한 이야기를 주제로 만들고 있다 — 강아지에 대한 모든 걸 알려 주는 채널이어야 한다.
#   견종 하나를 정해 특성 · 역사 등으로 늘려 나가면 주제가 훨씬 다양해진다" → 귀여운 공감 · 산책 팁 · 근거 없는 '속뜻' 중심을
#   견종 주간 시리즈 + 과학 · 역사 · 건강 · 훈련 지식 중심으로 개편. 모든 주제는 '처음 듣는 구체적인 사실' 하나가 중심.
ACCURACY = " 널리 확인된 사실만. 이름 · 연도 · 숫자는 확실할 때만 넣고 애매하면 빼기. 지어낸 일화 · 연구 금지."
# 카테고리: (설명, 대본 지시, 목소리 톤, 태그)
CATEGORIES = {
    "breed_deep": ("견종 집중 탐구 — 이번 주 견종 한 종류를 여러 각도로 깊게 (아래 '이번 견종 · 각도'를 따를 것)",
                   "첫 문장은 견종 이름과 그 각도의 가장 놀라운 사실을 바로 (예: '웰시코기는 원래 소 떼를 몰던 목양견이에요'), "
                   "중간은 그 사실의 이유 · 배경과 이어지는 구체적인 사실 2~3개, 마지막은 '이번 주는 OO 주간, 다음 이야기도 기대해 주세요'."
                   + ACCURACY,
                   "견종 다큐멘터리 해설자처럼 생생하고 다정하게",
                   ["견종", "강아지상식", "반려견"]),
    "science": ("강아지 몸과 감각의 과학 — 코 · 눈 · 귀 · 수염 · 발바닥 · 꼬리 · 체온 · 수면 · 소화 · 뇌의 구조와 연구로 밝혀진 사실",
                "첫 문장은 몸의 놀라운 사실 하나를 구체적으로 (예: '강아지 코 안에는 냄새만 맡는 통로가 따로 있어요'), "
                "중간은 그 구조가 왜 그런지 · 사람과 무엇이 다른지 2~3개, 마지막은 '처음 알았다면 좋아요!'." + ACCURACY,
                "신기한 비밀을 알려 주듯 생생하고 리듬감 있게",
                ["강아지상식", "강아지과학", "반려견"]),
    "history": ("강아지 역사 · 문화 — 늑대에서 개가 된 과정, 고대 견종, 역사 속 유명한 개, 나라마다 다른 개 문화, 일하는 개(안내견 · 구조견 · 탐지견 · 썰매견)의 역사",
                "첫 문장은 이야기의 가장 놀라운 장면이나 사실로 바로 시작, 중간은 실제 있었던 일 · 배경 2~3개, "
                "마지막은 그 이야기가 오늘의 강아지와 이어지는 한 문장." + ACCURACY,
                "옛날이야기를 들려주듯 몰입감 있게",
                ["강아지역사", "강아지상식", "반려견"]),
    "health": ("건강 · 관리 상식 — 보호자가 잘못 알고 있는 관리법, 먹으면 위험한 음식, 치아 · 피부 · 체중 · 예방접종 · 노령견 관리, 병원에 가야 할 신호",
               "첫 문장은 보호자가 흔히 잘못 아는 것이나 꼭 알아야 할 사실 하나, 중간은 이유와 바로 써먹는 방법 2~3개, "
               "마지막은 '걱정되면 꼭 동물병원에 물어보세요'처럼 안전하게. 진단 · 약 용량 단정 금지." + ACCURACY,
               "믿음직한 수의 상식 선생님처럼 차분하고 다정하게",
               ["강아지건강", "반려견관리", "반려견"]),
    "training": ("훈련 · 교육의 과학 — 강아지가 배우는 원리, 사회화 시기, 문제 행동이 생기는 진짜 원인과 해결, 보호자가 흔히 하는 훈련 실수",
                 "첫 문장은 보호자가 흔히 하는 실수나 의외의 원리 하나, 중간은 왜 그런지(학습 원리)와 바로 해 볼 방법 2~3개, "
                 "마지막은 '오늘 한 번 해 보세요'." + ACCURACY,
                 "든든한 훈련사처럼 쉽고 친근하게",
                 ["강아지훈련", "반려견교육", "반려견"]),
    "behavior": ("행동의 과학 — 연구 · 동물행동학으로 설명되는 강아지 행동 (늑대 시절 습성, 몸짓 언어, 의사소통)",
                 "첫 문장은 그 행동 장면을 구체적으로, 중간은 행동학적 이유(조상의 습성 · 몸짓 언어의 의미) 2~3가지, "
                 "마지막은 '우리 아이는 어떤지 댓글로!'. 귀엽다는 감상 · 근거 없는 추측 금지." + ACCURACY,
                 "다정하지만 정확하게, 알려 주는 말투로",
                 ["강아지행동", "강아지심리", "반려견"]),
    # 12/26 사장님: "견주들의 공감과 궁금증을 자극할 만한 내용으로" — 공감으로 시작하되 답은 진짜 정보
    "owner_q": ("견주들이 진짜 궁금해하는 질문 — 키우면서 한 번쯤 '왜 그러지?' 하고 검색해 본 것 (견종마다 다른 버릇 · 몸 · 습관 포함), 답은 확인된 정보로",
                "첫 문장은 견주라면 무릎을 칠 구체적인 장면 · 질문, 중간은 그 답(행동학 · 몸의 구조 · 견종 특성 등 확인된 이유) 2~3개와 "
                "집에서 해 볼 수 있는 것 하나, 마지막은 '우리 집은 어떤지 댓글로!'. 귀엽다는 감상만 늘어놓기 · 근거 없는 추측 금지." + ACCURACY,
                "견주 친구에게 '나도 그거 궁금했어!' 하며 알려 주듯 생생하고 다정하게",
                ["견주공감", "강아지상식", "반려견"]),
    "quiz": ("강아지 상식 퀴즈 — 보호자도 헷갈리는 사실 하나를 퀴즈로 (예: 강아지가 볼 수 있는 색은? · 강아지 코 지문은 다 다를까? · 세계에서 가장 오래된 견종은?)",
             "이 영상은 퀴즈 형식: 첫 문장은 질문 하나를 또렷하게, "
             "둘째 문장은 '3초 드릴게요!'처럼 두세 단어로 아주 짧게 생각할 틈 (길게 끌면 이 구간에서 시청자가 떠남), 그다음 정답을 한 문장으로 시원하게 공개, "
             "이어서 이유 · 덧붙일 신기한 사실 1~2개, 마지막은 '맞히셨나요? 댓글로 정답 인증!'. "
             "애매한 건 문제로 내지 말 것. 제목은 질문형으로." + ACCURACY,
             "퀴즈 진행자처럼 밝고 궁금하게, 정답에서 신나게",
             ["강아지퀴즈", "강아지상식", "반려견"]),
}
_W = {"breed_deep": 4, "owner_q": 3, "science": 2, "history": 1, "health": 2, "training": 1, "behavior": 1, "quiz": 1}
SLOTS = {
    "morning": ("아침 6시 반. 일어나서 아침 산책 나가기 전의 보호자들", _W),
    "noon": ("점심 12시 반. 점심시간에 잠깐 쉬며 보는 보호자 · 직장인들", _W),
    "evening": ("저녁 6시. 퇴근길 · 저녁 산책 전에 가볍게 보는 사람들", _W),
    "night": ("밤 9시. 저녁 산책 뒤 강아지와 쉬는 보호자들", _W),
}
LABELS = {"breed_deep": "견종 탐구", "science": "강아지 과학", "history": "강아지 역사", "health": "건강 상식",
          "training": "훈련 상식", "behavior": "행동의 과학", "quiz": "댕댕이 퀴즈", "owner_q": "견주 궁금증",
          # 예전 카테고리 (history.json 기록용)
          "breed": "견종 상식", "walk_tips": "산책 꿀팁", "cute": "댕댕이 공감", "trivia": "강아지 잡학"}

# 견종 주간 — 한 주(월~일)에 견종 하나, 그 주 견종 탐구 영상은 아래 각도를 겹치지 않게 하나씩
# 이름은 stock_video.BREEDS 의 키와 같게 (그래야 배경에 그 견종만 나옴)
WEEKLY_BREEDS = ["웰시코기", "진돗개", "골든리트리버", "시바견", "푸들", "보더콜리", "말티즈", "시베리안허스키", "비숑프리제",
                 "닥스훈트", "포메라니안", "비글", "사모예드", "치와와", "래브라도리트리버", "프렌치불독", "시츄", "슈나우저",
                 "요크셔테리어", "퍼그", "잭러셀", "달마시안", "그레이하운드", "말라뮤트", "파피용"]
BREED_ANGLES = ["기원과 탄생 역사 (어느 나라 · 어떤 목적으로 만들어졌나)", "원래 하던 일과 그 일이 지금 성격에 남긴 흔적",
                "이름의 유래", "생김새의 이유 (털 · 귀 · 꼬리 · 다리 · 체형이 왜 그렇게 생겼나)", "성격과 기질의 진짜 모습",
                "잘 생기는 건강 문제와 미리 챙길 점", "털 관리와 털 빠짐의 진실", "필요한 운동량 · 놀이 방법",
                "이 견종이 잘 맞는 사람 · 안 맞는 사람", "흔한 오해와 진실", "역사 속 · 유명한 이 견종 강아지",
                "지능 · 훈련할 때 알아둘 점", "크기 · 수명 · 숫자로 보는 이 견종", "비슷한 견종과 다른 점",
                "이 견종 보호자만 아는 특징"]


# 첫 대사 방식 — 12/26 사장님: "영상 시작 대사가 다 비슷하다 ('~만 몰랐다고요~?' 같은 것). 다양하고 재미있게"
# 영상마다 최근 4편과 다른 방식을 하나 골라 대본에 지시 (퀴즈는 질문 형식이라 제외)
HOOKS = {
    "fact": "가장 놀라운 사실을 단정형 한 문장으로 바로 던지기 (예: '웰시코기는 원래 소 떼를 몰던 개예요.')",
    "number": "구체적인 숫자로 시작 (예: '사람보다 냄새를 1만 배 넘게 잘 맡아요.') — 확실한 숫자만",
    "scene": "견주가 바로 떠올릴 장면을 현재형으로 생생하게 묘사 (예: '새벽 다섯 시, 침대 옆에서 들리는 한숨 소리.')",
    "myth": "흔한 오해를 먼저 말하고 바로 뒤집기 (예: '강아지는 흑백으로 본다? 사실이 아니에요.')",
    "story": "옛날이야기처럼 시간 · 장소로 시작 (예: '1800년대 영국의 한 탄광 마을.')",
    "versus": "두 가지를 맞붙이기 (예: '시바견과 진돗개, 진짜 차이는 꼬리에 있어요.')",
    "confess": "견주 입장의 솔직한 한마디로 시작 (예: '솔직히 우리 집 개가 천재인 줄 알았어요.')",
    "command": "짧은 지시로 시작 (예: '지금 강아지 발바닥 냄새 한번 맡아 보세요.')",
    "question": "답이 궁금해지는 구체적인 질문 하나 (예: '강아지는 왜 잠들기 전에 빙글빙글 돌까요?')",
}
BANNED_OPENERS = ("'~만 몰랐다고요?' · '알고 계셨나요?' · '혹시 ~ 본 적 있나요?' · '~하는 이유, 알려 드릴게요' · "
                  "'오늘은 ~' · '여러분' 같은 뻔한 시작")


# 영상 짜임 — 첫 대사만 바꿔서는 다 비슷해 보여서, 구성 자체를 영상마다 바꿈 (최근 4편과 안 겹치게, 퀴즈 카테고리는 제외)
FORMATS = {
    "deep": "한 가지 사실을 깊게 파고드는 설명형",
    "myth": "오해와 진실 — 많은 보호자가 믿는 말 하나를 검증해 뒤집기",
    "top3": "TOP3 — 같은 주제로 3가지를 3위부터 1위까지 짧고 빠르게",
    "versus": "A vs B 대결 — 두 견종 · 두 방법 · 사람 vs 강아지를 맞붙여 비교",
    "pov": "강아지 1인칭 시점 — 강아지가 직접 말하듯 (예: '나는 웰시코기. 내 원래 직업은요…'), 내용은 확인된 사실만",
    "numbers": "숫자로 보기 — 확실한 숫자 3~4개로 풀어 가기",
    "story": "실화 한 편 — 실제 있었던 일을 짧은 이야기로 (지어낸 일화 금지)",
    "checklist": "체크리스트 — '해당되면 손가락 하나씩 접어 보세요' 하고 3~4개 짚기",
    "whatif": "만약에 — '사람이 강아지 코를 가졌다면?' 같은 상상 질문을 사실로 풀기",
}


def pick_format(history: list[dict]) -> str:
    recent = {h.get("format") for h in history[-4:]}
    return random.choice([k for k in FORMATS if k not in recent] or list(FORMATS))


def pick_hook(history: list[dict]) -> str:
    recent = {h.get("hook") for h in history[-4:]}
    return random.choice([k for k in HOOKS if k not in recent] or list(HOOKS))


def weekly_breed(at: datetime) -> str:
    y, w, _ = at.isocalendar()
    return WEEKLY_BREEDS[(y * 53 + w) % len(WEEKLY_BREEDS)]


def pick_breed_angle(breed: str, history: list[dict]) -> str:
    done = {h.get("angle") for h in history if h.get("breed") == breed}
    left = [a for a in BREED_ANGLES if a not in done]
    return random.choice(left or BREED_ANGLES)


BASE_TAGS = ["Shorts", "투게독", "강아지"]
# 유튜브 예약 공개 시각 (KST) — 사장님 11/09 결정 06:30 / 18:00 / 21:00, 11/19 점심 12:30 추가 (하루 4편)
# → 12/22 하루 3편: 18시 칸 폐지 (그 칸의 플레이 영상 조회수 중앙값 42회 vs 강아지 영상 약 1,000회)
PUBLISH_TIMES = {"morning": (6, 30), "noon": (12, 30), "night": (21, 0)}
# 투게독 플레이 영상 (원래 18시 칸 이틀에 한 번) — 12/22 사장님 결정으로 중단. 다시 켜려면 True + 18시 칸 복구
PLAY_READY = False
HORIZON = timedelta(hours=26)    # 이 시간 안에 공개될 회차만 미리 만듦
LEAD = timedelta(minutes=25)     # 1편 제작·업로드 여유
SCENE_RULE = ("\n배경 영상 검색어(scenes)는 모두 강아지 장면으로: 첫 단어는 반드시 dog "
              "(예: \"dog running park\", \"dog tilting head indoor\", \"dog walking leash street\", \"dog sleeping sofa\"). "
              "특정 견종이면 두 번째 단어에 견종 영어 이름 (예: \"dog corgi grass\"). 고양이 · 사람 얼굴 클로즈업 금지.")


def is_play_slot(slot: str, at: datetime) -> bool:
    return slot == "evening" and at.date().toordinal() % 2 == 0


def pick_category(slot: str, history: list[dict]) -> str:
    """시간대 비중대로 랜덤, 단 직전 영상과 같은 카테고리는 피함."""
    weights = dict(SLOTS[slot][1])
    last = history[-1].get("category") if history else None
    if last in weights and len(weights) > 1:
        weights.pop(last)
    return random.choices(list(weights), weights=list(weights.values()))[0]


def current_slot(now: datetime) -> str:
    if 4 <= now.hour < 11:
        return "morning"
    if 11 <= now.hour < 15:
        return "noon"
    return "evening" if 15 <= now.hour < 19 else "night"


def load_history() -> list[dict]:
    return json.loads(HISTORY.read_text(encoding="utf-8")) if HISTORY.exists() else []


def pending_slots(now: datetime, history: list[dict]) -> list[tuple[str, datetime]]:
    """앞으로 HORIZON 안에 공개될 회차 중 아직 예약 업로드 안 된 것 (공개 시각 순)."""
    done = {h["publish_at"] for h in history if h.get("publish_at") and h.get("video_id")}
    todo = []
    for day in range(3):
        d = (now + timedelta(days=day)).date()
        for slot, (hh, mm) in PUBLISH_TIMES.items():
            at = datetime(d.year, d.month, d.day, hh, mm, tzinfo=KST)
            if at - now <= HORIZON and at.isoformat() not in done:
                todo.append((slot, at))
    todo.sort(key=lambda x: x[1])
    return [(slot, at) for i, (slot, at) in enumerate(todo) if at - now > LEAD * (i + 1)]


_TOP: list[str] | None = None


def top_titles(history: list[dict], n: int = 8) -> list[str]:
    """최근 공개 영상 중 조회수 상위 n개 제목 — 주제 고를 때 '이런 방향' 참고용 (한 번 실행에 한 번만 조회).
    못 가져오면 빈 목록 (제작은 그대로 진행)."""
    global _TOP
    if _TOP is not None:
        return _TOP
    _TOP = []
    try:
        from googleapiclient.discovery import build
        from youtube_uploader import get_credentials
        vids = [h for h in history[-150:] if h.get("video_id") and h.get("category") != "play"]
        yt = build("youtube", "v3", credentials=get_credentials(CHANNEL))
        views = {}
        ids = [h["video_id"] for h in vids]
        for i in range(0, len(ids), 50):
            for it in yt.videos().list(part="statistics", id=",".join(ids[i:i + 50])).execute().get("items", []):
                views[it["id"]] = int(it["statistics"].get("viewCount", 0))
        vids = sorted((h for h in vids if views.get(h["video_id"])), key=lambda h: views[h["video_id"]], reverse=True)
        _TOP = [f"{h['title']} (조회수 {views[h['video_id']]:,})" for h in vids[:n]]
    except Exception as e:
        print(f"  (잘 된 영상 목록 못 가져옴 — 없이 진행: {str(e)[:120]})")
    return _TOP


def run_once(slot: str, topic: str | None, upload: bool, privacy: str, category: str | None = None,
             publish_at: datetime | None = None) -> dict:
    from script_writer import fact_check, pick_topic, write_script
    from shorts_maker import BGM_MOODS, make_shorts

    history = load_history()
    if publish_at and is_play_slot(slot, publish_at) and PLAY_READY:
        return run_play(slot, upload, privacy, publish_at, history)
    category = category or pick_category(slot, history)
    cat_desc, guide, tone, cat_tags = CATEGORIES[category]
    report("plan", f"이번 회차는 '{LABELS[category]}'로 갑니다!", "pd", stage="plan", slot=slot, category=category,
           label=LABELS[category], publish_at=publish_at.isoformat() if publish_at else None,
           topic=None, title=None, voice=None, progress=None)
    breed = angle = ""
    fmt = "" if category == "quiz" else pick_format(history)
    focus = f"이번 카테고리: {cat_desc}"
    if fmt:
        focus += f"\n이번 영상 짜임: {FORMATS[fmt]} (이 짜임에 잘 맞는 주제로)"
    if category == "breed_deep":
        breed = weekly_breed(publish_at or datetime.now(KST))
        angle = pick_breed_angle(breed, history)
        focus += (f"\n이번 견종: {breed} (주제와 제목에 '{breed}'라는 이름을 그대로 넣을 것, 다른 견종 이야기 금지)"
                  f"\n이번 각도: {angle}")
        print(f"  🐕 이번 주 견종: {breed} · 각도: {angle}")
    if not topic:
        report("plan", "주제 회의 시작! 지난 영상이랑 안 겹치게 고를게요", "gemini")
        topic = pick_topic(PROFILE, f"{SLOTS[slot][0]}\n{focus}", [t for h in history for t in (h.get("topic"), h.get("title")) if t],
                           top_titles(history))
    report("plan", f"주제 확정: {topic}", "gemini", topic=topic)
    print(f"▶ [{slot}/{category}] 주제: {topic}")
    report("script", "대본 쓰기 시작합니다 ✍️", "gemini", stage="script")
    hook = "" if category == "quiz" or fmt == "pov" else pick_hook(history)
    opener = (f"\n(첫 문장 방식 — 카테고리 지침의 첫 문장 예시보다 우선: {HOOKS[hook]}. 예시 문장을 그대로 베끼지 말 것)" if hook else "")
    opener += f"\n(첫 문장 금지: {BANNED_OPENERS})"
    if fmt:
        opener += f"\n(영상 짜임: {FORMATS[fmt]})"
    last_titles = [h["title"] for h in history[-12:] if h.get("title")]
    opener += ("\n(제목: '반전 이유 · 비밀 · 진짜 속뜻 · 놀라운 · 충격' 같은 말 남발 금지. 최근 제목들과 다른 형식 · 말투로 — 최근 제목: "
               + " / ".join(last_titles) + ")")
    s = write_script(f"{topic}\n(채널 콘셉트: {PROFILE})\n(카테고리 지침: {guide}){opener}{SCENE_RULE}", seconds=30)
    s["sentences"] = fact_check(s["title"], s["sentences"])  # 12/26: 지어낸 일화 · 확인 안 된 숫자 거르기
    title, sentences = s["title"], s["sentences"]
    report("script", f"첫 문장은 \"{sentences[0]}\"", "gemini")
    report("script", f"제목 '{title}', 문장 {len(sentences)}개로 대본 확정!", "gemini", title=title)
    print(f"  제목: {title}\n" + "\n".join(f"  - {x}" for x in sentences) + "\n  장면: " + " / ".join(s.get("scenes") or []))

    now = datetime.now(KST)
    safe = re.sub(r'[\\/:*?"<>|\s]+', "_", title).strip("_")[:40]
    out = BASE / "output" / f"{now:%Y%m%d_%H%M}_{slot}_{safe}.mp4"
    out.parent.mkdir(exist_ok=True)
    make_shorts("\n".join(sentences), out, title=title, scenes=s.get("scenes"), tone=tone,
                label=f"TOGEDOG · {LABELS[category]}", bgm_mood=BGM_MOODS.get(category, ""))

    record = {"date": now.isoformat(timespec="minutes"), "slot": slot, "category": category, "topic": topic,
              "title": title, "file": out.name, "video_id": None}
    if hook:  # 다음 영상이 최근 4편과 다른 첫 대사 방식을 고르게
        record["hook"] = hook
    if fmt:
        record["format"] = fmt
    record["first"] = sentences[0]
    if breed:
        record["breed"], record["angle"] = breed, angle
        cat_tags = [breed, *cat_tags]
    if publish_at:
        record["publish_at"] = publish_at.isoformat()
    return finish(record, s, out, upload, privacy, publish_at, history, cat_tags)


def run_play(slot: str, upload: bool, privacy: str, publish_at: datetime | None, history: list[dict]) -> dict:
    """🎮 투게독 플레이 영상 (play_maker: 게임 촬영 모드를 로봇이 찍음 — 매번 사람 수 · 장면 · 낮/저녁이 다름)."""
    from play_maker import make_play
    now = datetime.now(KST)
    out = BASE / "output" / f"{now:%Y%m%d_%H%M}_{slot}_play.mp4"
    out.parent.mkdir(exist_ok=True)
    report("play", "오늘은 게임 플레이 영상! 투게독 접속해서 촬영 시작합니다 🎮", "player", stage="play", slot=slot,
           category="play", label="게임 플레이", publish_at=publish_at.isoformat() if publish_at else None,
           topic="투게독 플레이", title=None, voice=None, progress=None)
    s = make_play(out, avoid=[h["title"] for h in history if h.get("category") == "play"][-12:])
    report("play", f"촬영 · 편집 끝! 제목은 '{s['title']}'", "player", title=s["title"])
    print(f"▶ [{slot}/play] 제목: {s['title']}")
    record = {"date": now.isoformat(timespec="minutes"), "slot": slot, "category": "play", "topic": "투게독 플레이",
              "title": s["title"], "file": out.name, "video_id": None,
              "play": {k: s[k] for k in ("seed", "cast", "time", "scenes")}}
    if publish_at:
        record["publish_at"] = publish_at.isoformat()
    return finish(record, s, out, upload, privacy, publish_at, history, ["투게독플레이", "강아지게임"])


def finish(record: dict, s: dict, out, upload: bool, privacy: str, publish_at, history: list[dict],
           cat_tags: list[str]) -> dict:
    """업로드(선택) + history 기록."""
    from youtube_uploader import upload_video
    if upload:
        tags = [t.replace(" ", "") for t in s.get("tags", [])][:8]
        hashtags = list(dict.fromkeys(["Shorts", "투게독"] + cat_tags[:2] + tags[:3]))
        desc = (f"{s.get('description', '')}\n\n" + "\n".join(s["sentences"])
                + f"\n\n🐶 강아지와 함께 걷는 산책 게임, 투게독 → {APP_URL}\n\n" + " ".join("#" + t for t in hashtags))
        record["video_id"] = upload_video(out, f"{s['title']} #Shorts", CHANNEL, description=desc,
                                          tags=list(dict.fromkeys(BASE_TAGS + cat_tags + tags)), privacy=privacy,
                                          publish_at=publish_at)
    import stock_video  # 위에서 import하면 --plan(패키지 설치 전)이 requests 없어서 죽음
    record["clips"] = stock_video.take_picked()  # 다음 영상들이 같은 배경 클립을 안 쓰게
    import shorts_maker
    if shorts_maker.LAST_BGM:
        record["bgm"], shorts_maker.LAST_BGM = shorts_maker.LAST_BGM, ""
    if shorts_maker.LAST_STYLE:  # 다음 영상이 최근 3편과 다른 겉모습을 고르게
        record["style"], shorts_maker.LAST_STYLE = shorts_maker.LAST_STYLE, ""
    history.append(record)
    HISTORY.write_text(json.dumps(history, ensure_ascii=False, indent=1), encoding="utf-8")
    return record


def report_error(msg: str):
    """지금 일하던 부서 직원이 문제 보고."""
    from office import current_dept
    report(current_dept(), "앗, 문제가 생겼어요: " + (msg.strip().splitlines() or ["?"])[0][:120], "", kind="error")


def run_with_retry(**kw) -> dict | None:
    """실패 시 새 주제로 1번 더 시도 (Gemini 과부하·영상 검색 실패 등 일시적 오류 대비)."""
    for attempt in (1, 2):
        try:
            rec = run_once(**kw)
            print(f"✅ 완료: {rec}")
            return rec
        except SystemExit as e:
            if "토큰" in str(e) or "채널" in str(e):  # 로그인 문제는 재시도해도 소용없음
                raise
            print(f"⚠ {e}")
            report_error(str(e))
        except Exception as e:
            traceback.print_exc()
            report_error(f"{type(e).__name__}: {e}")
        print("⚠ 실패 → 재시도" if attempt == 1 else "❌ 2회 모두 실패")
        report("plan", "새 주제로 다시 해볼게요!" if attempt == 1 else "두 번 다 실패했어요… 다음 근무 때 다시 채울게요",
               "pd", stage="plan", kind="error" if attempt == 2 else "work")
    return None


def schedule():
    """예약 대기열 채우기. 하나가 실패해도 다음 회차는 계속 만들고, 실패가 있으면 마지막에 실패 처리."""
    todo = pending_slots(datetime.now(KST), load_history())
    if not todo:
        print("예약할 회차 없음 (이미 다 채워짐)")
        return
    print("만들 회차: " + ", ".join(f"{at:%m/%d %H:%M}({slot})" for slot, at in todo))
    failed = []
    for slot, at in todo:
        if at - datetime.now(KST) <= LEAD / 2:
            print(f"⏭ {at:%m/%d %H:%M} 공개 시각이 너무 가까워 건너뜀")
            failed.append(at)
            continue
        print(f"\n===== {at:%m/%d %H:%M} 공개 예약분 ({slot}) =====")
        report("plan", f"{at:%m/%d %H:%M} 공개분 작업 착수합니다!", "pd", stage="plan")
        if not run_with_retry(slot=slot, topic=None, upload=True, privacy="private", publish_at=at):
            failed.append(at)
        os.environ.pop("VOICE", None)  # 목소리 고정은 첫 편에만
    if failed:
        raise SystemExit("❌ 실패한 회차: " + ", ".join(f"{at:%m/%d %H:%M}" for at in failed))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--schedule", action="store_true", help="예약 대기열 채우기")
    p.add_argument("--plan", action="store_true", help="만들 회차 수만 출력")
    p.add_argument("--slot", choices=list(SLOTS))
    p.add_argument("--topic")
    p.add_argument("--category", choices=list(CATEGORIES))
    p.add_argument("--privacy", default="public", choices=["private", "unlisted", "public"])
    p.add_argument("--no-upload", action="store_true")
    p.add_argument("--publish-at", help="이 시각(KST, 예 2026-11-27T06:30)에 예약 공개 — 수동 제작분을 정해진 회차에 걸 때")
    a = p.parse_args()
    if a.plan:
        todo = pending_slots(datetime.now(KST), load_history())
        print(len(todo), " ".join(f"{at:%m/%d_%H:%M}" for _, at in todo))
        return
    if a.schedule:
        return schedule()
    slot = a.slot or current_slot(datetime.now(KST))
    at, privacy = None, a.privacy
    if a.publish_at:
        at = datetime.fromisoformat(a.publish_at).replace(tzinfo=KST)
        slot = next((k for k, (hh, mm) in PUBLISH_TIMES.items() if (hh, mm) == (at.hour, at.minute)), None)
        if not slot:
            raise SystemExit("❌ --publish-at 은 공개 시각(06:30/12:30/21:00) 중 하나여야 함")
        privacy = "private"  # 예약 공개는 비공개로 올린 뒤 publishAt 이 되면 공개
    if not run_with_retry(slot=slot, topic=a.topic, upload=not a.no_upload, privacy=privacy, category=a.category,
                          publish_at=at):
        raise SystemExit("❌ 2회 모두 실패")


if __name__ == "__main__":
    main()
