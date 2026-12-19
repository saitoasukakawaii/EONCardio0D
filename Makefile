CXX ?= c++
CXXFLAGS ?= -O3 -Wall -Wextra -Wpedantic
JSON_CFLAGS ?= $(shell pkg-config --cflags jsoncpp)
JSON_LIBS ?= $(shell pkg-config --libs jsoncpp)
YAML_CFLAGS ?= $(shell pkg-config --cflags yaml-cpp)
YAML_LIBS ?= $(shell pkg-config --libs yaml-cpp)
BUILD ?= build
LIB := $(BUILD)/libeoncardio0d.a
CORE_LIB := $(BUILD)/libeoncardio0d_core.a
CORE_OBJ := $(addprefix $(BUILD)/,model.o replacement.o network.o mynard.o coronary.o rk4.o simulation.o)
OBJ := $(CORE_OBJ) $(BUILD)/config.o $(BUILD)/config_document.o
CLI_OBJ := $(BUILD)/main.o $(BUILD)/cli_output.o
BIN := $(BUILD)/eon-cardio0d
CORE_TESTS := $(addprefix $(BUILD)/,test_model test_transient test_diagnostics)
TESTS := $(addprefix $(BUILD)/,test_cardio test_config test_cuff)

.DEFAULT_GOAL := all
.PHONY: all core test-core test paper-examples

paper-examples: $(BUILD)/eon-smith2004 $(BUILD)/eon-tonini2025 $(BUILD)/eon-mynard2012 $(BUILD)/eon-valves2012 $(BUILD)/eon-bjordalsbakke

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
all: $(LIB) $(BIN) $(BUILD)/compose_cardio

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

core: $(CORE_LIB) $(BUILD)/compose_cardio

test-core: core $(CORE_TESTS)
	$(BUILD)/test_model
	$(BUILD)/test_transient
	$(BUILD)/test_diagnostics
	$(BUILD)/compose_cardio

test: test-core $(TESTS) $(BIN)
	$(BUILD)/test_config
	$(BUILD)/test_cardio examples
	$(BUILD)/test_cuff examples/cuff
	python3 -B tests/test_cli.py $(BIN)

-include $(OBJ:.o=.d) $(CLI_OBJ:.o=.d) $(addsuffix .d,$(CORE_TESTS) $(TESTS))

.PHONY: validate validate-numerical
validate: test
	python3 -B validation/val/run.py --eon $(BIN)

validate-numerical: test
	python3 -B validation/val/run.py --eon $(BIN) --numerical-only

.PHONY: gui
gui: $(BIN)
	python3 -B gui/server.py --eon $(BIN) $(GUI_ARGS)
