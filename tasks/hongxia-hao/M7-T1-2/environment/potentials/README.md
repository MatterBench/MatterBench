# Potentials Directory

| File | Description |
|---|---|
| `potentials/Ti.eam.fs` | Fixed single-element Ti potential table; LAMMPS `units metal`, `pair_style eam/fs`, `pair_coeff * * /workspace/potentials/Ti.eam.fs Ti`. |

Original provenance and parameters of the potential table are preserved. See `/workspace/FILES.md` for resource status.

Distribution provenance: [OpenKIM MO_143373446649_001](https://doi.org/10.25950/fa46324e), M. I. Mendelev, T. L. Underwood, and G. J. Ackland (2016) (see file header). Distributed under GNU LGPL 2.1 with no warranty; see [LICENSE](LICENSE) in this directory. Version note (2026-12-14): relative to OpenKIM `Ti1.eam.fs`, the file was renamed to `Ti.eam.fs` and the leading `0.` on line 7 was written as `0` to match the NIST table; all other bytes are identical.
