# Optional transient cuff impact review

Compared 7102f058386104a8f7f3ee539394c7ac0f3664e8 with c0bc32cd84452443c955c084ec110c107826c5c1. The extra constitutive and branch laws require explicit cuff configuration. No legacy model sets these flags. Periodic runs retain the existing solver calls and output columns. The added CLI path uses absolute time only for cuff networks. Build changes register tests.

Both trees were built with the same local GCC, CMake, yaml-cpp 0.8.0 and JsonCpp 1.9.6. For each named YAML input we set min_cycles and the CLI cycle limit to two, preserving resolution. All runs reached that limit. Each baseline and candidate CSV/JSON pair compared byte-for-byte equal. This checks compatibility only. No archived result, threshold or study classification changes.

| File | SHA256 shared by both builds |
| --- | --- |
| ks_full.csv | 86f50c91c13729ca1be74cf9208538fe5695d0c2e598fe4a86c91c80dc1b2a64 |
| ks_full.json | e7efb3e6fc4d14d120ff93d850030180fb7f411c49f3a73ac15fe7e021887ee2 |
| liang_biv.csv | cb31ec46c4b1d49d4d8f2e64e4d4cc6eea73fc95f31b1ef2e2a0fc02285b8ef9 |
| liang_biv.json | 1430d06181de9d4a5072150326edd092a32f26629d8ba4af199892e748bcc778 |
| mynard.csv | 28ddd93f00bcf0478ed729df76fa145038d2f8bd3e2fdf3126bddd9d3800aea8 |
| mynard.json | efaec2b8de8c73d97ab2e112a2a2645620b84f1b8a273ea7fb7cd5d497062479 |
| sharma.csv | 3ebabd641da6e79b1f270917b39db67224467a690dc281bc21a2c7cd557d6384 |
| sharma.json | 28aeba217c0204fc1cc39c3e0c0ed13a94f9e4d7973d5b4cd145ea4ad3edc841 |
