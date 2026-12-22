#pragma once

namespace nbadb {

enum class QueryMode { ranking, gameLog, thresholdCount, comparison, playerSummary };

int runQueryCommand(QueryMode mode, int argc, char* const argv[]);

} // namespace nbadb
