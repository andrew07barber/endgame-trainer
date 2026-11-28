import chess,chess.pgn,io,json,chess.engine,sys
sys.path.insert(0,'/home/claude/gen'); from gen import score_cp
s=open('/home/claude/an.py').read().split('"""')[1]
g=chess.pgn.read_game(io.StringIO(s)); b=g.board(); fens={}
for i,m in enumerate(g.mainline_moves()):
    b.push(m)
    if i==66: fens['34']=b.fen()
    if i==76: fens['39']=b.fen()
eng=chess.engine.SimpleEngine.popen_uci("/usr/games/stockfish"); eng.configure({"Threads":1,"Hash":128})
out=[]
for k,mode,src in [('34','win','Your Houston game, move 34'),('39','draw','Your Houston game, move 39')]:
    bb=chess.Board(fens[k]); legal=list(bb.legal_moves)
    infos=eng.analyse(bb,chess.engine.Limit(depth=22),multipv=len(legal))
    sc=[(score_cp(i['score'].relative),bb.san(i['pv'][0])) for i in infos]
    print(k,sc)
    keep=sum(1 for s,_ in sc if (s>=300 if mode=='win' else s>=-60)); lose=len(sc)-keep
    fin=infos[0]; t=bb.copy(); pv=[]
    for m in fin['pv'][:12]: pv.append(t.san(m)); t.push(m)
    nu=len(bb.pieces(chess.PAWN,bb.turn)); no=len(bb.pieces(chess.PAWN,not bb.turn))
    out.append(dict(id='game-'+k,src=src,fen=fens[k],mode=mode,user='w' if bb.turn else 'b',pawns=[nu,no],eval=sc[0][0],keep=keep,lose=lose,total=len(legal),best=pv[0],pv=pv))
eng.quit()
json.dump(out,open('/home/claude/gen/games.json','w'),indent=0)
