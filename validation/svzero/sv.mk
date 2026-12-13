EIGEN ?= /usr/include/eigen3
SRCS = $(wildcard sv/src/model/*.cpp sv/src/algebra/*.cpp sv/src/solve/*.cpp) sv/applications/svzerodsolver.cpp
OBJS = $(patsubst %.cpp,obj/%.o,$(SRCS))
svzerodsolver: $(OBJS)
	g++ $^ -o $@
obj/%.o: %.cpp
	@mkdir -p $(dir $@)
	g++ -std=c++17 -O2 -DNDEBUG -I$(EIGEN) -Ijson/single_include -Isv/src/model -Isv/src/algebra -Isv/src/solve -c $< -o $@
