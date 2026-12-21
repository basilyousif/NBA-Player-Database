CXXFLAGS ?= -O2 -Wall -Wextra -Wpedantic

ifeq ($(OS),Windows_NT)
TARGET := NBADatabase.exe
else
TARGET := NBADatabase
endif

.PHONY: all
all: $(TARGET)

SOURCES := NBADatabase.cpp GameLogs.cpp PlayerQueries.cpp QueryCommand.cpp
HEADERS := GameLogs.hpp PlayerQueries.hpp QueryCommand.hpp

$(TARGET): $(SOURCES) $(HEADERS)
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) -std=c++17 $(LDFLAGS) -o $@ $(SOURCES) $(LDLIBS)
