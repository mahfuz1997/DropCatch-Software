import socket, sys, time, urllib.request
sys.path.insert(0, ".")
from dropcatch import desktop, desktop_old
for name, f in (("asking an empty port, as before", lambda: desktop_old.ours(3999)), ("holding the port", lambda: desktop.hold(3999).close())):
    for _ in range(2):
        t = time.perf_counter(); f(); print("%-36s %7.1f ms" % (name, (time.perf_counter() - t) * 1000))
