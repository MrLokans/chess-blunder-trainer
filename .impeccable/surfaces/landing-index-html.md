---
version: 1
slug: "landing-index-html"
primary_target: "landing/index.html"
related_targets: ["landing/style.css"]
---

# Landing page (blundertutor.com)

Scope: public marketing page, static HTML in `landing/`. Mode: Persuade.
Audience: club players (1000–2000) who keep losing to the same mistakes. Action: try the live demo; secondary: self-host via Docker.
Proof: one real miss from the demo DB (King’s Knight Opening, 3-min Chess.com game: 6. Nc3 played, 6. Qd8# was on the board). Keep: Lichess/Chess.com comparison, Docker one-liner. Cut: carousel, status list, Bauhaus shapes.
Memorable moment: the replay loop on the twin boards.

## Direction contract

THESIS: The trainer's verdict at poster scale. The page opens on what the product says after a blunder, your move beside the best move, rather than a headline beside a screenshot.

OWN-WORLD: The app's Annotated Scoresheet: warm paper, ink, 3px rules, square corners, Jost sentence-case display and caps labels, DM Sans body. Red only for the miss, green only for the best move, one yellow button. cburnett pieces on warm grey squares.

STORY: Visitor sees a real club-level blunder and its fix → understands the tool drills their own errors → sees how (import, analyse, drill) and how it differs from Lichess/Chess.com → runs the demo or the Docker command.

FIRST VIEWPORT: Nav with red square mark. Sentence-case verdict headline across two lines (~56px). Below: two ~400px boards side by side, left ink-framed "Your move" with red move text and eval, right green-framed "Best move"; a third column with a 3px top rule holds the pitch paragraph, yellow "Try the live demo", and the docker line. Signature interaction: an animated replay on the twins (Nc3 is played on the left and its chip settles at +2.09; the queen runs d1–d8 for mate on the right), looping with pauses, static under reduced motion.

FORM: Dealt lead (index 5 of 7 grounded structures, "result twins at poster scale"). seed:651f4c5e71686981

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
