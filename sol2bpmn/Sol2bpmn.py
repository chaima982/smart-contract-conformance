#!/usr/bin/env python3
"""
sol2bpmn.py - Convertit un smart contract en fichier .bpmn (BPMN 2.0) ouvrable dans Camunda Modeler.

Usage :
    python sol2bpmn.py MonContrat.sol                      # -> MonContrat.bpmn
    python sol2bpmn.py MonContrat.sol -c SaleClockAuction  # choisir le contrat cible
    python sol2bpmn.py MonContrat.sol --inline-depth 2     # deplier plus les fonctions internes
    python sol2bpmn.py MonContrat.sol --include-views --constructor
    python sol2bpmn.py abi.json                            # mode ABI (flux simplifie)

Aucune dependance : Python 3.7+ uniquement.

Regles de conversion (code Solidity) :
    - Une lane par fonction public/external (les view/pure sont ignorees sauf --include-views)
    - Chaque modifier (onlyOwner, whenNotPaused...) -> gateway de controle (+ fin "Revert")
    - require/assert           -> gateway (Non = fin Revert)
    - if / else                -> gateway exclusif (+ gateway de fusion)
    - for / while              -> tache avec marqueur de boucle
    - emit                     -> tache "Emettre ..."
    - transfer/send/call.value -> sendTask "Envoyer des ETH"
    - appel a une fonction interne -> depliee en ligne (prefixe [nomFonction]) jusqu'a --inline-depth
    - revert/throw             -> evenement de fin Erreur ; return -> fin
"""
import argparse
import json
import os
import re
import sys
from xml.sax.saxutils import quoteattr

GAP = 40
TASK_W, TASK_H = 170, 84
EV, GW = 36, 50
KEYWORDS = {"if", "for", "while", "require", "assert", "revert", "return", "emit", "new", "delete",
            "keccak256", "sha256", "abi", "address", "uint", "uint256", "int", "bytes", "bytes32",
            "payable", "type", "selfdestruct", "ecrecover", "msg", "block", "tx", "now", "this"}
HEADER_WORDS = {"public", "external", "internal", "private", "view", "pure", "payable", "constant",
                "virtual", "override", "returns"}


# --------------------------------------------------------------------------- parsing helpers
def strip_comments(s):
    out, i, n = [], 0, len(s)
    while i < n:
        c = s[i]
        if c in "\"'":
            j = i + 1
            while j < n and s[j] != c:
                j += 2 if s[j] == "\\" else 1
            out.append(s[i:j + 1])
            i = j + 1
        elif s.startswith("//", i):
            while i < n and s[i] != "\n":
                i += 1
        elif s.startswith("/*", i):
            j = s.find("*/", i + 2)
            i = n if j < 0 else j + 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def match_close(s, i, op, cl):
    """s[i] == op -> index of the matching closing char (ignores strings)."""
    depth, n = 0, len(s)
    while i < n:
        c = s[i]
        if c in "\"'":
            j = i + 1
            while j < n and s[j] != c:
                j += 2 if s[j] == "\\" else 1
            i = j
        elif c == op:
            depth += 1
        elif c == cl:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return n - 1


def norm(t):
    return " ".join(t.split())


def split_top(s, sep=","):
    parts, depth, cur = [], 0, []
    for c in s:
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        if c == sep and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(c)
    parts.append("".join(cur))
    return [norm(p) for p in parts if p.strip()]


ETH_SEND = re.compile(r"\.\s*send\s*\(|\.\s*call\s*(\.\s*value|\{)|\.\s*transfer\s*\(([^,()]|\([^()]*\))*\)\s*$")


def classify(text):
    t = norm(text)
    if not t or t == "_":
        return None
    m = re.match(r"(require|assert)\s*\(", t)
    if m:
        k = t.index("(")
        e = match_close(t, k, "(", ")")
        args = split_top(t[k + 1:e])
        return ("require", args[0] if args else "", args[1].strip("\"'") if len(args) > 1 else "")
    if re.match(r"(revert\b|throw\b)", t):
        return ("revert", t)
    if re.match(r"return\b", t):
        return ("return", t)
    if re.match(r"emit\b", t):
        return ("emit", t[4:].strip())
    if re.match(r"selfdestruct\s*\(", t):
        return ("revert", t)
    if ETH_SEND.search(t):
        return ("send", t)
    return ("stmt", t)


def parse_single(s, i):
    n = len(s)
    while i < n and s[i].isspace():
        i += 1
    if i >= n:
        return [], n
    if s[i] == "{":
        j = match_close(s, i, "{", "}")
        return parse_stmts(s[i + 1:j]), j + 1
    if s[i] == ";":
        return [], i + 1
    m = re.match(r"(if|for|while|do|unchecked)\b", s[i:])
    if m:
        kw = m.group(1)
        if kw == "unchecked":
            return parse_single(s, i + len(kw))
        if kw == "do":
            body, i2 = parse_single(s, i + 2)
            mw = re.compile(r"\s*while\b").match(s, i2)
            if mw:
                k = s.index("(", mw.end())
                e = match_close(s, k, "(", ")")
                cond = norm(s[k + 1:e])
                j = e + 1
                while j < n and s[j] != ";":
                    j += 1
                return [("loop", "do ... while (%s)" % cond, body)], j + 1
            return body, i2
        k = s.index("(", i)
        e = match_close(s, k, "(", ")")
        head = norm(s[k + 1:e])
        body, i2 = parse_single(s, e + 1)
        if kw == "if":
            me = re.compile(r"\s*else\b").match(s, i2)
            if me:
                ebody, i3 = parse_single(s, me.end())
                return [("if", head, body, ebody)], i3
            return [("if", head, body, [])], i2
        return [("loop", "%s (%s)" % (kw, head), body)], i2
    # instruction simple : jusqu'au ';' de profondeur 0
    depth, j = 0, i
    while j < n:
        c = s[j]
        if c in "\"'":
            q = c
            j += 1
            while j < n and s[j] != q:
                j += 2 if s[j] == "\\" else 1
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif c == ";" and depth == 0:
            break
        j += 1
    st = classify(s[i:j])
    return ([st] if st else []), j + 1


def parse_stmts(s):
    out, i = [], 0
    while i < len(s):
        lst, ni = parse_single(s, i)
        out.extend(lst)
        i = max(ni, i + 1)
    return out


class Fn:
    def __init__(self, kind, name, params, header, body):
        self.kind, self.name, self.params, self.body = kind, name, norm(params), body
        h = re.sub(r"returns\s*\([^)]*\)", " ", header)
        h = re.sub(r"override\s*(\([^)]*\))?", " ", h)
        words = re.findall(r"\w+(?:\s*\([^)]*\))?", h)
        self.visibility = next((w for w in words if w in ("public", "external", "internal", "private")), "public")
        self.mut = next((w for w in words if w in ("view", "pure", "constant")), "")
        self.payable = "payable" in words
        self.modifiers = [norm(w) for w in words if re.split(r"\W", w)[0] not in HEADER_WORDS]
        self._stmts = None

    @property
    def stmts(self):
        if self._stmts is None:
            self._stmts = parse_stmts(self.body) if self.body is not None else []
        return self._stmts

    def sig(self):
        return "%s(%s)" % (self.name, re.sub(r"\s+\w+(?=,|$)", "", self.params) if self.params else "")


class Contract:
    def __init__(self, name, bases, body):
        self.name, self.bases, self.fns, self.mods = name, bases, [], {}
        pos = 0
        rx = re.compile(r"\b(function|constructor|modifier)\b")
        while True:
            m = rx.search(body, pos)
            if not m:
                break
            kind = m.group(1)
            j = m.end()
            if kind == "constructor":
                name_ = "constructor"
            else:
                mn = re.compile(r"\s*(\w*)").match(body, j)
                name_ = mn.group(1) or ("fallback" if kind == "function" else "")
                j = mn.end()
            params = ""
            mp = re.compile(r"\s*\(").match(body, j)
            if mp:
                e = match_close(body, mp.end() - 1, "(", ")")
                params = body[mp.end():e]
                j = e + 1
            k = j
            while k < len(body) and body[k] not in "{;":
                if body[k] == "(":
                    k = match_close(body, k, "(", ")")
                k += 1
            header = body[j:k]
            if k < len(body) and body[k] == "{":
                e = match_close(body, k, "{", "}")
                fbody, pos = body[k + 1:e], e + 1
            else:
                fbody, pos = None, k + 1
            if kind == "function" and name_ == self.name:
                kind, name_ = "constructor", "constructor"
            fn = Fn(kind, name_, params, header, fbody)
            if kind == "modifier":
                self.mods[name_] = fn
            else:
                self.fns.append(fn)


def parse_contracts(src):
    src = strip_comments(src)
    res, pos = {}, 0
    rx = re.compile(r"\b(?:abstract\s+contract|contract|interface|library)\s+(\w+)(?:\s+is\s+([^{]+))?\s*\{")
    while True:
        m = rx.search(src, pos)
        if not m:
            break
        e = match_close(src, m.end() - 1, "{", "}")
        bases = [re.split(r"[\s(]", b.strip())[0] for b in (m.group(2) or "").split(",") if b.strip()]
        res[m.group(1)] = Contract(m.group(1), bases, src[m.end():e])
        pos = e + 1
    return res


def resolve(contracts, name, seen=None):
    """Retourne (fonctions, modifiers) apres heritage (le derive ecrase la base)."""
    seen = seen or set()
    fns, mods = {}, {}
    c = contracts[name]
    for b in c.bases:
        if b in contracts and b not in seen:
            bf, bm = resolve(contracts, b, seen | {name})
            fns.update(bf)
            mods.update(bm)
    for f in c.fns:
        fns[(f.name, len(split_top(f.params)))] = f
    mods.update(c.mods)
    return fns, mods


# --------------------------------------------------------------------------- layout / BPMN model
class Lane:
    def __init__(self, name):
        self.name = name
        self.nodes = []   # dict(id, kind, name, x, y (centre), w, h, extra)
        self.flows = []   # dict(src, tgt, name, pts)
        self.ext = -10 ** 9


class Model:
    def __init__(self):
        self.lanes = []
        self.cnt = 0

    def nid(self, p="N"):
        self.cnt += 1
        return "%s_%d" % (p, self.cnt)


def short(t, n=88):
    t = norm(t)
    return t if len(t) <= n else t[:n - 1] + "…"


class Builder:
    def __init__(self, model, funcs, mods, inline_depth):
        self.m, self.funcs, self.mods, self.depth = model, funcs, mods, inline_depth

    # -- primitives
    def add(self, L, kind, name, x, cy, w, h, pend, entry="left", extra=None):
        nid = self.m.nid(kind[:3])
        node = dict(id=nid, kind=kind, name=name, x=x, y=cy, w=w, h=h, extra=extra)
        L.nodes.append(node)
        L.ext = max(L.ext, cy + h // 2 + (40 if kind in ("end", "start") else 0))
        for p in pend:
            self.connect(L, p, node, entry)
        return node

    def connect(self, L, p, node, entry="left"):
        ex, ey = p["pt"]
        tl, ty = node["x"], node["y"]
        if entry == "top":
            pts = [(ex, ey), (node["x"] + node["w"] // 2, ty - node["h"] // 2)]
        elif entry == "bottom":
            tx, B = node["x"] + node["w"] // 2, node["y"] + node["h"] // 2
            if p["mode"] == "right":
                pts = [(ex, ey), (tx, ey), (tx, B)]
            else:
                ay = p["arc"]
                pts = [(ex, ey), (ex, ay), (tx, ay), (tx, B)]
                L.ext = max(L.ext, ay)
        else:
            if p["mode"] == "right":
                pts = [(ex, ey), (tl, ty)] if ey == ty else [(ex, ey), (tl - 15, ey), (tl - 15, ty), (tl, ty)]
            else:
                pts = [(ex, ey), (ex, ty), (tl, ty)]
        L.flows.append(dict(src=p["src"], tgt=node["id"], name=p.get("label", ""), pts=pts))

    @staticmethod
    def out_right(node, label=""):
        return dict(src=node["id"], pt=(node["x"] + node["w"], node["y"]), mode="right", label=label)

    @staticmethod
    def out_down(node, label="", arc=None):
        return dict(src=node["id"], pt=(node["x"] + node["w"] // 2, node["y"] + node["h"] // 2),
                    mode="down", label=label, arc=arc)

    def task(self, L, kind, name, x, cy, pend, extra=None):
        n = self.add(L, kind, short(name), x, cy, TASK_W, TASK_H, pend, extra=extra)
        return n, x + TASK_W + GAP, [self.out_right(n)]

    # -- helpers
    @staticmethod
    def terminal(stmts, inlined):
        if not stmts:
            return False
        last = stmts[-1]
        if last[0] == "revert" or (last[0] == "return" and not inlined):
            return True
        if last[0] == "if" and last[3]:
            return Builder.terminal(last[2], inlined) and Builder.terminal(last[3], inlined)
        return False

    def call_target(self, text, stack):
        for m in re.finditer(r"(?<![\w.])(\w+)\s*\(", text):
            nm = m.group(1)
            f = self.funcs.get(nm)
            if f and nm not in KEYWORDS and f.body is not None and nm not in stack and f.visibility != "external":
                return f
        return None

    # -- sequence builder
    def seq(self, L, stmts, x, cy, pend, depth=0, stack=(), prefix=""):
        inlined = depth > 0
        for st in stmts:
            if not pend:
                break
            k = st[0]
            if k == "require":
                g = self.add(L, "xgw", prefix + short(st[1], 60), x, cy, GW, GW, pend)
                lbl = "Revert" + (": " + short(st[2], 28) if st[2] else "")
                e = self.add(L, "revert", lbl, x + GW // 2 - EV // 2, cy + 110, EV, EV,
                             [self.out_down(g, "Non")], entry="top")
                pend = [self.out_right(g, "Oui")]
                x += GW + 90
            elif k == "revert":
                self.add(L, "revert", short(prefix + st[1], 40), x, cy, EV, EV, pend)
                pend = []
            elif k == "return" and not inlined:
                tgt = self.call_target(st[1], stack) if depth < self.depth else None
                if tgt:
                    x, pend = self.seq(L, tgt.stmts, x, cy, pend, depth + 1, stack + (tgt.name,),
                                       "[%s] " % tgt.name)
                    if not pend:
                        break
                n = self.add(L, "end", short(st[1], 40), x, cy, EV, EV, pend)
                pend = []
            elif k == "if":
                x, pend = self.do_if(L, st, x, cy, pend, depth, stack, prefix)
            elif k == "loop":
                body = st[2][0] if st[2] else None
                txt = prefix + st[1] + ((" → " + short(self.stmt_txt(body), 40)) if body else "")
                n, x, pend = self.task(L, "task", txt, x, cy, pend, extra="loop")
            else:
                # emit / send / stmt / return (inlined)
                text = st[1]
                tgt = self.call_target(text, stack) if depth < self.depth and k in ("stmt", "return") else None
                if tgt:
                    x, pend = self.seq(L, tgt.stmts, x, cy, pend, depth + 1, stack + (tgt.name,),
                                       "[%s] " % tgt.name)
                    continue
                if k == "emit":
                    ev_name = re.match(r"\w+", text).group(0)   # "AuctionCreated(...)" -> "AuctionCreated"
                    n, x, pend = self.task(L, "serviceTask", ev_name, x, cy, pend)
                elif k == "send":
                    n, x, pend = self.task(L, "sendTask", prefix + "Envoyer des ETH : " + text, x, cy, pend)
                elif re.search(r"\.\s*\w+\s*\(", text):
                    n, x, pend = self.task(L, "serviceTask", prefix + text, x, cy, pend)
                else:
                    n, x, pend = self.task(L, "task", prefix + text, x, cy, pend)
        return x, pend

    @staticmethod
    def stmt_txt(st):
        if st[0] in ("stmt", "send", "emit", "return", "revert"):
            return st[1]
        if st[0] == "require":
            return "require(%s)" % st[1]
        if st[0] == "if":
            return "if (%s)" % st[1]
        return st[1] if st[0] == "loop" else ""

    def do_if(self, L, st, x, cy, pend, depth, stack, prefix):
        _, cond, then, els = st
        inlined = depth > 0
        g = self.add(L, "xgw", prefix + short(cond, 60), x, cy, GW, GW, pend)
        gcx = x + GW // 2
        after = x + GW + GAP
        if not els and self.terminal(then, inlined):
            # garde : branche "Oui" sur une rangee inferieure, "Non" continue
            bx = gcx + GAP
            _, bpend = self.seq(L, then, bx, cy + 200, [self.out_down(g, "Oui")], depth, stack, prefix)
            # largeur de la branche -> evite tout chevauchement ulterieur
            bend = max([n["x"] + n["w"] + GAP for n in L.nodes if n["y"] >= cy + 150] + [after])
            return max(after, bend), [self.out_right(g, "Non")]
        # branche "Oui" en ligne
        saved = L.ext
        L.ext = -10 ** 9
        x2, pend2 = self.seq(L, then, after, cy, [self.out_right(g, "Oui")], depth, stack, prefix)
        ext_then = max(L.ext, cy + 40)
        L.ext = max(saved, ext_then)
        if not els:
            m = self.add(L, "xgw", "", x2, cy, GW, GW, pend2)
            ay = ext_then + 40
            self.connect(L, self.out_down(g, "Non", arc=ay), m, entry="bottom")
            return x2 + GW + GAP, [self.out_right(m)]
        # if / else : rangee "Non" sous la rangee "Oui"
        R = max(130, ext_then - cy + 70)
        x3, pend3 = self.seq(L, els, gcx + GAP, cy + R, [self.out_down(g, "Non")], depth, stack, prefix)
        if not pend2 and not pend3:
            return max(x2, x3), []
        mx = max(x2, x3)
        m = self.add(L, "xgw", "", mx, cy, GW, GW, pend2)
        for p in pend3:
            self.connect(L, p, m, entry="bottom")
        return mx + GW + GAP, [self.out_right(m)]

    # -- function lane
    def build_function(self, f):
        L = Lane(f.sig())
        cy = 0
        label = f.sig() + (" [payable]" if f.payable else "")
        s = self.add(L, "start", label, 140, cy, EV, EV, [])
        pend = [self.out_right(s)]
        x = 140 + EV + GAP
        # modifiers -> gateways de controle
        for mod in f.modifiers:
            mname = re.split(r"\W", mod)[0]
            md = self.mods.get(mname)
            cond = None
            if md:
                req = next((t for t in md.stmts if t[0] == "require"), None)
                cond = req[1] if req else None
                if cond is None:
                    ifs = next((t for t in md.stmts if t[0] == "if"), None)
                    cond = ("non (%s)" % ifs[1]) if ifs else None
            lab = "%s : %s" % (mname, cond) if cond else "Modifier %s" % mod
            g = self.add(L, "xgw", short(lab, 60), x, cy, GW, GW, pend)
            self.add(L, "revert", "Revert (%s)" % mname, x + GW // 2 - EV // 2, cy + 110, EV, EV,
                     [self.out_down(g, "Non")], entry="top")
            pend = [self.out_right(g, "Oui")]
            x += GW + 90
        x, pend = self.seq(L, f.stmts, x, cy, pend, 0, (f.name,), "")
        if pend:
            self.add(L, "end", "Transaction réussie", x, cy, EV, EV, pend)
        self.m.lanes.append(L)


# --------------------------------------------------------------------------- ABI mode
def build_abi(model, abi, include_views):
    b = Builder(model, {}, {}, 0)
    for it in abi:
        if it.get("type") != "function":
            continue
        view = it.get("stateMutability") in ("view", "pure") or it.get("constant")
        if view and not include_views:
            continue
        args = ",".join(i.get("type", "") for i in it.get("inputs", []))
        L = Lane("%s(%s)" % (it["name"], args))
        payable = it.get("stateMutability") == "payable" or it.get("payable")
        s = b.add(L, "start", L.name + (" [payable]" if payable else ""), 140, 0, EV, EV, [])
        pend, x = [b.out_right(s)], 140 + EV + GAP
        if payable:
            n, x, pend = b.task(L, "task", "Recevoir des ETH (msg.value)", x, 0, pend)
        n, x, pend = b.task(L, "serviceTask", "Exécuter " + it["name"], x, 0, pend)
        outs = ", ".join(o.get("type", "") for o in it.get("outputs", []))
        b.add(L, "end", "Retour : " + outs if outs else "Transaction réussie", x, 0, EV, EV, pend)
        model.lanes.append(L)
    ev = [it for it in abi if it.get("type") == "event"]
    if ev:
        L = Lane("Événements du contrat")
        x, pend = 140, []
        s = b.add(L, "start", "Événements possibles", x, 0, EV, EV, [])
        pend, x = [b.out_right(s)], x + EV + GAP
        for e in ev:
            n, x, pend = b.task(L, "serviceTask", "Émettre %s(%s)" % (e["name"], ",".join(i.get("type", "") for i in e.get("inputs", []))), x, 0, pend)
        b.add(L, "end", "Fin", x, 0, EV, EV, pend)
        model.lanes.append(L)



# --------------------------------------------------------------------------- mode simple (defaut)
def build_simple(model, items, title):
    """items = [(signature, details)] -> Start -> 'Quelle fonction ?' -> 1 tache par fonction -> Fin"""
    b = Builder(model, {}, {}, 0)
    L = Lane(title)
    s = b.add(L, "start", "Appel du contrat", 140, 0, EV, EV, [])
    g = b.add(L, "xgw", "Quelle fonction ?", 140 + EV + 60, 0, GW, GW, [b.out_right(s)])
    tx, rows = g["x"] + GW + 90, len(items)
    mx = tx + TASK_W + 90
    m = b.add(L, "xgw", "", mx, 0, GW, GW, [])
    for i, (sig, det) in enumerate(items):
        y = i * 110
        p = b.out_right(g, "") if i == 0 else b.out_down(g, "")
        n = b.add(L, "serviceTask", short(sig + (" — " + det if det else "")), tx, y, TASK_W, TASK_H, [p])
        b.connect(L, b.out_right(n), m, entry="left" if i == 0 else "bottom")
    b.add(L, "end", "Transaction réussie", mx + GW + 60, 0, EV, EV, [b.out_right(m)])
    model.lanes.append(L)

# --------------------------------------------------------------------------- XML output
def label_bounds(n):
    cx, cy = n["x"] + n["w"] // 2, n["y"]
    if n["kind"] == "xgw":
        return cx - 65, cy - GW // 2 - 50, 130, 46
    if n["kind"] == "start":
        return cx - 70, cy + EV // 2 + 4, 140, 44
    if n["kind"] in ("end", "revert"):
        return cx - 55, cy + EV // 2 + 4, 110, 44
    return None


def to_xml(model, pool_name):
    # normalisation verticale par lane
    top, tops = 40, []
    for L in model.lanes:
        ys = []
        for n in L.nodes:
            ys += [n["y"] - n["h"] // 2, n["y"] + n["h"] // 2]
            lb = label_bounds(n)
            if lb:
                ys += [lb[1], lb[1] + lb[3]]
        for f in L.flows:
            ys += [p[1] for p in f["pts"]]
        mn, mx = min(ys), max(ys)
        h = mx - mn + 80
        off = top + 40 - mn
        for n in L.nodes:
            n["y"] += off
        for f in L.flows:
            f["pts"] = [(a, b + off) for a, b in f["pts"]]
        tops.append((top, h))
        top += h
    width = max([n["x"] + n["w"] for L in model.lanes for n in L.nodes] + [400]) + 80
    inc, out, flowid = {}, {}, {}
    k = 0
    for L in model.lanes:
        for f in L.flows:
            k += 1
            f["id"] = "Flow_%d" % k
            out.setdefault(f["src"], []).append(f["id"])
            inc.setdefault(f["tgt"], []).append(f["id"])
    tag = dict(start="startEvent", end="endEvent", revert="endEvent", xgw="exclusiveGateway",
               task="task", serviceTask="serviceTask", sendTask="sendTask")
    x = ['<?xml version="1.0" encoding="UTF-8"?>',
         '<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL" '
         'xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI" xmlns:dc="http://www.omg.org/spec/DD/20100524/DC" '
         'xmlns:di="http://www.omg.org/spec/DD/20100524/DI" id="Definitions_1" targetNamespace="http://sol2bpmn/generated">',
         '  <bpmn:error id="Error_Revert" name="Revert" errorCode="REVERT"/>',
         '  <bpmn:collaboration id="Collaboration_1"><bpmn:participant id="Participant_1" name=%s processRef="Process_1"/></bpmn:collaboration>' % quoteattr(pool_name),
         '  <bpmn:process id="Process_1" name=%s isExecutable="false">' % quoteattr(pool_name),
         '    <bpmn:laneSet id="LaneSet_1">']
    for i, L in enumerate(model.lanes):
        L.id = "Lane_%d" % (i + 1)
        refs = "".join("<bpmn:flowNodeRef>%s</bpmn:flowNodeRef>" % n["id"] for n in L.nodes)
        x.append('      <bpmn:lane id="%s" name=%s>%s</bpmn:lane>' % (L.id, quoteattr(L.name), refs))
    x.append('    </bpmn:laneSet>')
    for L in model.lanes:
        for n in L.nodes:
            inner = "".join("<bpmn:incoming>%s</bpmn:incoming>" % a for a in inc.get(n["id"], []))
            inner += "".join("<bpmn:outgoing>%s</bpmn:outgoing>" % a for a in out.get(n["id"], []))
            if n["kind"] == "revert":
                inner += '<bpmn:errorEventDefinition errorRef="Error_Revert"/>'
            if n.get("extra") == "loop":
                inner += "<bpmn:standardLoopCharacteristics/>"
            t = tag[n["kind"]]
            x.append('    <bpmn:%s id="%s" name=%s>%s</bpmn:%s>' % (t, n["id"], quoteattr(n["name"]), inner, t))
        for f in L.flows:
            nm = ' name="%s"' % f["name"] if f["name"] else ""
            x.append('    <bpmn:sequenceFlow id="%s" sourceRef="%s" targetRef="%s"%s/>' % (f["id"], f["src"], f["tgt"], nm))
    x.append('  </bpmn:process>')
    x.append('  <bpmndi:BPMNDiagram id="BPMNDiagram_1"><bpmndi:BPMNPlane id="BPMNPlane_1" bpmnElement="Collaboration_1">')
    x.append('    <bpmndi:BPMNShape id="Participant_1_di" bpmnElement="Participant_1" isHorizontal="true"><dc:Bounds x="40" y="40" width="%d" height="%d"/></bpmndi:BPMNShape>' % (width, top - 40))
    for L, (ty, h) in zip(model.lanes, tops):
        x.append('    <bpmndi:BPMNShape id="%s_di" bpmnElement="%s" isHorizontal="true"><dc:Bounds x="70" y="%d" width="%d" height="%d"/></bpmndi:BPMNShape>' % (L.id, L.id, ty, width - 30, h))
    for L in model.lanes:
        for n in L.nodes:
            lb = label_bounds(n)
            lab = '<bpmndi:BPMNLabel><dc:Bounds x="%d" y="%d" width="%d" height="%d"/></bpmndi:BPMNLabel>' % lb if lb else ""
            mk = ' isMarkerVisible="true"' if n["kind"] == "xgw" else ""
            x.append('    <bpmndi:BPMNShape id="%s_di" bpmnElement="%s"%s><dc:Bounds x="%d" y="%d" width="%d" height="%d"/>%s</bpmndi:BPMNShape>'
                     % (n["id"], n["id"], mk, n["x"], n["y"] - n["h"] // 2, n["w"], n["h"], lab))
        for f in L.flows:
            wp = "".join('<di:waypoint x="%d" y="%d"/>' % p for p in f["pts"])
            x.append('    <bpmndi:BPMNEdge id="%s_di" bpmnElement="%s">%s</bpmndi:BPMNEdge>' % (f["id"], f["id"], wp))
    x.append('  </bpmndi:BPMNPlane></bpmndi:BPMNDiagram>')
    x.append('</bpmn:definitions>')
    return "\n".join(x)


# --------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description="Smart contract (.sol ou ABI .json) -> .bpmn pour Camunda")
    ap.add_argument("input", help="fichier .sol ou ABI .json")
    ap.add_argument("-o", "--output", help="fichier .bpmn de sortie")
    ap.add_argument("-c", "--contract", help="contrat cible (defaut : le dernier du fichier)")
    ap.add_argument("--inline-depth", type=int, default=1, help="profondeur de depliage des fonctions internes (defaut 1)")
    ap.add_argument("--include-views", action="store_true", help="inclure les fonctions view/pure")
    ap.add_argument("--detail", action="store_true", help="diagramme detaille (une lane par fonction avec tout le flux)")
    ap.add_argument("--constructor", action="store_true", help="inclure le constructeur")
    a = ap.parse_args()

    src = open(a.input, encoding="utf-8").read()
    model = Model()
    base = os.path.splitext(os.path.basename(a.input))[0]
    try:
        data = json.loads(src)
    except ValueError:
        data = None
    if isinstance(data, dict) and "abi" in data:
        data = data["abi"]
    if isinstance(data, list) and not a.detail:
        items = []
        for it in data:
            if it.get("type") != "function":
                continue
            view = it.get("stateMutability") in ("view", "pure") or it.get("constant")
            if view and not a.include_views:
                continue
            args = ",".join(i.get("type", "") for i in it.get("inputs", []))
            pay = it.get("stateMutability") == "payable" or it.get("payable")
            items.append(("%s(%s)" % (it["name"], args), "payable" if pay else ""))
        build_simple(model, items, "Contrat (ABI) " + base)
        title = "Contrat (ABI) " + base
    elif isinstance(data, list):
        build_abi(model, data, a.include_views)
        title = "Contrat (ABI) " + base
    else:
        contracts = parse_contracts(src)
        if not contracts:
            sys.exit("Aucun contrat Solidity trouve dans " + a.input)
        name = a.contract or list(contracts)[-1]
        if name not in contracts:
            sys.exit("Contrat '%s' introuvable. Disponibles : %s" % (name, ", ".join(contracts)))
        fns, mods = resolve(contracts, name)
        by_name = {}
        for f in fns.values():
            if f.body is not None and f.kind == "function":
                by_name[f.name] = f
        b = Builder(model, by_name, mods, a.inline_depth)
        items = []
        for f in fns.values():
            if f.body is None:
                continue
            if f.kind == "constructor":
                if not a.constructor:
                    continue
            elif f.visibility not in ("public", "external"):
                continue
            if f.mut in ("view", "pure", "constant") and not a.include_views:
                continue
            if a.detail:
                b.build_function(f)
            else:
                det = ", ".join(([ "payable"] if f.payable else []) + [re.split(r"\W", m)[0] for m in f.modifiers])
                items.append((f.sig(), det))
        if not a.detail and items:
            build_simple(model, items, name)
        title = name
    if not model.lanes:
        sys.exit("Aucune fonction a modeliser (essayez --include-views).")
    out = a.output or os.path.splitext(a.input)[0] + ".bpmn"
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(to_xml(model, title))
    print("OK : %s  (%d lanes, %d elements)" % (out, len(model.lanes), sum(len(L.nodes) for L in model.lanes)))


if __name__ == "__main__":
    main()