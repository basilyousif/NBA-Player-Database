#include "PlayerQueries.hpp"

#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>
#include <tuple>
#include <unordered_map>

namespace nbadb {
namespace {

bool inRange(const std::string& value, const std::optional<std::string>& first,
             const std::optional<std::string>& last)
{
    return (!first || value >= *first) && (!last || value <= *last);
}

struct PlayerTotals {
    const PlayerGame* latestGame = nullptr;
    std::size_t games = 0;
    std::int64_t total = 0;
};

void addGame(PlayerTotals& totals, const PlayerGame& game, std::size_t statIndex)
{
    const auto value = game.boxScore[statIndex];
    if ((value > 0 && totals.total > std::numeric_limits<std::int64_t>::max() - value) ||
        (value < 0 && totals.total < std::numeric_limits<std::int64_t>::min() - value)) {
        throw std::overflow_error("Player stat total exceeds the supported range");
    }
    ++totals.games;
    totals.total += value;

    const auto* latest = totals.latestGame;
    if (!latest || std::tie(game.gameDate, game.gameId) > std::tie(latest->gameDate, latest->gameId)) {
        totals.latestGame = &game;
    }
}

} // namespace

void validateGameFilters(const GameFilters& filters)
{
    if (filters.firstSeason) {
        parseSeasonYear(*filters.firstSeason);
    }
    if (filters.lastSeason) {
        parseSeasonYear(*filters.lastSeason);
    }
    if (filters.firstDate) {
        parseGameYear(*filters.firstDate);
    }
    if (filters.lastDate) {
        parseGameYear(*filters.lastDate);
    }
    if (filters.firstSeason && filters.lastSeason && *filters.firstSeason > *filters.lastSeason) {
        throw std::invalid_argument("First season must be on or before the last season");
    }
    if (filters.firstDate && filters.lastDate && *filters.firstDate > *filters.lastDate) {
        throw std::invalid_argument("First date must be on or before the last date");
    }
    if (filters.playerId && *filters.playerId <= 0) {
        throw std::invalid_argument("Player ID must be positive");
    }
    if ((filters.team && filters.team->empty()) || (filters.opponent && filters.opponent->empty())) {
        throw std::invalid_argument("Team and opponent filters cannot be empty");
    }
}

bool matchesGame(const PlayerGame& game, const GameFilters& filters)
{
    return inRange(game.season, filters.firstSeason, filters.lastSeason) &&
           inRange(game.gameDate, filters.firstDate, filters.lastDate) &&
           (!filters.playerId || game.playerId == *filters.playerId) &&
           (!filters.team || game.team == *filters.team) &&
           (!filters.opponent || game.opponent == *filters.opponent) &&
           (!filters.home || game.home == *filters.home);
}

std::optional<int> resolvePlayerId(const std::vector<PlayerGame>& games, std::string_view name)
{
    std::optional<int> id;
    for (const auto& game : games) {
        if (game.playerName != name) {
            continue;
        }
        if (id && *id != game.playerId) {
            throw std::invalid_argument("More than one player matches that name. Use --player-id.");
        }
        id = game.playerId;
    }
    return id;
}

std::vector<RankedPlayer> rankPlayers(const std::vector<PlayerGame>& games, const RankingQuery& query)
{
    validateGameFilters(query.filters);
    const auto statIndex = static_cast<std::size_t>(query.stat);
    if (statIndex >= static_cast<std::size_t>(BoxStat::count)) {
        throw std::invalid_argument("Invalid box-score stat");
    }
    if (query.minimumGames == 0 || (query.limit && *query.limit == 0)) {
        throw std::invalid_argument("Minimum games and result limit must be positive");
    }
    if (query.minimumValue && !std::isfinite(*query.minimumValue)) {
        throw std::invalid_argument("Minimum value must be finite");
    }

    std::unordered_map<int, PlayerTotals> byPlayer;
    for (const auto& game : games) {
        if (matchesGame(game, query.filters)) {
            addGame(byPlayer[game.playerId], game, statIndex);
        }
    }

    const bool rankByTotal = query.aggregation == Aggregation::total;
    std::vector<RankedPlayer> rankings;
    rankings.reserve(byPlayer.size());
    for (const auto& [id, totals] : byPlayer) {
        if (totals.games < query.minimumGames) {
            continue;
        }
        const auto perGame = static_cast<long double>(totals.total) / totals.games;
        const auto value = rankByTotal ? static_cast<long double>(totals.total) : perGame;
        if (!query.minimumValue || value >= *query.minimumValue) {
            rankings.push_back({id, totals.latestGame->playerName, totals.games, totals.total, perGame});
        }
    }

    std::sort(rankings.begin(), rankings.end(), [rankByTotal](const auto& left, const auto& right) {
        if (rankByTotal && left.total != right.total) {
            return left.total > right.total;
        }
        if (!rankByTotal && left.perGame != right.perGame) {
            return left.perGame > right.perGame;
        }
        return left.playerId < right.playerId;
    });
    if (query.limit && rankings.size() > *query.limit) {
        rankings.resize(*query.limit);
    }
    return rankings;
}

} // namespace nbadb
