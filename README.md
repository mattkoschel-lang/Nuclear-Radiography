# Nuclear-Radiography Tomography Benchmark

This repository contains a tomographic geometry, likelihood, and inverse-crime benchmark comparing 3-6-9 polar, uniform, and golden-angle projection geometries.

## Features

- Adjoint operator verification
- Cutoff-based SVD conditioning and effective rank
- Transmission MLEM, SIRT, and SIRT-TV reconstruction
- 2x high-resolution forward simulation with optional detector PSF blur
- ROI-level RMSE reporting and collapse/stall flags
- Optional side-by-side PNG diagnostics

## Install

```bash
pip install -r requirements.txt
```

## Run

```bash
python -m koschel_engine.core --size 32 --angles 16 --detectors 48 --seeds 10
```

Use `--solver mlem`, `--solver sirt`, or `--solver sirt-tv`. Use `--tv-sweep` to sweep TV weights, `--sweep` to compare angle counts, and `--save-plot benchmark.png` to export diagnostics.

Run `python -m koschel_engine.core --help` for all options.
