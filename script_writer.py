"""주제 → 쇼츠 대본(제목/문장/설명/태그) 자동 작성 (Gemini 무료 API)."""
import json
import os
import re
import time

import httpx
from google import genai
from google.genai import errors, types

from settings import BASE, load_env
# 순서대로 시도 (과부하/한도 초과 시 다음 모델로). 특정 모델 고정 시 .env에 GEMINI_MODEL=
HTTP = types.HttpOptions(timeout=90_000)  # ms — 응답 없이 몇 분씩 멈추는 것 방지
# gemini-flash-latest 별칭은 11/09 기준 404(종료) — 목록이 다 죽어도 discover_models()가 대체 모델을 찾음
FALLBACK_MODELS = ["gemini-3.8-flash", "gemini-3.5-flash", "gemini-2.5-flash", "gemini-3.5-flash-lite"]

PROMPT = """너는 유튜브 쇼츠 대본 작가야. 주제: "{topic}"

조건:
- 한국어, 소리 내어 읽었을 때 약 {seconds}초 분량 (대략 {chars}자 내외)
- 문장 {n_min}~{n_max}개. 각 문장은 화면 자막 한 장면이 되므로 짧고 임팩트 있게 (한 문장 35자 이내)
- 첫 문장은 스크롤을 멈추게 하는 강한 후킹, 마지막 문장은 여운이나 행동 유도
- ⚠️ 시청 유지: 시청자가 가장 많이 떠나는 곳은 3~7초, 즉 둘째 · 셋째 문장 (12/22 채널 분석). 둘째 문장에서 바로 답의 실마리나
  의외의 사실을 던질 것. 인사 · 배경 설명 · '오늘은 ~를 알아볼게요' · 첫 문장을 다른 말로 되풀이하기 금지.
  핵심을 끝까지 아껴 두지 말고 절반 안에 한 번 터뜨린 뒤, 이유와 덧붙일 사실로 이어 가기.
- 잘 된 영상은 다시 보는 사람이 많음: 마지막 정리 문장이 첫 문장의 질문 · 장면과 자연스럽게 이어지게
  (영상이 처음으로 다시 돌아가도 어색하지 않게). 단 아래 (마무리) 지시가 있으면 그 문장이 맨 끝.
- 주제 뒤에 붙은 카테고리 지침의 형식과 말투를 우선으로 따를 것
- 이모지, 해시태그, 따옴표, 괄호, 화자 표시 없이 읽을 문장만

- scenes: 각 문장 뒤에 깔릴 배경 영상의 Pexels 영어 검색어 (sentences와 같은 개수).
  2~4단어, 구체적인 피사체+장소+빛이 있는 시네마틱 실사 장면 (예: "soccer player running stadium",
  "ocean waves golden sunset", "forest fog morning light", "city lights bokeh night", "runner sunrise road",
  "dog tilting head indoor", "cat sleeping sunny window").
  첫 단어는 반드시 장면의 주인공 명사 하나 (dog, cat, woman, runner, ocean, coffee 등 — cute·happy 같은 형용사로 시작 금지).
  강아지는 dog, 고양이는 cat으로.
  주제와 직접 관련된 장면을 우선하고, 너무 어둡거나 추상적인 검색어(dark, particles, abstract, space)는 피할 것.
  사람 얼굴 클로즈업, 글자, 로고는 피할 것. 문장 내용과 감정에 어울리되 장면이 서로 다양하게.

JSON으로만 답해:
{{"title": "영상 제목(25자 이내, 해시태그 없이)",
  "sentences": ["문장1", "문장2", ...],
  "scenes": ["english query 1", "english query 2", ...],
  "description": "영상 설명 2~3줄",
  "tags": ["태그1", "태그2", "태그3", "태그4", "태그5"]}}"""


def discover_models(client, kind: str = "text") -> list[str]:
    """지금 키로 쓸 수 있는 모델 목록에서 대체 후보 찾기 (구글이 모델을 종료해도 멈추지 않게).
    text = 일반 flash 계열(최신 버전 먼저, lite는 뒤로), tts = 이름에 tts가 들어간 모델."""
    import re
    try:
        names = [m.name.removeprefix("models/") for m in client.models.list()]
    except Exception as e:
        print(f"  (모델 목록 조회 실패: {str(e)[:100]})")
        return []
    if kind == "tts":
        return [n for n in names if "tts" in n]
    skip = ("image", "tts", "audio", "live", "embedding", "omni", "research", "preview", "exp", "banana")
    cands = [n for n in names if n.startswith("gemini-") and "flash" in n and not any(k in n for k in skip)]
    ver = lambda n: [int(x) for x in re.findall(r"\d+", n.split("-")[1])] if len(n.split("-")) > 1 else [0]
    return sorted(cands, key=lambda n: ("lite" in n, [-x for x in ver(n)]))


def _generate(client, models, prompt, config):
    """모델별 최대 2회 시도. 과부하(429/5xx)·연결 끊김이면 재시도, 없는 모델(404)이면 바로 다음 모델.
    목록이 전부 실패하면 지금 쓸 수 있는 모델을 찾아 최대 3개 더 시도."""
    try:
        return _try_models(client, models, prompt, config)
    except SystemExit:
        extra = [m for m in discover_models(client) if m not in models][:3]
        if not extra:
            raise
        print(f"  대체 모델 시도: {', '.join(extra)}")
        return _try_models(client, extra, prompt, config)


def _try_models(client, models, prompt, config):
    last_err = None
    for m in models:
        for attempt in range(2):
            try:
                return client.models.generate_content(model=m, contents=prompt, config=config)
            except errors.APIError as e:
                if e.code not in (404, 429, 500, 502, 503, 504):
                    raise
                last_err = e
                print(f"  {m} 응답 없음({e.code})")
                if e.code == 404:
                    break
            except (httpx.HTTPError, ConnectionError) as e:  # 서버가 응답 없이 끊음·시간 초과
                last_err = e
                print(f"  {m} 연결 끊김({type(e).__name__})")
            if attempt == 0:
                time.sleep(5)
    raise SystemExit(f"모든 Gemini 모델이 응답하지 않습니다. 잠시 후 다시 시도하세요. ({last_err})")


TOPIC_PROMPT = """너는 유튜브 쇼츠 채널의 기획자야.
채널 콘셉트: {profile}
이번 업로드 시간대: {slot_desc}

이미 다룬 주제 · 제목 (소재가 겹치거나 비슷하면 안 됨 — 같은 행동 · 같은 품종 · 같은 음식은 표현만 바꿔도 중복):
{recent}
{winners}{rejected}
이 시간대 시청자가 스크롤을 멈출 만한, 이번 카테고리에 맞는 새 주제 후보 5개를 정해.
- 5개는 서로 다른 소재로. 위 목록에 없는, 아직 안 다룬 구체적인 상황 · 행동 · 물건 · 계절 이야기를 찾을 것.
- 형식도 섞을 것: '~하는 이유'만 반복하지 말고 퀴즈 · 비교(A vs B) · 순위(TOP3) · 체크리스트 · 오해와 진실 · 상황극 등.
- 너무 무겁거나 우울한 주제는 피하기.
JSON으로만 답해: {{"topics": ["후보1", "후보2", "후보3", "후보4", "후보5"]}}"""

# 제목마다 붙는 공통 말 — 빼고 비교해야 진짜 소재가 겹치는지 보임
_STOP = sorted(["고양이", "강아지", "댕댕이", "집사", "보호자", "진짜", "이유", "반전", "속마음", "속뜻", "의외의", "놀라운",
                "충격적인", "치명적인", "비밀", "심쿵", "하는", "유독", "절대", "안 되는", "되는", "위험한"], key=len, reverse=True)


def _bigrams(text: str) -> set[str]:
    t = re.sub(r"[^가-힣a-zA-Z0-9 ]", " ", text)
    for w in _STOP:
        t = t.replace(w, " ")
    t = re.sub(r"\s+", "", t)
    return {t[i:i + 2] for i in range(len(t) - 1)}


def similarity(a: str, b: str) -> float:
    """0~1. 지난 기록으로 맞춰 본 결과 0.6 이상이면 사람이 봐도 같은 소재 (예: '웰시코기 다리가 짧은 진짜/반전 이유')."""
    A, B = _bigrams(a), _bigrams(b)
    return len(A & B) / min(len(A), len(B)) if A and B else 0.0


SIMILAR = 0.6


def pick_topic(profile: str, slot_desc: str, recent: list[str], winners: list[str] | None = None) -> str:
    """후보 5개를 받아 지난 주제 · 제목 전체와 겹치지 않는 것을 고름. 다 겹치면 한 번 더 받고, 그래도면 가장 덜 겹치는 것."""
    load_env()
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"], http_options=HTTP)
    config = types.GenerateContentConfig(response_mime_type="application/json", temperature=1.0)
    fixed = os.environ.get("GEMINI_MODEL")
    rejected, best = [], None
    for _ in range(2):
        prompt = TOPIC_PROMPT.format(profile=profile, slot_desc=slot_desc,
                                     recent="\n".join(f"- {t}" for t in recent[-200:]) or "(없음)",
                                     winners=("\n이 채널에서 조회수가 특히 잘 나온 영상 (소재 반복은 금지 — 왜 잘 됐는지"
                                              "(공감 가는 구체적인 순간 · 궁금증 · 제목 형식)를 참고해 새 소재에 적용):\n"
                                              + "\n".join(f"- {t}" for t in winners) + "\n") if winners else "",
                                     rejected=("\n방금 낸 후보는 지난 영상과 겹쳐서 탈락 (이것들과도 다르게):\n"
                                               + "\n".join(f"- {t}" for t in rejected) + "\n") if rejected else "")
        data = json.loads(_generate(client, [fixed] if fixed else FALLBACK_MODELS, prompt, config).text)
        cands = [t.strip() for t in (data.get("topics") or [data.get("topic", "")]) if isinstance(t, str) and t.strip()]
        for t in cands:
            score = max((similarity(t, r) for r in recent), default=0.0)
            if score < SIMILAR:
                return t
            print(f"  주제 후보 탈락 (지난 영상과 {score:.0%} 겹침): {t}")
            rejected.append(t)
            if best is None or score < best[0]:
                best = (score, t)
    if best is None:
        raise RuntimeError("주제 후보를 받지 못했어요")
    return best[1]


IDEA_PROMPT = """너는 유튜브 쇼츠 채널의 기획자야.
채널 콘셉트: {profile}
대표님이 길에서 떠올린 아이디어를 메신저로 보냈어 (말투가 짧거나 구어체일 수 있음):
"{idea}"

이 아이디어의 핵심을 살려 쇼츠 주제 한 줄로 다듬고, 가장 잘 맞는 카테고리 키를 골라.
카테고리:
{categories}
주제는 구체적이고 궁금증이 생기게 (예: "고양이가 상자를 좋아하는 진짜 이유"). 대표님 의도를 바꾸지 말 것.
JSON으로만 답해: {{"topic": "주제", "category": "카테고리 키"}}"""


def shape_idea(profile: str, idea: str, categories: dict[str, str]) -> dict:
    """대표님 아이디어(디스코드) → 쇼츠 주제 + 카테고리."""
    load_env()
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"], http_options=HTTP)
    prompt = IDEA_PROMPT.format(profile=profile, idea=idea, categories="\n".join(f"- {k}: {v}" for k, v in categories.items()))
    config = types.GenerateContentConfig(response_mime_type="application/json", temperature=0.6)
    fixed = os.environ.get("GEMINI_MODEL")
    out = json.loads(_generate(client, [fixed] if fixed else FALLBACK_MODELS, prompt, config).text)
    return {"topic": out["topic"].strip(), "category": out.get("category") if out.get("category") in categories else None}


def write_script(topic: str, seconds: int = 30, model: str | None = None) -> dict:
    load_env()
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise SystemExit(f"GEMINI_API_KEY가 없습니다. {BASE / '.env'} 파일에 GEMINI_API_KEY=키값 을 넣어주세요.")
    client = genai.Client(api_key=key, http_options=HTTP)
    n = max(2, round(seconds / 4.5))
    prompt = PROMPT.format(topic=topic, seconds=seconds, chars=seconds * 7, n_min=n - 1, n_max=n + 1)
    config = types.GenerateContentConfig(response_mime_type="application/json", temperature=0.9)
    fixed = model or os.environ.get("GEMINI_MODEL")
    resp = _generate(client, [fixed] if fixed else FALLBACK_MODELS, prompt, config)
    data = json.loads(resp.text)
    data["sentences"] = [s.strip() for s in data["sentences"] if s.strip()]
    return data
