MIL results
===========

Results of the MIL test cases of :doc:`08_verification_plan` and of the experiments of
ADR-010 and ADR-013. This page is generated from the runs in the same CI pipeline::

    python -m sim.harness.cli --experiments

"Reported" marks a measured value without a pass criterion; "reported, not met" marks one
that misses a limit which does not decide the test (ADR-013). The limits of the simulation
are listed in ADR-011: these are results of a model, not of a vehicle.

.. include:: ../build/mil/results.rst
