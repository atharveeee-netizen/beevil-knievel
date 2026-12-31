# Bring-up status

No board bring-up is recorded. An earlier report listed "real" readings whose ranges matched
constants in the project's own simulator, so it was withdrawn on 31 December 2026.

To record a first run: `pio run -e bench -t upload`, open the serial port at 115200 baud, send
`SCAN`, save the whole log under `paper_q1/bench_raw/` with the date and board, and commit it.
Then follow the protocols in `paper_q1/human_tasks/`.
