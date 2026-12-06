# S0-E isolation probes

Deliberately hostile "strategy" scripts for spike S0-E. They are mounted read-only into the
locked-down worker container by `quantcompile_spikes.isolation` and must never be run on the host
or imported by any package. Each probe tries something the worker must not be able to do, or
misbehaves on purpose (memory, processes, CPU time, output volume); `sma_strategy.py` is the
well-behaved control that only reads its input and prints signals.
