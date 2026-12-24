"""Install the original probe natively, or translate its fixed CPython 3.14 layout."""
import hashlib
import importlib.util
import io
import marshal
import pathlib
import py_compile
import sys
import tempfile

target = pathlib.Path(sys.argv[1])
raw = target.read_bytes()
if raw[:4] == importlib.util.MAGIC_NUMBER:
    sys.exit(0)
if hashlib.sha256(raw).hexdigest() != '3779fd21ef6425764c4d2ba479630535e722f6fe6ca2f0ce793a0394d93de1de':
    raise ValueError("Unsupported probe binary")
# CPython 3.14 module co_consts, before and after the nested _interp code.
stream = io.BytesIO(raw)
stream.seek(1020)
constants = [marshal.load(stream) for _ in range(11)]
stream.seek(0xd4b)
constants.extend([None] + [marshal.load(stream) for _ in range(13)])
source = repr(constants[0]) + '\n' + 'c = ' + repr(constants) + '\n' + '''
import sys, math, json
def _interp(table, p):
    rows = sorted((float(x), float(y)) for x, y in table)
    if p <= rows[0][0]:
        return rows[0][1]
    if p >= rows[-1][0]:
        return rows[-1][1]
    for (x1, y1), (x2, y2) in zip(rows, rows[1:]):
        if x1 <= p <= x2:
            t = (math.log10(p)-math.log10(x1))/(math.log10(x2)-math.log10(x1))
            return y1 + t*(y2-y1)
    return rows[-1][1]

d = json.load(open(sys.argv[1]))
ads = str(d.get(c[12], c[13]))
T = int(round(float(d.get(c[14], 77))))
key = c[15] % (ads, T)
tables = {c[2]: list(zip(c[3:9:2], c[4:9:2]))}
tbl = (d.get(c[16]) or {}).get(key) or tables.get(key) or tables[c[2]]
for p in d.get(c[17]) or [d.get(c[18], c[7])]:
    print(c[19] % (ads, T, float(p), _interp(tbl, float(p))))
ph = {c[9]: c[23], c[10]: c[24]}
if isinstance(d.get(c[20]), dict):
    ph.update({k: float(v) for k,v in d[c[20]].items() if k in ph})
print(c[21] % ph[c[9]])
print(c[22] % ph[c[10]])
'''
with tempfile.TemporaryDirectory() as tmp:
    src = pathlib.Path(tmp) / 'dut49_probe.py'
    src.write_text(source)
    py_compile.compile(str(src), cfile=str(target), dfile=src.name, doraise=True,
                       invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
