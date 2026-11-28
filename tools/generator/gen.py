"""Generate realistic K+P vs K+P training positions, filtered by Stockfish.

Each output record:
  fen, mode ('win'|'draw'), user ('w'|'b'), pawns [user, opp],
  eval (cp, user's view, final depth), keep (# legal moves that keep result),
  lose (# legal moves that spoil it), total (# legal moves), best (SAN), pv (SAN list)
"""
import chess, chess.engine, random, json, sys, time, multiprocessing as mp

SF = "/usr/games/stockfish"
RANK_W = {1: 30, 2: 30, 3: 24, 4: 12, 5: 4}  # 0-based rank index for white pawns (rank 2..6)


def rand_rank():
    r = random.random() * 100
    acc = 0
    for k, w in RANK_W.items():
        acc += w
        if r < acc:
            return k
    return 1


def place_pawns(board, color, n, files_taken):
    placed = 0
    tries = 0
    while placed < n and tries < 400:
        tries += 1
        f = random.randrange(8)
        # discourage doubled pawns
        if f in files_taken[color] and random.random() < 0.85:
            continue
        rk = rand_rank()
        if color == chess.BLACK:
            rk = 7 - rk
        sq = chess.square(f, rk)
        if board.piece_at(sq):
            continue
        board.set_piece_at(sq, chess.Piece(chess.PAWN, color))
        files_taken[color].add(f)
        placed += 1
    return placed == n


def interlock(board, n_lock):
    """Move some black pawns so they sit directly in front of white pawns (blocked chains)."""
    wps = list(board.pieces(chess.PAWN, chess.WHITE))
    random.shuffle(wps)
    bps = list(board.pieces(chess.PAWN, chess.BLACK))
    random.shuffle(bps)
    for w, b in zip(wps[:n_lock], bps[:n_lock]):
        front = w + 8
        if front <= 63 and not board.piece_at(front) and chess.square_rank(front) <= 5:
            board.remove_piece_at(b)
            board.set_piece_at(front, chess.Piece(chess.PAWN, chess.BLACK))


def random_position(mode):
    for _ in range(200):
        b = chess.Board(None)
        user = random.choice([chess.WHITE, chess.BLACK])
        # diff = user pawns - opponent pawns
        if mode == "win":
            n_user = random.randint(1, 8)
            diff = random.choices([0, 1, 2, -1], [45, 35, 12, 8])[0]
            n_opp = n_user - diff
        else:
            n_opp = random.randint(1, 8)
            diff = random.choices([0, -1, -2, 1], [50, 35, 8, 7])[0]
            n_user = n_opp + diff
        if not (0 <= n_user <= 8 and 0 <= n_opp <= 8):
            continue
        files = {chess.WHITE: set(), chess.BLACK: set()}
        nw, nb = (n_user, n_opp) if user == chess.WHITE else (n_opp, n_user)
        if not place_pawns(b, chess.WHITE, nw, files):
            continue
        if not place_pawns(b, chess.BLACK, nb, files):
            continue
        if random.random() < 0.6:
            interlock(b, random.randint(1, max(1, min(nw, nb))))
        # kings: bias toward the centre/pawn zone
        empties = [s for s in chess.SQUARES if not b.piece_at(s)]
        wk = random.choice(empties)
        bk = random.choice([s for s in empties if s != wk and chess.square_distance(s, wk) > 1])
        b.set_piece_at(wk, chess.Piece(chess.KING, chess.WHITE))
        b.set_piece_at(bk, chess.Piece(chess.KING, chess.BLACK))
        b.turn = user
        if not b.is_valid():
            continue
        if b.is_check():
            continue
        if b.is_game_over():
            continue
        return b, user, n_user, n_opp
    return None


def score_cp(s):
    if s.is_mate():
        m = s.mate()
        return 10000 - abs(m) * 10 if m > 0 else -10000 + abs(m) * 10
    return s.score()


def evaluate(eng, b, mode, quick_d, multi_d, final_d):
    info = eng.analyse(b, chess.engine.Limit(depth=quick_d))
    sc = score_cp(info["score"].relative)
    if mode == "win" and not (500 <= sc <= 1700):
        return None
    if mode == "draw" and abs(sc) > 30:
        return None
    legal = list(b.legal_moves)
    if len(legal) < 2:
        return None
    infos = eng.analyse(b, chess.engine.Limit(depth=multi_d), multipv=len(legal))
    scores = [(score_cp(i["score"].relative), i["pv"][0]) for i in infos]
    if mode == "win":
        keep = sum(1 for s, _ in scores if s >= 300)
        lose = sum(1 for s, _ in scores if s < 150)
    else:
        keep = sum(1 for s, _ in scores if s >= -60)
        lose = sum(1 for s, _ in scores if s <= -300)
    if lose == 0 or keep == 0:
        return None  # trivial (nothing can go wrong) or inconsistent
    fin = eng.analyse(b, chess.engine.Limit(depth=final_d))
    fs = score_cp(fin["score"].relative)
    if mode == "win" and fs < 450:
        return None
    if mode == "draw" and abs(fs) > 25:
        return None
    pv = fin.get("pv", [])[:12]
    tmp = b.copy()
    pv_san = []
    for m in pv:
        pv_san.append(tmp.san(m))
        tmp.push(m)
    return dict(eval=fs, keep=keep, lose=lose, total=len(legal),
                best=pv_san[0] if pv_san else None, pv=pv_san)


def worker(args):
    seed, quota, mode, buckets, final_d = args
    random.seed(seed)
    eng = chess.engine.SimpleEngine.popen_uci(SF)
    eng.configure({"Threads": 1, "Hash": 64})
    out = []
    need = dict(buckets)
    t0 = time.time()
    tries = 0
    while sum(need.values()) > 0 and time.time() - t0 < quota:
        tries += 1
        r = random_position(mode)
        if not r:
            continue
        b, user, nu, no = r
        bucket = max(nu, no)
        if need.get(bucket, 0) <= 0:
            continue
        try:
            res = evaluate(eng, b, mode, 12, 14, final_d)
        except Exception:
            continue
        if not res:
            continue
        need[bucket] -= 1
        rec = dict(fen=b.fen(), mode=mode, user="w" if user else "b", pawns=[nu, no], **res)
        out.append(rec)
        print(json.dumps(rec), flush=True)
    eng.quit()
    return out


if __name__ == "__main__":
    mode = sys.argv[1]
    per_bucket = int(sys.argv[2])
    quota = int(sys.argv[3])
    seed = int(sys.argv[4])
    final_d = int(sys.argv[5]) if len(sys.argv) > 5 else 22
    buckets = {k: per_bucket for k in range(1, 9)}
    worker((seed, quota, mode, buckets, final_d))
