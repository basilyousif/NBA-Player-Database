#pragma once

#include <array>
#include <cstddef>
#include <string>
#include <string_view>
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

struct SeasonCoverage {
    std::string season;
    std::size_t games;
    std::size_t rows;
};

// The date and season validators return the first year in the input.
int parseGameYear(std::string_view date);
int parseSeasonYear(std::string_view season);
BoxStat parseBoxStat(std::string_view column);
std::string_view boxStatColumn(BoxStat stat);

// Throws std::runtime_error if a file cannot be read or a record is invalid.
std::vector<PlayerGame> loadGameLogs(const std::vector<std::string>& paths);
std::vector<SeasonCoverage> summarizeCoverage(const std::vector<PlayerGame>& games);

} // namespace nbadb
