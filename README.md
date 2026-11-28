# Endgame Trainer

Endgame drills against Stockfish, running entirely in the browser.

- **Pawn endings:** Convert (completely winning) or Hold (dead draw), 1-8 pawns per side.
  Structures are evolved from the starting pawn set so they look like real games, the
  side to move has no capture, and a quick natural-looking move fails (the "trap").
- **Philidor:** hold rook and pawn against rook.
- **Lucena:** win rook and pawn against rook.
- **My games:** positions from Andrew's own games.
- Positions live in `positions.json`. Each was checked with a deep Stockfish search.
- `tools/generator/gen2.py` builds and checks positions (needs Stockfish 16).

## Third-party code
- Stockfish.js 18 (`sf/`), GPLv3, see `sf/COPYING-stockfish.txt`. Source: https://github.com/nmrugg/stockfish.js
- chess.js 1.4.0 (`chess.js`), BSD-2-Clause, see `LICENSE-chess.js`.
