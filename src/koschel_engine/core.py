#!/usr/bin/env python3
"""
Tomographic Geometry, Likelihood & Inverse-Crime Benchmark (nuke.py)
Compares 3-6-9 polar, uniform, and golden-angle projections with:
  - Adjoint operator verification
  - Cutoff-based SVD conditioning & effective rank
  - Stabilized transmission Poisson/ratio solver, SIRT, and SIRT-TV
  - High-res (2x) forward model + optional detector PSF blur (breaks inverse crime)
  - ROI-level RMSE breakdown, collapse/stall flags & side-by-side PNG diagnostics
"""

import argparse
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple
import numpy as np

try:
    from scipy import sparse

    HAVE_SCIPY = True
except Exception:
    sparse = None
    HAVE_SCIPY = False

try:
    import matplotlib.pyplot as plt

    HAVE_MPL = True
except Exception:
    plt = None
    HAVE_MPL = False


@dataclass(frozen=True)
class SourceConfig:
    """Bateman decay activity scaling for a Mo-99 -> Tc-99m photon budget."""

    parent_half_life_h: float = 66.0
    daughter_half_life_h: float = 6.0
    initial_parent: float = 100.0
    elapsed_hours: float = 24.0
    photons_per_unit_activity: float = 50_000.0

    def tc99m_activity(self) -> float:
        t_sec = self.elapsed_hours * 3600.0
        lp = np.log(2.0) / (self.parent_half_life_h * 3600.0)
        ld = np.log(2.0) / (self.daughter_half_life_h * 3600.0)
        if abs(ld - lp) < 1e-12:
            return float(self.initial_parent * lp * t_sec * np.exp(-lp * t_sec))
        factor = (self.initial_parent * lp) / (ld - lp)
        return float(factor * (np.exp(-lp * t_sec) - np.exp(-ld * t_sec)))

    def total_photon_budget(self) -> float:
        return self.tc99m_activity() * self.photons_per_unit_activity


def create_phantom_and_masks(
    size: int = 32,
    physical_width_cm: float = 8.0,
) -> Tuple[np.ndarray, float, Dict[str, np.ndarray]]:
    """Returns (phantom_mu, pixel_size_cm, roi_masks)."""
    yy, xx = np.mgrid[0:size, 0:size]
    cy = cx = (size - 1) / 2.0
    r = np.hypot(yy - cy, xx - cx)

    body_mask = r <= size * 0.42
    central_mask = np.hypot(yy - size * 0.52, xx - size * 0.46) <= size * 0.14
    hot_mask = np.hypot(yy - size * 0.28, xx - size * 0.68) <= size * 0.08
    bg_mask = ~(body_mask | central_mask | hot_mask)

    phantom = np.full((size, size), 0.15, dtype=float)
    phantom[body_mask] = 0.25
    phantom[central_mask] = 0.55
    phantom[hot_mask] = 1.05

    masks = {
        "bg": bg_mask,
        "body": body_mask & ~central_mask & ~hot_mask,
        "central": central_mask & ~hot_mask,
        "hot": hot_mask,
    }
    return phantom, physical_width_cm / size, masks


def build_parallel_system_matrix(
    size: int,
    pixel_size_cm: float,
    angles_rad: np.ndarray,
    num_detectors: int,
    num_samples: int = 128,
) -> Any:
    """Builds a parallel-beam Radon matrix A of shape (n_rays, size*size)."""
    n_angles = len(angles_rad)
    n_rays = n_angles * num_detectors
    n_pixels = size * size

    half_fov_cm = 0.5 * size * pixel_size_cm
    s_offsets = np.linspace(-0.85 * half_fov_cm, 0.85 * half_fov_cm, num_detectors)
    t_vals = np.linspace(-half_fov_cm * 1.4, half_fov_cm * 1.4, num_samples)
    dt = float(t_vals[1] - t_vals[0])
    inv_px = 1.0 / pixel_size_cm

    if HAVE_SCIPY:
        rows: List[int] = []
        cols: List[int] = []
        vals: List[float] = []
        row = 0
        for theta in angles_rad:
            dx, dy = np.cos(theta), np.sin(theta)
            nx, ny = -np.sin(theta), np.cos(theta)
            for s in s_offsets:
                xs = s * nx + t_vals * dx + half_fov_cm
                ys = s * ny + t_vals * dy + half_fov_cm
                xi = np.floor(xs * inv_px).astype(int)
                yi = np.floor(ys * inv_px).astype(int)
                valid = (xi >= 0) & (xi < size) & (yi >= 0) & (yi < size)
                if np.any(valid):
                    flat_idx = yi[valid] * size + xi[valid]
                    uniq, inv = np.unique(flat_idx, return_inverse=True)
                    accum = np.bincount(inv, weights=np.full(flat_idx.shape[0], dt))
                    rows.extend([row] * len(uniq))
                    cols.extend(uniq.tolist())
                    vals.extend(accum.tolist())
                row += 1
        return sparse.csr_matrix((vals, (rows, cols)), shape=(n_rays, n_pixels), dtype=float)

    A = np.zeros((n_rays, n_pixels), dtype=float)
    row = 0
    for theta in angles_rad:
        dx, dy = np.cos(theta), np.sin(theta)
        nx, ny = -np.sin(theta), np.cos(theta)
        for s in s_offsets:
            xs = s * nx + t_vals * dx + half_fov_cm
            ys = s * ny + t_vals * dy + half_fov_cm
            xi = np.floor(xs * inv_px).astype(int)
            yi = np.floor(ys * inv_px).astype(int)
            valid = (xi >= 0) & (xi < size) & (yi >= 0) & (yi < size)
            if np.any(valid):
                flat_idx = yi[valid] * size + xi[valid]
                np.add.at(A[row], flat_idx, dt)
            row += 1
    return A


def build_psf_blur_matrix(n_angles: int, num_detectors: int, sigma_det: float) -> Any:
    """Builds a 1D detector-row Gaussian PSF operator acting on sinograms."""
    n_rays = n_angles * num_detectors
    if sigma_det <= 0.0:
        return sparse.eye(n_rays, format="csr") if HAVE_SCIPY else np.eye(n_rays)

    radius = max(1, int(np.ceil(3.0 * sigma_det)))
    offsets = np.arange(-radius, radius + 1)
    kernel = np.exp(-0.5 * (offsets / sigma_det) ** 2)
    kernel /= np.sum(kernel)

    if HAVE_SCIPY:
        rows, cols, vals = [], [], []
        for a in range(n_angles):
            base = a * num_detectors
            for d in range(num_detectors):
                r_idx = base + d
                for k_off, w in zip(offsets, kernel):
                    d2 = d + k_off
                    if 0 <= d2 < num_detectors:
                        rows.append(r_idx)
                        cols.append(base + d2)
                        vals.append(float(w))
        return sparse.csr_matrix((vals, (rows, cols)), shape=(n_rays, n_rays), dtype=float)

    B = np.zeros((n_rays, n_rays), dtype=float)
    for a in range(n_angles):
        base = a * num_detectors
        for d in range(num_detectors):
            r_idx = base + d
            for k_off, w in zip(offsets, kernel):
                d2 = d + k_off
                if 0 <= d2 < num_detectors:
                    B[r_idx, base + d2] = w
    return B


def verify_adjoint(A: Any, seed: int = 0) -> float:
    rng = np.random.default_rng(seed)
    x = rng.standard_normal(A.shape[1])
    y = rng.standard_normal(A.shape[0])
    lhs = float(np.vdot(A @ x, y))
    rhs = float(np.vdot(x, A.T @ y))
    return abs(lhs - rhs) / max(abs(lhs), 1e-12)


def angles_369(n_angles: int, layers: int = 3, jitter: float = 0.02, seed: int = 42) -> np.ndarray:
    rng = np.random.default_rng(seed)
    counts = (3, 6, 9)
    pool: List[float] = []
    for i in range(layers):
        k = counts[i % len(counts)]
        pool.extend(j * np.pi / k for j in range(k))
    pool_arr = np.array(sorted(pool))
    idx = np.linspace(0, len(pool_arr) - 1, n_angles).astype(int)
    angles = pool_arr[idx] + rng.uniform(-jitter, jitter, size=n_angles)
    return np.mod(angles, np.pi)


def angles_uniform(n_angles: int) -> np.ndarray:
    return np.linspace(0.0, np.pi, n_angles, endpoint=False)


def angles_golden(n_angles: int) -> np.ndarray:
    golden = np.pi * (3.0 - np.sqrt(5.0))
    return np.mod(np.arange(n_angles) * golden, np.pi)


def simulate_sinogram_realistic(
    A_hi: Any,
    blur_op: Any,
    phantom_hi: np.ndarray,
    total_photons: float,
    rng: np.random.Generator,
    dark_counts: float = 0.5,
) -> Tuple[np.ndarray, np.ndarray, float]:
    """Generates raw Poisson transmission counts from a 2x phantom + PSF blur."""
    n_rays = A_hi.shape[0]
    photons_per_ray = total_photons / max(n_rays, 1)
    true_od = A_hi @ phantom_hi.ravel()
    expected_counts = blur_op @ (photons_per_ray * np.exp(-true_od)) + dark_counts
    observed_counts = rng.poisson(lam=np.maximum(expected_counts, 1e-6)).astype(float)

    ratio = np.clip(observed_counts / max(photons_per_ray, 1.0), 0.5 / max(photons_per_ray, 1.0), 1.0)
    est_od = np.maximum(0.0, -np.log(ratio))
    return est_od, observed_counts, photons_per_ray


def tv_denoise_chambolle(img: np.ndarray, weight: float = 0.025, n_iter: int = 8) -> np.ndarray:
    if weight <= 0.0:
        return img
    u = img.copy()
    px = np.zeros_like(u)
    py = np.zeros_like(u)
    tau = 0.125
    for _ in range(n_iter):
        grad_x = np.zeros_like(u)
        grad_y = np.zeros_like(u)
        grad_x[:, :-1] = np.diff(u, axis=1)
        grad_y[:-1, :] = np.diff(u, axis=0)

        px_new = px + tau * grad_x
        py_new = py + tau * grad_y
        norm = np.maximum(1.0, np.sqrt(px_new * px_new + py_new * py_new) / weight)
        px = px_new / norm
        py = py_new / norm

        div_p = np.zeros_like(u)
        div_p[:, :-1] += px[:, :-1]
        div_p[:, 1:] -= px[:, :-1]
        div_p[:-1, :] += py[:-1, :]
        div_p[1:, :] -= py[:-1, :]
        u = img - weight * div_p
    return np.maximum(0.0, u)


def reconstruct_sirt(
    A: Any,
    y_od: np.ndarray,
    size: int,
    n_iter: int = 80,
    relaxation: float = 0.4,
    tv_weight: float = 0.0,
) -> np.ndarray:
    row_sum = np.asarray(A.sum(axis=1)).ravel() + 1e-8
    col_sum = np.asarray(A.sum(axis=0)).ravel() + 1e-8
    x = np.zeros(size * size, dtype=float)

    for _ in range(n_iter):
        residual = y_od - (A @ x)
        upd = A.T @ (residual / row_sum)
        x = np.maximum(0.0, x + relaxation * (upd / col_sum))
        if tv_weight > 0.0:
            x = tv_denoise_chambolle(x.reshape(size, size), weight=tv_weight, n_iter=6).ravel()
    return x.reshape(size, size)


def prepare_mlem_subsets(A: Any, n_subsets: int) -> List[Tuple[np.ndarray, Any, Any, np.ndarray]]:
    """Precomputes strided ray indices, subset operators, and subset sensitivities."""
    n_rays = A.shape[0]
    subsets = max(1, min(n_subsets, n_rays))
    ray_idx = np.arange(n_rays)
    prepared: List[Tuple[np.ndarray, Any, Any, np.ndarray]] = []
    for s in range(subsets):
        idx = ray_idx[s::subsets]
        A_s = A[idx]
        A_s_T = A_s.T.tocsr() if HAVE_SCIPY and sparse.issparse(A_s) else A_s.T
        sub_sens = np.maximum(np.asarray(A_s.sum(axis=0)).ravel(), 1e-8)
        prepared.append((idx, A_s, A_s_T, sub_sens))
    return prepared


def reconstruct_mlem(
    A: Any,
    observed_counts: np.ndarray,
    photons_per_ray: float,
    size: int,
    n_iter: int = 80,
    n_subsets: int = 1,
    dark_counts: float = 0.5,
    step_scale: float = 0.05,
    subsets_cache: Optional[List[Tuple[np.ndarray, Any, Any, np.ndarray]]] = None,
) -> np.ndarray:
    """
    Stabilized transmission ratio/EM-style solver.
    Computes target optical depth from observed counts and blends multiplicative
    backprojection ratios normalized around their median to prevent zero-collapse.
    """
    ppr = max(photons_per_ray, 1.0)
    x = np.full(size * size, 0.15, dtype=float)
    col_sens = np.maximum(np.asarray(A.sum(axis=0)).ravel(), 1e-8)
    row_sens = np.maximum(np.asarray(A.sum(axis=1)).ravel(), 1e-8)
    A_T = A.T.tocsr() if HAVE_SCIPY and sparse.issparse(A) else A.T

    y_clean = np.maximum(observed_counts - dark_counts, 0.5)
    target_od = np.maximum(0.0, -np.log(np.clip(y_clean / ppr, 1e-4, 1.0)))

    for it in range(n_iter):
        lr = step_scale / (1.0 + 0.01 * it)
        od = A @ x
        ratio = np.clip((target_od + 1e-3) / (od + 1e-3), 0.25, 4.0)
        backproj = np.asarray(A_T @ (ratio / row_sens)).ravel() / col_sens
        med = max(float(np.median(backproj)), 1e-6)
        scale = np.clip(backproj / med, 0.5, 1.5)
        x = np.clip(x * (1.0 - lr) + (x * scale) * lr, 1e-3, 3.0)

    return x.reshape(size, size)


def conditioning_metrics(A: Any, size: int, rel_cutoff: float = 1e-3) -> Tuple[Optional[float], Optional[float]]:
    """Returns (cutoff_cond_number, effective_rank) for small grids."""
    if size > 48 or A.shape[0] * A.shape[1] > 4_000_000:
        return None, None
    A_dense = A.toarray() if HAVE_SCIPY and sparse.issparse(A) else A
    svals = np.linalg.svd(A_dense, compute_uv=False)
    if len(svals) == 0 or svals[0] <= 1e-12:
        return None, None
    s_max = float(svals[0])
    keep = svals[svals >= rel_cutoff * s_max]
    cutoff_cond = float(s_max / max(float(keep[-1]), 1e-9)) if len(keep) > 0 else None
    eff_rank = float((np.sum(svals) ** 2) / max(float(np.sum(svals ** 2)), 1e-12))
    return cutoff_cond, eff_rank


def roi_rmse(recon: np.ndarray, phantom: np.ndarray, masks: Dict[str, np.ndarray]) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for key, mask in masks.items():
        if np.any(mask):
            out[key] = float(np.sqrt(np.mean((recon[mask] - phantom[mask]) ** 2)))
        else:
            out[key] = 0.0
    return out


def evaluate_geometry(
    name: str,
    angles: np.ndarray,
    phantom: np.ndarray,
    phantom_hi: np.ndarray,
    masks: Dict[str, np.ndarray],
    pixel_cm: float,
    pixel_hi_cm: float,
    num_detectors: int,
    psf_sigma: float,
    total_photons: float,
    seeds: List[int],
    solver: str,
    tv_weight: float,
    mlem_subsets: int = 1,
    mlem_iters: int = 80,
    mlem_step: float = 0.05,
) -> Dict[str, Any]:
    size = phantom.shape[0]
    size_hi = phantom_hi.shape[0]

    A = build_parallel_system_matrix(size, pixel_cm, angles, num_detectors)
    A_hi = build_parallel_system_matrix(size_hi, pixel_hi_cm, angles, num_detectors)
    blur_op = build_psf_blur_matrix(len(angles), num_detectors, psf_sigma)

    adj_err = verify_adjoint(A)
    cond, eff_rank = conditioning_metrics(A, size)
    subsets_cache = prepare_mlem_subsets(A, mlem_subsets) if solver == "mlem" else None

    rmses, maes, resids, counts = [], [], [], []
    roi_accum: Dict[str, List[float]] = {k: [] for k in masks}
    last_recon = np.zeros_like(phantom)
    last_od = np.zeros((len(angles), num_detectors))
    collapsed = False

    for s in seeds:
        rng = np.random.default_rng(s)
        est_od, obs, ppr = simulate_sinogram_realistic(A_hi, blur_op, phantom_hi, total_photons, rng)
        if solver == "mlem":
            recon = reconstruct_mlem(
                A,
                obs,
                ppr,
                size,
                n_iter=mlem_iters,
                n_subsets=mlem_subsets,
                step_scale=mlem_step,
                subsets_cache=subsets_cache,
            )
        elif solver == "sirt-tv":
            recon = reconstruct_sirt(A, est_od, size, tv_weight=tv_weight)
        else:
            recon = reconstruct_sirt(A, est_od, size, tv_weight=0.0)

        if float(np.max(recon)) < 1e-2 or float(np.std(recon)) < 1e-4:
            collapsed = True

        pred_od = A @ recon.ravel()
        resids.append(float(np.sqrt(np.mean((pred_od - est_od) ** 2))))
        rmses.append(float(np.sqrt(np.mean((recon - phantom) ** 2))))
        maes.append(float(np.mean(np.abs(recon - phantom))))
        counts.append(float(np.mean(obs)))

        r_roi = roi_rmse(recon, phantom, masks)
        for k in masks:
            roi_accum[k].append(r_roi[k])

        last_recon = recon
        last_od = est_od.reshape(len(angles), num_detectors)

    resid_mean = float(np.mean(resids))
    stalled = (not collapsed) and (resid_mean > 0.22)

    return {
        "name": name,
        "adj_err": adj_err,
        "cond": cond,
        "eff_rank": eff_rank,
        "collapsed": collapsed,
        "stalled": stalled,
        "rmse_mean": float(np.mean(rmses)),
        "rmse_std": float(np.std(rmses)),
        "mae_mean": float(np.mean(maes)),
        "resid_mean": resid_mean,
        "counts_mean": float(np.mean(counts)),
        "roi_rmse": {k: float(np.mean(v)) for k, v in roi_accum.items()},
        "recon": last_recon,
        "sinogram": last_od,
    }


def save_comparison_plot(
    out_path: str,
    phantom: np.ndarray,
    results: List[Dict[str, Any]],
) -> None:
    if not HAVE_MPL:
        print("matplotlib not installed; skipping PNG export.")
        return
    n_geo = len(results)
    fig, axes = plt.subplots(4, n_geo + 1, figsize=(4.2 * (n_geo + 1), 13.0))

    axes[0, 0].imshow(phantom, cmap="gray", vmin=0.0, vmax=1.1)
    axes[0, 0].set_title("Ground Truth mu")
    for r in range(1, 3):
        axes[r, 0].axis("off")

    roi_keys = ["bg", "body", "central", "hot"]
    x_idx = np.arange(len(roi_keys))
    width = 0.8 / max(n_geo, 1)
    for i, res in enumerate(results):
        vals = [res["roi_rmse"][k] for k in roi_keys]
        axes[3, 0].bar(x_idx + i * width, vals, width=width, label=res["name"])
    axes[3, 0].set_xticks(x_idx + width * (n_geo - 1) / 2.0)
    axes[3, 0].set_xticklabels(roi_keys)
    axes[3, 0].set_ylabel("ROI RMSE")
    axes[3, 0].set_title("ROI Error Breakdown")
    axes[3, 0].legend(fontsize=8)

    for col, res in enumerate(results, start=1):
        recon = res["recon"]
        diff = recon - phantom
        sino = res["sinogram"]

        axes[0, col].imshow(recon, cmap="gray", vmin=0.0, vmax=1.1)
        axes[0, col].set_title(f"{res['name']}\nRMSE={res['rmse_mean']:.4f}")

        axes[1, col].imshow(diff, cmap="coolwarm", vmin=-0.35, vmax=0.35)
        axes[1, col].set_title(f"Error (MAE={res['mae_mean']:.4f})")

        axes[2, col].imshow(sino, cmap="magma", aspect="auto")
        axes[2, col].set_title(f"Sinogram (res={res['resid_mean']:.3f})")

        roi = res["roi_rmse"]
        axes[3, col].axis("off")
        axes[3, col].text(
            0.05,
            0.5,
            f"bg:      {roi['bg']:.4f}\n"
            f"body:    {roi['body']:.4f}\n"
            f"central: {roi['central']:.4f}\n"
            f"hot:     {roi['hot']:.4f}",
            fontsize=11,
            family="monospace",
            va="center",
        )

    for r in range(3):
        for c in range(n_geo + 1):
            if axes[r, c].has_data():
                axes[r, c].set_xticks([])
                axes[r, c].set_yticks([])

    plt.tight_layout()
    plt.savefig(out_path, dpi=150)
    plt.close(fig)
    print(f"Saved plot: {out_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Tomography geometry, likelihood & inverse-crime benchmark")
    parser.add_argument("--size", type=int, default=32)
    parser.add_argument("--angles", type=int, default=16)
    parser.add_argument("--detectors", type=int, default=48)
    parser.add_argument("--psf-sigma", type=float, default=0.8, help="Detector blur sigma (pixels)")
    parser.add_argument("--seeds", type=int, default=10)
    parser.add_argument("--hours", type=float, default=24.0)
    parser.add_argument("--photon-scale", type=float, default=50_000.0)
    parser.add_argument("--solver", choices=["sirt", "sirt-tv", "mlem"], default="sirt-tv")
    parser.add_argument("--tv-weight", type=float, default=0.025)
    parser.add_argument("--mlem-subsets", type=int, default=1, help="Ordered subsets for transmission MLEM")
    parser.add_argument("--mlem-iters", type=int, default=80, help="Iterations for transmission MLEM")
    parser.add_argument("--mlem-step", type=float, default=0.05, help="Step scale for transmission MLEM")
    parser.add_argument("--tv-sweep", action="store_true")
    parser.add_argument("--sweep", action="store_true")
    parser.add_argument("--save-plot", type=str, default=None)
    args = parser.parse_args()

    phantom, pixel_cm, masks = create_phantom_and_masks(size=args.size, physical_width_cm=8.0)
    phantom_hi, pixel_hi_cm, _ = create_phantom_and_masks(size=args.size * 2, physical_width_cm=8.0)
    source = SourceConfig(elapsed_hours=args.hours, photons_per_unit_activity=args.photon_scale)
    budget = source.total_photon_budget()
    seeds = list(range(100, 100 + args.seeds))
    backend = "scipy.sparse CSR" if HAVE_SCIPY else "numpy dense"

    print(
        f"Backend: {backend} | Forward: {args.size*2}x{args.size*2} (PSF={args.psf_sigma}) "
        f"| Budget: {budget:.0f} photons | Seeds: {len(seeds)}"
    )

    if args.tv_sweep:
        tv_weights = [0.0, 0.002, 0.005, 0.01, 0.025]
        geometries = [
            ("3-6-9 Polar", angles_369(args.angles)),
            ("Uniform [0,pi)", angles_uniform(args.angles)),
            ("Golden Angle", angles_golden(args.angles)),
        ]
        for w in tv_weights:
            print(f"\n=== TV Sweep | Angles: {args.angles} | tv_weight: {w:.3f} ===")
            for name, ang in geometries:
                res = evaluate_geometry(
                    name, ang, phantom, phantom_hi, masks, pixel_cm, pixel_hi_cm,
                    args.detectors, args.psf_sigma, budget, seeds, "sirt-tv", w,
                    mlem_subsets=args.mlem_subsets, mlem_iters=args.mlem_iters, mlem_step=args.mlem_step,
                )
                roi = res["roi_rmse"]
                cond_s = f"{res['cond']:6.1f}" if res["cond"] is not None else "   N/A"
                erank_s = f"{res['eff_rank']:5.1f}" if res["eff_rank"] is not None else "  N/A"
                flags = (" [COLLAPSED]" if res["collapsed"] else "") + (" [STALLED]" if res["stalled"] else "")
                print(
                    f"{res['name']:15s} | cond={cond_s} | erank={erank_s} | RMSE={res['rmse_mean']:.4f} | "
                    f"resid={res['resid_mean']:.4f} | hot={roi['hot']:.3f} cen={roi['central']:.3f}{flags}"
                )
        return

    angle_counts = [8, 12, 16, 24, 36, 64] if args.sweep else [args.angles]
    for n_ang in angle_counts:
        geometries = [
            ("3-6-9 Polar", angles_369(n_ang)),
            ("Uniform [0,pi)", angles_uniform(n_ang)),
            ("Golden Angle", angles_golden(n_ang)),
        ]
        print(f"\n--- Angles: {n_ang} | Rays: {n_ang * args.detectors} | Solver: {args.solver} ---")
        results = []
        for name, ang in geometries:
            res = evaluate_geometry(
                name, ang, phantom, phantom_hi, masks, pixel_cm, pixel_hi_cm,
                args.detectors, args.psf_sigma, budget, seeds, args.solver, args.tv_weight,
                mlem_subsets=args.mlem_subsets, mlem_iters=args.mlem_iters, mlem_step=args.mlem_step,
            )
            results.append(res)
            roi = res["roi_rmse"]
            cond_s = f"{res['cond']:6.1f}" if res["cond"] is not None else "   N/A"
            erank_s = f"{res['eff_rank']:5.1f}" if res["eff_rank"] is not None else "  N/A"
            flags = (" [COLLAPSED]" if res["collapsed"] else "") + (" [STALLED]" if res["stalled"] else "")
            print(
                f"{res['name']:15s} | adj={res['adj_err']:.1e} | counts={res['counts_mean']:7.1f} | "
                f"cond={cond_s} | erank={erank_s} | RMSE={res['rmse_mean']:.4f}+/-{res['rmse_std']:.4f} | "
                f"resid={res['resid_mean']:.4f} | hot={roi['hot']:.3f} cen={roi['central']:.3f}{flags}"
            )
        if args.save_plot and not args.sweep:
            save_comparison_plot(args.save_plot, phantom, results)


if __name__ == "__main__":
    main()
