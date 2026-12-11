"""Send one phrase to the Piper server and print how many audio bytes came back."""
import json
import os
import socket
import sys

s = socket.socket(socket.AF_UNIX)
s.connect(os.environ["NOVAOS_PIPER_SOCK"])
s.sendall((json.dumps({"text": " ".join(sys.argv[1:]) or "test", "length_scale": 1.0}) + "\n").encode())
total = 0
while True:
    data = s.recv(16384)
    if not data:
        break
    total += len(data)
print(total)
