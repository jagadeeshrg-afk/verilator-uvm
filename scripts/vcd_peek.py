"""Print value changes of selected signals from a VCD file as a compact table.
usage: vcd_peek.py <file.vcd> <t_start> <t_end> <scope-substring> <signal> [<signal> ...]
Times are in the VCD's time unit. Prints one row per time at which any selected signal changed.
"""
import sys

path, t0, t1, scope_sub = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
wanted = sys.argv[5:]

ids = {}          # vcd id -> signal name
scope = []
with open(path, encoding='ascii', errors='replace') as f:
    for line in f:
        s = line.split()
        if not s:
            continue
        if s[0] == '$scope':
            scope.append(s[2])
        elif s[0] == '$upscope':
            scope.pop()
        elif s[0] == '$var':
            name = s[4]
            full = '.'.join(scope)
            if name in wanted and scope_sub in full and name not in ids.values():
                ids[s[3]] = name
        elif s[0] == '$enddefinitions':
            break
    cur = {n: '?' for n in wanted}
    t = 0
    changed = False
    rows = []

    def flush():
        if changed and t0 <= t <= t1:
            rows.append((t, dict(cur)))

    for line in f:
        line = line.strip()
        if not line:
            continue
        if line[0] == '#':
            flush()
            t = int(line[1:])
            changed = False
            if t > t1:
                break
        elif line[0] in '01xzXZ':
            i = line[1:]
            if i in ids:
                cur[ids[i]] = line[0]
                changed = True
        elif line[0] in 'bB':
            v, i = line[1:].split()
            if i in ids:
                cur[ids[i]] = str(int(v, 2)) if set(v) <= set('01') else v
                changed = True
    flush()

missing = [w for w in wanted if w not in ids.values()]
if missing:
    print('not found in scope containing %r: %s' % (scope_sub, ', '.join(missing)))
print('%10s  ' % 'time' + '  '.join('%-*s' % (max(len(w), 3), w) for w in wanted))
for t, vals in rows:
    print('%10d  ' % t + '  '.join('%-*s' % (max(len(w), 3), vals[w]) for w in wanted))
print('(%d rows)' % len(rows))
