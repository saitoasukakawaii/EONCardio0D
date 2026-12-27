CXX ?= c++
CXXFLAGS ?= -O3 -Wall -Wextra -Wpedantic
JSON_CFLAGS ?= $(shell pkg-config --cflags jsoncpp)
JSON_LIBS ?= $(shell pkg-config --libs jsoncpp)
YAML_CFLAGS ?= $(shell pkg-config --cflags yaml-cpp)
YAML_LIBS ?= $(shell pkg-config --libs yaml-cpp)
BUILD ?= build
LIB := $(BUILD)/libeoncardio0d.a
CORE_LIB := $(BUILD)/libeoncardio0d_core.a
CORE_OBJ := $(addprefix $(BUILD)/,model.o replacement.o network.o mynard.o coronary.o rk4.o simulation.o rcr.o energy.o)
OBJ := $(CORE_OBJ) $(BUILD)/config.o $(BUILD)/config_document.o
CLI_OBJ := $(BUILD)/main.o $(BUILD)/cli_output.o
BIN := $(BUILD)/eon-cardio0d
CORE_TESTS := $(addprefix $(BUILD)/,test_model test_transient test_diagnostics test_boundaries test_tree test_pressure_law test_meanloop test_curcio test_tlalka test_hydraulic test_energy)
TESTS := $(addprefix $(BUILD)/,test_cardio test_config test_cuff)

.DEFAULT_GOAL := all
.PHONY: all core test-core test paper-examples

paper-examples: $(BUILD)/eon-smith2004 $(BUILD)/eon-tonini2025 $(BUILD)/eon-mynard2012 $(BUILD)/eon-valves2012 $(BUILD)/eon-bjordalsbakke $(BUILD)/eon-kung2014 $(BUILD)/eon-zenker2007 $(BUILD)/eon-curcio2020 $(BUILD)/eon-tlalka2026 $(BUILD)/eon-rosalia2021 $(BUILD)/eon-thiel2026

THIEL := validation/literature-refresh/thiel2026
$(BUILD)/eon-thiel2026: $(THIEL)/forward.cpp $(LIB)
	$(CXX) $(CPPFLAGS) -Iinclude $(CXXFLAGS) -std=c++17 $(LDFLAGS) $^ $(JSON_LIBS) $(YAML_LIBS) $(LDLIBS) -o $@

ROSALIA := validation/literature-refresh/rosalia2021
HYDRAULIC := include/eoncardio0d/experimental
$(BUILD)/eon-rosalia2021: $(ROSALIA)/forward.cpp $(HYDRAULIC)/hydraulic_chamber.hpp $(HYDRAULIC)/hydraulic_step.hpp $(CORE_LIB) | $(BUILD)
	$(CXX) $(CPPFLAGS) -Iinclude $(CXXFLAGS) -std=c++17 $(LDFLAGS) $< $(CORE_LIB) $(LDLIBS) -o $@

BAROREFLEX := experimental/tlalka-baroreflex
$(BUILD)/test_tlalka.o: tests/test_tlalka.cpp | $(BUILD)
	$(CXX) $(CPPFLAGS) -Iinclude -I$(BAROREFLEX) $(CXXFLAGS) -std=c++17 -MMD -MP -c $< -o $@

$(BUILD)/eon-tlalka2026: validation/literature-refresh/tlalka2026/forward.cpp $(BAROREFLEX)/model.hpp $(BAROREFLEX)/integration.hpp | $(BUILD)
	$(CXX) $(CPPFLAGS) -I$(BAROREFLEX) $(CXXFLAGS) -std=c++17 $(LDFLAGS) $< $(LDLIBS) -o $@

MEANLOOP := experimental/zencur-meanloop
CURCIO := validation/literature-refresh/curcio2020
$(BUILD)/test_curcio.o: tests/test_curcio.cpp | $(BUILD)
	$(CXX) $(CPPFLAGS) -I$(MEANLOOP) -I$(CURCIO) $(CXXFLAGS) -std=c++17 -MMD -MP -c $< -o $@

$(BUILD)/eon-curcio2020: $(CURCIO)/forward.cpp $(CURCIO)/profiles.hpp $(MEANLOOP)/curcio.hpp $(MEANLOOP)/model.hpp $(MEANLOOP)/equilibrium.hpp $(MEANLOOP)/step_control.hpp | $(BUILD)
	$(CXX) $(CPPFLAGS) -I$(MEANLOOP) $(CXXFLAGS) -std=c++17 $(LDFLAGS) $< $(LDLIBS) -o $@

$(BUILD)/test_meanloop.o: tests/test_meanloop.cpp | $(BUILD)
	$(CXX) $(CPPFLAGS) -I$(MEANLOOP) $(CXXFLAGS) -std=c++17 -MMD -MP -c $< -o $@

$(BUILD)/eon-zenker2007: validation/literature-refresh/zenker2007/forward.cpp $(MEANLOOP)/model.hpp $(MEANLOOP)/equilibrium.hpp | $(BUILD)
	$(CXX) $(CPPFLAGS) -I$(MEANLOOP) $(CXXFLAGS) -std=c++17 $(LDFLAGS) $< $(LDLIBS) -o $@

$(BUILD)/eon-kung2014: validation/literature-refresh/kung2014/closed.cpp $(CORE_LIB)
	$(CXX) $(CPPFLAGS) -Iinclude $(CXXFLAGS) -std=c++17 $(LDFLAGS) $^ $(LDLIBS) -o $@

$(BUILD)/eon-bjordalsbakke: validation/replay/forward-expansion/forward.cpp $(LIB)
	$(CXX) $(CPPFLAGS) -Iinclude $(CXXFLAGS) -std=c++17 $(LDFLAGS) $^ $(JSON_LIBS) $(YAML_LIBS) $(LDLIBS) -o $@

$(BUILD)/eon-valves2012: validation/replay/mynard-diagnosis/replay.cpp $(LIB)
	$(CXX) $(CPPFLAGS) -Iinclude $(CXXFLAGS) -std=c++17 $(LDFLAGS) $^ $(JSON_LIBS) $(YAML_LIBS) $(LDLIBS) -o $@

$(BUILD)/eon-mynard2012: validation/replay/mynard2012/replay.cpp $(LIB)
	$(CXX) $(CPPFLAGS) -Iinclude $(CXXFLAGS) -std=c++17 $(LDFLAGS) $^ $(JSON_LIBS) $(YAML_LIBS) $(LDLIBS) -o $@

$(BUILD)/eon-smith2004: validation/replay/disease/smith.cpp $(LIB)
	$(CXX) $(CPPFLAGS) -Iinclude $(CXXFLAGS) -std=c++17 $(LDFLAGS) $^ $(JSON_LIBS) $(YAML_LIBS) $(LDLIBS) -o $@

$(BUILD)/eon-tonini2025: validation/replay/inverse/forward.cpp $(LIB)
	$(CXX) $(CPPFLAGS) -Iinclude $(YAML_CFLAGS) $(CXXFLAGS) -std=c++17 $(LDFLAGS) $^ $(JSON_LIBS) $(YAML_LIBS) $(LDLIBS) -o $@
all: $(LIB) $(BIN) $(BUILD)/compose_cardio $(BUILD)/eon-trace

$(BUILD):
	mkdir -p $@

# Only format adapters need the corresponding third-party headers.
$(BUILD)/config_document.o: private FORMAT_CFLAGS = $(JSON_CFLAGS) $(YAML_CFLAGS)
$(BUILD)/cli_output.o: private FORMAT_CFLAGS = $(JSON_CFLAGS)

$(BUILD)/%.o: src/%.cpp | $(BUILD)
	$(CXX) $(CPPFLAGS) -Iinclude $(FORMAT_CFLAGS) $(CXXFLAGS) -std=c++17 -MMD -MP -c $< -o $@

$(BUILD)/test_%.o: tests/test_%.cpp | $(BUILD)
	$(CXX) $(CPPFLAGS) -Iinclude $(CXXFLAGS) -std=c++17 -MMD -MP -c $< -o $@

$(CORE_LIB): $(CORE_OBJ)
	$(AR) rcs $@ $^

$(LIB): $(OBJ)
	$(AR) rcs $@ $^

$(BIN): $(CLI_OBJ) $(LIB)
	$(CXX) $(LDFLAGS) $^ $(JSON_LIBS) $(YAML_LIBS) $(LDLIBS) -o $@

$(TESTS): %: %.o $(LIB)
	$(CXX) $(LDFLAGS) $^ $(JSON_LIBS) $(YAML_LIBS) $(LDLIBS) -o $@

$(CORE_TESTS): %: %.o $(CORE_LIB)
	$(CXX) $(LDFLAGS) $^ $(LDLIBS) -o $@

$(BUILD)/compose_cardio: examples/compose.cpp $(CORE_LIB)
	$(CXX) $(CPPFLAGS) -Iinclude $(CXXFLAGS) -std=c++17 $(LDFLAGS) $^ $(LDLIBS) -o $@

$(BUILD)/eon-trace: $(BUILD)/trace_diagnostics.o $(CORE_LIB)
	$(CXX) $(LDFLAGS) $^ $(LDLIBS) -o $@

$(BUILD)/trace_diagnostics.o: tools/trace_diagnostics.cpp | $(BUILD)
	$(CXX) $(CPPFLAGS) -Iinclude $(CXXFLAGS) -std=c++17 -MMD -MP -c $< -o $@

core: $(CORE_LIB) $(BUILD)/compose_cardio $(BUILD)/eon-trace

test-core: core $(CORE_TESTS)
	$(BUILD)/test_model
	$(BUILD)/test_transient
	$(BUILD)/test_boundaries
	$(BUILD)/test_pressure_law
	$(BUILD)/test_meanloop
	$(BUILD)/test_curcio
	$(BUILD)/test_tlalka
	$(BUILD)/test_hydraulic
	$(BUILD)/test_energy
	$(BUILD)/test_tree
	$(BUILD)/test_diagnostics
	$(BUILD)/compose_cardio

test: test-core $(TESTS) $(BIN) $(BUILD)/eon-zenker2007 $(BUILD)/eon-curcio2020 $(BUILD)/eon-tlalka2026 $(BUILD)/eon-rosalia2021 $(BUILD)/eon-thiel2026
	$(BUILD)/test_config
	$(BUILD)/test_cardio examples
	$(BUILD)/test_cuff examples/cuff
	python3 -B tests/test_cli.py $(BIN)
	python3 -B $(THIEL)/audit_thiel.py --exe $(BIN) --study $(BUILD)/eon-thiel2026
	python3 -B tests/test_trace.py $(BUILD)/eon-trace
	python3 -B tests/test_energy_sources.py $(BIN)
	python3 -B tests/test_stenosis.py $(BIN)
	python3 -B validation/literature-refresh/cabg2025/audit_cabg.py --trace $(BUILD)/eon-trace --exe $(BIN)
	python3 -B validation/literature-refresh/regazzoni2022/audit_regazzoni.py --trace $(BUILD)/eon-trace --exe $(BIN)
	python3 -B validation/literature-refresh/ozturk2022/audit_ozturk.py --trace $(BUILD)/eon-trace
	python3 -B validation/literature-refresh/ozturk2022/replay_transfer.py --exe $(BIN) --quick
	python3 -B validation/literature-refresh/periodic-boundaries/verify_rcr.py $(BIN)
	python3 -B validation/literature-refresh/zenker2007/audit.py --exe $(BUILD)/eon-zenker2007
	python3 -B validation/literature-refresh/zenker2007/inference/audit_inference.py --exe $(BUILD)/eon-zenker2007
	python3 -B validation/literature-refresh/zenker2007/resistance/audit_resistance.py --exe $(BUILD)/eon-zenker2007
	python3 -B $(CURCIO)/audit_curcio.py --exe $(BUILD)/eon-curcio2020
	python3 -B $(ROSALIA)/audit_hydraulic.py --exe $(BUILD)/eon-rosalia2021
	python3 -B validation/literature-refresh/tlalka2026/audit_tlalka.py --exe $(BUILD)/eon-tlalka2026
	python3 -B validation/literature-refresh/tlalka2026/figures/audit_plates.py --exe $(BUILD)/eon-tlalka2026

-include $(OBJ:.o=.d) $(CLI_OBJ:.o=.d) $(BUILD)/trace_diagnostics.d $(addsuffix .d,$(CORE_TESTS) $(TESTS))

.PHONY: validate validate-numerical
validate: test
	python3 -B validation/val/run.py --eon $(BIN)

validate-numerical: test
	python3 -B validation/val/run.py --eon $(BIN) --numerical-only

.PHONY: gui
gui: $(BIN)
	python3 -B gui/server.py --eon $(BIN) $(GUI_ARGS)
