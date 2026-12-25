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
- 첫 문장은 매번 다른 말투 · 구조로. 주제 뒤에 (첫 문장 방식)이 있으면 그 방식을 따르고 (첫 문장 금지) 표현은 쓰지 말 것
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
이 채널은 '강아지에 대한 모든 것을 알려 주는 지식 채널'이야. 이번 카테고리에 맞는 새 주제 후보 5개를 정해.
- 모든 주제는 보호자 대부분이 처음 듣는 '구체적인 사실 · 지식' 하나가 중심이어야 함
  (예: 견종이 원래 하던 일, 이름의 유래, 몸 구조의 수치, 역사 속 실제 사건, 연구로 밝혀진 사실, 흔한 관리 상식의 오류).
- ⚠️ 금지 (12/26 사장님: "당연한 이야기를 주제로 만들고 있다, 터무니없다"):
  누구나 아는 당연한 이야기(강아지는 산책을 좋아해요 · 주인을 반겨요 · 자면서 꿈을 꿔요),
  근거 없는 '속뜻 · 진짜 마음' 추측, 억지 감성 · 귀여움 나열, 사소한 일상 공감, 지어낸 사실.
- 5개는 서로 다른 소재로, 위 목록과 겹치지 않게. 너무 무겁거나 우울한 주제는 피하기.
- 주제 문장을 '~의 놀라운 비밀 · 반전 이유'로 끝내는 꼴 반복 금지. 견주가 '어, 우리 애 얘기다!' 하고 멈추거나 '진짜?' 하고 궁금해질 표현으로.
- 각 후보에 그 주제의 핵심 사실(fact)을 한 문장으로 같이 적을 것. 확실하지 않은 사실이면 그 후보는 내지 말 것.
JSON으로만 답해: {{"topics": [{{"topic": "주제", "fact": "핵심 사실 한 문장"}}, ...5개]}}"""

JUDGE_PROMPT = """너는 강아지 지식 유튜브 채널의 깐깐한 편집장이야. 아래 쇼츠 주제 후보를 심사해.
{cands}

후보마다 1~10점:
- new: 강아지 보호자 대부분이 이미 아는 당연한 이야기면 1~3, 처음 듣는 구체적인 사실이면 8~10
- true: 핵심 사실이 널리 확인된 사실이면 9~10, 애매하거나 과장 · 지어낸 것 같으면 1~5
- fun: 끝까지 보고 싶을 만큼 궁금한가
JSON으로만 답해: {{"scores": [{{"i": 번호, "new": 점수, "true": 점수, "fun": 점수}}, ...]}}"""


def judge_topics(client, models, cands: list[dict]) -> list[tuple[float, dict]]:
    """편집장 심사 — 당연한 이야기 · 확인 안 된 사실은 탈락. [(점수, 후보)] 통과한 것만, 높은 순."""
    lines = "\n".join(f"{i}. {c['topic']} — 핵심 사실: {c.get('fact', '')}" for i, c in enumerate(cands))
    try:
        data = json.loads(_generate(client, models, JUDGE_PROMPT.format(cands=lines),
                                    types.GenerateContentConfig(response_mime_type="application/json", temperature=0.2)).text)
    except Exception as e:  # 심사가 실패해도 제작은 계속 (후보 순서대로)
        print(f"  (주제 심사 건너뜀: {str(e)[:100]})")
        return [(0.0, c) for c in cands]
    out = []
    for sc in data.get("scores") or []:
        try:
            i, n, tr, f = int(sc["i"]), float(sc["new"]), float(sc["true"]), float(sc["fun"])
        except (KeyError, TypeError, ValueError):
            continue
        if not 0 <= i < len(cands):
            continue
        ok = n >= 7 and tr >= 8
        print(f"  주제 심사 {'✔' if ok else '✘'} 새로움 {n:.0f} · 정확 {tr:.0f} · 재미 {f:.0f}: {cands[i]['topic']}")
        if ok:
            out.append((n + tr + f, cands[i]))
    return sorted(out, key=lambda x: x[0], reverse=True)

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
        models = [fixed] if fixed else FALLBACK_MODELS
        data = json.loads(_generate(client, models, prompt, config).text)
        raw = data.get("topics") or [data.get("topic", "")]
        cands = [c if isinstance(c, dict) else {"topic": c} for c in raw if c]
        cands = [c for c in cands if isinstance(c.get("topic"), str) and c["topic"].strip()]
        fresh = []
        for c in cands:
            t = c["topic"].strip()
            score = max((similarity(t, r) for r in recent), default=0.0)
            if score < SIMILAR:
                fresh.append(c)
                continue
            print(f"  주제 후보 탈락 (지난 영상과 {score:.0%} 겹침): {t}")
            rejected.append(t)
        passed = judge_topics(client, models, fresh) if fresh else []
        if passed:
            c = passed[0][1]
            return f"{c['topic'].strip()} (핵심 사실: {c['fact'].strip()})" if c.get("fact") else c["topic"].strip()
        for c in fresh:  # 심사에서 다 떨어짐 → 다음 회의에서 다르게
            rejected.append(c["topic"].strip())
            if best is None:
                best = (1.0, c["topic"].strip())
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


FACT_PROMPT = """너는 강아지 지식 채널의 사실 확인 담당이야. 아래 쇼츠 대본 문장들을 한 줄씩 검토해.
제목: {title}
{lines}

고칠 것 (12/26 시험에서 실제로 나온 문제들):
- 지어낸 일화 · 사건 (예: '미국에선 욕조로 숨은 개 덕에 토네이도를 피했죠' 같은 출처 없는 이야기)
- 확인되지 않은 숫자 · 연도 · 연구 결과, 과장된 비교 ('90%가 틀리는', '1만 배' 등 확실하지 않으면)
- 추측을 사실처럼 단정한 것, 견종 역사를 다른 견종과 섞은 것
고치는 법: 문제 있는 문장만, 같은 길이 · 같은 말투로, 널리 확인된 사실로 바꾸거나 단정을 누그러뜨리기.
문제없는 문장은 글자 하나도 바꾸지 말 것. 문장 개수는 그대로.
JSON으로만 답해: {{"sentences": ["문장1", ...], "fixed": ["고친 이유 한 줄", ...]}}"""


def fact_check(title: str, sentences: list[str]) -> list[str]:
    """대본 사실 확인 — 지어낸 일화 · 확인 안 된 숫자를 고친 문장 목록 (실패하면 원래 문장 그대로)."""
    try:
        load_env()
        client = genai.Client(api_key=os.environ["GEMINI_API_KEY"], http_options=HTTP)
        lines = "\n".join(f"{i + 1}. {s}" for i, s in enumerate(sentences))
        config = types.GenerateContentConfig(response_mime_type="application/json", temperature=0.2)
        fixed = os.environ.get("GEMINI_MODEL")
        data = json.loads(_generate(client, [fixed] if fixed else FALLBACK_MODELS,
                                    FACT_PROMPT.format(title=title, lines=lines), config).text)
        out = [str(s).strip() for s in data.get("sentences") or []]
        if len(out) != len(sentences) or not all(out):
            print("  (사실 확인 결과 문장 수가 달라 원래 대본 사용)")
            return sentences
        for note in data.get("fixed") or []:
            print(f"  🔎 사실 확인: {note}")
        return out
    except Exception as e:  # 실패해도 제작은 계속
        print(f"  (사실 확인 건너뜀: {str(e)[:100]})")
        return sentences
