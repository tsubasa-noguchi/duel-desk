"""バトルフェイズ: 盤面のモンスターの攻撃力・守備力（場の強化を含む）、攻撃の操作、ダメージの計算とライフ。

操作はプロジェクターのライフの帯に映したボタン（指で押す）か POST /api/action {action: "battle", player, act}:
  "start"（⚔ バトル開始）→ 自分の攻撃表示のモンスターの列の下に「攻撃」ボタン →
  押すと、相手のモンスターが 0 体ならダイレクトアタック、1 体ならそのモンスターへ、2 体以上なら相手のモンスターの列の
  下に「ここ」ボタンが出て選ぶ → 攻撃の演出 → ダメージを計算してライフを減らす（「1つ戻す」で取り消せる）。
  "end"（バトル終了）・"back"（選び直す）。60 秒なにもしなければ終わる。
相手が裏側守備表示なら、攻撃の演出の後「表にしてください」と出し、表になって名前が分かったら（engine.summon_fx →
on_named）計算する。破壊されたモンスターはマスに破壊の演出と「墓地へ」（カードは手で墓地へ動かす）。
マス番号はカメラ側（engine と同じ）。持ち主は cardfx.owner（1 = ステージの下、2 = 上）、ライフ・帯の番号は持ち主 − 1。
"""
from __future__ import annotations

import threading
import time

from . import carddb
from .cardfx import owner, targets as fx_targets

IDLE_END = 60.0        # この秒数なにもしなければバトルを終える
FLIP_WAIT = 25.0       # 裏側守備のカードが表になるのを待つ秒数
SIGNATURE = {          # そのカードだけの攻撃の演出（cardfx.json）
    "青眼の白龍": "atk_white_dragon", "真紅眼の黒竜": "atk_red_eyes", "青眼の究極竜": "atk_ultimate",
    "ブラック・マジシャン": "atk_dark_magician", "マジシャン・オブ・ブラックカオス": "atk_dark_magician",
    "ブラック・マジシャン・ガール": "atk_dm_girl",
}
ATTR_KEY = {"光": "light", "闇": "dark", "地": "earth", "水": "water", "炎": "fire", "風": "wind", "神": "light"}


class Battle:
    def __init__(self, engine):
        self.e = engine
        self.mode: list[dict | None] = [None, None]   # プレイヤー（0 = 下、1 = 上）ごとのバトルの状態
        self.links: dict[int, tuple[int, str]] = {}    # 装備・対象に付くカードのマス → (付けたモンスターのマス, カード名)
        # ターンの終わりまでの効果（天使・悪魔のサイコロ、右手に盾を左手に剣を）。発動したカードはすぐ墓地へ行くので、
        # カードが場にある間ではなく、次にバトルフェイズを終えるまで（TEMP_MAX 秒まで）。cells None = 場の全部
        self.temps: list[dict] = []
        self.setmode: list[dict | None] = [None, None]
        self.toolmode: list[float | None] = [None, None]   # 帯の「ツール」を開いている（開いた時刻）   # 帯の「設定」の中（menu: main / start / end / pinch）
        self.lifemode: list[dict | None] = [None, None]   # ライフの入力中（opp: 相手が対象、t: 最後に押した時刻）
        self.tokmode: list[float | None] = [None, None]   # トークンの表示形式を変えている最中（始めた時刻）
        self.gy_links: list[tuple[int, str, int]] = []   # 墓地から装備したカード（モンスターのマス・名前・持ち主）: ギルファー・デーモン
        self.choosing: dict | None = None   # 対象を選んでいる最中（cell・name・player・cands・t）
        self.pending: dict | None = None               # 表になるのを待っている攻撃
        self._lock = threading.RLock()
        self._timer: threading.Timer | None = None

    # ---- 盤面 --------------------------------------------------------------------------------
    def _g(self):
        return self.e.grid_det

    def _cells(self, zone: str, side: int | None = None) -> list[int]:
        g = self._g()
        if g is None:
            return []
        n = g.model.rows * g.model.cols
        toks = self.e.tokens
        return [k for k in range(n) if (g.occupied[k] or (zone == "monster" and k in toks)) and self.e.zone_of(k) == zone
                and (side is None or owner(self.e, k) == side)]

    def name(self, k: int) -> str | None:
        g = self._g()
        if k in self.e.tokens and (g is None or not g.occupied[k]):
            return self.e.tokens[k]["name"]   # トークン（ステージに映している）
        return g.names[k] if g is not None and g.occupied[k] else None

    def face_down(self, k: int) -> bool:
        n = self.name(k)
        return n is None or n == "_back"

    def defense(self, k: int) -> bool:
        t = self.e.tokens.get(k)
        if t is not None:
            return bool(t["defense"])
        return bool(self.e._pos.get(k)) or self.name(k) == "_back"

    def monsters(self, side: int | None = None) -> list[int]:
        return self._cells("monster", side)

    def _faceup_named(self, zones: tuple[str, ...]) -> list[tuple[int, dict]]:
        out = []
        for z in zones:
            for k in self._cells(z):
                d = carddb.get(self.name(k))
                if d:
                    out.append((k, d))
        return out

    @staticmethod
    def _match(d: dict, cond: dict) -> bool:
        return all(d.get(key) == v for key, v in (cond or {}).items())

    def _clean_gy_links(self) -> None:
        # 装備したモンスターが場を離れた・墓地の記録が消えた（墓地のマスが空になった・リセット）ら外す
        gy = getattr(self.e, "gy_cards", {})
        self.gy_links = [x for x in self.gy_links if self.name(x[0]) is not None and x[1] in gy.get(x[2], [])]

    def gy_equip(self, gy: int, name: str, side: int, delay: float) -> bool:
        """墓地へ送られた時に装備するカード（carddb rules gy_equip）。場のモンスター（両方・トークン・裏守備も）が 2 体以上なら
        持ち主に選んでもらう（choosing、演出は選んでから）。1 体ならそのまま。False: 装備しない（演出は呼んだ側がそのまま出す）。"""
        r = (carddb.get(name) or {}).get("rules", {}).get("gy_equip")
        cands = self.monsters()
        if not r or not cands:
            return False
        if len(cands) == 1:
            self._gy_link(gy, name, side, cands[0], delay)
            return True
        opp = [k for k in cands if owner(self.e, k) != side]   # 相手のモンスターを先に並べる
        self.choosing = {"cell": gy, "name": name, "player": side - 1, "cands": opp + [k for k in cands if k not in opp],
                         "t": time.time() + delay, "gy": side}
        threading.Timer(delay, lambda: (self.e.emit(type="stage", action="battle_msg", player=side - 1,
                                                    text=f"{carddb.short(name, 8)}を装備するモンスターを選ぶ"), self.refresh())).start()
        return True

    def _gy_link(self, gy: int, name: str, side: int, k: int, delay: float) -> None:
        from .cardfx import special_of, table
        self.gy_links.append((k, name, side))
        sp = special_of(name)
        dur = float(table().get(sp, {}).get("dur", 0)) if sp else 0.0
        if sp:
            self.e._special_fx(sp, gy, delay=delay, targets=[self.e.stage_cell(k)])
        self.e.emit(type="info", text=f"{carddb.short(name, 10)} を {self.name(k) or 'モンスター'} に装備")
        self._show_buff([k], delay + dur - 0.8)
        threading.Timer(delay + 0.1, self.refresh).start()

    def _clean_links(self) -> None:
        for s, (m, nm) in list(self.links.items()):
            if self.name(s) != nm or self.name(m) is None:
                self.links.pop(s, None)

    def stats(self, k: int, vs: int | None = None) -> dict | None:
        """そのマスのモンスターの今の攻撃力・守備力と、何で上がった・下がったか（buffs）。分からなければ None。"""
        d = carddb.get(self.name(k))
        if not d or d.get("kind") != "monster" or d.get("atk") is None:
            return None
        side = owner(self.e, k)
        atk, df = int(d["atk"]), int(d.get("def") or 0)
        buffs: list[dict] = []

        def add(src, a=0, b=0):
            nonlocal atk, df
            if a or b:
                atk += a
                df += b
                buffs.append({"src": src, "atk": a, "def": b})

        self._clean_temps()
        for tp in self.temps:
            if tp.get("swap") and not self.face_down(k):   # 元々の攻撃力と守備力を入れ替える（強化より先）
                a0, d0 = atk, df
                atk, df = d0, a0
                buffs.append({"src": tp["src"], "atk": d0 - a0, "def": a0 - d0, "swap": True})

        for _, f in self._faceup_named(("field",)):
            for r in f.get("rules", {}).get("field", []):
                if self._match(d, r.get("match")):
                    add(f["name"], r.get("atk", 0), r.get("def", 0))
        for m in self.monsters():
            md = carddb.get(self.name(m)) if not self.face_down(m) else None
            for r in (md or {}).get("rules", {}).get("aura", []):
                if (r.get("side") == "all" or owner(self.e, m) == side) and self._match(d, r.get("match")):
                    add(md["name"], r.get("atk", 0), r.get("def", 0))
        self._clean_links()
        for s, (m, nm) in self.links.items():
            if m != k:
                continue
            r = (carddb.get(nm) or {}).get("rules", {}).get("equip", {})
            if r.get("special") == "megamorph":
                me, op = self.e.lp[side - 1], self.e.lp[2 - side]
                add(nm, int(d["atk"]) if me < op else -(int(d["atk"]) // 2) if me > op else 0)
            else:
                add(nm, r.get("atk", 0), r.get("def", 0))
        self._clean_gy_links()
        for m, nm, _sd in self.gy_links:
            if m == k:
                r = (carddb.get(nm) or {}).get("rules", {}).get("gy_equip", {})
                add(nm, r.get("atk", 0), r.get("def", 0))
        for tp in self.temps:
            if tp.get("dv") and k in tp["cells"]:
                add(tp["src"], tp["dv"], tp["dv"])
        gc = d.get("rules", {}).get("gy_count")
        if gc:   # 墓地の決まったカードの数だけ（ブラック・マジシャン・ガール）。墓地は engine.gy_cards の記録
            want = {carddb.norm(x) for x in gc["names"]}
            sides = (1, 2) if gc.get("side", "both") == "both" else ((3 - side,) if gc["side"] == "opp" else (side,))
            n = 0
            for sd in sides:
                for nm in getattr(self.e, "gy_cards", {}).get(sd, []):
                    cd = carddb.get(nm)
                    if cd and carddb.norm(cd["name"]) in want:
                        n += 1
            nf = 0
            if gc.get("field"):   # 場（両方・表向き）のも数える（ユーザーの希望。本来のカードは墓地だけ）
                for m in self.monsters():
                    cd = carddb.get(self.name(m)) if m != k and not self.face_down(m) else None
                    if cd and carddb.norm(cd["name"]) in want:
                        nf += 1
            if n:
                add(f"墓地の{gc.get('label', '')} {n} 体", gc.get("atk", 0) * n, gc.get("def", 0) * n)
            if nf:
                add(f"場の{gc.get('label', '')} {nf} 体", gc.get("atk", 0) * nf, gc.get("def", 0) * nf)
        sc = d.get("rules", {}).get("scale")
        if sc:
            n = sum(1 for m in self.monsters(3 - side if sc.get("side") == "opp" else side)
                    if self._match(carddb.get(self.name(m)) or {}, sc.get("match")))
            add(f"{d['name']}（{n} 体）", sc.get("atk", 0) * n)
        bt = d.get("rules", {}).get("battle")
        if bt and vs is not None and self._match(carddb.get(self.name(vs)) or {}, bt.get("vs")):
            add(d["name"], bt.get("atk", 0), bt.get("def", 0))
        return {"name": d["name"], "atk": max(0, atk), "def": max(0, df), "base_atk": d["atk"], "base_def": d.get("def"),
                "level": d.get("level"), "attr": d.get("attr"), "race": d.get("race"), "buffs": buffs}

    def direct_ok(self, k: int) -> bool:
        """相手のモンスターがいても直接攻撃できるか（carddb rules direct_if: 相手の場が表向きの決まった属性のモンスターだけ）。"""
        r = (carddb.get(self.name(k)) or {}).get("rules", {}).get("direct_if")
        if not r:
            return False
        opp = self.monsters(3 - owner(self.e, k))
        attrs = [(carddb.get(self.name(t)) or {}).get("attr") if not self.face_down(t) else None for t in opp]
        return bool(opp) and all(a in r["attrs"] for a in attrs)

    def can_attack(self, k: int) -> tuple[bool, str]:
        if self.face_down(k) or self.defense(k):
            return False, "守備表示"
        side = owner(self.e, k)
        self._clean_links()
        for s, (m, nm) in self.links.items():
            if m == k and (carddb.get(nm) or {}).get("rules", {}).get("equip", {}).get("no_attack"):
                return False, nm
        for s, f in self._faceup_named(("st",)):
            if f.get("rules", {}).get("lock") == "opp" and owner(self.e, s) != side:
                return False, f["name"]
        return True, ""

    # ---- 発動・召喚した時（engine.summon_fx から）---------------------------------------------
    def on_named(self, cell: int, name: str | None, delay: float = 2.6) -> None:
        """カードの名前が決まった: 装備を付ける・場の強化を見せる・表になるのを待っている攻撃を続ける。"""
        if cell is None:
            return
        p = self.pending
        if p and p["target"] == cell and name != "_back":
            if not carddb.get(name):
                # 表になったが、カード名・攻守が分からない: もう一度置き直してもらう（待つのは続ける）
                self.e.emit(type="info", text="表にしたカードが分かりません。マスに置き直してください")
                self.e.emit(type="stage", action="battle_msg", player=1 - p["player"],
                            text="カードが分かりません。置き直してください")
                p["t"] = time.time()
                return
            self.pending = None
            self.e.emit(type="stage", action="battle_msg", player=1 - p["player"], text="")
            threading.Timer(delay, lambda: self._resolve(p["attacker"], cell, p["player"])).start()
            return
        if not name:
            return
        d = carddb.get(name)
        if not d:
            return
        rules = d.get("rules", {})
        revive = {(carddb.get(x) or {}).get("name") for x in getattr(self.e, "REVIVE", ())}
        if d["name"] in revive:
            self._revive_t = time.time()
        elif d.get("kind") == "monster" and time.time() - getattr(self, "_revive_t", 0) < 40:
            gc = getattr(self.e, "gy_cards", {})
            me = owner(self.e, cell)
            for sd in (me, 3 - me):   # 蘇生したモンスター: 墓地の記録から 1 枚減らす
                lst = gc.get(sd, [])
                hit = [i for i, nm in enumerate(lst) if (carddb.get(nm) or {}).get("name") == d["name"]]
                if hit:
                    del lst[hit[-1]]
                    self._revive_t = 0
                    self.on_gy_change()
                    break
        if rules.get("heal_per_monster"):   # ホーリー・エルフの祝福: 場のモンスター（裏守備・トークンも）1 体につき回復
            n = len(self.monsters())
            if n:
                me = owner(self.e, cell) - 1
                amt = int(rules["heal_per_monster"]) * n
                threading.Timer(delay, lambda: self.e.lp_change(me, amt)).start()   # 演出の後
                self.e.emit(type="info", text=f"{d['name']}: 場のモンスター {n} 体 → {self._pname(me)} のライフ +{amt}")
            else:
                self.e.emit(type="info", text=f"{d['name']}: 場にモンスターがいないので回復なし")
        if rules.get("swap"):
            self.swap_all(d["name"], delay + 0.4)
        elif "equip" in rules:
            cands = self.choice_cands(cell, name)
            if len(cands) >= 2:   # 対象を選ぶ（発動した人の帯に、候補の列の真下のボタン）
                self.choosing = {"cell": cell, "name": name, "player": owner(self.e, cell) - 1, "cands": cands, "t": time.time()}
                self.e.emit(type="info", text=f"{d['name']}: 対象のモンスターを選んでください（帯のボタン）")
                self.e.emit(type="stage", action="battle_msg", player=self.choosing["player"], text=f"{carddb.short(d['name'], 8)}の対象を選ぶ")
                self.refresh()
                return
            rule = "own_last_monster" if rules["equip"].get("to") == "own" else "opp_last_monster"
            t = fx_targets(self.e, rule, cell)
            if t:
                self.links[cell] = (t[0], name)
                self._show_buff(t, delay + 0.4)
        elif "field" in rules or "aura" in rules:
            hit = [m for m in self.monsters() if self.stats(m) and any(b["src"] == d["name"] for b in self.stats(m)["buffs"])]
            if hit:
                self._show_buff(hit, delay + 0.4)
        elif d.get("kind") == "monster":
            st = self.stats(cell)
            if st and st["buffs"]:
                self._show_buff([cell], delay + 1.2)
        self.refresh()

    def on_gy_change(self) -> None:
        """墓地の記録が変わった: 墓地を数えるモンスター（ブラック・マジシャン・ガール）の攻撃力を見せ直す。"""
        hit = [m for m in self.monsters() if not self.face_down(m)
               and (carddb.get(self.name(m)) or {}).get("rules", {}).get("gy_count")]
        if hit:
            self._show_buff(hit, 2.4)   # 墓地の演出の後
        self.refresh()

    def dice_buff(self, st_cell: int, name: str, cells: list[int], dv: int) -> None:
        """天使のサイコロ・悪魔のサイコロ: 出た目 ×100 を対象のモンスターに（そのカードが場にある間）。"""
        self.temps.append({"src": name, "cells": list(cells), "dv": int(dv), "t": time.time()})
        self._show_buff(cells, 0)
        self.refresh()

    TEMP_MAX = 180.0

    def _clean_temps(self) -> None:
        now = time.time()
        self.temps = [tp for tp in self.temps if now - tp["t"] < self.TEMP_MAX]

    def swap_all(self, name: str, delay: float = 0.0) -> None:
        """右手に盾を左手に剣を: 場の表向きのモンスター全部の元々の攻撃力と守備力を入れ替える。"""
        self.temps.append({"src": name, "swap": True, "t": time.time()})
        self._show_buff([m for m in self.monsters() if not self.face_down(m)], delay)
        self.refresh()

    def _show_buff(self, cells: list[int], delay: float) -> None:
        """強化・弱体化されたモンスターに光と数字（+500 など）。"""
        def go():
            for k in cells:
                st = self.stats(k)
                if not st:
                    continue
                da = st["atk"] - int(st["base_atk"])
                if not da and not st["buffs"]:
                    continue
                fx = "buff_up" if da >= 0 else "buff_down"
                self.e._special_fx(fx, k, targets=[], label=f"攻{st['atk']}" + (f"（{da:+d}）" if da else ""))
        threading.Timer(delay, go).start()

    # ---- 操作 --------------------------------------------------------------------------------
    def press(self, player: int, act: str) -> dict:
        """帯のボタン・操作画面から。act: start / end / back / a<マス>（攻撃するモンスター）/ t<マス>（攻撃先）。"""
        with self._lock:
            m = self.mode[player]
            if act == "start":
                self.tokmode[player] = None
                self.lifemode[player] = None
                self.setmode[player] = None
                self.toolmode[player] = None
                if m:
                    return self._end(player, "バトルフェイズを終わりました")
                self.mode[player] = {"step": "atk", "attacker": None, "count": {}, "t": time.time()}
                self.e.emit(type="info", text=f"{self._pname(player)} のバトルフェイズ")
                self.e.bank.play("pos_atk") if "pos_atk" in self.e.bank.sounds else None
                self.refresh()
                return {"ok": True}
            if act.startswith("c"):   # 対象を選んだ（闇の呪縛など）
                return self._choose(player, int(act[1:]))
            if act.startswith("S"):   # 帯の「設定」
                return self._settings(player, act[1:])
            if act.startswith("T"):   # 帯の「ツール」
                return self._tools(player, act[1:])
            if act.startswith("L"):   # ライフの入力（帯の「ライフ」）
                return self._life(player, act[1:])
            if act == "k":   # トークンの表示形式を変える（帯の「トークン」→ トークンの列の真下に「攻撃へ／守備へ」）
                self.tokmode[player] = time.time()
                self.refresh()
                return {"ok": True}
            if act == "kend":
                self.tokmode[player] = None
                self.refresh()
                return {"ok": True}
            if act.startswith("p"):
                k = int(act[1:])
                t = self.e.tokens.get(k)
                if t is None or owner(self.e, k) != player + 1:
                    raise ValueError("自分のトークンではありません")
                self.tokmode[player] = time.time()
                self.e.token_set_pos(k, not t["defense"])
                self.refresh()
                return {"ok": True}
            if act.startswith("x"):   # 起動効果（デビル・フランケン: ライフを払う）。バトルフェイズでなくても押せる
                return self._activate(player, int(act[1:]))
            if not m:
                raise ValueError("バトルフェイズではありません（⚔ で始める）")
            m["t"] = time.time()
            if act == "end":
                return self._end(player, "バトルフェイズを終わりました")
            if act == "back":
                m.update(step="atk", attacker=None)
                self.refresh()
                return {"ok": True}
            if act[:1] == "a":
                k = int(act[1:])
                ok, why = self.can_attack(k)
                if owner(self.e, k) != player + 1 or not ok:
                    raise ValueError(f"このモンスターは攻撃できません（{why}）")
                opp = self.monsters(2 - player)
                if not opp:
                    self._attack(player, k, None)
                elif self.direct_ok(k):   # 直接攻撃もできる（ドラゴンに乗るワイバーン）: 攻撃先に「ダイレクト」も出して選ぶ
                    m.update(step="tgt", attacker=k)
                    self.refresh()
                elif len(opp) == 1:
                    self._attack(player, k, opp[0])
                else:
                    m.update(step="tgt", attacker=k)
                    self.refresh()
                return {"ok": True}
            if act == "d" and m.get("attacker") is not None and self.direct_ok(m["attacker"]):
                self._attack(player, m["attacker"], None)
                return {"ok": True}
            if act[:1] == "t" and m.get("attacker") is not None:
                t = int(act[1:])
                if t not in self.monsters(2 - player):
                    raise ValueError("そこに相手のモンスターはいません")
                self._attack(player, m["attacker"], t)
                return {"ok": True}
            raise ValueError("bad battle act")

    # ---- 帯の「ツール」（道具箱）: デュエル中に使う ライフ増減・サイコロ・コイン ------------------------------
    def _tools(self, player: int, a: str) -> dict:
        e = self.e
        if a == "":
            self.toolmode[player] = time.time()
            self.setmode[player] = self.lifemode[player] = self.tokmode[player] = None
        elif a == "x":
            self.toolmode[player] = None
        elif a == "l":
            self.toolmode[player] = None
            return self._life(player, "")
        elif a in ("d", "c"):
            self.toolmode[player] = None
            self.refresh()
            e.roll("dice" if a == "d" else "coin", player=player)
            return {"ok": True}
        else:
            raise ValueError("bad tools act")
        self.refresh()
        return {"ok": True}

    def _tools_ui(self, player: int) -> list[dict]:
        return [{"id": "Tx", "label": "戻る", "sub": "", "kind": "end", "slot": 1, "gap": 0.5},
                {"id": "Td", "label": "サイコロ", "icon": "dice", "kind": "act", "slot": 1, "gap": 0.4},
                {"id": "Tc", "label": "コイン", "icon": "coin", "kind": "act", "slot": 1, "gap": 0.4},
                {"id": "Tl", "label": "ライフ増減", "sub": "", "kind": "act", "slot": 1}]   # ライフ増減は一番右

    # ---- 帯の「設定」（歯車）: 盤面全体に映す設定の画面（背景・BGM・音楽を止める）。デュエル中に使う想定ではないが使える -----
    # page: main / bg / bgm / start / end / pinch。ステージには settings_ui（stage.html renderSettings）で送る
    MUSIC_SLOTS = {"start": "開始", "end": "決着", "pinch": "ピンチ 3000以下",
                   "blue_eyes": "ブルー\u200bアイズ", "black_chaos": "ブラック・カオス", "ultimate": "アルティ\u200bメット"}   # \u200b: 2 行にする時の切れ目

    def _settings(self, player: int, a: str) -> dict:
        e, now = self.e, time.time()
        sm = self.setmode[player]
        if a == "":
            self.setmode[player] = {"menu": "main", "t": now}
            self.setmode[1 - player] = None   # 画面は 1 つ（盤面全体）
            self.toolmode[player] = self.lifemode[player] = self.tokmode[player] = None
        elif sm is None:
            raise ValueError("設定を開いていません")
        elif a == "q":   # 閉じる
            self.setmode[player] = None
        elif a == "x":   # 戻る: 曲の一覧 → BGM 設定 → 設定 → 閉じる
            back = {"main": None, "bg": "main", "bgm": "main"}.get(sm["menu"], "bgm")
            self.setmode[player] = {"menu": back, "t": now} if back else None
        elif a in ("g", "b"):
            self.setmode[player] = {"menu": "bg" if a == "g" else "bgm", "t": now}
        elif a == "s":   # 音楽のミュート（押すたびに切り替え）
            sm["t"] = now
            e.toggle_music_mute()
        elif a.startswith("m:"):   # 曲を選ぶ一覧へ
            self.setmode[player] = {"menu": a[2:], "t": now}
        elif a.startswith("p:"):   # 曲を選んだ（p:<slot>:<番号>、-1 = なし）
            _, slot, i = a.split(":")
            ml = e.music_list()
            key = ml[int(i)] if 0 <= int(i) < len(ml) else ""
            e.set_music(slot, key)
            e.emit(type="info", text=f"{self.MUSIC_SLOTS.get(slot, slot)}: {e.music_file(key) if key else 'なし'}")
            self.setmode[player] = {"menu": "bgm", "t": now}
        elif a.startswith("h:"):   # 背景を選んだ（h:<番号>）
            th = e.themes()
            i = int(a[2:])
            if 0 <= i < len(th):
                e.set_board_theme(th[i][0])
            sm["t"] = now
        else:
            raise ValueError("bad settings act")
        self.refresh()
        return {"ok": True}

    @staticmethod
    def _fname(f: str, n: int = 22) -> str:
        """曲のファイル名（長ければ拡張子を残して真ん中を詰める）。"""
        return f if len(f) <= n else f[:n - 7] + "…" + f[-6:]

    def _bgm_muted(self) -> bool:
        try:
            return "bgm" in self.e.bank.muted
        except Exception:
            return False

    def settings_view(self, player: int) -> dict:
        """設定の画面の中身（stage.html renderSettings）: 見出しとボタン（id・label・sub・sel = 選んでいる）。"""
        sm, e = self.setmode[player], self.e
        if not sm:
            return {"open": False}
        m = sm["menu"]
        if m == "main":
            title, items = "設定", [{"id": "Sg", "label": "背景設定", "sub": e.theme_label(e.config.get("board_theme") or "classic")},
                                    {"id": "Sb", "label": "BGM設定", "sub": "流すタイミングごとに曲を選ぶ"},
                                    ({"id": "Ss", "label": "音楽", "icon": "mute", "sub": "ミュート中（押すと戻す）", "sel": True}
                                     if self._bgm_muted() else
                                     {"id": "Ss", "label": "音楽", "icon": "speaker", "sub": "押すとミュート"})]
        elif m == "bg":
            cur = e.config.get("board_theme") or "classic"
            title = "背景設定"
            items = [{"id": f"Sh:{i}", "label": lab, "sub": "画像" if k.startswith("img:") else "", "sel": k == cur}
                     for i, (k, lab) in enumerate(e.themes())]
        elif m == "bgm":
            title = "BGM設定"
            items = []
            for slot, lab in self.MUSIC_SLOTS.items():
                cur = e.music_key(slot)
                items.append({"id": f"Sm:{slot}", "label": lab, "sub": self._fname(e.music_file(cur)) if cur else "なし"})
        else:
            slot = m
            cur = e.config.get(f"music_{slot}") or ""
            title = f"{self.MUSIC_SLOTS.get(slot, slot)} の曲を選ぶ"
            items = [{"id": f"Sp:{slot}:{i}", "label": self._fname(e.music_file(k)), "sub": "", "sel": k == cur}
                     for i, k in enumerate(e.music_list())]
            items.append({"id": f"Sp:{slot}:-1", "label": "なし", "sub": "流さない", "sel": not cur})
        return {"open": True, "page": m, "title": title, "items": items, "back": m != "main"}

    # ---- ライフの入力（帯の「ライフ」→ 1〜9・0・00・C・対象（自分／相手）・− / ＋）-----------------------
    LIFE_IDLE = 40.0

    def _life(self, player: int, a: str) -> dict:
        e, now = self.e, time.time()
        lm = self.lifemode[player]
        if a == "":
            self.lifemode[player] = {"opp": False, "t": now}   # 対象は自分から
            self.tokmode[player] = None
            e.lp_pending[player] = 0
        elif lm is None:
            raise ValueError("ライフの入力中ではありません")
        elif a == "x":
            self.lifemode[player] = None
            e.lp_pending[player] = 0
        elif a.startswith("n"):
            v = e.lp_pending[player]
            if v or a[1:].strip("0"):   # 先頭の 0 は入れない
                e.lp_pending[player] = min(99999, int(f"{v or ''}{a[1:]}"))
            lm["t"] = now
        elif a == "c":
            e.lp_pending[player] = 0
            lm["t"] = now
        elif a == "t":
            lm["opp"] = not lm["opp"]
            lm["t"] = now
        elif a in ("m", "p"):
            amount = e.lp_pending[player]
            e.lp_pending[player] = 0
            self.lifemode[player] = None
            if amount:
                e.lp_change(1 - player if lm["opp"] else player, -amount if a == "m" else amount)
        else:
            raise ValueError("bad life act")
        e._lp_pend_t[player] = now
        e.emit(type="stage", action="lp_pending", pending=list(e.lp_pending))
        self.refresh()
        return {"ok": True}

    def _life_ui(self, player: int) -> list[dict]:
        lm, v = self.lifemode[player], self.e.lp_pending[player]
        btns = [{"id": "Lx", "label": "戻る", "sub": "", "kind": "end", "slot": 1, "gap": 0.5}]
        for d in ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "00"]:
            btns.append({"id": f"Ln{d}", "label": d, "sub": "", "kind": "num", "slot": 1, "hold": 0.15})
        btns[-1]["gap"] = 0.5
        btns.append({"id": "Lc", "label": "C", "sub": "", "kind": "num", "slot": 1, "hold": 0.15, "gap": 0.5})
        btns.append({"id": "Lt", "label": "相手" if lm["opp"] else "自分", "sub": "対象", "kind": "tgt", "slot": 1, "gap": 0.5})
        btns.append({"id": "disp", "label": f"{v}" if v else "−", "sub": f"{'相手' if lm['opp'] else '自分'}のライフ", "kind": "disp"})
        if v:   # 数字を入れてから − / ＋（長押し 0.8 秒）
            btns.append({"id": "Lm", "label": "−", "sub": "減らす", "kind": "act", "slot": 1, "hold": 0.8})
            btns.append({"id": "Lp", "label": "＋", "sub": "増やす", "kind": "act", "slot": 1, "hold": 0.8})
        return btns

    def _pname(self, player: int) -> str:
        return self.e.config["player_names"][player]

    def _end(self, player: int, text: str) -> dict:
        self.mode[player] = None
        if self.temps:   # ターンの終わりまでの効果は、バトルフェイズを終えたら消す
            self.temps = []
            text += "（ターンの終わりまでの効果を戻しました）"
        if self.pending and self.pending["player"] == player:
            self.pending = None
        self.e.emit(type="info", text=text)
        self.refresh()
        return {"ok": True}

    def tick(self) -> None:
        """エンジンのループから時々。放っておかれたバトル・表になるのを待つ攻撃を終える。"""
        now = time.time()
        self._choose_timeout()
        for p in (0, 1):
            sm = self.setmode[p]
            if sm and now - sm["t"] > 90.0:   # 設定の画面は 90 秒何も押さなければ閉じる
                self.setmode[p] = None
                self.refresh()
            if self.toolmode[p] and now - self.toolmode[p] > self.LIFE_IDLE:
                self.toolmode[p] = None
                self.refresh()
            lm = self.lifemode[p]
            if lm and now - lm["t"] > self.LIFE_IDLE:   # 40 秒何も押さなければ閉じる
                self.lifemode[p] = None
                self.e.lp_pending[p] = 0
                self.refresh()
            if self.tokmode[p] and now - self.tokmode[p] > 30.0:   # 30 秒操作がなければ戻す
                self.tokmode[p] = None
                self.refresh()
            m = self.mode[p]
            if m and now - m["t"] > IDLE_END:
                self._end(p, "しばらく操作がなかったので、バトルフェイズを終わりました")
        pd = self.pending
        if pd and now - pd["t"] > FLIP_WAIT:
            self.pending = None
            self.e.emit(type="info", text="裏側守備のカードが表にならなかったので、この攻撃のダメージ計算をやめました")
        # （表にする時はカードを持ち上げて置き直すので、マスが空・名前が不明になっても取り消さない。
        #  前はここで取り消していて、表にしたカードでダメージ計算ができなかった）

    def attacks_left(self, player: int, k: int) -> int:
        m = self.mode[player] or {}
        d = carddb.get(self.name(k)) or {}
        return int(d.get("rules", {}).get("attacks", 1)) - m.get("count", {}).get(k, 0)

    # ---- 対象を選ぶ（闇の呪縛・装備カードなど 1 体を対象に取るカード）-------------------------------------------------
    CHOOSE_WAIT = 40.0

    def choice_cands(self, cell: int, name: str | None) -> list[int]:
        """対象の候補（装備: to own = 自分、opp = 相手のモンスター全部。トークンも含む）。"""
        d = carddb.get(name) if name else None
        r = (d or {}).get("rules", {}).get("equip")
        if not r:
            return []
        me = owner(self.e, cell)
        return list(self.monsters(me if r.get("to") == "own" else 3 - me))

    def _choose(self, player: int, k: int) -> dict:
        c = self.choosing
        if not c or c["player"] != player or k not in c["cands"]:
            raise ValueError("選べる対象ではありません")
        self.choosing = None
        if c.get("gy"):   # 墓地から装備（ギルファー・デーモン）
            self.e.emit(type="stage", action="battle_msg", player=player, text="")
            self._gy_link(c["cell"], c["name"], c["gy"], k, 0.0)
            self.refresh()
            return {"ok": True}
        self.links[c["cell"]] = (k, c["name"])
        self.e.emit(type="stage", action="battle_msg", player=player, text="")
        from .cardfx import special_of, table
        sp = special_of(c["name"])
        dur = float(table().get(sp, {}).get("dur", 0)) if sp else 0.0
        if sp:
            self.e._special_fx(sp, c["cell"], targets=[self.e.stage_cell(k)])
        self.e.emit(type="info", text=f"{carddb.short(c['name'], 10)} → {self.name(k) or 'モンスター'}")
        self._show_buff([k], dur + 0.2)
        self.refresh()
        return {"ok": True}

    def _choose_timeout(self) -> None:
        """選ばれないまま CHOOSE_WAIT 秒: いちばん新しく出たモンスターにする（前と同じ決め方）。カードが去ったらやめる。"""
        c = self.choosing
        if not c:
            return
        cands = [k for k in c["cands"] if self.name(k) is not None]
        if (not c.get("gy") and self.name(c["cell"]) != c["name"]) or not cands:
            self.choosing = None
            self.e.emit(type="stage", action="battle_msg", player=c["player"], text="")
            self.refresh()
            return
        if time.time() - c["t"] > self.CHOOSE_WAIT:
            t = self.e._card_t
            self._choose(c["player"], max(cands, key=lambda k: t.get(k, 0)))

    # ---- 起動効果（carddb の rules activate: cost_lp ライフを払う。ライフが cost_lp より多い時だけ）----------------------
    def activations(self, player: int) -> list[dict]:
        """バトルフェイズでない時に帯に出すボタン（その効果を持つ表向きのモンスターの真下）。"""
        out = []
        for k in self.monsters(player + 1):
            d = carddb.get(self.name(k)) if not self.face_down(k) else None
            r = (d or {}).get("rules", {}).get("activate")
            if not r or self.e.lp[player] <= int(r.get("cost_lp", 0)):
                continue
            out.append({"id": f"x{k}", "label": r.get("label", "効果"), "sub": f"LP−{r['cost_lp']}" if r.get("cost_lp") else "",
                        "col": self.e.stage_cell(k) % self._g().model.cols, "kind": "act"})
        if any(owner(self.e, k) == player + 1 for k in self.e.tokens):   # 自分のトークンがある: 表示形式を変えるボタン
            out.append({"id": "k", "label": "トークン", "sub": "表示形式", "col": None, "kind": "act"})
        return out

    def _activate(self, player: int, k: int) -> dict:
        d = carddb.get(self.name(k)) if not self.face_down(k) else None
        r = (d or {}).get("rules", {}).get("activate")
        if not r or owner(self.e, k) != player + 1:
            raise ValueError("このモンスターの効果は使えません")
        cost = int(r.get("cost_lp", 0))
        if self.e.lp[player] <= cost:
            self.e.emit(type="stage", action="battle_msg", player=player, text=f"ライフが {cost} より多くないと使えません")
            raise ValueError(f"ライフが {cost} より多くないと使えません")
        from .cardfx import special_of
        sp = special_of(d["name"])
        if sp:
            self.e._special_fx(sp, k)
        if cost:
            threading.Timer(0.6, lambda: self.e.lp_change(player, -cost)).start()   # 演出が始まってからライフが減る
        self.e.emit(type="info", text=f"{d['name']} の効果: ライフを {cost} 払いました" if cost else f"{d['name']} の効果")
        threading.Timer(0.8, self.refresh).start()
        return {"ok": True}

    def ui(self, player: int) -> list[dict]:
        """帯に出すボタン。col はステージの列（そのモンスターの真下に出す）。"""
        if self.setmode[player]:
            return []   # 設定の画面は盤面全体（settings_ui）。帯のボタンは隠す
        if self.toolmode[player]:
            return self._tools_ui(player)
        if self.lifemode[player]:
            return self._life_ui(player)
        if self.tokmode[player]:
            btns = [{"id": "kend", "label": "戻る", "sub": "", "col": None, "kind": "end"}]
            for k, t in self.e.tokens.items():
                if owner(self.e, k) == player + 1:
                    btns.append({"id": f"p{k}", "label": "攻撃へ" if t["defense"] else "守備へ", "sub": carddb.short(t["name"], 5),
                                 "col": self.e.stage_cell(k) % self._g().model.cols, "kind": "tgt"})
            return btns
        c = self.choosing
        if c and c["player"] == player:
            btns, used = [], {}
            for t in c["cands"]:
                lab = carddb.short(self.name(t), 6) if self.name(t) and not self.face_down(t) else "裏守備" if self.face_down(t) else "？"
                col = self.e.stage_cell(t) % self._g().model.cols
                n = used.get(col, 0)
                used[col] = n + 1
                sub = ("相手" if owner(self.e, t) != player + 1 else "自分") if c.get("gy") else "対象"
                # 両方のプレイヤーのモンスターが同じ列: 横にずらして並べる（off はマスの幅の割合）
                btns.append({"id": f"c{t}", "label": lab, "sub": sub, "col": col, "kind": "tgt", "off": [-0.26, 0.26][n % 2] if n or sum(
                    1 for u in c["cands"] if self.e.stage_cell(u) % self._g().model.cols == col) > 1 else 0})
            return btns
        m = self.mode[player]
        if not m:
            return []
        btns = [{"id": "end", "label": "バトル", "sub": "終了", "col": None, "kind": "end"}]
        if m["step"] == "tgt" and m.get("attacker") is not None:
            btns = [{"id": "back", "label": "戻る", "sub": "", "col": None, "kind": "end"}]
            if self.direct_ok(m["attacker"]):
                btns.append({"id": "d", "label": "ダイレクト", "sub": "アタック", "col": None, "kind": "act"})
            for t in self.monsters(2 - player):
                st = self.stats(t)
                lab = carddb.short(self.name(t), 6) if st else "裏守備" if self.face_down(t) else "？"
                sub = "" if not st else (f"守{st['def']}" if self.defense(t) else f"攻{st['atk']}")
                btns.append({"id": f"t{t}", "label": lab, "sub": sub or "ここ", "col": self.e.stage_cell(t) % self._g().model.cols,
                             "kind": "tgt"})
            return btns
        for k in self.monsters(player + 1):
            ok, _ = self.can_attack(k)
            if not ok or self.attacks_left(player, k) <= 0:
                continue
            st = self.stats(k)
            btns.append({"id": f"a{k}", "label": "攻撃", "sub": f"{st['atk']}" if st else carddb.short(self.name(k), 5),
                         "col": self.e.stage_cell(k) % self._g().model.cols, "kind": "atk"})
        return btns

    def refresh(self) -> None:
        if self._g() is None:
            return
        if self.e.tokens:   # トークンの札の攻守を、効果を受けた今の数値に（変わった時だけ送る）
            try:
                sig = repr([(k, self.stats(k)) for k in sorted(self.e.tokens)])
                if sig != getattr(self, "_tok_sig", None):
                    self._tok_sig = sig
                    self.e._tokens_emit()
            except Exception:
                pass
        sv = next((dict(self.settings_view(p), player=p) for p in (0, 1) if self.setmode[p]), {"open": False})
        if sv != getattr(self, "_set_sig", None):
            self._set_sig = sv
            self.e.emit(type="stage", action="settings_ui", **sv)
        for p in (0, 1):
            ch = bool(self.choosing and self.choosing["player"] == p) or bool(self.tokmode[p]) or bool(self.lifemode[p]) or bool(self.setmode[p]) or bool(self.toolmode[p])
            self.e.emit(type="stage", action="battle_ui", player=p, on=self.mode[p] is not None or ch, buttons=self.ui(p),
                        extra=[] if self.mode[p] or ch else self.activations(p))

    # ---- 攻撃 --------------------------------------------------------------------------------
    def _fx_of(self, k: int, direct: bool) -> str:
        from . import cardfx
        d = carddb.get(self.name(k)) or {}
        fx = SIGNATURE.get(d.get("name", ""))
        if not fx:
            a = ATTR_KEY.get(d.get("attr", ""), "light")
            fx = f"atkbig_{a}" if (d.get("level") or 0) >= 7 else f"atk_{a}"
        if direct:
            fx += "_direct"
        return fx if fx in cardfx.table() else ("atk_light_direct" if direct else "atk_light")

    def _hit_t(self, fx: str) -> float:
        from . import cardfx
        return float(cardfx.table().get(fx, {}).get("hit", 1.0))

    def _attack(self, player: int, k: int, t: int | None) -> None:
        m = self.mode[player]
        m["count"][k] = m["count"].get(k, 0) + 1
        m.update(step="atk", attacker=None)
        fx = self._fx_of(k, t is None)
        hit = self._hit_t(fx)
        an = carddb.short(self.name(k), 12)
        if t is None:
            st = self.stats(k)
            self.e._special_fx(fx, k, targets=[])
            if st:
                dmg = st["atk"]
                self.e.emit(type="info", text=f"{an} のダイレクトアタック！ {self._pname(1 - player)} に {dmg} ダメージ")
                threading.Timer(hit + 0.15, lambda: dmg and self.e.lp_change(1 - player, -dmg)).start()
            else:
                self.e.emit(type="info", text=f"ダイレクトアタック（{an} の攻撃力が分からないので、ライフは手で減らしてください）")
        else:
            self.e._special_fx(fx, k, targets=[self.e.stage_cell(t)])
            if self.face_down(t):
                # 裏側守備（または手が乗っていてカードが分からなかった）: 表にして（置き直して）名前が分かったら計算する
                back = self.name(t) == "_back"
                self.pending = {"attacker": k, "target": t, "player": player, "t": time.time()}
                ask = "カードを表にしてください" if back else "カードを置き直してください"
                self.e.emit(type="info", text=f"{an} が{'裏側守備の' if back else ''}モンスターを攻撃！ {ask}")
                threading.Timer(hit + 0.3, lambda: self.e.emit(type="stage", action="battle_msg", player=1 - player,
                                                               text=f"攻撃されました。{ask}")).start()
            else:
                threading.Timer(hit, lambda: self._resolve(k, t, player, delay=0.15)).start()
        threading.Timer(hit + 1.5, self.refresh).start()
        self.refresh()

    def _resolve(self, k: int, t: int, player: int, delay: float = 0.0) -> None:
        """ダメージ計算: 攻撃表示どうしは攻撃力の差、守備表示は守備力と比べる（貫通がなければダメージなし）。"""
        a, d = self.stats(k, vs=t), self.stats(t, vs=k)
        an, dn = carddb.short(self.name(k), 10), carddb.short(self.name(t), 10)
        if not a or not d:
            self.e.emit(type="info", text=f"{an} → {dn}: 攻撃力・守備力が分からないので、ライフは手で計算してください")
            return
        A = a["atk"]
        ar = (carddb.get(self.name(k)) or {}).get("rules", {})
        pierce = ar.get("pierce") or any((carddb.get(nm) or {}).get("rules", {}).get("equip", {}).get("pierce")
                                         for s, (m, nm) in self.links.items() if m == k)
        rocket = ar.get("rocket")
        guard = 1900 if (carddb.get(self.name(t)) or {}).get("name") == "翻弄するエルフの剣士" else None
        dead, dmg_to, dmg = [], None, 0
        if self.defense(t):
            T = d["def"]
            if A > T:
                dead.append(t)
                if pierce:
                    dmg_to, dmg = 1 - player, A - T
            elif A < T and not rocket:
                dmg_to, dmg = player, T - A
            text = f"{an}（攻{A}）→ {dn}（守{T}）"
        else:
            T = d["atk"]
            if A > T:
                dead.append(t)
                dmg_to, dmg = 1 - player, A - T
            elif A < T:
                if not rocket:
                    dead.append(k)
                    dmg_to, dmg = player, T - A
            elif A > 0:
                dead += [t] if rocket else [k, t]
            text = f"{an}（攻{A}）→ {dn}（攻{T}）"
        if guard and t in dead and A >= guard:
            dead.remove(t)
        res = []
        if dead:
            res.append("・".join(carddb.short(self.name(x), 10) for x in dead) + " を破壊")
        if dmg:
            res.append(f"{self._pname(dmg_to)} に {dmg} ダメージ")
        self.e.emit(type="info", text=text + "： " + ("、".join(res) if res else "どちらも無事"))

        def apply():
            for x in dead:
                self.e._special_fx("destroyed", x, targets=[])
            if dmg:
                self.e.lp_change(dmg_to, -dmg)
            toks = [x for x in dead if x in self.e.tokens]
            if toks:   # トークンは墓地へ行かずに消える（破壊の演出の後に絵を消す）
                threading.Timer(1.2, lambda: self.e.token_remove(toks, fx=True)).start()
            cards = [x for x in dead if x not in toks]
            if cards:
                threading.Timer(1.6, lambda: [self.e.emit(type="stage", action="battle_msg", player=owner(self.e, x) - 1,
                                                          text="破壊されたカードを墓地へ") for x in cards[:1]]).start()
        threading.Timer(delay, apply).start() if delay else apply()
        threading.Timer(delay + 1.0, self.refresh).start()

    # ---- 画面に出す情報 -----------------------------------------------------------------------
    def cell_info(self, k: int) -> dict | None:
        """プレイ画面の盤面に出す: 攻撃力・守備力・強化。"""
        if self.e.zone_of(k) != "monster":
            return None
        st = self.stats(k)
        if not st:
            return None
        return {"atk": st["atk"], "def": st["def"], "base_atk": st["base_atk"], "base_def": st["base_def"],
                "level": st["level"], "attr": st["attr"], "race": st["race"],
                "buffs": [f"{b['src']} {b['atk']:+d}" + (f"/{b['def']:+d}" if b["def"] else "") for b in st["buffs"]]}

    def state(self) -> dict:
        return {"mode": [bool(m) for m in self.mode], "pending": bool(self.pending)}
