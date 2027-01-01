from api import *
from fastapi.testclient import TestClient

c = TestClient(app, base_url="http://127.0.0.1:8010")
key = c.put("/api/new", json=demo).json()
print(key, versions)
for action in ["Verify", "Synthesize", "Run"]:
    j = c.post(f"/api/{key}/{action}", json=demo).json()
    print(j, flush=True)
pool.shutdown()
for f in root.joinpath(key).glob("*/log"):
    print(f.read_text()[-500:])
