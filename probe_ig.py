"""인스타 토큰·주소 확인용(읽기 전용, 게시 안 함). 토큰 값은 출력하지 않는다."""
import os
import requests

uid, tok = os.environ["IG_USER_ID"], os.environ["IG_ACCESS_TOKEN"]
print("토큰 길이", len(tok), "끝 공백/줄바꿈", tok != tok.strip(), "시작 2글자", tok[:2], "공백 포함", any(c.isspace() for c in tok.strip()))
tok = tok.strip()
for host in ("graph.instagram.com", "graph.facebook.com"):
    for path, fields in ((uid, "username,account_type,media_count"), ("me", "id,name")):
        try:
            r = requests.get(f"https://{host}/v23.0/{path}", params={"fields": fields, "access_token": tok}, timeout=30)
            body = r.json() if r.content else {}
            if "error" in body:
                body = {k: body["error"].get(k) for k in ("type", "code", "message")}
            print(host, path if path == "me" else "IG_USER_ID", r.status_code, body)
        except Exception as e:
            print(host, path, "예외", type(e).__name__)
# recheck 1796113480
# recheck2 1796113556
# recheck3 1796113579
