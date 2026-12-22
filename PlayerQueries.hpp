#pragma once

#include "GameLogs.hpp"

#include <cstdint>
#include <optional>

namespace nbadb {

struct GameFilters {
    std::optional<std::string> firstSeason;
    std::optional<std::string> lastSeason;
    std::optional<std::string> firstDate;
    std::optional<std::string> lastDate;
    std::optional<int> playerId;
    std::optional<std::string> team;
    std::optional<std::string> opponent;
    std::optional<bool> home;
};

enum class Aggregation { total, perGame };

struct RankingQuery {
    GameFilters filters;
    BoxStat stat = BoxStat::points;
    Aggregation aggregation = Aggregation::perGame;
    std::size_t minimumGames = 1;
    std::optional<long double> minimumValue;
    std::optional<std::size_t> limit;
};

struct RankedPlayer {
    int playerId;
    std::string playerName;
    std::size_t games;
    std::int64_t total;
    long double perGame;
};

struct ThresholdQuery {
    GameFilters filters;
    BoxStat stat = BoxStat::points;
    int threshold = 0;
    std::size_t minimumGames = 1;
    std::optional<std::size_t> limit;
};

struct ThresholdCount {
    int playerId;
    std::string playerName;
    std::size_t games;
    std::size_t qualifyingGames;
};

struct ComparisonQuery {
    GameFilters filters;
    std::vector<int> playerIds;
    std::vector<BoxStat> stats;
};

struct ComparedStat {
    BoxStat stat;
    std::int64_t total;
    std::optional<long double> perGame;
};

struct ComparedPlayer {
    int playerId;
    std::string playerName;
    std::size_t games;
    std::vector<ComparedStat> stats;
};

void validateGameFilters(const GameFilters& filters);
bool matchesGame(const PlayerGame& game, const GameFilters& filters);
std::optional<int> resolvePlayerId(const std::vector<PlayerGame>& games, std::string_view name);
std::vector<RankedPlayer> rankPlayers(const std::vector<PlayerGame>& games, const RankingQuery& query);

// The returned rows refer to the input vector and are ordered newest first.
std::vector<const PlayerGame*> findGameLogs(const std::vector<PlayerGame>& games, const GameFilters& filters,
                                           std::optional<std::size_t> last);
std::vector<ThresholdCount> countThresholdGames(const std::vector<PlayerGame>& games, const ThresholdQuery& query);
std::vector<ComparedPlayer> comparePlayers(const std::vector<PlayerGame>& games, const ComparisonQuery& query);
std::vector<ComparedPlayer> summarizePlayers(const std::vector<PlayerGame>& games, const ComparisonQuery& query);

} // namespace nbadb
