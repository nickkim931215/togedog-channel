"""릴스 준비: 방금 만든 쇼츠 mp4 를 R2 에 올려 (영상 + 문구 json) 인스타 릴스 발행 대기열에 넣는다.
autopilot 직후 별도 단계로 돌며, 실패해도 YouTube 쪽에는 영향 없음 (workflow 에서 continue-on-error).

  python reels_stage.py            # output/ 의 새 영상 중 아직 안 올린 것 (history.json 기준)
  python reels_stage.py --dry      # R2 에 안 올리고 문구만 출력
"""
import argparse
import json
from datetime import datetime, timedelta, timezone

import reels_r2
from settings import BASE

KST = timezone(timedelta(hours=9))
APP_URL = "https://togedog.app"
TAGS = {
    "breed": ["견종", "강아지상식", "반려견"],
    "walk_tips": ["강아지산책", "산책꿀팁", "반려견"],
    "behavior": ["강아지행동", "강아지심리", "반려견"],
    "cute": ["귀여운강아지", "댕댕이", "강아지일상"],
    "quiz": ["강아지퀴즈", "강아지상식", "반려견"],
    "trivia": ["강아지잡학", "강아지상식", "반려견"],
    "play": ["투게독플레이", "강아지게임", "산책게임"],
}


def slot_id(publish_at: str) -> str:
    return datetime.fromisoformat(publish_at).strftime("%Y%m%dT%H%M")


def caption(rec: dict) -> str:
    tags = list(dict.fromkeys(["릴스", "투게독", "강아지"] + TAGS.get(rec.get("category"), ["반려견"])))
    return (f"{rec['title']}\n\n🐶 강아지와 함께 걷는 산책 게임, 투게독\n프로필 링크에서 바로 해볼 수 있어요!\n\n"
            + " ".join("#" + t for t in tags))


def pending(history: list[dict]) -> list[dict]:
    now = datetime.now(KST)
    out = []
    for h in history:
        if not (h.get("publish_at") and h.get("video_id") and h.get("file")):
            continue
        at = datetime.fromisoformat(h["publish_at"])
        if at < now - timedelta(hours=2):  # 이미 지난 회차는 안 올림
            continue
        if not (BASE / "output" / h["file"]).exists():
            continue
        out.append(h)
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--dry", action="store_true")
    a = p.parse_args()
    history = json.loads((BASE / "history.json").read_text(encoding="utf-8"))
    todo = pending(history)
    print(f"릴스 준비 대상 {len(todo)}편")
    for h in todo:
        sid = slot_id(h["publish_at"])
        meta = {"id": sid, "publish_at": h["publish_at"], "title": h["title"], "caption": caption(h),
                "category": h.get("category"), "video_key": f"reels/{sid}.mp4"}
        if a.dry:
            print(json.dumps(meta, ensure_ascii=False, indent=1))
            continue
        if reels_r2.get(f"reels/{sid}.json") is not None or reels_r2.get(f"reels/done/{sid}") is not None:
            print(f"  {sid} 이미 준비됨 — 건너뜀")
            continue
        reels_r2.put(meta["video_key"], (BASE / "output" / h["file"]).read_bytes(), "video/mp4")
        meta["video_url"] = reels_r2.public_url(meta["video_key"])
        reels_r2.put(f"reels/{sid}.json", json.dumps(meta, ensure_ascii=False).encode(), "application/json")  # 영상 뒤에
        print(f"  ✅ {sid} {h['title']}")


if __name__ == "__main__":
    main()
