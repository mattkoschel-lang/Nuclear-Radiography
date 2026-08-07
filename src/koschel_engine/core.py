"""Koschel Geometric Engine core module

This module contains the lattice generator, the Koschel cipher, prime utilities,
and an interactive CLI adapted from the user's original script.

This is provided as a proof-of-concept educational library. The cipher is
not intended for production cryptographic use.
"""

from __future__ import annotations

import re
import math
import hashlib
import json
import os
from typing import List, Tuple

# --- 1. CORE PRIME VERIFIER ---

def is_prime(n: int) -> bool:
    n = int(n)
    if n <= 1:
        return False
    if n <= 3:
        return True
    if n % 2 == 0 or n % 3 == 0:
        return False
    i = 5
    while i * i <= n:
        if n % i == 0 or n % (i + 2) == 0:
            return False
        i += 6
    return True

# --- 2. GEOMETRY CORE (Flower of Life & Tesla) ---

class KoschelFlowerGenerator:
    def __init__(self, radius: float = 30.0, layers: int = 5) -> None:
        self.radius = float(radius)
        self.layers = int(layers)

    def generate_centers(self) -> List[Tuple[float, float]]:
        centers: List[Tuple[float, float]] = [(0.0, 0.0)]
        for n in range(1, self.layers + 1):
            for i in range(6 * n):
                angle = 2 * math.pi * i / (6 * n)
                centers.append((self.radius * n * math.cos(angle), self.radius * n * math.sin(angle)))
        return centers

class KoschelPatternEngine:
    def __init__(
        self,
        center_x: float = 0.0,
        center_y: float = 0.0,
        R: float = 30.0,
        alpha: float = 0.18,
        beta: float = 0.12,
        delta: float = 0.14,
        freq: float = 0.08,
        phase: float = 0.0,
        weight: float = 1.0,
        gamma: Tuple[float, float, float, float] = (1.0, 0.5, 0.3, 0.12),
    ) -> None:
        self.center_x = float(center_x)
        self.center_y = float(center_y)
        self.R = float(R)
        self.alpha = float(alpha)
        self.beta = float(beta)
        self.delta = float(delta)
        self.freq = float(freq)
        self.phase = float(phase)
        self.weight = float(weight)
        self.gamma0, self.gamma1, self.gamma2, self.gamma3 = gamma

    def _phi_k(self, t: float) -> float:
        return self.delta * math.sin(2 * math.pi * self.freq * t + self.phase)

    def _theta(self, j: int, k: int, t: float) -> float:
        return (2 * math.pi * j / k) + self._phi_k(t)

    def _A_k(self, i: int, k: int) -> float:
        return math.sin(2 * math.pi * i / k)

    def _S_k(self, t: float) -> float:
        return math.sin(2 * math.pi * self.freq * t + self.phase)

    def radial_distance(self, i: int, k: int, t: float) -> float:
        return self.R * (i + self.alpha * self._A_k(i, k) + self.beta * self._S_k(t))

    def intensity(self, i: int, j: int, k: int, t: float) -> float:
        A = self._A_k(i, k)
        theta = self._theta(j, k, t)
        S = self._S_k(t)
        return self.weight * (
            self.gamma0 + self.gamma1 * A + self.gamma2 * math.cos(theta) + self.gamma3 * S
        )

    def point(self, i: int, j: int, k: int, t: float) -> Tuple[float, float, float]:
        theta = self._theta(j, k, t)
        r = self.radial_distance(i, k, t)
        x = self.center_x + r * math.cos(theta)
        y = self.center_y + r * math.sin(theta)
        return x, y, self.intensity(i, j, k, t)

    def generate_points(self, k: int, i_max: int, t: float = 0.0) -> List[Tuple[int, int, float, float, float]]:
        points = []
        for i in range(1, i_max + 1):
            for j in range(k):
                x, y, intensity = self.point(i, j, k, t)
                points.append((i, j, x, y, intensity))
        return points


class KoschelCipher:
    def __init__(self, radius: int = 33, layers: int = 9) -> None:
        self.radius = int(radius)
        self.layers = int(layers)
        self.keyspace = self._generate_keyspace()

    def _generate_keyspace(self) -> List[int]:
        gen = KoschelFlowerGenerator(self.radius, self.layers)
        return [int(hashlib.sha256(f"{p[0]:.8f},{p[1]:.8f}".encode()).hexdigest()[:16], 16) for p in gen.generate_centers()]

    def encrypt(self, plaintext: str) -> str:
        data = plaintext.encode()
        encrypted = bytearray()
        for i, byte in enumerate(data):
            key = self.keyspace[i % len(self.keyspace)]
            encrypted.append(byte ^ ((key >> (i % 56)) & 0xFF))
        return encrypted.hex()

    def decrypt(self, ciphertext: str) -> str:
        try:
            data = bytes.fromhex(ciphertext)
            decrypted = bytearray()
            for i, byte in enumerate(data):
                key = self.keyspace[i % len(self.keyspace)]
                decrypted.append(byte ^ ((key >> (i % 56)) & 0xFF))
            return decrypted.decode()
        except Exception:
            return "Decryption Failed: Geometry Mismatch."

# --- 3. MAIN INTERFACE ---

def _default_save_path() -> str:
    # Use local directory by default; users can pass a full path in the CLI
    return os.path.abspath(os.path.join(os.getcwd(), "lattice_data.json"))


def smart_calculator():
    stealth_active, cipher = False, None
    print("\n--- Python Math Utility v1.0.8 ---")
    print("Standard arithmetic, Prime, Riemann, and Export modes active.")
    while True:
        try:
            raw_input_str = input("\n[Geo-Engine] > ").strip()
            if not raw_input_str:
                continue
            cmd = raw_input_str.lower()
            nums = [float(n) if '.' in n else int(n) for n in re.findall(r"[-+]?\d*\.\d+|\d+", raw_input_str)]
            # A. EXIT / EMERGENCY LOCK
            if cmd in ["exit", "quit"]:
                if stealth_active:
                    stealth_active, cipher = False, None
                    print("\n!!! GEOMETRIC ENGINE DISENGAGED !!!")
                    continue
                else:
                    print("G'day Mate!")
                    break
            # B. THE SECRET HANDSHAKE
            if raw_input_str == "Sydney":
                seed = int(hashlib.md5(raw_input_str.encode()).hexdigest(), 16)
                cipher = KoschelCipher(radius=(seed % 50) + 10, layers=(seed % 10) + 3)
                stealth_active = True
                print("!!! GEOMETRIC ENGINE ENGAGED !!!")
                continue
            # C. PATTERN EXPORT / GENERATION FROM ROTATIONAL GRID EQUATIONS
            if cmd.startswith("pattern"):
                if len(nums) < 2:
                    print("Usage: pattern <k> <i_max> [t] [R] [weight]")
                    continue
                k = max(1, int(nums[0]))
                i_max = max(1, int(nums[1]))
                t = nums[2] if len(nums) > 2 else 0.0
                R = nums[3] if len(nums) > 3 else 30.0
                weight = nums[4] if len(nums) > 4 else 1.0
                engine = KoschelPatternEngine(R=R, weight=weight)
                points = engine.generate_points(k, i_max, t)
                print(f"Pattern generated for symmetry k={k}, layers={i_max}, t={t}, R={R}, weight={weight}")
                sample_count = min(len(points), 12)
                for i, j, x, y, intensity in points[:sample_count]:
                    print(f"i={i}, j={j}, x={x:.4f}, y={y:.4f}, I={intensity:.6f}")
                if len(points) > sample_count:
                    print(f"... {len(points) - sample_count} more points")
                if "save" in cmd or "export" in cmd:
                    save_path = _default_save_path().replace(".json", "_pattern.json")
                    data = {
                        "k": k,
                        "i_max": i_max,
                        "t": t,
                        "R": R,
                        "weight": weight,
                        "points": [{"i": i, "j": j, "x": round(x, 4), "y": round(y, 4), "intensity": round(intensity, 6)} for i, j, x, y, intensity in points],
                    }
                    with open(save_path, "w") as f:
                        json.dump(data, f, indent=4)
                    print(f"Pattern Data Saved: {save_path}")
                continue
            # D. LATTICE EXPORT (Saves to working directory by default)
            elif "next" in cmd and "prime" in cmd and nums:
                n = int(nums[0])
                candidate = n + 1
                if candidate > 2 and candidate % 2 == 0:
                    candidate += 1
                while not is_prime(candidate):
                    candidate += 2 if candidate > 2 else 1
                print(f"The next Prime after {n} is: {candidate}")
                continue
            # E. STANDARD PRIME VERIFIER
            elif "prime" in cmd and nums:
                n = int(nums[0])
                if is_prime(n):
                    print(f"Verified: {n} is Prime.")
                else:
                    print(f"Result: {n} is Composite.")
                continue
            # F. RIEMANN TURÁN CHECK
            elif "riemann" in cmd and len(nums) >= 3:
                m = len(nums) // 2
                bm_1, bm, bm_p1 = nums[m-1], nums[m], nums[m+1]
                gap = (bm**2) - (((2*m-1)/(2*m+1)) * bm_1 * bm_p1)
                print(f"Turán Result: {gap:.6f} ({'Positive' if gap > 0 else 'Negative'})")
                continue
            # G. STEALTH LOCK/UNLOCK
            elif cmd.startswith("lock "):
                if stealth_active:
                    print(f"LOCKED: {cipher.encrypt(raw_input_str[5:])}")
                else:
                    print("Unknown command.")
                continue
            elif cmd.startswith("unlock "):
                if stealth_active:
                    print(f"UNLOCKED: {cipher.decrypt(raw_input_str[7:])}")
                else:
                    print("Unknown command.")
                continue
            # H. BASIC MATH
            elif any(x in cmd for x in ["add", "plus", "+"]) and nums:
                print(f"Sum: {sum(nums):.3f}")
                continue
            else:
                print("Unrecognized command. Try: save, prime, next prime, riemann, lock <text>, unlock <hex>, Sydney, exit")
        except Exception as e:
            print(f"Error: {e}")


if __name__ == "__main__":
    smart_calculator()
