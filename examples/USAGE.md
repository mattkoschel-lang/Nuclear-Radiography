# Example usage for the Koschel Geometric Engine

Run the interactive CLI:

    python -m koschel_engine.core

Commands to try once in the prompt:

- Sydney
  - Activates stealth mode and generates the geometry-based keyspace.
- save 3 25
  - Generates a lattice with 3 layers and radius 25 and saves to ./lattice_data.json
- prime 101
  - Verifies primality of 101
- next prime 1000
  - Finds the next prime after 1000
- riemann 1 2 3 4 5
  - A basic Turán-like check (requires 3+ numbers)
- lock hello
  - When stealth is active, returns an encrypted hex string
- unlock <hex>
  - When stealth is active, decrypts the hex

Notes
- This library is a proof-of-concept. The cipher is not safe for production encryption.
- If you'd like the lattice saved to a specific path, edit _default_save_path in src/koschel_engine/core.py
