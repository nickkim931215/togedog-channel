"""투게독 플레이 쇼츠: 게임 촬영 모드(togedog.app/?record)를 로봇이 조작해 찍고 → 장면 이어 붙이기 · 자막 · 게임 음악.

영상마다 느낌이 다르게 (씨앗 하나로 전부 정함 — 같은 씨앗이면 같은 영상):
  연출 캐릭터 수(한산 ~ 북적) · 낮/저녁 · 장면 3~4개 고르기와 순서 · 확대/축소 · 내 캐릭터(🎲 랜덤) · 자막 문구 · 음악 시작 위치
가상 시계(vclock.js): 느린 컴퓨터(클라우드는 그래픽 카드 없음)라도 한 장 = 1/30초로 찍어 영상이 매끄럽다.

  python play_maker.py [--seed 42] [--out output/play.mp4] [--base http://localhost:3123]
"""
import argparse
import base64
import json
import os
import random
import re
import shutil
import subprocess
import time
from pathlib import Path

from settings import BASE
from shorts_maker import FFMPEG

APP = os.environ.get("TOGEDOG_BASE", "https://togedog.app")
VCLOCK = (BASE / "vclock.js").read_text(encoding="utf-8")
BGM = BASE / "bgm" / "game.mp3"
QR = BASE / "assets" / "qr.png"  # togedog.app QR (사장님이 준 집 모양, 여백 잘라 냄)
QR_W, QR_H, QR_Y = 420, 484, 520  # 마무리 화면 QR 크기 · 위치 (원본 222x256 비율)
FONT = BASE / "fonts" / "Pretendard-ExtraBold.otf"
FPS = 30
W, H = 540, 960  # × 2 = 1080x1920
DPR = float(os.environ.get("PLAY_DPR", "2"))  # 시험할 땐 1 (4배 빠름)

# 내 캐릭터 이름 (🎲 랜덤 이름 대신 — 영상에 어울리는 것만)
OWNERS = ["몽이맘", "콩이아빠", "보리집사", "초코언니", "두부형", "하루맘", "산책러", "댕댕집사", "뭉치누나", "까미아빠"]
PETS = ["몽이", "콩이", "보리", "초코", "두부", "하루", "뭉치", "까미", "토리", "구름"]


class Cam:
    """가상 시계로 한 장씩 찍기."""

    def __init__(self, page, folder: Path):
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        self.page, self.dir, self.n = page, folder, 0
        self.cdp = page.context.new_cdp_session(page)
        page.evaluate("window.__vt.freeze()")

    def step(self):
        self.page.evaluate(f"window.__vt.step({1000 / FPS})")

    def frames(self, secs: float):
        for _ in range(round(secs * FPS)):
            self.step()
            data = self.cdp.send("Page.captureScreenshot", {"format": "jpeg", "quality": 88, "optimizeForSpeed": True})["data"]
            (self.dir / f"f{self.n:06d}.jpg").write_bytes(base64.b64decode(data))
            self.n += 1

    def skip(self, secs: float):
        for _ in range(round(secs * FPS)):
            self.step()

    def save(self, out: Path) -> float:
        subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", "f%06d.jpg",
                        "-vf", "scale=1080:1920", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", str(out.resolve())],
                       cwd=self.dir, check=True)
        return self.n / FPS


def click(page, loc):
    loc.first.wait_for(timeout=15000)
    loc.first.click(force=True)  # 가상 시계라 반짝이는 버튼이 '멈출' 때까지 기다리지 않게


def hold(page, cam, key: str, secs: float, shoot=True):
    page.keyboard.down(key)
    (cam.frames if shoot else cam.skip)(secs)
    page.keyboard.up(key)


# ---------- 장면: (출발 자리 후보, 자막 후보, 찍기) — 길이 5~7초 ----------

def s_walk(page, cam, r):
    cam.skip(1)
    hold(page, cam, "ArrowUp", r.uniform(2.5, 3.5))
    hold(page, cam, r.choice(["ArrowLeft", "ArrowRight"]), r.uniform(1, 1.5))
    cam.frames(1.5)


def s_talk(page, cam, r):
    cam.skip(1)
    cam.frames(0.8)
    click(page, page.get_by_role("button", name="말하기", exact=True))
    cam.frames(0.6)
    click(page, page.get_by_role("button", name="안녕하세요 👋"))
    page.keyboard.press("Escape")
    cam.frames(4)


def s_photo(page, cam, r):
    hold(page, cam, "ArrowDown", 0.25, shoot=False)  # 강을 등지게 → 강 · 다리가 배경
    cam.skip(0.8)
    click(page, page.get_by_role("button", name="사진", exact=True))
    cam.skip(1.5)
    cam.frames(2.2)
    click(page, page.get_by_role("button", name="사진 찍기"))
    cam.frames(1.8)


def s_futsal(page, cam, r):
    click(page, page.get_by_role("button", name="풋살 하기"))
    cam.skip(1.2)
    cam.frames(6.5)


def s_dogpark(page, cam, r):
    click(page, page.get_by_role("button", name="가까이", exact=True))
    click(page, page.get_by_role("button", name="강아지 놀게 하기"))
    cam.skip(1)
    cam.frames(5.5)


def s_bungeo(page, cam, r):
    """🐟 붕어빵 트럭 앞에서 붕어빵 먹기 (겨울판)"""
    cam.skip(1)
    cam.frames(1.6)
    click(page, page.get_by_role("button", name=re.compile("붕어빵 먹기")))
    cam.frames(3.8)


def s_gift(page, cam, r):
    """🎅 산타 선물 상자 앞에서 열기 (뼈다구 보상)"""
    cam.skip(1)
    cam.frames(1.8)
    click(page, page.get_by_role("button", name=re.compile("산타 선물 열기")))
    cam.frames(3.6)


def s_snowrun(page, cam, r):
    """🐾 눈 쌓인 땅을 달리기 — 발자국 · 눈가루, 멈추면 눈 냄새 킁킁"""
    click(page, page.get_by_role("button", name="가까이", exact=True))
    cam.skip(0.8)
    page.keyboard.down("Shift")
    hold(page, cam, "ArrowUp", r.uniform(2.6, 3.2))
    page.keyboard.up("Shift")
    cam.frames(3.2)


def s_xmas(page, cam, r):
    """🎄 크리스마스 트리 앞 (캐롤은 편집 때 입힘) — 서 있으면 강아지가 눈을 킁킁"""
    cam.skip(1)
    hold(page, cam, "ArrowUp", 1.8)
    cam.frames(4.4)


def s_river(page, cam, r):
    cam.skip(1)
    hold(page, cam, r.choice(["ArrowLeft", "ArrowRight"]), r.uniform(5, 6.5))


def s_auto(page, cam, r):
    click(page, page.get_by_role("button", name="자동 산책", exact=True))
    cam.skip(1.5)
    cam.frames(r.uniform(5, 6.5))


def s_ending(page, cam, r):
    click(page, page.get_by_role("button", name="멀리", exact=True))
    cam.skip(1.2)
    cam.frames(4.5)


SCENES = {
    "walk": (["0,16", "0,12", "-2,6"], ["우리 아이와 동네 산책 🐾", "오늘도 산책 나왔어요", "강아지랑 3D 산책"], s_walk),
    "talk": (["-2,6", "2,4"], ["지나가는 이웃에게 인사!", "동네 친구들과 인사해요", "안녕하세요~ 👋"], s_talk),
    "photo": (["-92,-35"], ["우리 아이 사진도 찰칵 📸", "한강 배경으로 인생샷"], s_photo),
    "futsal": (["futsal"], ["풋살장에서 한 판 ⚽", "강아지들은 펜스 밖에서 응원 중"], s_futsal),
    # dogpark(반려견 놀이터)는 뺌: 강아지들이 화면 밖으로 뛰어나감 (11/10 시험 · 전단 촬영)
    "river": (["-40,-46", "-60,-40"], ["한강 따라 걷기", "강바람 맞으며 산책"], s_river),
    # ❄️ 겨울판 전용 (--snow): 붕어빵 트럭(-118,-20) · 크리스마스 트리(-106,-15)
    "bungeo": (["-118,-16.2"], ["붕어빵 트럭 발견! 🐟", "따끈한 붕어빵 한 입 🐟"], s_bungeo),
    "xmas": (["-106,-2", "-104,-1"], ["크리스마스 트리 앞에서 캐롤이 나와요 🎄", "트리 가까이 가면 오르골 캐롤 🎶"], s_xmas),
    "gift": (["gift"], ["산타 선물 찾았다! 🎅", "곳곳에 숨은 산타 선물 🎁"], s_gift),
    "snowrun": (["8,30", "12,32"], ["눈 위에 발자국이 쏙쏙 🐾", "눈 쌓인 길을 신나게 달려요 ❄️"], s_snowrun),
    # auto(자동 산책)는 뺌: 가상 시계로 찍으면 지도가 못 따라와 하늘색 빈 화면 (11/10 시험)
}
ENDING_AT = ["0,12", "0,16"]
# ❄️ 겨울 시즌: 이 기간엔 자동 예약 플레이 영상이 겨울판(눈 · 붕어빵 · 트리 캐롤)으로 만들어짐 (사장님 11/26 "자동 예약에 넣어줘")
WINTER_FROM, WINTER_TO = "2026-11-27", "2027-02-28"
GIFT_TO = "2026-12-25"  # 산타 선물 이벤트가 끝나는 날 (이후엔 선물 장면 뺌 — 게임에 상자가 없음)


def kst_today() -> str:
    from datetime import datetime, timedelta, timezone
    return datetime.now(timezone(timedelta(hours=9))).strftime("%Y-%m-%d")


def winter_season(today: str | None = None) -> bool:
    return WINTER_FROM <= (today or kst_today()) <= WINTER_TO


WINTER_SCENES = ["gift", "bungeo", "snowrun", "xmas"]  # 이번에 업데이트된 것 전부 (선물 · 붕어빵 · 눈 발자국 · 트리 캐롤)
WINTER_ACC = {"head": ["santa-hat", "antlers-reindeer", "beanie-snow"], "neck": ["scarf-xmas", "snowflake-necklace"], "feet": ["boots-santa", "boots-snow"]}


def open_game(browser, at: str, cfg: dict, r: random.Random):
    ctx = browser.new_context(viewport={"width": W, "height": H}, device_scale_factor=DPR, is_mobile=True, has_touch=True,
                              locale="ko-KR")
    ctx.add_init_script("""localStorage.setItem("togedog-install-later", String(Date.now()));
localStorage.setItem("togedog-lang", "ko"); localStorage.setItem("togedog-lite", "0");""")
    ctx.add_init_script(VCLOCK)
    page = ctx.new_page()
    q = f"record&seed={cfg['seed']}&n={cfg['n']}&talk={cfg['talk']}&at={at}&time={cfg['time']}" + ("&snow=1" if cfg.get('snow') else "") + (f"&acc={cfg['acc']}" if cfg.get('acc') else "")
    page.goto(f"{cfg['base']}/?{q}", wait_until="domcontentloaded", timeout=120000)
    go = page.get_by_role("button", name="투게독 3D 프로필 생성하기")
    go.wait_for(timeout=180000)
    # 내 캐릭터: 🎲 랜덤 (견종 · 옷) + 이름
    page.evaluate(f"Math.random = (() => {{ let s = {cfg['seed']} >>> 0; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); }})()")
    page.get_by_role("button", name="🎲 랜덤").first.click()
    for label, name in (("투게독시민", cfg["owner"]), ("댕댕이", cfg["pet"])):  # 이름 칸 (자리 글씨 = 기본 이름)
        box = page.get_by_placeholder(label).first
        if box.count() and box.is_visible():
            box.fill(name)
    go.click()
    page.get_by_role("button", name="설정", exact=True).wait_for(timeout=240000)
    page.wait_for_timeout(9000)  # 지도 · 풀 · 연출 캐릭터 자리 잡기
    for _ in range(3):  # 알림 카드 닫기
        b = page.get_by_role("button", name="닫기")
        if b.count() and b.first.is_visible():
            b.first.click(force=True)
            page.wait_for_timeout(400)
    zoom = r.choice([None, None, "가까이", "멀리"])  # 확대 / 축소 섞기 (버튼 이름 = 가까이 · 멀리, 3단계 중 가운데에서 시작)
    if zoom:
        page.get_by_role("button", name=zoom, exact=True).first.click(force=True)
        page.wait_for_timeout(300)
    return ctx, page


def plan(seed: int, base: str = APP, snow: bool = False) -> dict:
    r = random.Random(seed)
    n = r.choice([r.randint(8, 14), r.randint(18, 30), r.randint(32, 50)])  # 한산 · 보통 · 북적 (촬영 자리 가까운 사람부터 나옴)
    if snow:  # 겨울판: 업데이트된 장면을 전부(선물은 이벤트 기간만), 트리(캐롤)는 마지막
        picks = [s for s in WINTER_SCENES if s != "gift" or kst_today() <= GIFT_TO]
    else:
        picks = r.sample([s for s in SCENES if s not in ("bungeo", "xmas")], r.choice([3, 4]))
    return {
        "seed": seed, "base": base, "n": n, "talk": 8, "snow": snow,
        "time": r.choices(["day", "night"], weights=[7, 3] if not snow else [6, 4])[0],
        "owner": r.choice(OWNERS), "pet": r.choice(PETS),
        "scenes": [(s, r.choice(SCENES[s][0]), r.choice(SCENES[s][1])) for s in picks],
        "ending_at": r.choice(ENDING_AT),
        "acc": ",".join(r.choice(v) for v in WINTER_ACC.values()) if snow else "",
        "bgm_from": r.randint(0, 600),
    }


def headline(cfg: dict) -> str:
    n = cfg["n"]
    return "오늘은 한산한 동네 🌿" if n < 15 else "오늘 동네 북적북적! 🐶🐶" if n >= 32 else "오늘도 이웃들과 함께"


def shoot(cfg: dict, work: Path, headed=False) -> list[tuple[Path, str | None]]:
    from playwright.sync_api import sync_playwright
    r = random.Random(cfg["seed"] ^ 0x5bd1)
    clips = []
    with sync_playwright() as p:
        exe = os.environ.get("CHROME_PATH") or (r"C:\Program Files\Google\Chrome\Application\chrome.exe" if os.name == "nt" else None)
        browser = p.chromium.launch(executable_path=exe, headless=not headed,
                                    args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
        jobs = [(s, at, cap, SCENES[s][2]) for s, at, cap in cfg["scenes"]] + [("ending", cfg["ending_at"], None, s_ending)]
        for i, (name, at, cap, fn) in enumerate(jobs):
            t0 = time.time()
            ctx, page = open_game(browser, at, cfg, r)
            try:
                cam = Cam(page, work / name)
                fn(page, cam, r)
                out = work / f"{i:02d}_{name}.mp4"
                secs = cam.save(out)
                clips.append((out, cap))
                print(f"  🎬 {name}: {secs:.1f}초 ({time.time() - t0:.0f}초 걸림)")
            except Exception as e:  # 한 장면이 안 되면 빼고 계속
                print(f"  ⚠ {name} 실패: {str(e).splitlines()[0]}")
                page.screenshot(path=str(work / f"{name}-error.png"))
            ctx.close()
        browser.close()
    if len(clips) < 3 or clips[-1][1] is not None:
        raise RuntimeError(f"촬영된 장면이 부족해요 ({len(clips)}개)")
    return clips


def _dur(path: Path) -> float:
    out = subprocess.run([FFMPEG, "-i", str(path)], capture_output=True, text=True, errors="ignore").stderr
    h, m, s = out.split("Duration: ")[1].split(",")[0].split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


SCRIPT_PROMPT = """너는 유튜브 쇼츠 '투게독' 채널의 내레이터 대본 작가야.
투게독 = 내 강아지와 함께 동네 · 한강을 걷는 3D 산책 게임 (폰 브라우저에서 바로, 설치 없음).
아래는 방금 찍은 게임 플레이 영상의 장면 순서야. 장면마다 내레이션 한 문장씩 써 줘.

장면 (순서대로, 길이):
{scenes}
분위기: 동네에 다른 보호자 {n}명 ({crowd}), {time}. 내 캐릭터 '{owner}', 강아지 '{pet}'.

규칙:
- sentences 는 정확히 {count}개, 장면 순서와 1:1. 각 문장은 그 장면 길이 안에 읽히게 한국어 {chars_each}자 안쪽.
- 마지막 문장(마무리 장면)은 '투게독'을 부르며 해 보라고 권하기 (링크 · 주소 말하지 않기).
- 친구에게 내 산책을 보여 주듯 밝고 다정한 브이로그 말투, 존댓말. 과장 광고 · 1등 같은 표현 금지. 이모지 금지.
- title: 쇼츠 제목 25자 안쪽 (이모지 1개까지), description: 2문장, tags: 5개 (# 없이).
- title 은 이번 영상에만 있는 장면 · 사람 수 · 시간대를 살려서. 아래 지난 제목들과 단어 · 구조가 겹치지 않게 (예: 지난번이 '눈 오는 날 산책'이면 이번엔 붕어빵 · 선물 · 트리 · 이웃 인사 같은 다른 순간으로).
{avoid}
JSON: {{"title": "...", "sentences": ["..."], "description": "...", "tags": ["..."]}}"""

SCENE_DESC = {"walk": "공원 광장을 강아지와 걷기", "talk": "지나가는 이웃에게 '안녕하세요' 말풍선 인사",
              "photo": "한강 다리 앞에서 사진 모드로 강아지와 사진 찍기", "futsal": "한강 풋살장에서 풋살 (강아지들은 펜스 밖 구경)",
              "dogpark": "반려견 놀이터 벤치에 앉으니 강아지들끼리 뛰어놂", "river": "한강 산책로 따라 걷기",
              "auto": "자동 산책", "bungeo": "눈 내리는 겨울, 붕어빵 트럭 앞에서 따끈한 붕어빵 먹기 (먹으면 걸음 보너스)",
              "xmas": "큰 크리스마스 트리 앞에 서면 오르골 캐롤이 흘러나옴 (강아지는 눈 냄새를 킁킁)", "gift": "지도 곳곳에 숨은 산타 선물 상자를 찾아 열기 (뼈다구 보상, 12월 25일까지 매일 바뀜)", "snowrun": "눈이 쌓인 땅을 달리면 발자국이 남고 눈가루가 튐", "ending": "마무리: 동네 전체를 멀리서 + 투게독 로고"}


def write_play_script(cfg: dict, names: list[str], lens: list[float], avoid: list[str] | None = None) -> dict:
    """찍힌 장면에 맞춘 내레이션 대본 (Gemini)."""
    from google import genai
    from google.genai import types
    from script_writer import FALLBACK_MODELS, HTTP, _generate
    from settings import load_env
    load_env()
    n = cfg["n"]
    prompt = SCRIPT_PROMPT.format(
        scenes="\n".join(f"{i + 1}. {SCENE_DESC.get(k, k)} ({l:.0f}초)" for i, (k, l) in enumerate(zip(names, lens))),
        n=n, crowd="한산함" if n < 15 else "북적북적" if n >= 32 else "적당히 붐빔",
        time=("저녁 노을 · 가로등" if cfg["time"] == "night" else "맑은 낮") + (" · 눈이 펑펑 내리고 땅에 눈이 쌓인 겨울 (크리스마스 시즌)" if cfg.get("snow") else ""),
        owner=cfg["owner"], pet=cfg["pet"], count=len(names), chars_each=int(min(lens) * 5.5),
        avoid=("지난 플레이 영상 제목:\n" + "\n".join(f"- {t}" for t in avoid)) if avoid else "")
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"], http_options=HTTP)
    resp = _generate(client, FALLBACK_MODELS, prompt,
                     types.GenerateContentConfig(response_mime_type="application/json", temperature=0.9))
    data = json.loads(resp.text)
    data["sentences"] = [x.strip() for x in data["sentences"] if x.strip()]
    if len(data["sentences"]) != len(names):
        raise RuntimeError(f"대본 문장 수가 장면 수와 다름 ({len(data['sentences'])} != {len(names)})")
    return data


def narration(sentences: list[str], work: Path, tone: str):
    """낭독 → (wav, [(시작, 끝, 문장)], 목소리) — 강아지 쇼츠와 같은 Gemini 목소리 · 끝 잡음 자르기 · 싱크."""
    from voice_gemini import narrate
    wav = work / "voice.wav"
    timed, voice = narrate(sentences, wav, FFMPEG, tone)
    spans = [(w[0][0], w[-1][1], s) for w, s in zip(timed, sentences) if w]
    return wav, spans, voice


def wrap(s: str, n: int = 14) -> list[str]:
    """자막 두 줄 나누기 (띄어쓰기 기준, 가운데에 가깝게)."""
    if len(s) <= n:
        return [s]
    cut = [i for i, c in enumerate(s) if c == " "]
    if not cut:
        return [s]
    i = min(cut, key=lambda i: abs(i - len(s) / 2))
    return [s[:i], s[i + 1:]]


def edit(clips: list[tuple[Path, str | None]], cfg: dict, out: Path, voice: tuple[Path, list] | None = None):
    """장면 사이 부드럽게(xfade) · 자막 · 마무리 화면 · 게임 음악 (+ 내레이션이 있으면 말에 맞춘 자막 · 음악 작게)."""
    fade = 0.4
    font = FONT.name  # 필터에 C: 가 들어가면 깨져서 글꼴 폴더에서 실행
    # 자막 글꼴(Pretendard)엔 이모지가 없어 네모로 나옴 → 자막에선 이모지 빼기 (제목 · 설명엔 그대로)
    plain = lambda s: re.sub("[\U0001F000-\U0001FFFF☀-➿️‍]", "", s).strip()
    esc = lambda s: plain(s).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'").replace("%", "\\%")

    def text(t, size, color, border, y, extra=""):
        return (f"drawtext=fontfile='{font}':text='{esc(t)}':fontsize={size}:fontcolor={color}:borderw={max(3, size // 11)}"
                f":bordercolor={border}:x=(w-text_w)/2:y={y}{extra}")

    args, f, lens = [FFMPEG, "-y", "-loglevel", "error"], [], []
    for path, _ in clips:
        args += ["-i", str(path.resolve())]
        lens.append(_dur(path))
    total = sum(lens) - fade * (len(clips) - 1)
    # 문장마다 그 장면이 시작할 때 말하게 (한 번에 낭독한 소리를 문장별로 잘라 옮김 · 앞 문장과 안 겹치게)
    #  place = [(낭독 속 시작, 끝, 영상 속 시작, 문장)]
    extra, place = 0.0, []
    if voice:
        starts = [sum(lens[:i]) - fade * i for i in range(len(clips))]
        at = 0.0
        for i, (s0, s1, line) in enumerate(voice[1]):
            a0, a1 = max(0.0, s0 - 0.06), s1 + 0.12
            at = max(starts[min(i, len(starts) - 1)] + 0.35, at)
            place.append((a0, a1, at, line))
            at += (a1 - a0) + 0.2
        extra = max(0.0, at + 0.6 - total)
    extra = max(extra, 1.5)  # QR 찍을 시간 (마무리 화면 1.5초 더)
    total += extra
    args += ["-ss", str(cfg["bgm_from"]), "-i", str(BGM.resolve())]
    if voice:
        args += ["-i", str(voice[0].resolve())]
    qi = len(clips) + (2 if voice else 1)  # 마무리 화면 QR (사장님 QR · 11/10 "프로필에 링크 있어요"와 함께)
    args += ["-i", str(QR.resolve())]
    last = len(clips) - 1
    for i, (_, cap) in enumerate(clips):
        chain = ["setpts=PTS-STARTPTS", "scale=1080:1920", f"fps={FPS}", "format=yuv420p"]
        if i == last and extra:
            chain.append(f"tpad=stop_mode=clone:stop_duration={extra:.2f}")
        if not voice:
            if i == 0:
                chain.append(text(headline(cfg), 70, "white", "0xf97316", "h*0.16", ":enable='lt(t,2.6)'"))
            if cap:
                chain.append(text(cap, 72, "white", "0x3b2a1a", "h*0.60", ":alpha='if(lt(t,0.25),t/0.25,1)'"))
        if i == last:
            # 마무리: 어둡게 → 투게독 · 한 줄 · 주소 → QR 카드 + "프로필에 링크 있어요!" (아래 h*0.62 는 내레이션 자막 자리)
            chain += ["drawbox=x=0:y=0:w=iw:h=ih:color=black@0.45:t=fill:enable='gte(t,0.6)'",
                      text("투게독", 150, "white", "0xf97316", "h*0.07", ":enable='gte(t,0.6)'"),
                      text("우리 아이와 함께 걷는 동네", 58, "white", "0x3b2a1a", "h*0.07+185", ":enable='gte(t,0.8)'"),
                      text("togedog.app", 76, "0xfde68a", "0x3b2a1a", "h*0.07+270", ":enable='gte(t,1.0)'"),
                      f"drawbox=x=(iw-{QR_W + 48})/2:y={QR_Y - 24}:w={QR_W + 48}:h={QR_H + 48}:color=white:t=fill:enable='gte(t,1.2)'",
                      text("프로필에 링크 있어요!", 66, "white", "0xf97316", f"{QR_Y + QR_H + 52}", ":enable='gte(t,1.4)'")]
            f.append(f"[{i}:v]{','.join(chain)}[v{i}a]")
            f.append(f"[{qi}:v]scale={QR_W}:{QR_H}:flags=neighbor,format=yuva420p[qr]")
            f.append(f"[v{i}a][qr]overlay=x=(W-w)/2:y={QR_Y}:enable='gte(t,1.2)'[v{i}]")
            continue
        f.append(f"[{i}:v]{','.join(chain)}[v{i}]")
    prev, t = "v0", lens[0]
    for i in range(1, len(clips)):
        f.append(f"[{prev}][v{i}]xfade=transition=fade:duration={fade}:offset={t - fade:.3f}[x{i}]")
        prev, t = f"x{i}", t + lens[i] - fade
    if voice:
        # 말하는 동안 자막 (영상 전체 시간 기준, 두 줄까지)
        subs = []
        for a0, a1, at, line in place:
            rows = wrap(plain(line))
            for k, row in enumerate(rows):
                y = f"h*0.62+{(k - (len(rows) - 1) / 2) * 92:.0f}"
                subs.append(text(row, 74, "white", "0x3b2a1a", y, f":enable='between(t,{at:.2f},{at + a1 - a0 + 0.3:.2f})'"))
        f.append(f"[{prev}]{','.join(subs)}[vout]")
        prev = "vout"
        n, vi = len(place), len(clips) + 1
        f.append(f"[{vi}:a]aresample=44100,asplit={n}" + "".join(f"[s{k}]" for k in range(n)))
        for k, (a0, a1, at, _) in enumerate(place):
            ms = int(at * 1000)
            f.append(f"[s{k}]atrim=start={a0:.3f}:end={a1:.3f},asetpts=PTS-STARTPTS,adelay={ms}|{ms}[p{k}]")
        f += [f"[{len(clips)}:a]atrim=duration={total:.3f},volume=0.22,afade=t=in:d=0.5,afade=t=out:st={total - 1.5:.3f}:d=1.5[m]",
              "[m]" + "".join(f"[p{k}]" for k in range(n)) + f"amix=inputs={n + 1}:duration=first:normalize=0[a]"]
    else:
        f.append(f"[{len(clips)}:a]atrim=duration={total:.3f},afade=t=in:d=0.5,afade=t=out:st={total - 1.5:.3f}:d=1.5,volume=0.8[a]")
    args += ["-filter_complex", ";".join(f), "-map", f"[{prev}]", "-map", "[a]", "-c:v", "libx264", "-preset", "medium",
             "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out.resolve())]
    subprocess.run(args, cwd=FONT.parent, check=True)
    return total


TITLES = ["강아지랑 한강 산책하는 게임 🐶", "우리 강아지랑 동네 한 바퀴 🐾", "강아지 키우면 꼭 해봐야 할 게임",
          "이웃 댕댕이들과 산책하는 3D 게임", "오늘의 투게독 산책 로그 🐕", "강아지랑 같이 걷는 동네가 있다?"]
TONE = "밝고 다정하게, 친구에게 내 산책 브이로그를 보여 주듯 신나게"


def add_carol(out: Path, clips: list, cfg: dict):
    """🎄 트리 장면(xmas)이 나오는 동안 게임 속 오르골 캐롤을 깔아 준다 (촬영 로봇은 게임 소리를 못 담음)."""
    names = [p.stem.split("_", 1)[1] for p, _ in clips]
    if "xmas" not in names:
        return
    from carol_synth import synth
    lens = [_dur(p) for p, _ in clips]
    i = names.index("xmas")
    start = max(0.0, sum(lens[:i]) - 0.4 * i)
    dur = lens[i] + 0.4
    wav = synth(dur, out.with_suffix(".carol.wav"))
    tmp = out.with_suffix(".tmp.mp4")
    d = int(start * 1000)
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", str(out.resolve()), "-i", str(wav.resolve()),
                    "-filter_complex", f"[1:a]adelay={d}|{d},volume=0.9[c];[0:a][c]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]",
                    "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", str(tmp.resolve())], check=True)
    tmp.replace(out)
    wav.unlink(missing_ok=True)
    print(f"  🎄 캐롤 입힘 ({start:.1f}초부터 {dur:.1f}초)")


def make_play(out: Path, seed: int | None = None, base: str = APP, headed=False, scenes: list[str] | None = None,
              voice: bool = True, reuse: bool = False, snow: bool | None = None, avoid: list[str] | None = None) -> dict:
    seed = seed if seed is not None else int(time.time()) % 1_000_000
    if snow is None:  # 자동: 겨울 시즌이면 겨울판
        snow = winter_season()
    cfg = plan(seed, base, snow)
    if scenes:  # 시험: 장면 직접 고르기
        r = random.Random(seed)
        cfg["scenes"] = [(s, r.choice(SCENES[s][0]), r.choice(SCENES[s][1])) for s in scenes]
    print(f"▶ 플레이 영상 씨앗 {seed}: 사람 {cfg['n']}명 · {cfg['time']} · 장면 {[s for s, _, _ in cfg['scenes']]}")
    work = BASE / "cache" / f"play_{seed}"
    if reuse:  # 시험: 찍어 둔 장면으로 편집만
        caps = {s: c for s, _, c in cfg["scenes"]}
        clips = [(p, caps.get(p.stem.split("_", 1)[1])) for p in sorted(work.glob("[0-9][0-9]_*.mp4"))]
    else:
        clips = shoot(cfg, work, headed)
    r = random.Random(seed)
    meta = {
        "title": r.choice(TITLES),
        "sentences": [headline(cfg)] + [c for _, c in clips if c],
        "description": "내 강아지와 함께 걷는 3D 산책 게임, 투게독! 이웃 강아지들을 만나고, 인사하고, 사진도 찍어요. "
                       "설치 없이 폰 브라우저에서 바로 할 수 있어요.",
        "tags": ["강아지게임", "산책", "반려견", "한강", "모바일게임"],
    }
    # 🎙 내레이션: 찍힌 장면 순서대로 대본 → 낭독. 안 되면 내레이션 없이 (자막 + 음악)
    narr, spoken = None, None
    if voice:
        try:
            names = [p.stem.split("_", 1)[1] for p, _ in clips]
            script = write_play_script(cfg, names, [_dur(p) for p, _ in clips], avoid)
            print("  대본:\n" + "\n".join(f"   - {x}" for x in script["sentences"]))
            wav, spans, spoken = narration(script["sentences"], work, TONE)
            narr = (wav, spans)
            meta.update({k: script[k] for k in ("title", "sentences", "description", "tags") if script.get(k)})
        except Exception as e:
            print(f"  ⚠ 내레이션 실패 → 자막 + 음악만: {str(e)[:200]}")
    secs = edit(clips, cfg, out, narr)
    if cfg.get("snow"):
        add_carol(out, clips, cfg)
    print(f"  ✅ {out.name} ({secs:.1f}초{' · 내레이션 ' + spoken if spoken else ''})")
    return {**meta, "seed": seed, "cast": cfg["n"], "time": cfg["time"], "scenes": [s for s, _, _ in cfg["scenes"]],
            "voice": spoken}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int)
    ap.add_argument("--out", default=str(BASE / "output" / "play_test.mp4"))
    ap.add_argument("--base", default=APP)
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--scenes", help="쉼표로 (시험용)")
    ap.add_argument("--no-voice", action="store_true", help="내레이션 없이")
    ap.add_argument("--snow", action="store_true", help="❄️ 겨울판 강제 (붕어빵 트럭 · 크리스마스 트리 · 선물 · 눈 발자국)")
    ap.add_argument("--no-snow", action="store_true", help="겨울 시즌이어도 평소 영상으로")
    ap.add_argument("--reuse", action="store_true", help="촬영 건너뛰고 cache/play_<seed> 장면으로 편집만 (시험용)")
    a = ap.parse_args()
    Path(a.out).parent.mkdir(exist_ok=True)
    print(json.dumps(make_play(Path(a.out), a.seed, a.base, a.headed, a.scenes.split(",") if a.scenes else None, not a.no_voice, a.reuse, True if a.snow else (False if a.no_snow else None)), ensure_ascii=False, indent=1))
