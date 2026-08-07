# Koschel Geometric Engine: Advanced Lattice & Cryptography Framework

This repository introduces a theoretical computational framework that leverages complex geometric lattices (inspired by the "Flower of Life" topologies) and advanced prime number algorithms. Originally conceptualized to explore the mathematical foundations for next-generation nuclear radiography, this engine generates spatial coordinates and cryptographic keyspaces intended to surpass the structural and security limitations of standard contemporary models.

While this repository currently serves as a mathematical proof-of-concept, the geometric coordinate generation and Turán inequality checks provide a novel computational baseline for researchers exploring advanced spatial imaging and encrypted data mapping.

Key Features
- Geometric Lattice Generation: The KoschelFlowerGenerator maps multi-layered spatial coordinates based on radial geometry, exporting data structurally for external simulation.
- Koschel Spatial Cipher: A custom, geometry-bound encryption protocol. It derives its keyspace from the SHA-256 hashes of the generated lattice coordinates, creating a highly complex stream cipher.
- Advanced Mathematical Utility:
  - High-efficiency core prime verification and next-prime identification.
  - Riemann-Turán inequality checks for analyzing sequences of numbers.
- Stealth CLI Interface: A dual-layer command-line interface featuring a hidden geometric engine for secure, locked-state operations.

Quickstart
1. Install requirements:

   pip install -r requirements.txt

2. Run the interactive utility:

   python -m koschel_engine.core

3. Example: generate and save a lattice (layers=3, radius=25):

   In the interactive prompt type: save 3 25

Files added
- src/koschel_engine/core.py — the main library + CLI (cleaned and modularized version of your script)
- src/koschel_engine/__init__.py — package init
- README.md — this overview and quickstart
- requirements.txt — runtime dependencies
- LICENSE — MIT license
- .gitignore — common Python ignores
- examples/USAGE.md — example commands and notes

Notes
- I changed the default export location from an Android-specific path to a cross-platform path (by default it writes to ./lattice_data.json; you can change the path with an environment variable or edit the code).
- The interactive CLI preserves your "Sydney" secret handshake and stealth mode behavior.

If you'd like, I can:
- Add unit tests (pytest) and a CI workflow (GitHub Actions).
- Publish a small PyPI-ready pyproject.toml and entry point.
- Harden the cipher (it's a toy stream cipher; do not use for real secrets) and add benchmarks.
