#pragma once

#include <array>
#include <cstddef>
#include <string>
#include <vector>

namespace nbadb {

enum class BoxStat {
    points,
    rebounds,
    assists,
    fieldGoalsMade,
    fieldGoalsAttempted,
    threePointersMade,
    threePointersAttempted,
    freeThrowsMade,
    freeThrowsAttempted,
    offensiveRebounds,
    defensiveRebounds,
    steals,
    blocks,
    turnovers,
    personalFouls,
    plusMinus,
    count,
};

struct PlayerGame {
    std::string gameId;
    std::string gameDate;
    std::string season;
    int playerId;
    std::string playerName;
    std::string team;
    std::string opponent;
    bool home;
    double minutes;
    std::array<int, static_cast<std::size_t>(BoxStat::count)> boxScore;
};

// Throws std::runtime_error if a file cannot be read or a record is invalid.
std::vector<PlayerGame> loadGameLogs(const std::vector<std::string>& paths);

} // namespace nbadb
