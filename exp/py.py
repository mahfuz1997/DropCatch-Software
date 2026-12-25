"""One Python version: how long the start's imports take, the word tables, and one core scoring made-up names with their price."""
import sys, time; T0 = time.perf_counter()
import os, random, hashlib, gc, tempfile
sys.path.insert(0, ".")
import uvicorn
from dropcatch.web.app import create_app
t1 = time.perf_counter()
from dropcatch.db import DB
from dropcatch.scoring import bulk as B, text as T, price as P
from dropcatch.scoring.service import load_tables
gc.disable(); t = time.perf_counter(); load_tables(); tables = time.perf_counter() - t; gc.enable()
r = random.Random(7); words = sorted(w for w, z in T.english().items() if z >= 3.6 and 3 <= len(w) <= 9); usual = sorted(w for w, z in T.english().items() if z >= 4.4 and 3 <= len(w) <= 8)
def name():
    k = r.random(); w = r.choice
    s = (w(usual) + w(words) if k < .5 else w(words) + w(usual) + w(words) if k < .62 else w(words) if k < .7 else
         "".join(w("bcdfgklmnprstvz") + w("aeiou") for _ in range(r.randint(2, 4))) + w(["", "n", "r", "x", "ly"]) if k < .84 else
         w(words) + str(r.randint(1, 999)) if k < .92 else "".join(w("abcdefghijklmnopqrstuvwxyz") for _ in range(r.randint(3, 6))) if k < .97 else w(words) + "-" + w(words))
    return s + w([".com"] * 7 + [".net", ".org", ".io", ".ai"])
names = [name() for _ in range(5000)]
class Sales: keywords = {}
B._use({}, {}, None, {"usual": P.usual_of(None), "factor": 1.0, "wanted": [100.0] * 101, "cost": 10.0, "sales": None})
from dropcatch import whole as W
sink = []; W.put = lambda *a: sink.append(a)
B._score_names(names[:1000], {}, {}, ("x", {})); gc.collect(); gc.freeze()
best = 9e9
for _ in range(3):
    t = time.perf_counter(); B._score_names(names[1000:], {}, {}, ("x", {})); best = min(best, time.perf_counter() - t)
sum_ = hashlib.sha256(repr(sink[-1][2:]).encode()).hexdigest()[:10]
print("SEEN %-28s start's imports %4.0f ms, word tables %.2f s, scoring with price %4.0f us a name = %4.0f names a second, results %s" % (
    sys.argv[1] + " " + sys.version.split()[0], (t1 - T0) * 1e3, tables, best / 4000 * 1e6, 4000 / best, sum_), flush=True)
os._exit(0)
