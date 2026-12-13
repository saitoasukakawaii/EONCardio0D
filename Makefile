CXX ?= c++
CXXFLAGS ?= -O3 -Wall -Wextra -Wpedantic
JSON_CFLAGS ?= $(shell pkg-config --cflags jsoncpp)
JSON_LIBS ?= $(shell pkg-config --libs jsoncpp)
YAML_CFLAGS ?= $(shell pkg-config --cflags yaml-cpp)
YAML_LIBS ?= $(shell pkg-config --libs yaml-cpp)
BUILD ?= build
LIB := $(BUILD)/libeoncardio0d.a
OBJ := $(addprefix $(BUILD)/,network.o mynard.o coronary.o rk4.o config.o simulation.o)
BIN := $(BUILD)/eon-cardio0d
TEST := $(BUILD)/test_cardio

.DEFAULT_GOAL := all
.PHONY: all test paper-examples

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

$(BUILD)/%.o: src/%.cpp | $(BUILD)
	$(CXX) $(CPPFLAGS) -Iinclude $(JSON_CFLAGS) $(YAML_CFLAGS) $(CXXFLAGS) -std=c++17 -MMD -MP -c $< -o $@

$(BUILD)/test_cardio.o: tests/test_cardio.cpp | $(BUILD)
	$(CXX) $(CPPFLAGS) -Iinclude $(CXXFLAGS) -std=c++17 -MMD -MP -c $< -o $@

$(LIB): $(OBJ)
	$(AR) rcs $@ $^

$(BIN): $(BUILD)/main.o $(LIB)
	$(CXX) $(LDFLAGS) $^ $(JSON_LIBS) $(YAML_LIBS) $(LDLIBS) -o $@

$(TEST): $(BUILD)/test_cardio.o $(LIB)
	$(CXX) $(LDFLAGS) $^ $(JSON_LIBS) $(YAML_LIBS) $(LDLIBS) -o $@

$(BUILD)/compose_cardio: examples/compose.cpp $(LIB)
	$(CXX) $(CPPFLAGS) -Iinclude $(CXXFLAGS) -std=c++17 $(LDFLAGS) $^ $(JSON_LIBS) $(YAML_LIBS) $(LDLIBS) -o $@

$(BUILD)/test_diagnostics: tests/test_diagnostics.cpp include/eoncardio0d/diagnostics.hpp include/eoncardio0d/cardio.hpp | $(BUILD)
	$(CXX) $(CPPFLAGS) -Iinclude $(CXXFLAGS) -std=c++17 $(LDFLAGS) $< -o $@

test: $(TEST) $(BIN) $(BUILD)/compose_cardio $(BUILD)/test_diagnostics
	$(BUILD)/test_diagnostics
	$(TEST) examples
	$(BUILD)/compose_cardio

-include $(OBJ:.o=.d) $(BUILD)/main.d $(BUILD)/test_cardio.d

.PHONY: validate validate-numerical
validate: test
	python3 -B validation/val/run.py --eon $(BIN)

validate-numerical: test
	python3 -B validation/val/run.py --eon $(BIN) --numerical-only

.PHONY: gui
gui: $(BIN)
	python3 -B gui/server.py --eon $(BIN) $(GUI_ARGS)
