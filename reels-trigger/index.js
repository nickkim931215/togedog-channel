// 릴스 발행 시각(KST 06:28/12:28/17:58/20:58 + 30분 뒤 예비)에 GitHub 'togedog reels' 워크플로우를 직접 시작한다.
// GitHub 무료 예약(schedule)이 몇 시간씩 늦거나 빠져서, 정확한 시각은 Cloudflare 예약이 맡는다.
// 비밀값: GH_TOKEN (fine-grained, togedog-channel 저장소 Actions: Read and write)
const URL = "https://api.github.com/repos/nickkim931215/togedog-channel/actions/workflows/reels.yml/dispatches";

async function dispatch(env) {
  let last = "";
  for (let i = 0; i < 3; i++) {
    const r = await fetch(URL, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.GH_TOKEN}`,
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "togedog-reels-trigger",
      },
      body: JSON.stringify({ ref: "main" }),
    });
    if (r.status === 204) return "ok";
    last = `${r.status} ${(await r.text()).slice(0, 200)}`;
    await new Promise((res) => setTimeout(res, 5000 * (i + 1)));
  }
  throw new Error("dispatch 실패: " + last);
}

export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(dispatch(env).then(() => console.log("dispatched", event.cron)));
  },
  // 수동 확인용: /run?key=… 는 안 만든다(공개 주소 없음). 상태 확인은 wrangler tail 로.
  async fetch() {
    return new Response("togedog-reels-trigger", { status: 404 });
  },
};
