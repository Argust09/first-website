import json
import urllib.request

API_URL = "http://localhost:8000/v1/chat"
MY_ARGUST_KEY = "argust_sk_Lz8rxiWL9hLPI96tOYoJTwbYez-yWnZR"

payload = json.dumps({"prompt": "Hello Argust! Who created you?"}).encode("utf-8")
req = urllib.request.Request(
    API_URL,
    data=payload,
    headers={
        "Content-Type": "application/json",
        "X-API-Key": MY_ARGUST_KEY,
    },
)

with urllib.request.urlopen(req) as response:
    print(response.read().decode("utf-8"))
