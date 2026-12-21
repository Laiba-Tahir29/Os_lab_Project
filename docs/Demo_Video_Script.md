# Demo Video Script — Project #18: Thread Pool Library (D4)

**Target Length:** 6 minutes 30 seconds (fits rubric requirement: **5–8 minutes**)  
**Rule Check:** Build from scratch ✅ | Main features ✅ | Edge cases & results ✅ | **Every member speaks** ✅  
**Environment:** Ubuntu 22.04+ (native, VM, or WSL2) with terminal font enlarged for readability.

---

## Segment 1 — Intro & Build From Scratch (0:00 – 1:45) — **Aliza Ibrar**

**Screen:** Terminal in `threadpool-library/` root (briefly show folder tree or `README.md`).

**Commands to run live:**
```bash
ls
make clean && make all
./build/demo_basic
```

**What to say (~1 min 45 s):**
- Introduce the group (Aliza Ibrar, Laiba Tahir, Shaariff Mujtaba), course (OS, BSCS 5B), and Project #18: **Thread Pool Library in C**.
- Explain the problem briefly: creating a new POSIX thread for every short task wastes ~60–70 µs per task in kernel overhead.
- Show `make clean && make all` compiling cleanly with `-std=c11 -O2 -Wall -Wextra -Werror -pthread`.
- Run `./build/demo_basic` and point out:
  - Only **4 unique `tid` values** repeat across all 12 tasks (thread reuse).
  - Out-of-order completion (true parallel execution).
  - `Peak queue length: 8`, `12/12` completed, and clean destruction.
- Hand over to Laiba: *"Now Laiba will demonstrate our extra feature: dynamic pool resizing and live statistics."*

---

## Segment 2 — Extra Feature: Dynamic Resizing & Live Dashboard (1:45 – 3:45) — **Laiba Tahir**

**Screen:** Terminal running `demo_dynamic` (briefly glance at `manager_loop` in `src/threadpool.c` if time permits).

**Commands to run live:**
```bash
./build/demo_dynamic
```

**What to say (~2 min):**
- Explain the extra feature: **Dynamic Pool Resizing with Live Statistics** (`threadpool_create_dynamic` + `threadpool_get_stats`).
- Mention the manager thread wakes every **100 ms** using `pthread_cond_timedwait` (so shutdown wakes it immediately, not after waiting 100 ms):
  - **Scale up:** When queue length ≥ 2 and all workers are busy (up to `max_threads`).
  - **Scale down:** After ~500 ms idle (`IDLE_TICKS_TO_SHRINK = 5`), only when `queue_count == 0`, so zero tasks are ever dropped.
- Point at the live table output:
  - Baseline `2` idle threads → burst of `50` tasks → grows `2 → 4 → 6 → 8` (200 ms polling shows every second step) → drains to `50/50` → waits ~500 ms → shrinks `8 → 7 → 6 → 5 → 4 → 3 → 2`.
  - Mention the invariant: `Busy + Queue + Completed = 50` on every row.
- Hand over to Shaariff: *"Next, Shaariff will show our unit tests, edge cases, Valgrind checks, and benchmark results."*

---

## Segment 3 — Tests, Edge Cases, Valgrind & Benchmarks (3:45 – 6:30) — **Shaariff Mujtaba**

**Screen:** Terminal for tests + Valgrind, then switch briefly to the PNG charts in `docs/` (`cpu_tiny`, `cpu_heavy`, `io`, `mixed`).

**Commands to run live:**
```bash
make test
valgrind --leak-check=full ./build/tests
./build/benchmark cpu_tiny --repeats 2 --csv /tmp/demo_bench.csv
```
*(Optional quick extra if time allows: show `output_valgrind_helgrind.txt` or run `make tsan`.)*

**What to say (~2 min 45 s):**
- Walk through the **10/10 passing tests**, highlighting edge cases:
  - Invalid inputs & immediate destroy.
  - **100,000 tasks** running exact-once.
  - Queue capacity `1` (blocking + `try_submit` returning `-1`).
  - Submit after shutdown, graceful (`1`) vs immediate (`0`) destroy, nested task submissions (no self-deadlock), multiple waits, and dynamic grow/shrink.
- Show **Valgrind Memcheck**: `71 allocs, 71 frees, 0 bytes in use at exit, 0 errors` (plus mention Helgrind, TSan, and ASan+UBSan also passed with 0 errors/races).
- Run the quick `cpu_tiny` benchmark sample and switch to the 8 generated charts in `docs/`:
  - `cpu_tiny`: Pool-4 is up to **193.1x faster** than TPR (and beats Pool-16 due to single-mutex contention).
  - `cpu_heavy`: Pool-16 is up to **7.75x faster**.
  - `io`: Pool-16 wins up to 10,000 tasks, while TPR (batch 64) wins at 50,000 because 64 sleeping threads overlap more I/O waits.
  - `mixed`: Pool-16 wins **1.72x–2.65x** across all task counts.
- Wrap up with one key takeaway: reusing threads massively reduces creation overhead, while sizing pools to match CPU vs I/O workloads and lock contention matters just as much.

---

## Recording Checklist
- [ ] Duration between **5:00 and 8:00 minutes**
- [ ] All 3 members speak clearly (Aliza, Laiba, Shaariff)
- [ ] Terminal builds from scratch (`make clean && make all`)
- [ ] Shows `demo_basic`, `demo_dynamic`, `make test`, Valgrind, and benchmark/charts
- [ ] Export as MP4 (`OS_Project_GroupXX_Demo.mp4`) or upload as an **Unlisted YouTube/Drive link**
