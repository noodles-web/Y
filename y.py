#!/usr/bin/env python3
"""Y — control center minimaliste pour Linux (Nobara / Fedora / KDE)."""
import glob, json, os, re, select, shlex, shutil, socket, subprocess, sys
import random, signal, termios, threading, time, traceback, tty, unicodedata

VERSION = "1.2"
R, B = "\033[0m", "\033[1m"
def col(n): return "\033[38;5;%dm" % n
FG, MUT, ACC, WARN, BAD = col(252), col(243), col(111), col(179), col(167)
ENV = dict(os.environ, LC_ALL="C")
PAGE = os.sysconf("SC_PAGE_SIZE")
HZ = os.sysconf("SC_CLK_TCK")
ANSI = re.compile(r"\033\[[0-9;?]*[A-Za-z]")
BLOCKS = "▁▂▃▄▅▆▇█"
NAMES = ["Aperçu", "CPU", "Mémoire", "Stockage", "Réseau", "GPU", "Processus", "Système", "Contrôle", "Historique", "Gaming", "Conteneurs", "Ports", "Journal", "Mises à jour", "Focus", "Snake", "2048"]

# ───────────────────────── utilitaires ─────────────────────────
def rd(path, default=""):
    try:
        with open(path) as f:
            return f.read().strip()
    except Exception:
        return default

def sh(args, t=2):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=t, env=ENV)
        return r.stdout.strip()
    except Exception:
        return ""

_cache = {}
def cached(key, ttl, fn):
    now = time.time()
    v = _cache.get(key)
    if v and now - v[0] < ttl:
        return v[1]
    r = fn()
    _cache[key] = (now, r)
    return r

def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None

def hb(n):
    n = float(n)
    for u in ("o", "Ko", "Mo", "Go", "To"):
        if n < 1024 or u == "To":
            return ("%.0f %s" % (n, u)) if u == "o" else ("%.1f %s" % (n, u))
        n /= 1024

def rate(n): return hb(n) + "/s"

def dur(sec):
    sec = int(sec)
    d, r = divmod(sec, 86400)
    h, r = divmod(r, 3600)
    m = r // 60
    return (("%d j " % d) if d else "") + (("%d h " % h) if (h or d) else "") + ("%d min" % m)

def vlen(s): return len(ANSI.sub("", s))
def pad(s, w): return s + " " * max(0, w - vlen(s))

def tone(p): return ACC if p < 70 else (WARN if p < 90 else BAD)

def bar(p, w=22):
    p = max(0.0, min(100.0, p))
    f = int(round(w * p / 100))
    return tone(p) + "━" * f + MUT + "─" * (w - f) + R

def spark(vals, top=None, w=60):
    vals = list(vals)[-w:]
    if not vals:
        return ""
    t = top or max(vals) or 1
    return ACC + "".join(BLOCKS[min(7, int(max(0, v) / t * 7.999))] for v in vals) + R

def kv(k, v, w=16): return "%s%-*s%s%s%s%s" % (MUT, w, k, R, FG, v, R)

def meter(label, pct, right=""):
    return "%s%-16s%s%s %s%3.0f%%%s  %s%s%s" % (MUT, label, R, bar(pct), FG, pct, R, MUT, right, R)

def title(t): return ["", ACC + t + R]

# ───────────────────────── collecte ─────────────────────────
def mem():
    m = {}
    for l in rd("/proc/meminfo").splitlines():
        try:
            k, v = l.split(":")
            m[k] = int(v.split()[0]) * 1024
        except Exception:
            pass
    return m

def lscpu():
    d = {}
    for l in sh(["lscpu"]).splitlines():
        if ":" in l:
            k, v = l.split(":", 1)
            d[k.strip()] = v.strip()
    return d

def cpu_model():
    for l in rd("/proc/cpuinfo").splitlines():
        if l.startswith("model name"):
            return l.split(":", 1)[1].strip()
    return cached("lscpu", 3600, lscpu).get("Model name", "inconnu")

def freq():
    v = [int(x) for x in (rd(p) for p in glob.glob("/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq")) if x.isdigit()]
    return sum(v) / len(v) / 1000 if v else None

def temps():
    out = []
    for h in sorted(glob.glob("/sys/class/hwmon/hwmon*")):
        n = rd(h + "/name")
        for f in sorted(glob.glob(h + "/temp*_input")):
            v = rd(f)
            if v.lstrip("-").isdigit():
                lab = rd(f.replace("_input", "_label")) or os.path.basename(f).split("_")[0]
                t = int(v) / 1000
                if 0 < t < 130:
                    out.append((n, lab, t))
    return out

def fans():
    out = []
    for h in sorted(glob.glob("/sys/class/hwmon/hwmon*")):
        n = rd(h + "/name")
        for f in sorted(glob.glob(h + "/fan*_input")):
            v = rd(f)
            if v.isdigit():
                out.append((n, os.path.basename(f).split("_")[0], int(v)))
    return out

def bat():
    out = []
    for b in sorted(glob.glob("/sys/class/power_supply/BAT*")):
        cap = rd(b + "/capacity")
        if cap.isdigit():
            st = {"Charging": "en charge", "Discharging": "sur batterie", "Full": "chargée"}.get(rd(b + "/status"), rd(b + "/status").lower())
            out.append((os.path.basename(b), int(cap), st))
    return out

SKIP = ("/var/lib/containers", "/var/lib/docker", "/var/lib/flatpak/", "/snap")
FST = {"ext2", "ext3", "ext4", "xfs", "btrfs", "vfat", "exfat", "f2fs", "ntfs", "ntfs3", "fuseblk", "zfs"}
def disks():
    out, seen = [], set()
    for l in rd("/proc/mounts").splitlines():
        p = l.split()
        if len(p) < 3 or p[2] not in FST:
            continue
        dev, mp = p[0], p[1].replace("\\040", " ")
        if dev in seen or mp.startswith(SKIP):
            continue
        seen.add(dev)
        try:
            s = os.statvfs(mp)
        except OSError:
            continue
        tot = s.f_blocks * s.f_frsize
        free = s.f_bavail * s.f_frsize
        used = tot - s.f_bfree * s.f_frsize
        if tot <= 0:
            continue
        out.append(dict(mp=mp, dev=dev, fs=p[2], total=tot, used=used, pct=100.0 * used / max(1, used + free)))
    out.sort(key=lambda d: (d["mp"] != "/", d["mp"]))
    return out

def blk():
    out = []
    for l in sh(["lsblk", "-dnP", "-o", "NAME,SIZE,TYPE,ROTA,TRAN,MODEL"]).splitlines():
        try:
            d = dict(t.split("=", 1) for t in shlex.split(l))
        except Exception:
            continue
        if d.get("TYPE") == "disk" and not d.get("NAME", "").startswith(("zram", "loop")):
            out.append(d)
    return out

VEND = {"0x10de": "NVIDIA", "0x1002": "AMD", "0x8086": "Intel"}
def nvidia():
    res = []
    q = "utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw"
    for l in sh(["nvidia-smi", "--query-gpu=" + q, "--format=csv,noheader,nounits"]).splitlines():
        v = [x.strip() for x in l.split(",")]
        if len(v) >= 5:
            mu, mt = num(v[1]), num(v[2])
            res.append(dict(util=num(v[0]), vu=mu * 1048576 if mu is not None else None,
                            vt=mt * 1048576 if mt is not None else None, temp=num(v[3]), power=num(v[4])))
    return res

def gname(slot, vend):
    def f():
        try:
            p = shlex.split(sh(["lspci", "-mm", "-s", slot]))
            return p[2] + " " + p[3]
        except Exception:
            return vend
    return cached("gname" + slot, 3600, f)

def gpus():
    out, nv, ni = [], None, 0
    for c in sorted(glob.glob("/sys/class/drm/card[0-9]")):
        dev = os.path.realpath(c + "/device")
        vid = rd(dev + "/vendor")
        vend = VEND.get(vid, vid or "GPU")
        drv = os.path.basename(os.path.realpath(dev + "/driver")) if os.path.exists(dev + "/driver") else "—"
        g = dict(name=gname(os.path.basename(dev), vend), driver=drv, util=None, vu=None, vt=None, temp=None, power=None)
        b = rd(dev + "/gpu_busy_percent")
        if b.isdigit():
            g["util"] = float(b)
        vu, vt = rd(dev + "/mem_info_vram_used"), rd(dev + "/mem_info_vram_total")
        if vu.isdigit() and vt.isdigit():
            g["vu"], g["vt"] = float(vu), float(vt)
        for t in glob.glob(dev + "/hwmon/hwmon*/temp1_input"):
            if rd(t).isdigit():
                g["temp"] = int(rd(t)) / 1000
        p = glob.glob(dev + "/hwmon/hwmon*/power1_average")
        if p and rd(p[0]).isdigit():
            g["power"] = int(rd(p[0])) / 1e6
        if vid == "0x10de":
            if nv is None:
                nv = cached("nv", 2, nvidia)
            if ni < len(nv):
                g.update(nv[ni])
                ni += 1
        out.append(g)
    return out

def screens():
    out = []
    for st in sorted(glob.glob("/sys/class/drm/card*-*/status")):
        if rd(st) == "connected":
            d = os.path.dirname(st)
            modes = rd(d + "/modes").splitlines()
            out.append((os.path.basename(d).split("-", 1)[1], modes[0] if modes else "?"))
    return out

def ipinfo():
    try:
        return json.loads(sh(["ip", "-j", "addr"]) or "[]")
    except Exception:
        return []

def route():
    try:
        return json.loads(sh(["ip", "-j", "route", "show", "default"]) or "[]")
    except Exception:
        return []

def wifi():
    for l in sh(["nmcli", "-t", "-f", "ACTIVE,SSID,SIGNAL,RATE", "dev", "wifi"], 4).splitlines():
        p = l.split(":")
        if p and p[0] == "yes" and len(p) >= 4:
            return ":".join(p[1:-2]).replace("\\", ""), p[-2], p[-1]
    return None

def osrel():
    d = {}
    for l in rd("/etc/os-release").splitlines():
        if "=" in l:
            k, v = l.split("=", 1)
            d[k] = v.strip('"')
    return d

def pkgs():
    def f():
        r = len(sh(["rpm", "-qa"], 10).splitlines()) if shutil.which("rpm") else 0
        fl = len(sh(["flatpak", "list", "--app"], 5).splitlines()) if shutil.which("flatpak") else 0
        return r, fl
    return cached("pkgs", 1800, f)

def plasma():
    return cached("plasma", 3600, lambda: sh(["plasmashell", "--version"]).replace("plasmashell", "").strip())

def failed():
    return cached("failed", 15, lambda: [l.split()[0] for l in sh(["systemctl", "--failed", "--no-legend", "--plain"]).splitlines() if l.strip()])

def dmi(k): return rd("/sys/class/dmi/id/" + k) or "—"

# ───────────────────────── échantillonneur ─────────────────────────
class Sampler:
    def __init__(s):
        s.sort = "cpu"
        s.cpu_pct, s.cores, s.rx, s.tx, s.top = 0.0, [], 0.0, 0.0, []
        s.hist, s.rxh, s.txh = [], [], []
        s.t = time.time()
        s.cpu, s.net, s.proc = s._cpu(), s._net(), s._procs()

    def _cpu(s):
        out = []
        for l in rd("/proc/stat").splitlines():
            if l.startswith("cpu"):
                p = l.split()
                v = list(map(int, p[1:9]))
                out.append((sum(v), v[3] + v[4]))
        return out

    def _net(s):
        d = {}
        for l in rd("/proc/net/dev").splitlines()[2:]:
            if ":" in l:
                k, v = l.split(":", 1)
                k, f = k.strip(), v.split()
                if k != "lo" and len(f) >= 9:
                    d[k] = (int(f[0]), int(f[8]))
        return d

    def _procs(s):
        d = {}
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            try:
                st = open("/proc/%s/stat" % pid).read()
                i = st.rfind(")")
                name = st[st.find("(") + 1:i]
                f = st[i + 2:].split()
                rss = int(open("/proc/%s/statm" % pid).read().split()[1]) * PAGE
                d[pid] = (name, int(f[11]) + int(f[12]), rss)
            except Exception:
                continue
        return d

    def update(s):
        now = time.time()
        dt = max(now - s.t, 1e-3)
        c = s._cpu()
        pc = []
        for a, b in zip(s.cpu, c):
            dtot, didle = b[0] - a[0], b[1] - a[1]
            pc.append(100.0 * (1 - didle / dtot) if dtot > 0 else 0.0)
        if pc:
            s.cpu_pct, s.cores = pc[0], pc[1:]
        s.hist = (s.hist + [s.cpu_pct])[-60:]
        n = s._net()
        rx = tx = 0
        for k, (r_, t_) in n.items():
            if k in s.net:
                rx += max(0, r_ - s.net[k][0])
                tx += max(0, t_ - s.net[k][1])
        s.rx, s.tx = rx / dt, tx / dt
        s.rxh, s.txh = (s.rxh + [s.rx])[-60:], (s.txh + [s.tx])[-60:]
        p = s._procs()
        top = []
        for pid, (name, ticks, rss) in p.items():
            prev = s.proc.get(pid)
            cp = 100.0 * (ticks - prev[1]) / HZ / dt if prev and prev[1] <= ticks else 0.0
            top.append((cp, rss, pid, name))
        s.top = top
        s.cpu, s.net, s.proc, s.t = c, n, p, now

# ───────────────────────── vues ─────────────────────────
def v_overview(s, W, H):
    m = mem()
    used = m.get("MemTotal", 0) - m.get("MemAvailable", 0)
    L = [""]
    L.append(meter("Processeur", s.cpu_pct, cpu_model()[:44]))
    L.append(meter("Mémoire", 100.0 * used / max(1, m["MemTotal"]), "%s / %s" % (hb(used), hb(m["MemTotal"]))))
    if m.get("SwapTotal"):
        su = m["SwapTotal"] - m["SwapFree"]
        L.append(meter("Swap", 100.0 * su / m["SwapTotal"], "%s / %s" % (hb(su), hb(m["SwapTotal"]))))
    for g in gpus():
        if g["util"] is not None:
            L.append(meter("GPU", g["util"], g["name"][:44]))
    for d in disks()[:3]:
        L.append(meter("Disque " + d["mp"][:8], d["pct"], "%s / %s" % (hb(d["used"]), hb(d["total"]))))
    for n, p, st in bat():
        L.append(meter("Batterie", p, st))
    L.append("")
    L.append(kv("Réseau", "↓ %s     ↑ %s" % (rate(s.rx), rate(s.tx))))
    tt = temps()
    if tt:
        h = max(tt, key=lambda x: x[2])
        L.append(kv("Température", "%.0f °C  %s%s %s%s" % (h[2], MUT, h[0], h[1], R)))
    L.append(kv("Activité CPU", spark(s.hist, 100)))
    L += title("Système")
    L.append(kv("OS", osrel().get("PRETTY_NAME", "Linux")))
    L.append(kv("Noyau", os.uname().release))
    up = num(rd("/proc/uptime").split()[0]) if rd("/proc/uptime") else 0
    L.append(kv("Uptime", dur(up)))
    L.append(kv("Charge", "  ".join("%.2f" % x for x in os.getloadavg())))
    return L

def v_cpu(s, W, H):
    ci = cached("lscpu", 3600, lscpu)
    L = [""]
    L.append(kv("Modèle", cpu_model()))
    L.append(kv("Cœurs / threads", "%s × %s / %d" % (ci.get("Core(s) per socket", "?"), ci.get("Socket(s)", "1"), os.cpu_count() or 0)))
    f, mx = freq(), num(ci.get("CPU max MHz"))
    ftxt = "—" if f is None else "%.0f MHz" % f
    if f is not None and mx:
        ftxt += "   (max %.0f)" % mx
    L.append(kv("Fréquence", ftxt))
    L.append(kv("Gouverneur", rd("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor") or "—"))
    L.append(kv("Cache L3", ci.get("L3 cache", "—")))
    L.append(kv("Charge", "  ".join("%.2f" % x for x in os.getloadavg())))
    L += title("Utilisation")
    L.append(meter("Global", s.cpu_pct))
    L.append(kv("60 s", spark(s.hist, 100)))
    L.append("")
    half = (len(s.cores) + 1) // 2
    for i in range(half):
        j = i + half
        a = "%s%2d%s %s %s%3.0f%%%s" % (MUT, i, R, bar(s.cores[i], 16), FG, s.cores[i], R)
        b = "%s%2d%s %s %s%3.0f%%%s" % (MUT, j, R, bar(s.cores[j], 16), FG, s.cores[j], R) if j < len(s.cores) else ""
        L.append(pad(a, 34) + b)
    tt, ff = temps(), fans()
    if tt or ff:
        L += title("Capteurs")
        for n, lab, t in tt[:12]:
            L.append(kv("%s %s" % (n, lab), "%s%.0f °C%s" % (tone(t), t, R), 28))
        for n, lab, r_ in ff[:4]:
            L.append(kv("%s %s" % (n, lab), "%d tr/min" % r_, 28))
    return L

def v_mem(s, W, H):
    m = mem()
    tot = m["MemTotal"]
    used = tot - m["MemAvailable"]
    L = [""]
    L.append(meter("RAM", 100.0 * used / tot, "%s / %s" % (hb(used), hb(tot))))
    if m.get("SwapTotal"):
        su = m["SwapTotal"] - m["SwapFree"]
        L.append(meter("Swap", 100.0 * su / m["SwapTotal"], "%s / %s" % (hb(su), hb(m["SwapTotal"]))))
    L += title("Détail")
    for k, lab in (("MemAvailable", "Disponible"), ("Cached", "Cache"), ("Buffers", "Tampons"),
                   ("Shmem", "Partagée"), ("Slab", "Noyau (slab)"), ("Dirty", "En écriture")):
        if k in m:
            L.append(kv(lab, hb(m[k])))
    sw = rd("/proc/swaps").splitlines()[1:]
    if sw:
        L += title("Espaces de swap")
        for l in sw:
            p = l.split()
            if len(p) >= 4:
                L.append(kv(p[0], "%s  ·  %s utilisés  ·  %s" % (hb(int(p[2]) * 1024), hb(int(p[3]) * 1024), p[1]), 22))
    L += title("Plus gros consommateurs")
    for cp, rss, pid, name in sorted(s.top, key=lambda x: x[1], reverse=True)[:6]:
        L.append("%s%-26s%s%s%10s%s" % (FG, name[:26], R, MUT, hb(rss), R))
    return L

def v_disks(s, W, H):
    L = title("Périphériques")
    for d in blk():
        kind = "SSD" if d.get("ROTA") == "0" else "HDD"
        tran = (d.get("TRAN") or "").upper()
        L.append("%s%-10s%s%s%-10s%s%s%-6s%-6s%s%s" % (FG, d["NAME"], R, FG, d.get("SIZE", ""), R, MUT, kind, tran, R, (d.get("MODEL") or "").strip()))
    L += title("Volumes montés")
    for d in disks():
        L.append(meter(d["mp"][:14], d["pct"], "%s / %s  ·  %s" % (hb(d["used"]), hb(d["total"]), d["fs"])))
    return L

def v_net(s, W, H):
    L = [""]
    L.append(kv("Débit ↓", rate(s.rx)))
    L.append(kv("Débit ↑", rate(s.tx)))
    L.append(kv("↓ 60 s", spark(s.rxh)))
    L.append(kv("↑ 60 s", spark(s.txh)))
    L += title("Connectivité")
    rt = cached("route", 5, route)
    if rt:
        L.append(kv("Passerelle", "%s via %s" % (rt[0].get("gateway", "—"), rt[0].get("dev", "?"))))
    dns = [l.split()[1] for l in rd("/etc/resolv.conf").splitlines() if l.startswith("nameserver")]
    L.append(kv("DNS", "  ".join(dns) or "—"))
    w = cached("wifi", 10, wifi)
    if w:
        L.append(kv("Wi-Fi", "%s  ·  signal %s %%  ·  %s" % w))
    est = len(sh(["ss", "-H", "-tun", "state", "established"]).splitlines())
    lis = len(sh(["ss", "-H", "-tuln"]).splitlines())
    L.append(kv("Connexions", "%d établies  ·  %d ports en écoute" % (est, lis)))
    for i in cached("ip", 3, ipinfo):
        n = i.get("ifname", "?")
        if n == "lo" or n.startswith(("veth", "docker", "br-", "virbr")):
            continue
        L += ["", "%s%s%s  %s%s%s" % (B + FG, n, R, MUT, i.get("operstate", "?").lower(), R)]
        L.append(kv("MAC", i.get("address", "—")))
        for a in i.get("addr_info", []):
            if a.get("family") == "inet6" and a.get("scope") != "global":
                continue
            L.append(kv("IPv4" if a.get("family") == "inet" else "IPv6", "%s/%s" % (a.get("local"), a.get("prefixlen"))))
    return L

def v_gpu(s, W, H):
    L = [""]
    g = gpus()
    if not g:
        L.append(kv("GPU", "aucun détecté"))
    for i, x in enumerate(g):
        if i:
            L.append("")
        L.append(B + FG + x["name"] + R)
        L.append(kv("Pilote", x["driver"]))
        if x["util"] is not None:
            L.append(meter("Utilisation", x["util"]))
        if x["vt"] and x["vu"] is not None:
            L.append(meter("VRAM", 100.0 * x["vu"] / x["vt"], "%s / %s" % (hb(x["vu"]), hb(x["vt"]))))
        if x["temp"] is not None:
            L.append(kv("Température", "%.0f °C" % x["temp"]))
        if x["power"] is not None:
            L.append(kv("Puissance", "%.0f W" % x["power"]))
    L += title("Affichage")
    for n, mode in screens():
        L.append(kv(n, mode))
    L.append(kv("Session", os.environ.get("XDG_SESSION_TYPE", "?")))
    L.append(kv("Bureau", ("%s %s" % (os.environ.get("XDG_CURRENT_DESKTOP", "?"), plasma())).strip()))
    return L

def v_proc(s, W, H):
    n = max(5, H - 12)
    idx = 0 if s.sort == "cpu" else 1
    rows = sorted(s.top, key=lambda x: x[idx], reverse=True)[:n]
    L = ["", "%sTri : %s   ·   100 %% = 1 cœur   ·   touche s pour changer%s" % (MUT, "CPU" if s.sort == "cpu" else "mémoire", R), ""]
    L.append("%s%7s  %-28s%8s%12s%s" % (MUT, "PID", "PROCESSUS", "CPU", "MÉM", R))
    for cp, rss, pid, name in rows:
        L.append("%s%7s  %s%-28s%s%s%7.1f%%%s%s%12s%s" % (MUT, pid, FG, name[:28], R, tone(min(cp, 100)), cp, R, MUT, hb(rss), R))
    L.append("")
    L.append(kv("Processus", str(len(s.top)), 12))
    return L

def v_sys(s, W, H):
    o = osrel()
    up = num(rd("/proc/uptime").split()[0]) if rd("/proc/uptime") else 0
    rpm, fp = pkgs()
    fl = failed()
    fw = cached("fw", 30, lambda: sh(["firewall-cmd", "--state"]))
    L = [""]
    L.append(kv("OS", o.get("PRETTY_NAME", "Linux")))
    L.append(kv("Noyau", os.uname().release))
    L.append(kv("Architecture", os.uname().machine))
    L.append(kv("Hôte", socket.gethostname()))
    L.append(kv("Utilisateur", os.environ.get("USER", "?")))
    L.append(kv("Shell", os.path.basename(os.environ.get("SHELL", "?"))))
    L.append(kv("Session", "%s · %s %s" % (os.environ.get("XDG_SESSION_TYPE", "?"), os.environ.get("XDG_CURRENT_DESKTOP", "?"), plasma())))
    L += title("Temps")
    L.append(kv("Démarré", time.strftime("%d/%m/%Y %H:%M", time.localtime(time.time() - up))))
    L.append(kv("Uptime", dur(up)))
    L.append(kv("Charge", "  ".join("%.2f" % x for x in os.getloadavg())))
    L += title("Logiciel")
    L.append(kv("Paquets RPM", str(rpm)))
    L.append(kv("Flatpak", str(fp)))
    L += title("Sécurité & services")
    L.append(kv("Pare-feu", "actif" if "running" in fw else "inactif ou inconnu"))
    L.append(kv("SELinux", cached("se", 60, lambda: sh(["getenforce"])) or "—"))
    L.append(kv("Services en échec", ("%s%d%s  %s" % (WARN if fl else FG, len(fl), R, MUT + ", ".join(fl[:4]) + R)) if fl else "0"))
    L += title("Matériel")
    L.append(kv("Modèle", "%s %s" % (dmi("sys_vendor"), dmi("product_name"))))
    L.append(kv("Carte mère", "%s %s" % (dmi("board_vendor"), dmi("board_name"))))
    L.append(kv("BIOS", "%s (%s)" % (dmi("bios_version"), dmi("bios_date"))))
    return L

# ───────────────────────── extensions 1.1 ─────────────────────────
SCORE_FILE = os.path.expanduser("~/.local/share/y/snake_best")

_bg = {}
def bg(key, ttl, fn, default=None):
    """Exécute fn en arrière-plan, renvoie la dernière valeur connue (None = en cours)."""
    v = _bg.get(key)
    now = time.time()
    if v is None:
        v = _bg[key] = dict(t=0, val=default, run=False)
    if not v["run"] and now - v["t"] >= ttl:
        v["run"] = True
        def work():
            try:
                v["val"] = fn()
            except Exception:
                pass
            v["t"] = time.time()
            v["run"] = False
        threading.Thread(target=work, daemon=True).start()
    return v["val"]

def ping_ms(host):
    def f():
        out = sh(["ping", "-c", "1", "-W", "1", host], 3)
        m = re.search(r"time=([0-9.]+)", out)
        return float(m.group(1)) if m else -1.0
    return bg("ping" + host, 5, f)

def v_net_plus(s, W, H):
    L = v_net(s, W, H)
    L += title("Latence")
    rt = cached("route", 5, route)
    targets = []
    if rt and rt[0].get("gateway"):
        targets.append(("Passerelle", rt[0]["gateway"]))
    targets.append(("Internet", "1.1.1.1"))
    for lab, host in targets:
        ms = ping_ms(host)
        if ms is None:
            L.append(kv(lab, MUT + "mesure en cours…" + R))
        elif ms < 0:
            L.append(kv(lab, "%sinjoignable%s  %s%s%s" % (WARN, R, MUT, host, R)))
        else:
            L.append(kv(lab, "%s%.1f ms%s  %s%s%s" % (tone(min(ms, 100)), ms, R, MUT, host, R)))
    return L

def ports():
    d = {}
    for l in sh(["ss", "-H", "-tulnp"], 3).splitlines():
        p = l.split()
        if len(p) < 5:
            continue
        addr, _, port = p[4].rpartition(":")
        m = re.search(r'\(\("([^"]+)"', l)
        exposed = not (addr.startswith("127.") or addr in ("[::1]", "::1"))
        k = (p[0], port)
        prev = d.get(k)
        d[k] = (m.group(1) if m else (prev[0] if prev else "—"), exposed or (prev[1] if prev else False))
    rows = [(k[0], k[1], v[0], v[1]) for k, v in d.items()]
    rows.sort(key=lambda r: (not r[3], int(r[1]) if r[1].isdigit() else 0))
    return rows

def v_ports(s, W, H):
    rows = cached("ports", 3, ports)
    ex = sum(1 for r in rows if r[3])
    L = ["", kv("En écoute", "%d ports  ·  %s%d exposés au réseau%s" % (len(rows), WARN if ex else FG, ex, R))]
    L += ["", "%s%-6s%-8s%-24s%s%s" % (MUT, "PROTO", "PORT", "PROCESSUS", "PORTÉE", R)]
    for proto, port, proc, exp in rows[:max(5, H - 13)]:
        L.append("%s%-6s%s%-8s%-24s%s%s" % (MUT, proto, FG, port, proc[:22], (WARN + "réseau") if exp else (MUT + "local"), R))
    L += ["", MUT + "Les noms de processus complets nécessitent : sudo ss -tulnp" + R]
    return L

def journal():
    out = sh(["journalctl", "-p", "3", "-b", "-n", "14", "--no-pager", "-o", "json"], 5)
    rows = []
    for l in out.splitlines():
        try:
            d = json.loads(l)
        except Exception:
            continue
        msg = d.get("MESSAGE")
        if not isinstance(msg, str):
            msg = "[données binaires]"
        ts = int(d.get("__REALTIME_TIMESTAMP", "0")) / 1e6
        rows.append((ts, d.get("SYSLOG_IDENTIFIER") or d.get("_COMM") or "?", msg.replace("\n", " ")))
    return rows[::-1]

def v_journal(s, W, H):
    rows = bg("journal", 10, journal)
    L = title("Erreurs du démarrage en cours")
    if rows is None:
        L.append(kv("État", "lecture du journal…"))
        return L
    if not rows:
        L.append(kv("Journal", "aucune erreur lisible"))
        return L
    room = max(20, W - 32)
    for ts, ident, msg in rows[:max(4, H - 10)]:
        L.append("%s%s  %s%-16s%s %s%s%s" % (MUT, time.strftime("%H:%M:%S", time.localtime(ts)), FG, ident[:16], R, MUT, msg[:room], R))
    return L

def upd_check():
    rpm = []
    for l in sh(["dnf", "check-update", "-q"], 120).splitlines():
        p = l.split()
        if len(p) >= 3 and "." in p[0] and any(ch.isdigit() for ch in p[1]) and not l.startswith(" "):
            rpm.append((p[0], p[1]))
    fp = []
    if shutil.which("flatpak"):
        fp = [l.split("\t")[0] for l in sh(["flatpak", "remote-ls", "--updates", "--columns=application"], 40).splitlines() if l.strip()]
    return dict(rpm=rpm, fp=fp, t=time.time())

def v_upd(s, W, H):
    r = bg("upd", 1800, upd_check)
    L = title("Mises à jour disponibles")
    if r is None:
        L.append(kv("État", "vérification en cours…"))
        L.append(MUT + "Interrogation des dépôts, quelques secondes." + R)
        return L
    L.append(kv("Paquets RPM", str(len(r["rpm"]))))
    L.append(kv("Flatpak", str(len(r["fp"]))))
    L.append(kv("Vérifié à", time.strftime("%H:%M", time.localtime(r["t"]))))
    if r["rpm"]:
        L += title("Paquets")
        n = max(4, H - 17)
        for name, ver in r["rpm"][:n]:
            L.append("%s%-36s%s%s%s%s" % (FG, name[:36], R, MUT, ver[:30], R))
        if len(r["rpm"]) > n:
            L.append("%s… et %d autres%s" % (MUT, len(r["rpm"]) - n, R))
    L += ["", MUT + "Appliquer : Nobara Updater, ou sudo dnf upgrade" + R]
    return L

class Snake:
    DIRS = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}

    def __init__(s):
        v = rd(SCORE_FILE)
        s.best = int(v) if v.isdigit() else 0
        s.reset()

    def reset(s):
        cols, rows = shutil.get_terminal_size((100, 32))
        s.gw = max(10, min(30, (cols - 10) // 2))
        s.gh = max(6, min(16, rows - 16))
        cx, cy = s.gw // 2, s.gh // 2
        s.body = [(cx, cy), (cx - 1, cy), (cx - 2, cy)]
        s.dir = s.pending = (1, 0)
        s.score, s.speed = 0, 0.14
        s.over = s.paused = s.started = False
        s.last = time.time()
        s.food = s.place()

    def place(s):
        taken = set(s.body)
        free = [(x, y) for x in range(s.gw) for y in range(s.gh) if (x, y) not in taken]
        return random.choice(free) if free else None

    def save(s):
        try:
            os.makedirs(os.path.dirname(SCORE_FILE), exist_ok=True)
            with open(SCORE_FILE, "w") as f:
                f.write(str(s.best))
        except OSError:
            pass

    def turn(s, name):
        d = s.DIRS[name]
        if s.over or d == (-s.dir[0], -s.dir[1]):
            return
        s.pending = d
        if not s.started or s.paused:
            s.last = time.time()
        s.started, s.paused = True, False

    def toggle(s):
        if s.over:
            return
        if not s.started:
            s.started = True
        else:
            s.paused = not s.paused
        s.last = time.time()

    def tick(s):
        if s.over or s.paused or not s.started:
            return
        now = time.time()
        if now - s.last < s.speed:
            return
        s.last = now
        s.dir = s.pending
        nx, ny = s.body[0][0] + s.dir[0], s.body[0][1] + s.dir[1]
        if not (0 <= nx < s.gw and 0 <= ny < s.gh) or (nx, ny) in s.body[:-1]:
            s.over = True
            if s.score > s.best:
                s.best = s.score
                s.save()
            return
        s.body.insert(0, (nx, ny))
        if (nx, ny) == s.food:
            s.score += 1
            s.speed = max(0.06, 0.14 - 0.003 * s.score)
            s.food = s.place()
            if s.food is None:
                s.over = True
                if s.score > s.best:
                    s.best = s.score
                    s.save()
        else:
            s.body.pop()

GAME = None
def game():
    global GAME
    if GAME is None:
        GAME = Snake()
    return GAME

def v_snake(s, W, H):
    g = game()
    left = " " * max(0, (W - 2 * g.gw - 2) // 2)
    body, head = set(g.body), g.body[0]
    L = ["", left + "%sScore %s%d%s     %sRecord %s%d%s" % (MUT, FG, g.score, R, MUT, FG, g.best, R), ""]
    L.append(left + MUT + "┌" + "──" * g.gw + "┐" + R)
    for y in range(g.gh):
        row = []
        for x in range(g.gw):
            if (x, y) == head:
                row.append(B + FG + "██" + R)
            elif (x, y) in body:
                row.append(ACC + "██" + R)
            elif (x, y) == g.food:
                row.append(BAD + "● " + R)
            else:
                row.append("  ")
        L.append(left + MUT + "│" + R + "".join(row) + MUT + "│" + R)
    L.append(left + MUT + "└" + "──" * g.gw + "┘" + R)
    if g.over:
        msg = BAD + "Partie terminée" + MUT + "  ·  r pour rejouer" + R
    elif g.paused:
        msg = MUT + "En pause  ·  espace pour reprendre" + R
    elif not g.started:
        msg = MUT + "Flèche ou WASD pour démarrer" + R
    else:
        msg = ""
    L += ["", left + msg]
    return L

# ───────────────────────── extensions 1.2 ─────────────────────────
CONF_DIR = os.path.expanduser("~/.config/y")
CONF_FILE = CONF_DIR + "/config.json"
NOTES_FILE = CONF_DIR + "/notes.txt"
THEMES = {
    "azur": (252, 243, 111, 179, 167),
    "nord": (253, 245, 110, 222, 174),
    "gruvbox": (223, 245, 142, 214, 167),
    "graphite": (252, 242, 250, 215, 203),
    "clair": (235, 245, 25, 130, 124),
}
CONF = dict(theme="azur", cpu_temp=85, ram=90, disk=90, bat=15)
QUIET = [False]
MSG = ["", 0.0]
CONFIRM = [None]
PAL = dict(on=False, buf=b"")
ALERTS = []
_notified = {}
CTL_ROWS = ["prof", "vol", "bri", "wifi", "bt"]
CTL_SEL = [0]

def norm(x):
    return "".join(c for c in unicodedata.normalize("NFD", x.lower()) if unicodedata.category(c) != "Mn")

def apply_theme(name):
    global FG, MUT, ACC, WARN, BAD
    t = THEMES.get(name)
    if t:
        FG, MUT, ACC, WARN, BAD = [col(x) for x in t]
        CONF["theme"] = name

def load_conf():
    try:
        with open(CONF_FILE) as f:
            CONF.update({k: v for k, v in json.load(f).items() if k in CONF})
    except Exception:
        pass
    apply_theme(CONF["theme"])

def save_conf():
    try:
        os.makedirs(CONF_DIR, exist_ok=True)
        with open(CONF_FILE, "w") as f:
            json.dump(CONF, f, indent=2)
    except OSError:
        pass

def cycle_theme():
    names = list(THEMES)
    nxt = names[(names.index(CONF["theme"]) + 1) % len(names)] if CONF["theme"] in names else names[0]
    apply_theme(nxt)
    save_conf()
    say("Thème : " + nxt)

def say(text, secs=4):
    MSG[0], MSG[1] = text, time.time() + secs

def run(args, t=3):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=t, env=ENV)
        return r.returncode == 0, (r.stdout + r.stderr).strip()
    except Exception as e:
        return False, str(e)

def first(o, n=50):
    l = o.splitlines()
    return l[0][:n] if l else "échec"

def notify(key, title_, body):
    now = time.time()
    if now - _notified.get(key, 0) < 600 or not shutil.which("notify-send"):
        return
    _notified[key] = now
    try:
        subprocess.Popen(["notify-send", "-a", "Y", title_, body], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass

def check_alerts(s):
    out = []
    tt = temps()
    if tt:
        h = max(tt, key=lambda x: x[2])
        if h[2] >= CONF["cpu_temp"]:
            out.append(("temp", "Température élevée : %s %s %.0f °C" % (h[0], h[1], h[2]), 2))
    m = mem()
    if m.get("MemTotal"):
        p = 100.0 * (m["MemTotal"] - m.get("MemAvailable", 0)) / m["MemTotal"]
        if p >= CONF["ram"]:
            out.append(("ram", "Mémoire à %.0f %%" % p, 1))
    for d in disks():
        if d["pct"] >= CONF["disk"]:
            out.append(("disk" + d["mp"], "Disque %s plein à %.0f %%" % (d["mp"], d["pct"]), 1))
    for n, p, st in bat():
        if p <= CONF["bat"] and st == "sur batterie":
            out.append(("bat", "Batterie faible : %d %%" % p, 2))
    ALERTS[:] = out
    for k, msg, lvl in out:
        notify(k, "Y — alerte", msg)

LONG = dict(cpu=[], ram=[], temp=[], rx=[], tx=[])
_prev_update = Sampler.update
def _update_plus(s):
    _prev_update(s)
    m = mem()
    tt = temps()
    vals = (("cpu", s.cpu_pct),
            ("ram", 100.0 * (m.get("MemTotal", 1) - m.get("MemAvailable", 0)) / max(1, m.get("MemTotal", 1))),
            ("temp", max([t[2] for t in tt]) if tt else 0.0),
            ("rx", s.rx), ("tx", s.tx))
    for k, v in vals:
        LONG[k].append(v)
        del LONG[k][:-600]
    if not QUIET[0]:
        try:
            check_alerts(s)
        except Exception:
            pass
Sampler.update = _update_plus

def squash(vals, w):
    if len(vals) <= w:
        return list(vals)
    step = len(vals) / float(w)
    out = []
    for i in range(w):
        a = int(i * step)
        b = max(a + 1, int((i + 1) * step))
        chunk = vals[a:b]
        out.append(sum(chunk) / len(chunk))
    return out

def v_hist(s, W, H):
    w = max(20, W - 20)
    L = [""]
    specs = (("cpu", "Processeur", lambda v: "%.0f %%" % v, 100),
             ("ram", "Mémoire", lambda v: "%.0f %%" % v, 100),
             ("temp", "Température", lambda v: "%.0f °C" % v, None),
             ("rx", "Réseau ↓", rate, None),
             ("tx", "Réseau ↑", rate, None))
    for key, lab, fmt, top in specs:
        v = LONG[key]
        if not v:
            L.append(kv(lab, "…", 14))
            continue
        L.append("%s%-14s%s%s" % (MUT, lab, R, spark(squash(v, w), top, w)))
        L.append("%s%-14s min %s · moy %s · max %s%s" % (MUT, "", fmt(min(v)), fmt(sum(v) / len(v)), fmt(max(v)), R))
    L += ["", "%s≈ %d min d'historique · 1 échantillon par seconde%s" % (MUT, len(LONG["cpu"]) // 60, R)]
    return L

# ── Contrôle système ──
def _ctl_read():
    d = {}
    out = sh(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
    m = re.search(r"([0-9.]+)", out)
    d["vol"] = int(round(float(m.group(1)) * 100)) if m else None
    d["mute"] = "MUTED" in out
    bl = sh(["brightnessctl", "-m"]) if shutil.which("brightnessctl") else ""
    p = bl.split(",")
    d["bri"] = int(p[3].rstrip("%")) if len(p) >= 5 and p[3].rstrip("%").isdigit() else None
    d["wifi"] = sh(["nmcli", "radio", "wifi"]) or None
    bt = sh(["bluetoothctl", "show"], 3)
    mt = re.search(r"Powered:\s*(\w+)", bt)
    d["bt"] = (mt.group(1) == "yes") if mt else None
    d["prof"] = sh(["powerprofilesctl", "get"]) or None
    d["profs"] = re.findall(r"^(?:\* |  )([a-z-]+):", sh(["powerprofilesctl", "list"]), re.M)
    return d

def ctl_refresh():
    v = _bg.get("ctl")
    if v:
        v["t"] = 0

def ctl_adjust(delta):
    key = CTL_ROWS[CTL_SEL[0]]
    d = bg("ctl", 2, _ctl_read) or {}
    ok, out = True, ""
    if key == "prof":
        profs = d.get("profs") or ["power-saver", "balanced", "performance"]
        cur = d.get("prof")
        nxt = profs[(profs.index(cur) + (delta or 1)) % len(profs)] if cur in profs else profs[0]
        ok, out = run(["powerprofilesctl", "set", nxt])
    elif key == "vol":
        if delta == 0:
            ok, out = run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"])
        else:
            ok, out = run(["wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "5%+" if delta > 0 else "5%-"])
    elif key == "bri":
        if shutil.which("brightnessctl"):
            ok, out = run(["brightnessctl", "--min-value=1", "set", "5%-" if delta < 0 else "5%+"])
        else:
            ok, out = False, "brightnessctl absent"
    elif key == "wifi":
        ok, out = run(["nmcli", "radio", "wifi", "off" if d.get("wifi") == "enabled" else "on"])
    elif key == "bt":
        ok, out = run(["bluetoothctl", "power", "off" if d.get("bt") else "on"])
    ctl_refresh()
    if not ok:
        say("Action impossible : " + first(out))

def v_ctl(s, W, H):
    d = bg("ctl", 2, _ctl_read)
    L = title("Contrôle")
    if d is None:
        L.append(kv("État", "lecture…"))
        return L
    labs = {"prof": "Profil énergie", "vol": "Volume", "bri": "Luminosité", "wifi": "Wi-Fi", "bt": "Bluetooth"}
    for i, key in enumerate(CTL_ROWS):
        sel = i == CTL_SEL[0]
        head = ((ACC + "›" + R) if sel else " ") + " %s%-15s%s" % ((B + FG) if sel else MUT, labs[key], R)
        if key in ("vol", "bri"):
            p = d.get(key)
            if p is None:
                val = MUT + "indisponible" + R
            else:
                val = "%s %s%3d%%%s%s" % (bar(p, 22), FG, p, R, (MUT + "  muet" + R) if key == "vol" and d.get("mute") else "")
        elif key == "prof":
            profs = d.get("profs") or []
            val = FG + (d.get("prof") or "indisponible") + R + (MUT + "   " + " · ".join(profs) + R if profs else "")
        elif key == "wifi":
            val = FG + {"enabled": "activé", "disabled": "désactivé"}.get(d.get("wifi"), "indisponible") + R
        else:
            val = FG + ("activé" if d.get("bt") else ("désactivé" if d.get("bt") is False else "indisponible")) + R
        L.append(head + val)
    L += ["", MUT + "↑↓ choisir · + / − régler · espace basculer" + R]
    for b in sorted(glob.glob("/sys/class/power_supply/BAT*")):
        f = num(rd(b + "/energy_full") or rd(b + "/charge_full"))
        dsg = num(rd(b + "/energy_full_design") or rd(b + "/charge_full_design"))
        if f and dsg:
            L += title("Batterie")
            L.append(kv("Santé", "%.0f %% de la capacité d'origine" % (100.0 * f / dsg)))
            break
    L += title("Alertes")
    L.append(kv("Seuils", "temp ≥ %d °C · RAM ≥ %d %% · disque ≥ %d %% · batterie ≤ %d %%" % (CONF["cpu_temp"], CONF["ram"], CONF["disk"], CONF["bat"])))
    if ALERTS:
        for k, msg, lvl in ALERTS[:3]:
            L.append("%s● %s%s" % (BAD if lvl > 1 else WARN, msg, R))
    else:
        L.append(kv("État", "aucune alerte"))
    return L

# ── Gaming ──
def steam_games():
    games = {}
    for r in ("~/.local/share/Steam/steamapps", "~/.steam/steam/steamapps", "~/.var/app/com.valvesoftware.Steam/.local/share/Steam/steamapps"):
        for f in glob.glob(os.path.expanduser(r) + "/appmanifest_*.acf"):
            t = rd(f)
            a = re.search(r'"appid"\s+"(\d+)"', t)
            n = re.search(r'"name"\s+"([^"]+)"', t)
            if a and n and not n.group(1).startswith(("Proton", "Steam Linux Runtime", "Steamworks")):
                games[a.group(1)] = n.group(1)
    return games

def steam_running():
    games = cached("steamgames", 300, steam_games)
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            c = open("/proc/%s/cmdline" % pid, "rb").read().decode("utf8", "ignore")
        except Exception:
            continue
        if "SteamLaunch" in c:
            m = re.search(r"AppId=(\d+)", c)
            if m:
                return games.get(m.group(1), "AppId " + m.group(1))
    return ""

def vk_info():
    out = sh(["vulkaninfo", "--summary"], 8)
    names = re.findall(r"deviceName\s*=\s*(.+)", out)
    api = re.findall(r"apiVersion\s*=\s*(\S+)", out)
    drv = re.findall(r"driverName\s*=\s*(.+)", out)
    return list(zip(names, api, drv + [""] * len(names)))

def v_gaming(s, W, H):
    L = [""]
    cur = bg("steamrun", 3, steam_running)
    L.append(kv("Jeu en cours", (ACC + cur + R) if cur else (MUT + "aucun détecté" + R)))
    for g in gpus():
        if g["util"] is not None:
            L.append(meter("GPU", g["util"], g["name"][:40]))
        if g["vt"] and g["vu"] is not None:
            L.append(meter("VRAM", 100.0 * g["vu"] / g["vt"], "%s / %s" % (hb(g["vu"]), hb(g["vt"]))))
        if g["temp"] is not None:
            L.append(kv("Temp. GPU", "%.0f °C" % g["temp"]))
    tt = temps()
    if tt:
        h = max(tt, key=lambda x: x[2])
        L.append(kv("Temp. max", "%.0f °C  %s%s %s%s" % (h[2], MUT, h[0], h[1], R)))
    gm = bg("gamemode", 3, lambda: sh(["gamemoded", "-s"])) if shutil.which("gamemoded") else None
    if gm is None and not shutil.which("gamemoded"):
        L.append(kv("GameMode", MUT + "non installé" + R))
    else:
        L.append(kv("GameMode", "inactif" if gm and "inactive" in gm else ("actif" if gm and "active" in gm else "—")))
    if shutil.which("nvidia-smi"):
        nv = bg("nvdrv", 3600, lambda: sh(["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"]).splitlines()[:1])
        if nv:
            L.append(kv("Pilote NVIDIA", nv[0]))
    L += title("Outils")
    L.append("   ".join(("%s● %s%s" % (ACC, t, R)) if shutil.which(t) else ("%s○ %s%s" % (MUT, t, R))
                        for t in ("steam", "gamemoderun", "mangohud", "gamescope", "lutris", "heroic")))
    if shutil.which("vulkaninfo"):
        vk = bg("vk", 3600, vk_info)
        if vk:
            L += title("Vulkan")
            for name, api, drv in vk[:3]:
                L.append(kv(name[:30], "%s  %s%s%s" % (api, MUT, drv, R), 32))
    games = cached("steamgames", 300, steam_games)
    if games:
        L += title("Bibliothèque Steam · %d jeux" % len(games))
        L.append(MUT + " · ".join(sorted(games.values())[:6])[: W - 2] + R)
    L += ["", MUT + "FPS en direct : lance le jeu avec  mangohud %command%  dans les options Steam" + R]
    return L

# ── Conteneurs & VMs ──
def containers():
    res = []
    for tool in ("docker", "podman"):
        if shutil.which(tool):
            rows = []
            for l in sh([tool, "ps", "-a", "--format", "{{.Names}}\t{{.Status}}\t{{.Image}}"], 5).splitlines():
                p = l.split("\t")
                if len(p) >= 3:
                    rows.append(p)
            res.append((tool, rows))
    if shutil.which("virsh"):
        rows = []
        for l in sh(["virsh", "-c", "qemu:///system", "list", "--all"], 5).splitlines()[2:]:
            p = l.split(None, 2)
            if len(p) >= 3:
                rows.append([p[1], p[2], "VM"])
        res.append(("libvirt", rows))
    return res

def v_cont(s, W, H):
    res = bg("cont", 5, containers)
    L = [""]
    if res is None:
        L.append(kv("État", "lecture…"))
        return L
    if not res:
        L.append(kv("Conteneurs", "docker, podman et libvirt introuvables"))
        return L
    per = max(3, (H - 10) // len(res))
    for tool, rows in res:
        if len(L) > 1:
            L.append("")
        L.append("%s%s%s  %s%d%s" % (B + FG, tool, R, MUT, len(rows), R))
        if not rows:
            L.append(MUT + "  aucun (ou accès refusé)" + R)
        for name, status, image in rows[:per]:
            c = ACC if status.lower().startswith(("up", "running")) else MUT
            L.append("  %s%-22s%s%s%-24s%s%s%s%s" % (FG, name[:22], R, c, status[:24], R, MUT, image[:30], R))
    return L

# ── Focus : Pomodoro + notes ──
POMO = dict(mode="travail", left=25 * 60.0, running=False, last=0.0, count=0)
POMO_LEN = {"travail": 25 * 60, "pause": 5 * 60}

def pomo_tick():
    if not POMO["running"]:
        return
    now = time.time()
    POMO["left"] -= now - POMO["last"]
    POMO["last"] = now
    if POMO["left"] <= 0:
        done = POMO["mode"]
        if done == "travail":
            POMO["count"] += 1
        POMO["mode"] = "pause" if done == "travail" else "travail"
        POMO["left"] = float(POMO_LEN[POMO["mode"]])
        POMO["running"] = False
        msg = "Session terminée — prends une pause" if done == "travail" else "Pause terminée — au travail"
        notify("pomo%f" % now, "Y — Pomodoro", msg)
        say(msg, 8)

def key_focus(k):
    if k == b" ":
        POMO["running"] = not POMO["running"]
        POMO["last"] = time.time()
    elif k == b"r":
        POMO["left"] = float(POMO_LEN[POMO["mode"]])
        POMO["running"] = False
    elif k == b"m":
        POMO["mode"] = "pause" if POMO["mode"] == "travail" else "travail"
        POMO["left"] = float(POMO_LEN[POMO["mode"]])
        POMO["running"] = False
    else:
        return False
    return True

def notes():
    return [l for l in rd(NOTES_FILE).splitlines() if l.strip()]

def add_note(text):
    try:
        os.makedirs(CONF_DIR, exist_ok=True)
        with open(NOTES_FILE, "a") as f:
            f.write("%s  %s\n" % (time.strftime("%d/%m %H:%M"), text))
    except OSError:
        pass

def del_note():
    n = notes()[:-1]
    try:
        with open(NOTES_FILE, "w") as f:
            f.write("".join(l + "\n" for l in n))
    except OSError:
        pass

def v_focus(s, W, H):
    left = max(0, int(POMO["left"]))
    total = POMO_LEN[POMO["mode"]]
    f = int(36 * (1 - left / float(total)))
    L = title("Pomodoro")
    L.append("")
    L.append("  %s%02d:%02d%s   %s%s%s" % (B + FG, left // 60, left % 60, R, (ACC if POMO["mode"] == "travail" else WARN), POMO["mode"], R))
    L.append("  " + ACC + "━" * f + MUT + "─" * (36 - f) + R)
    L.append("")
    L.append(kv("État", "en cours" if POMO["running"] else "en pause"))
    L.append(kv("Sessions", str(POMO["count"])))
    L += title("Notes rapides")
    ns = notes()
    if not ns:
        L.append(MUT + "aucune note — /note <texte> pour en ajouter" + R)
    for n in ns[-max(3, H - 18):]:
        L.append(FG + n[:W - 2] + R)
    return L

# ── 2048 ──
class G2048:
    def __init__(s):
        v = rd(CONF_DIR + "/best2048")
        s.best = int(v) if v.isdigit() else 0
        s.reset()

    def reset(s):
        s.grid = [[0] * 4 for _ in range(4)]
        s.score, s.over, s.won = 0, False, False
        s.spawn()
        s.spawn()

    def spawn(s):
        e = [(r, c) for r in range(4) for c in range(4) if not s.grid[r][c]]
        if e:
            r, c = random.choice(e)
            s.grid[r][c] = 4 if random.random() < 0.1 else 2

    def can_move(s):
        for r in range(4):
            for c in range(4):
                if not s.grid[r][c]:
                    return True
                if c < 3 and s.grid[r][c] == s.grid[r][c + 1]:
                    return True
                if r < 3 and s.grid[r][c] == s.grid[r + 1][c]:
                    return True
        return False

    def move(s, d):
        if s.over:
            return
        def slide(line):
            vals = [x for x in line if x]
            out, i, gain = [], 0, 0
            while i < len(vals):
                if i + 1 < len(vals) and vals[i] == vals[i + 1]:
                    out.append(vals[i] * 2)
                    gain += vals[i] * 2
                    i += 2
                else:
                    out.append(vals[i])
                    i += 1
            return out + [0] * (4 - len(out)), gain
        g, gain = s.grid, 0
        if d in ("left", "right"):
            new = []
            for r in range(4):
                line = g[r][::-1] if d == "right" else g[r]
                res, gn = slide(line)
                gain += gn
                new.append(res[::-1] if d == "right" else res)
        else:
            cols = []
            for c in range(4):
                line = [g[r][c] for r in range(4)]
                if d == "down":
                    line = line[::-1]
                res, gn = slide(line)
                gain += gn
                cols.append(res[::-1] if d == "down" else res)
            new = [[cols[c][r] for c in range(4)] for r in range(4)]
        if new != g:
            s.grid = new
            s.score += gain
            s.spawn()
            if s.score > s.best:
                s.best = s.score
                try:
                    os.makedirs(CONF_DIR, exist_ok=True)
                    with open(CONF_DIR + "/best2048", "w") as f:
                        f.write(str(s.best))
                except OSError:
                    pass
            if any(v >= 2048 for row in s.grid for v in row):
                s.won = True
            if not s.can_move():
                s.over = True

G2048_INST = None
def g2048():
    global G2048_INST
    if G2048_INST is None:
        G2048_INST = G2048()
    return G2048_INST

TILE = {0: 236, 2: 60, 4: 61, 8: 67, 16: 68, 32: 74, 64: 75, 128: 110, 256: 109, 512: 108, 1024: 144, 2048: 179}
def tile_line(v, mid):
    bgc = "\033[48;5;%dm" % TILE.get(v, 215)
    fgc = "\033[38;5;%dm" % (255 if v < 128 else 16)
    txt = str(v) if (mid and v) else ""
    return bgc + fgc + B + txt.center(8) + R

def v_2048(s, W, H):
    g = g2048()
    left = " " * max(0, (W - 35) // 2)
    L = [left + "%sScore %s%d%s     %sRecord %s%d%s" % (MUT, FG, g.score, R, MUT, FG, g.best, R), ""]
    for row in g.grid:
        for mid in (False, True, False):
            L.append(left + " ".join(tile_line(v, mid) for v in row))
    if g.over:
        msg = BAD + "Plus de coups" + MUT + "  ·  r pour rejouer" + R
    elif g.won:
        msg = ACC + "2048 atteint — continue !" + R
    else:
        msg = ""
    L += ["", left + msg]
    return L

# ── Processus (avec sélection) ──
def term_pid(pid, s):
    name = s.proc.get(pid, ("?",))[0]
    try:
        os.kill(int(pid), signal.SIGTERM)
        say("SIGTERM envoyé à %s (%s)" % (name, pid))
    except PermissionError:
        say("Permission refusée pour %s (%s)" % (name, pid))
    except ProcessLookupError:
        say("Processus déjà terminé")

def kill_target(arg, s):
    if not arg:
        say("kill <pid ou nom>")
        return
    if arg.isdigit():
        pids = [arg] if arg in s.proc else []
    else:
        ex = [p for p, v in s.proc.items() if v[0] == arg]
        pids = ex or [p for p, v in s.proc.items() if v[0].lower().startswith(arg.lower())]
    pids = [p for p in pids if p not in ("1", str(os.getpid()))]
    if not pids:
        say("Aucun processus : " + arg)
    elif len(pids) > 1:
        say("%d processus correspondent — précise le PID" % len(pids))
    else:
        term_pid(pids[0], s)

def v_proc2(s, W, H):
    n = max(5, H - 14)
    idx = 0 if s.sort == "cpu" else 1
    rows = sorted(s.top, key=lambda x: x[idx], reverse=True)[:n]
    pids = [r[2] for r in rows]
    s.rows_pids = pids
    if getattr(s, "sel_pid", None) not in pids and pids:
        s.sel_pid = pids[0]
    L = ["", "%sTri : %s  ·  100 %% = 1 cœur%s" % (MUT, "CPU" if s.sort == "cpu" else "mémoire", R), ""]
    L.append(" %s%6s  %-28s%8s%12s%s" % (MUT, "PID", "PROCESSUS", "CPU", "MÉM", R))
    for cp, rss, pid, name in rows:
        sel = pid == s.sel_pid
        mark = (ACC + "›" + R) if sel else " "
        L.append(mark + "%s%6s  %s%-28s%s%s%7.1f%%%s%s%12s%s" % (MUT, pid, (B + FG) if sel else FG, name[:28], R, tone(min(cp, 100)), cp, R, MUT, hb(rss), R))
    L += ["", kv("Processus", str(len(s.top)), 12)]
    return L

def key_proc(k, s):
    pids = getattr(s, "rows_pids", [])
    cur = getattr(s, "sel_pid", None)
    i = pids.index(cur) if cur in pids else 0
    if k == b"\x1b[A" and pids:
        s.sel_pid = pids[max(0, i - 1)]
    elif k == b"\x1b[B" and pids:
        s.sel_pid = pids[min(len(pids) - 1, i + 1)]
    elif k == b"k" and pids:
        if pids[i] in ("1", str(os.getpid())):
            say("Processus protégé")
        else:
            CONFIRM[0] = (pids[i], s.proc.get(pids[i], ("?",))[0])
    elif k == b"s":
        s.sort = "mem" if s.sort == "cpu" else "cpu"
    else:
        return False
    return True

def key_ctl(k):
    if k == b"\x1b[A":
        CTL_SEL[0] = max(0, CTL_SEL[0] - 1)
    elif k == b"\x1b[B":
        CTL_SEL[0] = min(len(CTL_ROWS) - 1, CTL_SEL[0] + 1)
    elif k in (b"+", b"="):
        ctl_adjust(1)
    elif k in (b"-", b"_"):
        ctl_adjust(-1)
    elif k == b" ":
        ctl_adjust(0)
    else:
        return False
    return True

# ── Palette de commandes ──
CMDS = ["theme", "kill", "profil", "vol", "lum", "wifi", "bt", "note", "seuil", "aide", "quit"]
ARGHELP = {"theme": "azur · nord · gruvbox · graphite · clair", "kill": "pid ou nom du processus",
           "profil": "power-saver · balanced · performance", "vol": "0 à 100", "lum": "5 à 100",
           "wifi": "on · off", "bt": "on · off", "note": "texte · del",
           "seuil": "temp | ram | disque | batterie  <valeur>"}

def suggestions(buf):
    cmd, sp, _ = buf.lstrip().partition(" ")
    c = norm(cmd)
    if sp and c in ARGHELP:
        return ARGHELP[c]
    pool = [x for x in CMDS if x.startswith(c)] + [n.lower() for n in NAMES if norm(n).startswith(c)]
    return " · ".join(pool[:9])

def run_cmd(text, s):
    t = text.strip()
    if not t:
        return None
    cmd, _, arg = t.partition(" ")
    cmd, arg = norm(cmd), arg.strip()
    if cmd in ("quit", "exit", "q"):
        return "quit"
    if cmd == "aide":
        say("Commandes : " + " · ".join(CMDS) + " · ou le nom d'une vue", 8)
    elif cmd == "theme":
        key = norm(arg)
        if not arg:
            say("Thèmes : " + " · ".join(THEMES) + "  (actuel : %s)" % CONF["theme"], 8)
        elif key in THEMES:
            apply_theme(key)
            save_conf()
            say("Thème : " + key)
        else:
            say("Thème inconnu : " + arg)
    elif cmd == "kill":
        kill_target(arg, s)
    elif cmd == "profil":
        ok, out = run(["powerprofilesctl", "set", arg]) if arg else (False, "argument requis")
        say(("Profil : " + arg) if ok else "Profil non appliqué : " + first(out))
    elif cmd == "vol":
        if arg.isdigit():
            ok, out = run(["wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "%d%%" % min(100, int(arg))])
        else:
            ok, out = False, "valeur 0-100"
        say(("Volume : %s %%" % arg) if ok else "Volume : " + first(out))
    elif cmd == "lum":
        if arg.isdigit() and shutil.which("brightnessctl"):
            ok, out = run(["brightnessctl", "set", "%d%%" % max(5, min(100, int(arg)))])
        else:
            ok, out = False, "valeur 5-100 ou brightnessctl absent"
        say(("Luminosité : %s %%" % arg) if ok else "Luminosité : " + first(out))
    elif cmd == "wifi":
        ok, out = run(["nmcli", "radio", "wifi", arg]) if arg in ("on", "off") else (False, "on ou off")
        say(("Wi-Fi : " + arg) if ok else "Wi-Fi : " + first(out))
    elif cmd == "bt":
        ok, out = run(["bluetoothctl", "power", arg]) if arg in ("on", "off") else (False, "on ou off")
        say(("Bluetooth : " + arg) if ok else "Bluetooth : " + first(out))
    elif cmd == "note":
        if arg == "del":
            del_note()
            say("Dernière note supprimée")
        elif arg:
            add_note(arg)
            say("Note ajoutée")
        else:
            return NAMES.index("Focus")
    elif cmd == "seuil":
        p = arg.split()
        keys = {"temp": "cpu_temp", "ram": "ram", "disque": "disk", "disk": "disk", "batterie": "bat"}
        if len(p) == 2 and norm(p[0]) in keys and p[1].isdigit():
            CONF[keys[norm(p[0])]] = int(p[1])
            save_conf()
            say("Seuil %s : %s" % (norm(p[0]), p[1]))
        else:
            say("seuil temp|ram|disque|batterie <valeur>")
    else:
        for i, n in enumerate(NAMES):
            if norm(n).startswith(cmd):
                return i
        say("Commande inconnue : " + t)
    ctl_refresh()
    return None

VIEWS = [v_overview, v_cpu, v_mem, v_disks, v_net_plus, v_gpu, v_proc2, v_sys, v_ctl, v_hist, v_gaming, v_cont, v_ports, v_journal, v_upd, v_focus, v_snake, v_2048]

# ───────────────────────── rendu ─────────────────────────
def tabbar(tab, W):
    n = len(NAMES)
    def seg(i):
        return ("%s%s%s" % (B + ACC, NAMES[i], R)) if i == tab else ("%s%s%s" % (MUT, NAMES[i], R))
    if sum(len(x) for x in NAMES) + 3 * (n - 1) <= W:
        return "   ".join(seg(i) for i in range(n))
    lo = hi = tab
    width = len(NAMES[tab])
    while True:
        grew = False
        if hi + 1 < n and width + 3 + len(NAMES[hi + 1]) <= W - 6:
            hi += 1
            width += 3 + len(NAMES[hi])
            grew = True
        if lo > 0 and width + 3 + len(NAMES[lo - 1]) <= W - 6:
            lo -= 1
            width += 3 + len(NAMES[lo])
            grew = True
        if not grew:
            break
    return (MUT + "‹  " + R if lo > 0 else "") + "   ".join(seg(i) for i in range(lo, hi + 1)) + (MUT + "  ›" + R if hi < n - 1 else "")

HINTS = {
    "Snake": "flèches jouer · espace pause · r rejouer · tab sortir · q quitter",
    "2048": "flèches jouer · r rejouer · tab sortir · q quitter",
    "Processus": "↑↓ choisir · k terminer · s tri · / palette · q quitter",
    "Contrôle": "↑↓ choisir · + − régler · espace basculer · q quitter",
    "Focus": "espace start/pause · r reset · m mode · / palette · q quitter",
}
DEFAULT_HINT = "/ palette · 1-9 · ← → naviguer · t thème · g jeux · q quitter"

def frame(tab, s, strict=False):
    cols, rows = shutil.get_terminal_size((100, 32))
    W = max(60, min(cols - 4, 92))
    head = "%s%sY%s %scontrol center%s" % (B, FG, R, MUT, R)
    right = "%s%s  %s%s" % (MUT, socket.gethostname(), time.strftime("%H:%M:%S"), R)
    L = [head + " " * max(1, W - vlen(head) - vlen(right)) + right, ""]
    L.append(tabbar(tab, W))
    L.append(MUT + "─" * W + R)
    if strict:
        L += VIEWS[tab](s, W, rows)
    else:
        try:
            L += VIEWS[tab](s, W, rows)
        except Exception as e:
            L += ["", BAD + "Erreur dans la vue : %s" % e + R]
    body = L[:rows - 4]
    while len(body) < rows - 4:
        body.append("")
    body.append(MUT + "─" * W + R)
    if CONFIRM[0]:
        info = "%sTerminer %s (pid %s) ?  y pour confirmer · autre touche pour annuler%s" % (WARN, CONFIRM[0][1], CONFIRM[0][0], R)
    elif PAL["on"]:
        info = MUT + suggestions(PAL["buf"].decode("utf8", "ignore")) + R
    elif MSG[0] and time.time() < MSG[1]:
        info = FG + MSG[0] + R
    elif ALERTS:
        a = max(ALERTS, key=lambda x: x[2])
        more = len(ALERTS) - 1
        info = "%s● %s%s%s" % (BAD if a[2] > 1 else WARN, a[1], (" (+%d)" % more) if more else "", R)
    else:
        info = ""
    body.append(info)
    if PAL["on"]:
        foot = ACC + "/ " + R + FG + PAL["buf"].decode("utf8", "ignore") + ACC + "▏" + R
    else:
        foot = MUT + HINTS.get(NAMES[tab], DEFAULT_HINT) + R
    ver = "%sY %s%s" % (MUT, VERSION, R)
    body.append(foot + " " * max(1, W - vlen(foot) - vlen(ver)) + ver)
    return "\033[H" + "\r\n".join("  " + l + "\033[K" for l in body) + "\033[J"

def warm():
    for fn in (lambda: cached("lscpu", 3600, lscpu), pkgs, plasma, failed):
        try:
            fn()
        except Exception:
            pass

def selftest():
    s = Sampler()
    time.sleep(0.4)
    s.update()
    bad = 0
    for i, name in enumerate(NAMES):
        try:
            out = frame(i, s, strict=True)
            print("  ✓ %-10s %3d lignes" % (name, out.count("\r\n") + 1))
        except Exception:
            bad += 1
            print("  ✗ %s" % name)
            traceback.print_exc()
    print("Y %s — %d/%d vues OK" % (VERSION, len(NAMES) - bad, len(NAMES)))
    return 1 if bad else 0

KEYS = re.compile(rb"\x1b\[[A-D]|\x1b|.", re.S)
ARROW = {b"\x1b[A": "up", b"\x1b[B": "down", b"\x1b[C": "right", b"\x1b[D": "left",
         b"w": "up", b"s": "down", b"d": "right", b"a": "left"}

def key_game(k, name):
    d = ARROW.get(k)
    if name == "Snake":
        g = game()
        if d:
            g.turn(d)
            return True
        if k in (b" ", b"p"):
            g.toggle()
            return True
        if k == b"r":
            g.reset()
            return True
    elif name == "2048":
        g = g2048()
        if d:
            g.move(d)
            return True
        if k == b"r":
            g.reset()
            return True
    return False

def snapshot():
    s = Sampler()
    time.sleep(0.5)
    s.update()
    m = mem()
    up = rd("/proc/uptime").split()
    return dict(
        os=osrel().get("PRETTY_NAME"), kernel=os.uname().release, host=socket.gethostname(),
        uptime_s=int(float(up[0])) if up else 0, load=list(os.getloadavg()),
        cpu=dict(model=cpu_model(), percent=round(s.cpu_pct, 1), cores=[round(c, 1) for c in s.cores], freq_mhz=freq()),
        memory=dict(total=m.get("MemTotal"), available=m.get("MemAvailable"), swap_total=m.get("SwapTotal"), swap_free=m.get("SwapFree")),
        disks=[dict(mount=d["mp"], fs=d["fs"], total=d["total"], used=d["used"]) for d in disks()],
        temps=[dict(sensor=n, label=l, celsius=t) for n, l, t in temps()],
        network=dict(rx_bps=round(s.rx), tx_bps=round(s.tx)),
        gpus=gpus(), battery=[dict(name=n, percent=p, status=st) for n, p, st in bat()],
    )

def print_once():
    s = Sampler()
    time.sleep(0.5)
    s.update()
    for l in v_overview(s, 80, 40) + v_sys(s, 80, 40):
        print(ANSI.sub("", l))

def main():
    args = sys.argv[1:]
    if "--selftest" in args or "--json" in args or "--once" in args:
        QUIET[0] = True
    if "--selftest" in args:
        sys.exit(selftest())
    if "--json" in args:
        print(json.dumps(snapshot(), ensure_ascii=False, indent=2, default=str))
        return
    if "--once" in args:
        print_once()
        return
    if not sys.stdin.isatty():
        sys.exit("Y doit être lancé dans un terminal.")
    load_conf()
    threading.Thread(target=warm, daemon=True).start()
    s = Sampler()
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    tab = 0
    snake_i = NAMES.index("Snake")
    try:
        tty.setcbreak(fd)
        sys.stdout.write("\033[?1049h\033[?25l")
        time.sleep(0.3)
        s.update()
        done = False
        while not done:
            name = NAMES[tab]
            if name == "Snake":
                game().tick()
            pomo_tick()
            sys.stdout.write(frame(tab, s))
            sys.stdout.flush()
            r, _, _ = select.select([fd], [], [], 0.05 if name == "Snake" else 1.0)
            if r:
                for k in KEYS.findall(os.read(fd, 64)):
                    name = NAMES[tab]
                    if PAL["on"]:
                        if k in (b"\r", b"\n"):
                            text = PAL["buf"].decode("utf8", "ignore")
                            PAL["on"], PAL["buf"] = False, b""
                            res = run_cmd(text, s)
                            if res == "quit":
                                done = True
                                break
                            if isinstance(res, int):
                                tab = res
                        elif k in (b"\x1b", b"\x03"):
                            PAL["on"], PAL["buf"] = False, b""
                        elif k in (b"\x7f", b"\x08"):
                            PAL["buf"] = PAL["buf"][:-1]
                        elif len(k) == 1 and k[0] >= 32:
                            PAL["buf"] += k
                        continue
                    if k in (b"q", b"Q", b"\x03"):
                        done = True
                        break
                    if CONFIRM[0]:
                        pid, pname = CONFIRM[0]
                        CONFIRM[0] = None
                        if k in (b"y", b"Y"):
                            term_pid(pid, s)
                        else:
                            say("Annulé")
                        continue
                    if k == b"/":
                        PAL["on"], PAL["buf"] = True, b""
                        continue
                    if name in ("Snake", "2048") and key_game(k, name):
                        continue
                    if name == "Processus" and key_proc(k, s):
                        continue
                    if name == "Contrôle" and key_ctl(k):
                        continue
                    if name == "Focus" and key_focus(k):
                        continue
                    new = None
                    if k == b"\t":
                        new = (tab + 1) % len(NAMES)
                    elif k.isdigit() and 1 <= int(k) <= min(9, len(NAMES)):
                        new = int(k) - 1
                    elif k == b"g":
                        new = snake_i
                    elif k == b"t":
                        cycle_theme()
                    elif k in (b"\x1b[C", b"l"):
                        new = (tab + 1) % len(NAMES)
                    elif k in (b"\x1b[D", b"h"):
                        new = (tab - 1) % len(NAMES)
                    if new is not None:
                        tab = new
            if GAME is not None and NAMES[tab] != "Snake" and GAME.started and not GAME.over:
                GAME.paused = True
            if NAMES[tab] != "Snake" and time.time() - s.t >= 0.9:
                s.update()
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
        sys.stdout.write("\033[?25h\033[?1049l")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
