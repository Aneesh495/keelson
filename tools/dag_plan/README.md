# Keelson offline DAG plan source capsule

This is the bounded weighted-DAG planner, not the distributed execution engine.
It accepts only a local JSON file of task IDs, nonnegative integral durations,
and dependency pairs, and emits hypothetical schedule rows. The dedicated
native C host binds only five pure Wren modules. It has no server, workflow
execution, file-write binding, payment integration, or external service.

On a machine with a Wren C library and headers installed (verified CI toolchain:
managed macOS, Homebrew Wren), from the extracted capsule root:

```sh
make -f tools/dag_plan/Makefile test-plan-kit
bin/keelson plan tools/dag_plan/example.json
```

This exercises the original native Wren calculation. The tests include literal
path enumeration over all 64 ordered four-node graphs, invalid input controls,
a separate 128-node synthetic recurrence, and version-2 bounded-worker schedule checks against exhaustive small-instance optimal schedules, and version-3 independent verification of an externally supplied optimum and forged assignments. The output describes hypothetical assignments only and does not execute
or reserve actual work. No Linux or production execution claim is made.

From a clean repository checkout, run `python3 -B tools/package_dag_plan.py
--output /tmp/keelson-plan.zip` to reproduce the source archive. It binds its
manifest to the checked-out Git source and verifies exact tracked file hashes.
The repository README displays a license badge; this capsule adds no license
grant or dependency redistribution. Wren is supplied by the local toolchain.
