=======
History
=======

Relocatable Ocean Modelling in PYthon (rompy) is a modular Python library that
aims to streamline the setup, configuration, execution, and analysis of coastal
ocean models. Rompy combines templated model configuration with xarray-based
data handling and pydantic validation, enabling users to efficiently generate
model control files and input datasets for a variety of ocean and wave models.
The architecture centers on high-level execution control (`ModelRun`) and
flexible configuration objects, supporting both persistent scientific model
state and runtime backend selection. Rompy provides unified interfaces for
grids, data sources, boundary conditions, and spectra, with extensible plugin
support for new models and execution environments. Comprehensive documentation,
example Jupyter notebooks, and a robust logging/formatting framework make rompy
accessible for both research and operational workflows. Current model support
includes SWAN and SCHISM, with ongoing development for additional models and
cloud/HPC backends.

Key Features: - Modular architecture with clear separation of configuration and
execution logic - Templated, reproducible model configuration using pydantic
and xarray - Unified interfaces for grids, data, boundaries, and spectra -
Extensible plugin system for models, data sources, backends, and postprocessors
- Robust logging and formatting for consistent output and diagnostics - Example
  notebooks and comprehensive documentation for rapid onboarding - Support for
  local, Docker, and HPC execution backends

rompy is under active development—features, model support, and documentation
are continually evolving. Contributions and feedback are welcome!


********
Releases
********

Unreleased
__________

New Features
------------
* ``SourceIntakeESM`` (``model_type: intake_esm``) reads datasets from an intake-esm datastore, such as the NCI catalogues. The search is the source's ``query`` plus the data object's variables; with a time crop, only the files that overlap it are opened. Each variable's dataset is opened separately, with the dask ``processes`` scheduler, and the datasets are merged. It needs the new ``esm`` extra.

0.7.2 (2026-12-01)
___________________

Internal Changes
----------------
* The ``docs`` extra installs ``rompy-docs`` from PyPI. It depended on the GitHub repository, which PyPI does not accept in a package, so 0.7.0 and 0.7.1 were tagged but not published.

0.7.0 (2026-12-01)
___________________

New Features
------------
* Misspelled field names are reported instead of silently ignored: a model given an unknown field that resembles one of its fields raises an error that suggests the field, e.g. ``Unknown field 'tmie'. Did you mean 'time'?``. By `@tomdurrant <https://github.com/tomdurrant>`_ (`#27 <https://github.com/rom-py/rompy/pull/27>`_).
* ``DataBlob.copied_path`` gives the destination written by the last ``get()``, as a ``Path``. By `@tomdurrant <https://github.com/tomdurrant>`_ (`#36 <https://github.com/rom-py/rompy/pull/36>`_).

Bug Fixes
---------
* The check for misspelled fields accepts field aliases. Models could not be created with an alias, e.g. the ``break`` parameter of rompy-xbeach's wave models (`#40 <https://github.com/rom-py/rompy/pull/40>`_).
* ``DataBlob`` keeps the path it copied to as a ``Path``, the type ``get()`` returns, instead of a string (`#35 <https://github.com/rom-py/rompy/issues/35>`_).

Internal Changes
----------------
* The documentation is restructured as the hub of the rompy sites: concept, how-to and plugin pages, a models page and a per-module reference, built in strict mode with the shared ``rompy-docs`` configuration. The notebooks are rendered on the `rompy-notebooks site <https://rom-py.github.io/rompy-notebooks/>`_ (`#39 <https://github.com/rom-py/rompy/pull/39>`_).
* Docstrings and annotations shown in the API reference are corrected, including those of ``RompyBaseModel``, ``Filter`` and ``DataBoundary``.

0.6.0 (2026-02-18)
___________________

Breaking Changes
----------------
* CLI: Replaced `--processor` option with `--processor-config` (required) in `rompy postprocess` and `rompy pipeline` commands.
* API: `ModelRun.postprocess()` now requires a `BasePostprocessorConfig` instance instead of a string processor name.
* Pipeline: `LocalPipelineBackend.execute()` now accepts a `BasePostprocessorConfig` instance for the `processor` parameter.

New Features
------------
* Added Pydantic-based postprocessor configuration framework (`BasePostprocessorConfig`, `NoopPostprocessorConfig`).
* Added `--processor-config` CLI option for specifying postprocessor configuration files (YAML/JSON).
* Added `rompy.postprocess.config` entry point group for registering postprocessor configurations.
* Added `rompy backends validate --processor-type` for validating postprocessor configurations.
* Added comprehensive test suite for postprocessor configuration framework.
* Added example postprocessor configuration files.

0.5.0 (2025-07-13)
___________________

New Features
------------
* Improved logging for SCHISM model components.
* Added string formatting methods for SCHISM components.
* Added backend testing and execution scripts.
* Added backend config examples and quickstart test script.
* Added backend demo notebook and documentation.
* Added support for multiple include_modules in docker.
* Added docker backend test and setup.

Bug Fixes
---------
* Fixed backend demo notebook.
* Fixed merge issues and improved PyLibs import handling.
* Fixed mounting workspace in docker.
* Fixed issues from merge and removed redundant code.

Internal Changes
----------------
* Refactored backend approach using strong typing.
* Improved backend docs and tutorial.
* Consolidated documentation and removed legacy sections.
* Improved INPUT file diagnostics in Docker container.


0.4.0 (2025-07-10)
___________________

New Features
------------
* Refactored SCHISM boundary conditions, unified SCHISMDataTides and SCHISMDataOcean into SCHISMDataBoundaryConditions.
* Added support for pyTMD for tidal forcing.
* Added tidal database and updated yaml of tidal runs.
* Added boundary condition examples and documentation.
* Added plotting utilities and improved grid plotting.
* Added support for v5.12 vegetation model.
* Added MDT specification for TidalDataset for Z0.

Bug Fixes
---------
* Fixed duplicated subfolder for oceanum-atlas in database.json.
* Fixed test cases for pyTMD compatibility.
* Fixed decorators and case handling for tidal API.
* Fixed missing station.in file for tidal examples.
* Fixed case test with new tidal API.

Internal Changes
----------------
* Restructured SCHISM boundary condition naming.
* Overwrote pre-refactor config files with post-refactor versions.
* Cleaned up code and tests.
* Updated enum types and documentation.



0.3.0 (2023-03-29)
___________________

Major refactor: redefinition of the entire codebase using pydantic models.
Separation of concerns between runtime information and model configuration.
Added model_type field and pydantic basegrid.
Added methods to store and dump original inputs to RompyBaseModel.
Added json support to CLI.
Added iso timedelta for JSON serialization.
Added DataPoint object and timeseries-based sources.
Added validator for hotfiles against timestep.

Bug Fixes
---------
Fixed issue with create_model in older versions of pydantic.
Fixed validator of IDLA to fix serialization issue.
Fixed path definition in new test.
Fixed schism serialization issues.
Fixed bug in string output of regular grid for SWAN.

Internal Changes
----------------
Removed convenience imports from core.
Promoted appdirs dependency from schism to main list.
Reordered imports.
Refactored intake source to prevent recursion with dask.
Cleaned up debug messages and removed redundant code.

0.1.0 (2023-MM-DD)
___________________

Initial release of rompy with basic functionality for coastal ocean model configuration and execution.
Provided example Jupyter notebooks for setup, evaluation, and visualization.
Basic support for SWAN and SCHISM models.


.. _`CSIRO`: https://www.csiro.au/en/
.. _`Oceanum`: https://oceanum.science/
