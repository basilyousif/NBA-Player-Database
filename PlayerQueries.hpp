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

void validateGameFilters(const GameFilters& filters);
bool matchesGame(const PlayerGame& game, const GameFilters& filters);
std::optional<int> resolvePlayerId(const std::vector<PlayerGame>& games, std::string_view name);
std::vector<RankedPlayer> rankPlayers(const std::vector<PlayerGame>& games, const RankingQuery& query);

} // namespace nbadb
