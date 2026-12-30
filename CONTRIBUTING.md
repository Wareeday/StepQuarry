# Contributing

Start with the README installation and validation commands. Use an isolated environment and synthetic data. Rebuild after native edits. For a standalone native run on Linux use `g++ -std=c++20 -pthread tests/native.cpp -o /tmp/sq-test && /tmp/sq-test`.

Good first contributions include an offline adapter fixture, a backup round-trip test and a benchmark measuring queue fairness. Open a discussion in an issue before changing storage formats, public API contracts or replay semantics. Give a minimal reproducer and state the expected journal sequence.

Branch from main. Keep one concern per pull request, update docs and include regression tests. List exact commands, platform and limitations. Use git commit -s to certify the [Developer Certificate of Origin](https://developercertificate.org/). Contributions are licensed under Apache-2.0. Report security issues privately as described in SECURITY.md.
