PYTHON ?= python3.11
VENV ?= .venv
PY := $(VENV)/bin/python
PROFILE ?= default
WORK ?= build/$(PROFILE)
PORT ?= 8765
THREAD_ENV := OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1 BLIS_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
RUN := $(THREAD_ENV) $(PY) -m demandsense

.PHONY: setup test fixture baseline reproduce demo accept
setup:
	$(PYTHON) -m venv "$(VENV)"
	"$(PY)" -m pip install --disable-pip-version-check --only-binary=:all: $(PIP_FLAGS) -r requirements.lock
	"$(PY)" -m pip check

test:
	$(THREAD_ENV) "$(PY)" -m pytest -q

fixture:
	$(RUN) generate --profile "$(PROFILE)" --output "$(WORK)/fixture.csv" $(FIXTURE_FLAGS)

baseline: fixture
	$(RUN) baseline --input "$(WORK)/fixture.csv"

ifeq ($(PROFILE),tiny)
CALIBRATION_FOLDS ?= 2
EVALUATION_FOLDS ?= 4
else
CALIBRATION_FOLDS ?= 4
EVALUATION_FOLDS ?= 8
endif

PIP_FLAGS ?=
FIXTURE_FLAGS ?=
EVAL_FLAGS ?=

reproduce: fixture
	$(RUN) evaluate --input "$(WORK)/fixture.csv" --output "$(WORK)/runs" --calibration-folds "$(CALIBRATION_FOLDS)" --evaluation-folds "$(EVALUATION_FOLDS)" $(EVAL_FLAGS)

demo:
	$(RUN) demo --output "$(WORK)/runs" --port "$(PORT)"

ACCEPT_WORK ?= build/acceptance

accept: test
	"$(PY)" scripts/acceptance.py --venv "$(VENV)" --work "$(ACCEPT_WORK)"
