CXXFLAGS ?= -O2 -Wall -Wextra -Wpedantic

ifeq ($(OS),Windows_NT)
TARGET := NBADatabase.exe
else
TARGET := NBADatabase
endif

.PHONY: all
all: $(TARGET)

$(TARGET): NBADatabase.cpp
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) -std=c++17 $(LDFLAGS) -o $@ $< $(LDLIBS)
