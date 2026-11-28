"""Build drill positions from the Lichess puzzle database (CC0).

Pipeline
  1. Stream lichess_db_puzzle.csv.zst and keep puzzles tagged pawnEndgame or rookEndgame
     whose material is kings + pawns, or kings + one rook each + pawns.
  2. Play the opponent's first move (Lichess stores the position before it), so the
     drill starts with the solver to move.
  3. Sample evenly across pawn counts and rating bands.
  4. Check each with Stockfish: keep only completely winning (>= +4) or dead-drawn
     (|eval| <= 0.30) positions for the side to move, with at least one losing move.
  5. Write positions-lichess.json.

Usage: python3 build.py <puzzles.csv.zst|.csv> <out.json> [--per-cell N] [--workers N] [--depth D]
"""
import argparse, csv, io, json, os, random, sys, time, multiprocessing as mp
import chess, chess.engine

STOCKFISH = os.environ.get("STOCKFISH", "stockfish")
BANDS = [(0, 1500, "easier"), (1500, 1900, "medium"), (1900, 4000, "harder")]


def open_csv(path):
    if path.endswith(".zst"):
        import zstandard
        fh = open(path, "rb")
        stream = zstandard.ZstdDecompressor().stream_reader(fh)
        return io.TextIOWrapper(stream, encoding="utf-8")
    return open(path, encoding="utf-8")


def band_of(r):
    for lo, hi, name in BANDS:
        if lo <= r < hi:
            return name
    return "harder"


def classify(b):
    """Return (cat, user_pawns, opp_pawns) or None. b has the solver to move."""
    me, op = b.turn, not b.turn
    pieces = {c: {t: len(b.pieces(t, c)) for t in (chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)} for c in (me, op)}
    minor_or_queen = any(pieces[c][t] for c in (me, op) for t in (chess.KNIGHT, chess.BISHOP, chess.QUEEN))
    if minor_or_queen:
        return None
    ru, ro = pieces[me][chess.ROOK], pieces[op][chess.ROOK]
    pu, po = pieces[me][chess.PAWN], pieces[op][chess.PAWN]
    if pu + po == 0:
        return None
    if ru == 0 and ro == 0:
        if max(pu, po) > 8:
            return None
        return "pawn", pu, po
    if ru == 1 and ro == 1:
        if pu + po == 1:
            return "rook1", pu, po      # refined into lucena / philidor after the eval
        return "rook", pu, po
    return None


def refine_rook1(b, mode, pu):
    """Single-pawn rook endings: Lucena if the solver converts with the pawn on the
    7th and king in front; Philidor if the solver holds against the pawn."""
    me = b.turn
    if mode == "win" and pu == 1:
        p = next(iter(b.pieces(chess.PAWN, me)))
        rel = chess.square_rank(p) if me == chess.WHITE else 7 - chess.square_rank(p)
        k = b.king(me)
        krel = chess.square_rank(k) if me == chess.WHITE else 7 - chess.square_rank(k)
        if rel >= 5 and krel >= rel and abs(chess.square_file(k) - chess.square_file(p)) <= 1:
            return "lucena"
    if mode == "draw" and pu == 0:
        return "philidor"
    return "rook"


def score_cp(s):
    if s.is_mate():
        m = s.mate()
        return 10000 - abs(m) * 10 if m > 0 else -10000 + abs(m) * 10
    return s.score()


def collect(path, per_cell, seed):
    random.seed(seed)
    cells = {}   # (cat, bucket, band) -> reservoir list
    seen = {}
    n = 0
    t0 = time.time()
    for row in csv.DictReader(open_csv(path)):
        th = row["Themes"].split()
        if "pawnEndgame" not in th and "rookEndgame" not in th:
            continue
        n += 1
        try:
            b = chess.Board(row["FEN"])
            b.push_uci(row["Moves"].split()[0])
        except Exception:
            continue
        c = classify(b)
        if not c:
            continue
        cat, pu, po = c
        bucket = max(pu, po) if cat == "pawn" else (pu + po if cat == "rook" else 1)
        if cat == "rook":
            bucket = min(bucket, 8)
        key = (cat, bucket, band_of(int(row["Rating"])))
        rec = dict(fen=b.fen(), cat=cat, pawns=[pu, po], rating=int(row["Rating"]),
                   puzzle=row["PuzzleId"], game=row.get("GameUrl", ""), themes=th)
        k = seen.get(key, 0) + 1
        seen[key] = k
        res = cells.setdefault(key, [])
        cap = per_cell * 2          # oversample: some fail the engine check
        if len(res) < cap:
            res.append(rec)
        else:
            j = random.randrange(k)
            if j < cap:
                res[j] = rec
    print(f"endgame puzzles scanned: {n} in {time.time() - t0:.0f}s; cells: {len(cells)}", flush=True)
    return cells


_eng = None


def _init(depth):
    global _eng, _depth
    _eng = chess.engine.SimpleEngine.popen_uci(STOCKFISH)
    _eng.configure({"Threads": 1, "Hash": 64})
    _depth = depth


def check(rec):
    try:
        b = chess.Board(rec["fen"])
        quick = score_cp(_eng.analyse(b, chess.engine.Limit(depth=12))["score"].relative)
        if not (quick >= 350 or abs(quick) <= 40):
            return None
        fin = _eng.analyse(b, chess.engine.Limit(depth=_depth))
        fs = score_cp(fin["score"].relative)
        if fs >= 400:
            mode = "win"
        elif abs(fs) <= 30:
            mode = "draw"
        else:
            return None
        legal = list(b.legal_moves)
        infos = _eng.analyse(b, chess.engine.Limit(depth=12), multipv=len(legal))
        good = (lambda s: s >= 300) if mode == "win" else (lambda s: s >= -60)
        bad = (lambda s: s < 150) if mode == "win" else (lambda s: s <= -250)
        sc = [score_cp(i["score"].relative) for i in infos]
        keep, lose = sum(map(good, sc)), sum(map(bad, sc))
        if keep == 0 or lose == 0:
            return None
        cat = rec["cat"]
        if cat == "rook1":
            cat = refine_rook1(b, mode, rec["pawns"][0])
        t = b.copy(); pv = []
        for m in fin.get("pv", [])[:12]:
            pv.append(t.san(m)); t.push(m)
        return dict(cat=cat, fen=rec["fen"], mode=mode, user="w" if b.turn else "b", pawns=rec["pawns"],
                    eval=fs, keep=keep, lose=lose, total=len(legal), best=pv[0] if pv else None, pv=pv,
                    rating=rec["rating"], src="lichess", puzzle=rec["puzzle"], game=rec["game"])
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv"); ap.add_argument("out")
    ap.add_argument("--per-cell", type=int, default=40)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--depth", type=int, default=20)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    cells = collect(a.csv, a.per_cell, a.seed)
    out = []
    with mp.Pool(a.workers, initializer=_init, initargs=(a.depth,)) as pool:
        for key in sorted(cells, key=str):
            got = [r for r in pool.map(check, cells[key]) if r]
            # balance convert/hold inside the cell, then cap
            wins = [r for r in got if r["mode"] == "win"]; draws = [r for r in got if r["mode"] == "draw"]
            take = draws[: a.per_cell // 2]
            take += wins[: a.per_cell - len(take)]
            out += take
            print(key, "candidates", len(cells[key]), "verified", len(got), "kept", len(take), flush=True)
    for i, r in enumerate(out):
        r["id"] = f"li-{r['puzzle']}"
    json.dump(out, open(a.out, "w"), separators=(",", ":"))
    print("total kept", len(out))


if __name__ == "__main__":
    main()
