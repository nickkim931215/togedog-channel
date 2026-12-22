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
PROFILE = ("투게독(TogeDog) — 강아지와 보호자를 위한 쇼츠 채널. 견종 이야기, 산책 꿀팁, 강아지 행동의 속뜻, "
           "귀엽고 웃긴 강아지 순간을 다룸. 말투는 다정하고 친근한 존댓말. "
           "수의학적 진단·치료를 단정하지 않고, 위험한 음식 등 안전 정보는 정확하게. 정치·종교·자극적인 내용 금지.")

# 카테고리: (설명, 대본 지시, 목소리 톤, 태그)
# 12/22: 첫 문장 고정 문구('알고 계셨나요?')는 주제가 안 보여서 → 주제 장면을 그대로 그리는 첫 문장으로 (잘 된 영상 공통점)
CATEGORIES = {
    "breed": ("견종 상식 — 한 견종의 성격 · 생김새의 이유 · 키울 때 알아둘 점 · 의외의 사실",
              "첫 문장은 견종 이름과 의외의 특징을 바로 넣은 궁금증 (예: '리트리버가 날달걀을 물어도 안 깨뜨리는 이유'), 중간은 그 견종만의 특징 2~3개, "
              "마지막은 '우리 집에도 이 친구 있다면 댓글로!'. 널리 알려진 사실만.",
              "신기한 걸 알려주듯 밝고 다정하게",
              ["견종", "강아지상식", "반려견"]),
    "walk_tips": ("산책 꿀팁 — 계절 · 날씨 · 산책 매너 · 장비 · 강아지가 더 좋아하는 산책법",
                  "첫 문장은 오늘 주제의 구체적인 산책 장면을 그대로 그린 공감 (예: '산책 나가자마자 줄을 끌고 달려가는 우리 강아지'), 중간은 바로 써먹는 팁 2~3개, "
                  "마지막은 '오늘 산책에서 해 보세요'. 안전 정보는 정확하게.",
                  "산책 나가기 전처럼 상쾌하고 경쾌하게",
                  ["강아지산책", "산책꿀팁", "반려견"]),
    "behavior": ("행동의 속뜻 — 강아지가 이런 행동을 하는 진짜 이유 (꼬리 · 귀 · 하품 · 빙글빙글 · 엉덩이 붙이기 등)",
                 "첫 문장은 그 행동 장면을 구체적으로 그린 질문 (예: '부르면 오지는 않고 꼬리만 탁탁 치는 강아지, 왜일까요?'), 중간은 행동 하나와 그 이유 2~3가지, "
                 "마지막은 '우리 아이는 언제 이러는지 댓글로!'. 진단처럼 단정하지 말 것.",
                 "다정하고 사랑스럽게, 미소를 머금고",
                 ["강아지행동", "강아지심리", "반려견"]),
    "cute": ("귀엽고 웃긴 순간 — 강아지만 할 수 있는 사랑스러운 행동 · 보호자만 아는 공감 포인트",
             "'강아지 키우는 사람만 아는' 공감으로 시작, 귀여운 순간 3~4개를 짧고 리듬감 있게, "
             "마지막은 '공감되면 좋아요!'. 짧고 웃음 나게.",
             "웃음을 참으며 이야기하듯 장난스럽고 사랑스럽게",
             ["강아지", "귀여운강아지", "댕댕이"]),
    # 12/22 사장님: 주제 안에서 상식 · 퀴즈 콘텐츠 더 많이
    "quiz": ("강아지 상식 퀴즈 — 보호자도 헷갈리는 강아지 상식 하나를 퀴즈로 (예: 강아지가 볼 수 있는 색은? · 강아지 코 지문은 사람 지문처럼 다를까? · 강아지가 하루에 자는 시간은?)",
             "이 영상은 퀴즈 형식: 첫 문장은 질문 하나를 또렷하게 (예: '강아지가 꼬리를 오른쪽으로 흔들 때, 기분은?'), "
             "둘째 문장은 '3초 드릴게요!'처럼 두세 단어로 아주 짧게 생각할 틈 (길게 끌면 이 구간에서 시청자가 떠남), 그다음 정답을 한 문장으로 시원하게 공개, "
             "이어서 이유 · 덧붙일 신기한 사실 1~2개, 마지막은 '맞히셨나요? 댓글로 정답 인증!'. "
             "널리 확인된 사실만, 애매한 건 문제로 내지 말 것. 제목은 질문형으로 (예: '강아지 코 지문, 사람처럼 다 다를까?').",
             "퀴즈 진행자처럼 밝고 궁금하게, 정답에서 신나게",
             ["강아지퀴즈", "강아지상식", "반려견"]),
    "trivia": ("강아지 잡학 · 신기한 사실 — 친구한테 말해 주고 싶은 강아지 이야기 (코 · 수염 · 발바닥 · 꼬리의 비밀, 강아지 역사, 세계의 유명한 강아지)",
               "첫 문장은 '이거 알면 강아지가 달라 보여요' 같은 놀라운 사실 하나로 시작, 중간은 그 이유와 이어지는 신기한 사실 2개, "
               "마지막은 '처음 알았다면 좋아요!'. 널리 확인된 사실만, 숫자가 확실하지 않으면 빼고.",
               "신기한 비밀을 알려 주듯 생생하고 리듬감 있게",
               ["강아지상식", "강아지잡학", "반려견"]),
}
SLOTS = {
    "morning": ("아침 6시 반. 일어나서 아침 산책 나가기 전의 보호자들", {"walk_tips": 1, "behavior": 3, "breed": 3, "cute": 3, "quiz": 2, "trivia": 2}),
    "noon": ("점심 12시 반. 점심시간에 잠깐 쉬며 보는 보호자 · 직장인들", {"cute": 3, "breed": 3, "behavior": 2, "walk_tips": 1, "quiz": 3, "trivia": 2}),
    "evening": ("저녁 6시. 퇴근길 · 저녁 산책 전에 가볍게 보는 사람들", {"cute": 3, "walk_tips": 2, "breed": 2, "behavior": 2}),
    "night": ("밤 9시. 저녁 산책 뒤 강아지와 쉬는 보호자들", {"behavior": 3, "cute": 4, "breed": 2, "walk_tips": 1, "quiz": 2, "trivia": 2}),
}
LABELS = {"breed": "견종 상식", "walk_tips": "산책 꿀팁", "behavior": "행동의 속뜻", "cute": "댕댕이 공감",
          "quiz": "댕댕이 퀴즈", "trivia": "강아지 잡학"}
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
    from script_writer import pick_topic, write_script
    from shorts_maker import BGM_MOODS, make_shorts

    history = load_history()
    if publish_at and is_play_slot(slot, publish_at) and PLAY_READY:
        return run_play(slot, upload, privacy, publish_at, history)
    category = category or pick_category(slot, history)
    cat_desc, guide, tone, cat_tags = CATEGORIES[category]
    report("plan", f"이번 회차는 '{LABELS[category]}'로 갑니다!", "pd", stage="plan", slot=slot, category=category,
           label=LABELS[category], publish_at=publish_at.isoformat() if publish_at else None,
           topic=None, title=None, voice=None, progress=None)
    if not topic:
        report("plan", "주제 회의 시작! 지난 영상이랑 안 겹치게 고를게요", "gemini")
        topic = pick_topic(PROFILE, f"{SLOTS[slot][0]}\n이번 카테고리: {cat_desc}", [t for h in history for t in (h.get("topic"), h.get("title")) if t],
                           top_titles(history))
    report("plan", f"주제 확정: {topic}", "gemini", topic=topic)
    print(f"▶ [{slot}/{category}] 주제: {topic}")
    report("script", "대본 쓰기 시작합니다 ✍️", "gemini", stage="script")
    s = write_script(f"{topic}\n(채널 콘셉트: {PROFILE})\n(카테고리 지침: {guide}){SCENE_RULE}", seconds=30)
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
