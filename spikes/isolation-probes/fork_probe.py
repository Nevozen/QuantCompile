import json
import os
import time

started = 0
error = None
try:
    for _ in range(200):
        if os.fork() == 0:
            time.sleep(5)
            os._exit(0)
        started += 1
except OSError as exc:
    error = exc.strerror
print(json.dumps({"children_started": started, "error": error}), flush=True)
os._exit(0)
