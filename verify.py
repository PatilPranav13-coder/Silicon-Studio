from api import *
from fastapi.testclient import TestClient

c = TestClient(app)
key = c.put("/api/new", json=demo).json()
print(key, versions)
for action in ["Verify", "Synthesize", "Run"]:
    j = c.post(f"/api/{key}/{action}", json=demo).json()
    print(j, flush=True)
pool.shutdown()
for f in root.joinpath(key).glob("*/log"):
    print(f.read_text()[-500:])
