# NEXT-EXT-23: atomic checkpoint publication and repeated recovery

Header-only opt-in file I/O around existing accepted-state checkpoint
contracts. Serialize the entire model first, create an exclusive staging
file in the destination directory, write and flush its bytes, close, then
atomically replace the destination name. POSIX also fsyncs the directory;
an error after replacement is specifically reported as publication with
unknown durability. Windows uses MoveFileExW with REPLACE_EXISTING and
WRITE_THROUGH (no cross-volume copy). The old complete checkpoint remains
visible until publication. Restoration reads a bounded payload and calls
the existing transactional model parser, preserving identity/clock/state
validation; it never changes the checkpoint schema.

The contract requires one writer, a trusted directory and a local
filesystem that honors the native rename/sync semantics. No distributed
filesystem or power-loss certification, multiple-writer locking, automatic
Slurm resubmission, stale temporary-file cleanup after hard process death,
or retention of multiple generations is claimed. A separate checkpoint
filename per job is recommended. A failed prepublication write does not
advance the published accepted clock; resume from the last committed file.

Use `checkpoint_io::save_network(path, model)` and
`checkpoint_io::restore_network(path, model)`, or the matching
`save_coupler/restore_coupler` templates for EONCardioCoupling.

The native test compares eight actual generations through 12.37 seconds
of sampled R/HR feedback; exercises staged-but-unpublished data, bad
serialization, malformed restore and missing directory, and requires
exact same-build continuation. Tests do not simulate power failure.
Build separately from the base solver:

    cmake -S experimental/checkpoint-io -B build-checkpoint-io
    cmake --build build-checkpoint-io --config Release --target test_atomic_checkpoint
    ctest --test-dir build-checkpoint-io -C Release -R '^atomic_checkpoint$' --output-on-failure -V
