# Endgame Trainer

Endgame drills against Stockfish, running entirely in the browser.

- **Pawn endings:** Convert (completely winning) or Hold (dead draw), 1-8 pawns per side.
  Structures are evolved from the starting pawn set so they look like real games, and a
  quick natural-looking move fails (the "trap"), so obvious captures and runaway passers
  are filtered out.
- **Philidor:** hold rook and pawn against rook from varied starting setups.
- **Lucena:** win rook and pawn against rook (pawn on the 6th or 7th).
- When you defend, the engine picks the most testing of its equally good moves
  (pawn pushes, king advances, checks, no repetition) instead of shuffling.
- **Rook endings:** real rook endgames from Lichess puzzles (appears once the pipeline has run).
- **Lichess pipeline:** `.github/workflows/lichess.yml` runs `tools/lichess/build.py` on GitHub's
  servers. It downloads the Lichess puzzle database (CC0), keeps pawn and rook endgame puzzles,
  checks each with Stockfish and commits `positions-lichess.json`. Run it from the Actions tab
  ("Build Lichess positions" > Run workflow); it also runs when its files change.
- Positions live in `positions.json`. Each was checked with a deep Stockfish search.
- `tools/generator/gen2.py` builds and checks positions (needs Stockfish 16).

## Third-party code
- Stockfish.js 18 (`sf/`), GPLv3, see `sf/COPYING-stockfish.txt`. Source: https://github.com/nmrugg/stockfish.js
- chess.js 1.4.0 (`chess.js`), BSD-2-Clause, see `LICENSE-chess.js`.
