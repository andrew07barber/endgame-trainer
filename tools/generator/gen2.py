"""Harder training positions, checked with Stockfish.

Usage:
  python3 gen2.py pawn  <win|draw> <per_bucket> <seconds> <seed> [min_pawns]
  python3 gen2.py philidor <count> <seconds> <seed>
  python3 gen2.py lucena   <count> <seconds> <seed>

Pawn endings:
  * Structures come from "evolving" the starting pawn set with random pawn moves
    and pawn trades, then removing pawns (as if pieces were traded off), so they
    look like real games rather than random clutter.
  * The side to move has no capture available.
  * A "glance" search (Stockfish 16 with its classical evaluation, depth 2-4, a
    rough stand-in for a quick human look) must pick a move that spoils the
    result, while the deep search finds the real answer: the "trap".
    Needs Stockfish 16 (the last version with "Use NNUE").
Output: one JSON record per line.
"""
import chess, chess.engine, random, json, sys, time

SF = "/usr/games/stockfish"


def score_cp(s):
    if s.is_mate():
        m = s.mate()
        return 10000 - abs(m) * 10 if m > 0 else -10000 + abs(m) * 10
    return s.score()


def san_line(b, moves, n=12):
    t = b.copy(); out = []
    for m in moves[:n]:
        out.append(t.san(m)); t.push(m)
    return out


# ---------------------------------------------------------------- pawn endings
def evolve_structure():
    b = chess.Board(None)
    for f in range(8):
        b.set_piece_at(chess.square(f, 1), chess.Piece(chess.PAWN, chess.WHITE))
        b.set_piece_at(chess.square(f, 6), chess.Piece(chess.PAWN, chess.BLACK))
    color = chess.WHITE
    for _ in range(random.randint(10, 26)):
        moves = []
        for sq in b.pieces(chess.PAWN, color):
            f, r = chess.square_file(sq), chess.square_rank(sq)
            d = 1 if color == chess.WHITE else -1
            nr = r + d
            limit_ok = (nr <= 4) if color == chess.WHITE else (nr >= 3)
            fwd = chess.square(f, nr)
            if limit_ok and not b.piece_at(fwd):
                moves.append((sq, fwd, 3))
                start = 1 if color == chess.WHITE else 6
                if r == start:
                    fwd2 = chess.square(f, r + 2 * d)
                    if not b.piece_at(fwd2):
                        moves.append((sq, fwd2, 2))
            for df in (-1, 1):
                if 0 <= f + df < 8 and 0 <= nr < 8:
                    t = chess.square(f + df, nr)
                    p = b.piece_at(t)
                    if p and p.color != color:
                        moves.append((sq, t, 2))
        if moves:
            sq, to, _ = random.choices(moves, [w for *_, w in moves])[0]
            b.remove_piece_at(to)
            b.set_piece_at(to, chess.Piece(chess.PAWN, color))
            b.remove_piece_at(sq)
        color = not color
    return b


MIN_N = 1


def pawn_position(mode):
    for _ in range(300):
        b = evolve_structure()
        user = random.choice([chess.WHITE, chess.BLACK])
        n = random.randint(MIN_N, 8)
        if mode == "win":
            nu, no = random.choice([(n, n), (n, n), (n, n - 1)])
        else:
            nu, no = random.choice([(n, n), (n, n), (n - 1, n)])
        if nu < 0 or no < 0:
            continue
        have_u = list(b.pieces(chess.PAWN, user)); have_o = list(b.pieces(chess.PAWN, not user))
        if len(have_u) < nu or len(have_o) < no:
            continue
        for sq in random.sample(have_u, len(have_u) - nu): b.remove_piece_at(sq)
        for sq in random.sample(have_o, len(have_o) - no): b.remove_piece_at(sq)
        pawns = list(b.pieces(chess.PAWN, chess.WHITE)) + list(b.pieces(chess.PAWN, chess.BLACK))
        # kings: active, near the pawns
        def king_sq(color, avoid):
            for _ in range(60):
                if pawns and random.random() < 0.75:
                    p = random.choice(pawns)
                    s = chess.square(min(7, max(0, chess.square_file(p) + random.randint(-2, 2))),
                                     min(7, max(0, chess.square_rank(p) + random.randint(-2, 2))))
                else:
                    s = chess.square(random.randint(1, 6), random.randint(1, 6) if color == chess.WHITE else random.randint(1, 6))
                if b.piece_at(s) or (avoid is not None and chess.square_distance(s, avoid) < 2):
                    continue
                return s
            return None
        wk = king_sq(chess.WHITE, None)
        if wk is None: continue
        b.set_piece_at(wk, chess.Piece(chess.KING, chess.WHITE))
        bk = king_sq(chess.BLACK, wk)
        if bk is None: continue
        b.set_piece_at(bk, chess.Piece(chess.KING, chess.BLACK))
        b.turn = user
        if not b.is_valid() or b.is_check() or b.is_game_over():
            continue
        if any(b.is_capture(m) for m in b.legal_moves):
            continue
        return b, user, nu, no
    return None


def judge(eng, b, mode, *, sh=None, quick=12, multi=16, final=22, need_trap=True, win_lo=400, win_hi=1600):
    sc = score_cp(eng.analyse(b, chess.engine.Limit(depth=quick))["score"].relative)
    if mode == "win" and not (win_lo <= sc <= win_hi): return None
    if mode == "draw" and abs(sc) > 30: return None
    legal = list(b.legal_moves)
    if len(legal) < 2: return None
    infos = eng.analyse(b, chess.engine.Limit(depth=multi), multipv=len(legal))
    good = lambda s: s >= 300 if mode == "win" else s >= -60
    bad = lambda s: s < 150 if mode == "win" else s <= -250
    res = {i["pv"][0]: score_cp(i["score"].relative) for i in infos}
    keep = sum(1 for s in res.values() if good(s)); lose = sum(1 for s in res.values() if bad(s))
    if keep == 0 or lose == 0: return None
    trap = None
    for d in ((2, 4) if sh else ()):
        sm = sh.analyse(b, chess.engine.Limit(depth=d))["pv"][0]
        if sm in res and bad(res[sm]):
            trap = b.san(sm); break
    if need_trap and not trap: return None
    fin = eng.analyse(b, chess.engine.Limit(depth=final))
    fs = score_cp(fin["score"].relative)
    if mode == "win" and fs < 400: return None
    if mode == "draw" and abs(fs) > 30: return None
    if not good(res.get(fin["pv"][0], -99999)):  # deep best must agree with multipv
        return None
    return dict(eval=fs, keep=keep, lose=lose, total=len(legal), trap=trap,
                best=b.san(fin["pv"][0]), pv=san_line(b, fin["pv"]))


# ---------------------------------------------------------------- rook endings
def orient(b):
    """Random colour swap and file mirror of a White-attacking setup."""
    if random.random() < 0.5:
        b = b.transform(chess.flip_horizontal)
    if random.random() < 0.5:
        b = b.mirror()
    return b


def philidor():
    """Classic Philidor setup. White: K+R+P, king on the 5th rank beside/ahead of the pawn.
    Black (user, to move) defends with K on the queening square and R that belongs on the 6th rank."""
    for _ in range(500):
        b = chess.Board(None)
        f = random.randint(1, 6)  # b..g
        pr = random.choice([3, 4, 4, 5])          # pawn on 4th, 5th or 6th rank
        P = chess.square(f, pr)
        kr = 4 if pr < 5 else random.choice([4, 5])
        wk = chess.square(min(7, max(0, f + random.choice([-1, 0, 1]))), kr)
        if wk == P: continue
        bk = chess.square(min(7, max(0, f + random.choice([0, 0, -1, 1]))), 7)
        wr = random.choice([chess.square(random.randint(0, 7), 6)] * 2 + [chess.square(random.choice([0, 7]), random.randint(0, 6))])
        if random.random() < 0.5:
            br = chess.square(random.randint(0, 7), 5)        # already on the 6th: don't leave it
        else:
            br = random.choice([s for s in chess.SQUARES if chess.square_rank(s) in (7, 6, 2, 1, 0)])
        sqs = [P, bk, wk, wr, br]
        if len(set(sqs)) < 5 or chess.square_distance(wk, bk) < 2: continue
        b.set_piece_at(P, chess.Piece(chess.PAWN, chess.WHITE))
        b.set_piece_at(bk, chess.Piece(chess.KING, chess.BLACK)); b.set_piece_at(wk, chess.Piece(chess.KING, chess.WHITE))
        b.set_piece_at(wr, chess.Piece(chess.ROOK, chess.WHITE)); b.set_piece_at(br, chess.Piece(chess.ROOK, chess.BLACK))
        b.turn = chess.BLACK
        if not b.is_valid() or b.is_check() or b.is_game_over(): continue
        if any(b.is_capture(m) for m in b.legal_moves): continue
        return orient(b)
    return None


def lucena():
    """White (user): K on queening square, P on 7th, defending king cut off; White to move and win."""
    for _ in range(500):
        b = chess.Board(None)
        f = random.randint(1, 6)
        P = chess.square(f, 6); wk = chess.square(f, 7)
        side = random.choice([-1, 1])
        kf = f + side * random.randint(2, 3)
        if not 0 <= kf <= 7: continue
        bk = chess.square(kf, random.randint(5, 7))
        rf = f + side  # white rook cuts the king off on the file between
        wr = chess.square(rf, random.randint(0, 4))
        other = [x for x in range(8) if (x - f) * side < 0]
        if not other: continue
        br = chess.square(random.choice(other), random.randint(0, 5))
        sqs = [P, wk, bk, wr, br]
        if len(set(sqs)) < 5: continue
        b.set_piece_at(P, chess.Piece(chess.PAWN, chess.WHITE)); b.set_piece_at(wk, chess.Piece(chess.KING, chess.WHITE))
        b.set_piece_at(bk, chess.Piece(chess.KING, chess.BLACK)); b.set_piece_at(wr, chess.Piece(chess.ROOK, chess.WHITE))
        b.set_piece_at(br, chess.Piece(chess.ROOK, chess.BLACK))
        b.turn = chess.WHITE
        if not b.is_valid() or b.is_game_over(): continue
        if any(b.is_capture(m) for m in b.legal_moves): continue
        return orient(b)
    return None


def main():
    kind = sys.argv[1]
    eng = chess.engine.SimpleEngine.popen_uci(SF)
    eng.configure({"Threads": 1, "Hash": 64})
    # "glance" engine: classical hand-written evaluation, very shallow search
    sh = chess.engine.SimpleEngine.popen_uci(SF)
    sh.configure({"Use NNUE": False, "Threads": 1, "Hash": 16})
    if kind == "pawn":
        mode, per, secs, seed = sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5])
        global MIN_N
        MIN_N = int(sys.argv[6]) if len(sys.argv) > 6 else 1
        random.seed(seed); need = {k: per for k in range(MIN_N, 9)}
        t0 = time.time()
        while sum(need.values()) and time.time() - t0 < secs:
            r = pawn_position(mode)
            if not r: continue
            b, user, nu, no = r
            k = max(nu, no)
            if need.get(k, 0) <= 0: continue
            try: res = judge(eng, b, mode, sh=sh)
            except Exception: continue
            if not res: continue
            need[k] -= 1
            print(json.dumps(dict(cat="pawn", fen=b.fen(), mode=mode, user="w" if user else "b", pawns=[nu, no], **res)), flush=True)
    else:
        count, secs, seed = int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
        random.seed(seed); mode = "draw" if kind == "philidor" else "win"
        made = 0; t0 = time.time(); seen = set()
        while made < count and time.time() - t0 < secs:
            b = philidor() if kind == "philidor" else lucena()
            if not b or b.fen() in seen: continue
            try:
                res = judge(eng, b, mode, need_trap=False, quick=14, multi=18, final=24, win_lo=300, win_hi=99999)
            except Exception: continue
            if not res: continue
            if res["lose"] / res["total"] < 0.2: continue
            seen.add(b.fen()); made += 1
            user = "w" if b.turn == chess.WHITE else "b"
            print(json.dumps(dict(cat=kind, fen=b.fen(), mode=mode, user=user, pawns=[len(b.pieces(chess.PAWN, b.turn)), len(b.pieces(chess.PAWN, not b.turn))], **res)), flush=True)
    eng.quit(); sh.quit()


if __name__ == "__main__":
    main()
