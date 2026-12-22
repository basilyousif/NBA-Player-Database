#include "PlayerQueries.hpp"

#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>
#include <tuple>
#include <unordered_map>
#include <utility>

namespace nbadb {
namespace {

bool inRange(const std::string& value, const std::optional<std::string>& first,
             const std::optional<std::string>& last)
{
    return (!first || value >= *first) && (!last || value <= *last);
}

std::string_view teamCode(std::string_view code)
{
    return code == "SAN" ? "SAS" : code;
}

bool isLater(const PlayerGame& left, const PlayerGame& right)
{
    return std::tie(left.gameDate, left.gameId) > std::tie(right.gameDate, right.gameId);
}

struct Appearances {
    const PlayerGame* latestGame = nullptr;
    std::size_t games = 0;

    void add(const PlayerGame& game)
    {
        ++games;
        if (!latestGame || isLater(game, *latestGame)) {
            latestGame = &game;
        }
    }
};

struct PlayerTotals {
    Appearances appearances;
    std::array<std::int64_t, static_cast<std::size_t>(BoxStat::count)> values{};
};

std::size_t checkedStatIndex(BoxStat stat)
{
    const auto index = static_cast<std::size_t>(stat);
    if (index >= static_cast<std::size_t>(BoxStat::count)) {
        throw std::invalid_argument("Invalid box-score stat");
    }
    return index;
}

void validateLimits(std::size_t minimumGames, std::optional<std::size_t> limit)
{
    if (minimumGames == 0 || (limit && *limit == 0)) {
        throw std::invalid_argument("Minimum games and result limit must be positive");
    }
}

void addStat(std::int64_t& total, int value)
{
    if ((value > 0 && total > std::numeric_limits<std::int64_t>::max() - value) ||
        (value < 0 && total < std::numeric_limits<std::int64_t>::min() - value)) {
        throw std::overflow_error("Player stat total exceeds the supported range");
    }
    total += value;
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
           (!filters.team || teamCode(game.team) == teamCode(*filters.team)) &&
           (!filters.opponent || teamCode(game.opponent) == teamCode(*filters.opponent)) &&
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
    const auto statIndex = checkedStatIndex(query.stat);
    validateLimits(query.minimumGames, query.limit);
    if (query.minimumValue && !std::isfinite(*query.minimumValue)) {
        throw std::invalid_argument("Minimum value must be finite");
    }

    std::unordered_map<int, PlayerTotals> byPlayer;
    for (const auto& game : games) {
        if (matchesGame(game, query.filters)) {
            auto& totals = byPlayer[game.playerId];
            totals.appearances.add(game);
            addStat(totals.values[statIndex], game.boxScore[statIndex]);
        }
    }

    const bool rankByTotal = query.aggregation == Aggregation::total;
    std::vector<RankedPlayer> rankings;
    rankings.reserve(byPlayer.size());
    for (const auto& [id, totals] : byPlayer) {
        const auto& appearances = totals.appearances;
        if (appearances.games < query.minimumGames) {
            continue;
        }
        const auto total = totals.values[statIndex];
        const auto perGame = static_cast<long double>(total) / appearances.games;
        const auto value = rankByTotal ? static_cast<long double>(total) : perGame;
        if (!query.minimumValue || value >= *query.minimumValue) {
            rankings.push_back({id, appearances.latestGame->playerName, appearances.games, total, perGame});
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

std::vector<const PlayerGame*> findGameLogs(const std::vector<PlayerGame>& games, const GameFilters& filters,
                                           std::optional<std::size_t> last)
{
    validateGameFilters(filters);
    if (last && *last == 0) {
        throw std::invalid_argument("Game-log limit must be positive");
    }

    std::vector<const PlayerGame*> results;
    for (const auto& game : games) {
        if (matchesGame(game, filters)) {
            results.push_back(&game);
        }
    }
    std::sort(results.begin(), results.end(), [](const auto* left, const auto* right) {
        if (left->gameDate == right->gameDate && left->gameId == right->gameId) {
            return left->playerId < right->playerId;
        }
        return isLater(*left, *right);
    });
    if (last && results.size() > *last) {
        results.resize(*last);
    }
    return results;
}

std::vector<ThresholdCount> countThresholdGames(const std::vector<PlayerGame>& games, const ThresholdQuery& query)
{
    validateGameFilters(query.filters);
    validateLimits(query.minimumGames, query.limit);
    const auto statIndex = checkedStatIndex(query.stat);

    struct Counts {
        Appearances appearances;
        std::size_t qualifying = 0;
    };

    std::unordered_map<int, Counts> byPlayer;
    for (const auto& game : games) {
        if (!matchesGame(game, query.filters)) {
            continue;
        }
        auto& count = byPlayer[game.playerId];
        count.appearances.add(game);
        if (game.boxScore[statIndex] >= query.threshold) {
            ++count.qualifying;
        }
    }

    std::vector<ThresholdCount> results;
    results.reserve(byPlayer.size());
    for (const auto& [id, count] : byPlayer) {
        const auto& appearances = count.appearances;
        if (appearances.games >= query.minimumGames) {
            results.push_back({id, appearances.latestGame->playerName, appearances.games, count.qualifying});
        }
    }
    std::sort(results.begin(), results.end(), [](const auto& left, const auto& right) {
        if (left.qualifyingGames != right.qualifyingGames) {
            return left.qualifyingGames > right.qualifyingGames;
        }
        return left.playerId < right.playerId;
    });
    if (query.limit && results.size() > *query.limit) {
        results.resize(*query.limit);
    }
    return results;
}

std::vector<ComparedPlayer> comparePlayers(const std::vector<PlayerGame>& games, const ComparisonQuery& query)
{
    if (query.filters.playerId || query.playerIds.size() < 2 || query.stats.empty()) {
        throw std::invalid_argument("Select at least two players and one stat for comparison");
    }
    return summarizePlayers(games, query);
}

std::vector<ComparedPlayer> summarizePlayers(const std::vector<PlayerGame>& games, const ComparisonQuery& query)
{
    validateGameFilters(query.filters);
    if (query.filters.playerId || query.playerIds.empty() || query.stats.empty()) {
        throw std::invalid_argument("Select players by ID and at least one stat");
    }

    std::vector<std::size_t> indices;
    for (const auto stat : query.stats) {
        const auto index = checkedStatIndex(stat);
        if (std::find(indices.begin(), indices.end(), index) != indices.end()) {
            throw std::invalid_argument("Specify each comparison stat only once");
        }
        indices.push_back(index);
    }

    struct ComparisonTotals {
        const PlayerGame* latestAvailable = nullptr;
        PlayerTotals matching;
    };

    std::unordered_map<int, ComparisonTotals> selected;
    for (const auto id : query.playerIds) {
        if (id <= 0 || !selected.try_emplace(id).second) {
            throw std::invalid_argument("Comparison player IDs must be positive and distinct");
        }
    }
    for (const auto& game : games) {
        const auto found = selected.find(game.playerId);
        if (found == selected.end()) {
            continue;
        }
        auto& player = found->second;
        if (!player.latestAvailable || isLater(game, *player.latestAvailable)) {
            player.latestAvailable = &game;
        }
        if (matchesGame(game, query.filters)) {
            player.matching.appearances.add(game);
            for (const auto index : indices) {
                addStat(player.matching.values[index], game.boxScore[index]);
            }
        }
    }

    std::vector<ComparedPlayer> results;
    results.reserve(selected.size());
    for (const auto id : query.playerIds) {
        const auto& player = selected.at(id);
        if (!player.latestAvailable) {
            throw std::invalid_argument("No imported player has ID " + std::to_string(id));
        }
        const auto& appearances = player.matching.appearances;
        const auto* label = appearances.latestGame ? appearances.latestGame : player.latestAvailable;
        ComparedPlayer row{id, label->playerName, appearances.games, {}};
        for (std::size_t position = 0; position < indices.size(); ++position) {
            const auto total = player.matching.values[indices[position]];
            std::optional<long double> perGame;
            if (row.games != 0) {
                perGame = static_cast<long double>(total) / row.games;
            }
            row.stats.push_back({query.stats[position], total, perGame});
        }
        results.push_back(std::move(row));
    }
    return results;
}

} // namespace nbadb
