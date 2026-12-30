# Benchmark protocol

Run `python benchmarks/run.py -n 1000` after installing the wheel. The first loop times 100,000 sequential Python-to-native push/claim/finish cycles with one slot. The second measures submission through result retrieval on a fresh SQLite file with one async no-op tool per run, synchronous durability and five warmups. Every result is checked. local.json records a 100-sample Linux smoke run in a shared environment. Its storage and CPU allocation are uncontrolled. Do not extrapolate it to provider calls or production throughput.

For release testing record revision, CPU, RAM, disk, filesystem, interpreter, flags, dependency versions and random seed. Run five independent trials and publish raw timings with RSS and p50/p95/p99. Compare only matching concurrency and durable commit guarantees. Exercise 1 KiB to 1 MiB snapshots, interrupted writes, saturation, recovery and a 72-hour soak. External framework comparisons remain open.
