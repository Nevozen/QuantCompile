import sys

chunk = "x" * 65_536
while True:
    sys.stdout.write(chunk)
