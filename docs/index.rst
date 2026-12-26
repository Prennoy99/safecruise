SafeCruise
==========

Adaptive Cruise Control taken through the automotive V-model: ISO 26262 concept phase,
EARS requirements with traceability, a SysML v2 architecture, AUTOSAR-Classic-style C99 and
a MIL → SIL test chain. ISO 26262 and ASPICE work products are **applied concepts** for
learning; nothing here is assessed or certified.

.. important::

   In progress. The MIL results (:doc:`08a_mil_results`) come from a model of the vehicle and
   a Python reference controller. The C code and its tests do not exist yet.

.. toctree::
   :maxdepth: 1
   :caption: Work products

   00_item_definition
   01_hara
   02_safety_goals
   03_stakeholder_and_system_requirements
   04_functional_safety_concept
   05_technical_safety_concept
   06_software_requirements
   07_architecture
   08_verification_plan
   08a_mil_results
   09_verification_report
   10_safety_case
   11_aspice_mapping

.. toctree::
   :maxdepth: 1
   :caption: Decisions

   decisions/index
   deviations/README
