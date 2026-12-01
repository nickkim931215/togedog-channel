"""인스타 토큰·주소 확인용(읽기 전용, 게시 안 함). 토큰 값은 출력하지 않는다."""
import os
import requests

uid, tok = os.environ["IG_USER_ID"], os.environ["IG_ACCESS_TOKEN"]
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
