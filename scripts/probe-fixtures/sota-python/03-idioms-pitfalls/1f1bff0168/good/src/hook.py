import json
import sys

event = json.loads(sys.stdin.buffer.read().decode("utf-8"))
print(event["name"])
