# Endgame Trainer

Pawn-ending drills against Stockfish, running entirely in the browser.

- **Convert:** completely winning positions to win against best defence.
- **Hold:** dead-drawn positions where a natural move loses.
- Positions live in `positions.json`. Each was checked with a deep Stockfish search.
- `tools/generator/` holds the script that builds and checks positions.

Planned: rook endings (Philidor, Lucena).

## Third-party code
- Stockfish.js 18 (`sf/`), GPLv3, see `sf/COPYING-stockfish.txt`. Source: https://github.com/nmrugg/stockfish.js
- chess.js 1.4.0 (`chess.js`), BSD-2-Clause, see `LICENSE-chess.js`.
