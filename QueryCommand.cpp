#include "QueryCommand.hpp"

#include "PlayerQueries.hpp"

#include <algorithm>
#include <charconv>
#include <cmath>
#include <cstdlib>
#include <iomanip>
#include <iostream>
#include <locale>
#include <map>
#include <sstream>
#include <stdexcept>
#include <variant>

namespace nbadb {
namespace {

using Options = std::map<std::string_view, std::string_view>;
using PlayerSelector = std::variant<int, std::string_view>;

struct QueryArguments {
    std::vector<std::string> paths;
    std::vector<PlayerSelector> players;
    std::vector<BoxStat> stats;
    GameFilters filters;
    Options options;
};

template <typename Integer>
Integer parseInteger(std::string_view text, const char* option, bool positive = true)
{
    Integer value{};
    const auto end = text.data() + text.size();
    const auto result = std::from_chars(text.data(), end, value);
    if (result.ec != std::errc{} || result.ptr != end || (positive && value <= 0)) {
        throw std::invalid_argument(std::string(option) +
                                    (positive ? " requires a positive integer" : " requires an integer"));
    }
    return value;
}

long double parseMinimum(const std::string& text)
{
    std::istringstream input(text);
    input.imbue(std::locale::classic());
    long double value{};
    if (!(input >> std::noskipws >> value) || !input.eof() || !std::isfinite(value)) {
        throw std::invalid_argument("--min-value requires a finite number");
    }
    return value;
}

std::optional<std::string> take(Options& options, std::string_view option)
{
    const auto found = options.find(option);
    if (found == options.end()) {
        return std::nullopt;
    }
    std::string value(found->second);
    options.erase(found);
    return value;
}

std::optional<std::size_t> takeLimit(Options& options, const char* option)
{
    const auto value = take(options, option);
    if (value) {
        return parseInteger<std::size_t>(*value, option);
    }
    return std::nullopt;
}

void rejectUnknownOptions(const Options& options)
{
    if (!options.empty()) {
        throw std::invalid_argument("Unknown option: " + std::string(options.begin()->first));
    }
}

QueryArguments parseArguments(QueryMode mode, int argc, char* const argv[])
{
    QueryArguments args;
    for (int index = 0; index < argc; ++index) {
        const std::string_view argument(argv[index]);
        if (argument.substr(0, 2) != "--") {
            args.paths.emplace_back(argument);
            continue;
        }
        if (++index == argc || std::string_view(argv[index]).substr(0, 2) == "--") {
            throw std::invalid_argument("Missing value for " + std::string(argument));
        }
        const std::string_view value(argv[index]);
        if (argument == "--player" || argument == "--player-id") {
            if (mode != QueryMode::comparison && !args.players.empty()) {
                throw std::invalid_argument("Use a single --player or --player-id");
            }
            if (argument == "--player") {
                args.players.emplace_back(value);
            } else {
                args.players.emplace_back(parseInteger<int>(value, "--player-id"));
            }
        } else if (argument == "--stat") {
            const auto stat = parseBoxStat(value);
            const bool singleStat = mode == QueryMode::ranking || mode == QueryMode::thresholdCount;
            if ((singleStat && !args.stats.empty()) ||
                std::find(args.stats.begin(), args.stats.end(), stat) != args.stats.end()) {
                throw std::invalid_argument("Repeated option: --stat");
            }
            args.stats.push_back(stat);
        } else if (!args.options.emplace(argument, value).second) {
            throw std::invalid_argument("Repeated option: " + std::string(argument));
        }
    }
    if (args.paths.empty()) {
        throw std::invalid_argument("Supply at least one game-log CSV path");
    }
    if (args.stats.empty()) {
        args.stats.push_back(BoxStat::points);
        if (mode == QueryMode::gameLog || mode == QueryMode::comparison || mode == QueryMode::playerSummary) {
            args.stats.push_back(BoxStat::rebounds);
            args.stats.push_back(BoxStat::assists);
        }
    }

    auto& filters = args.filters;
    filters.firstSeason = take(args.options, "--from-season");
    filters.lastSeason = take(args.options, "--to-season");
    filters.firstDate = take(args.options, "--from-date");
    filters.lastDate = take(args.options, "--to-date");
    filters.team = take(args.options, "--team");
    filters.opponent = take(args.options, "--opponent");
    if (const auto season = take(args.options, "--season")) {
        if (filters.firstSeason || filters.lastSeason) {
            throw std::invalid_argument("Use --season or a season range");
        }
        filters.firstSeason = filters.lastSeason = season;
    }
    if (const auto venue = take(args.options, "--venue")) {
        if (*venue != "home" && *venue != "away") {
            throw std::invalid_argument("--venue requires home or away");
        }
        filters.home = *venue == "home";
    }
    return args;
}

int resolve(const PlayerSelector& selector, const std::vector<PlayerGame>& games)
{
    if (const auto* id = std::get_if<int>(&selector)) {
        return *id;
    }
    const auto name = std::get<std::string_view>(selector);
    const auto id = resolvePlayerId(games, name);
    if (!id) {
        throw std::invalid_argument("No imported player matches: " + std::string(name));
    }
    return *id;
}

bool reportCoverage(const std::vector<PlayerGame>& games, const GameFilters& filters)
{
    bool reportedSeason = false;
    for (const auto& coverage : summarizeCoverage(games)) {
        if ((filters.firstSeason && coverage.season < *filters.firstSeason) ||
            (filters.lastSeason && coverage.season > *filters.lastSeason)) {
            continue;
        }
        std::clog << coverage.season << " input coverage: " << coverage.games << " games";
        if (coverage.season >= "2021-22" && coverage.season <= "2025-26" && coverage.games != 1230) {
            std::clog << " (a complete regular season has 1230 games)";
        }
        std::clog << '\n';
        reportedSeason = true;
    }
    if (!reportedSeason) {
        std::clog << "No imported games in the requested season range.\n";
    }
    return reportedSeason;
}

void writeField(std::string_view value)
{
    if (value.find_first_of("\t\"") == std::string_view::npos) {
        std::cout << value;
        return;
    }

    std::cout << '"';
    for (const auto character : value) {
        if (character == '"') {
            std::cout << '"';
        }
        std::cout << character;
    }
    std::cout << '"';
}

void writeRankings(const std::vector<RankedPlayer>& rankings, const RankingQuery& query)
{
    const auto stat = boxStatColumn(query.stat);
    std::cout << "rank\tplayer_id\tplayer\tgames\ttotal_" << stat << '\t' << stat << "_per_game\n";
    for (std::size_t index = 0; index < rankings.size(); ++index) {
        const auto& player = rankings[index];
        std::cout << index + 1 << '\t' << player.playerId << '\t';
        writeField(player.playerName);
        std::cout << '\t' << player.games
                  << '\t' << player.total << '\t' << std::fixed << std::setprecision(1) << player.perGame << '\n';
    }
}

void showRankings(QueryArguments& args, const std::vector<PlayerGame>& games)
{
    RankingQuery query;
    query.filters = args.filters;
    query.stat = args.stats.front();
    if (const auto aggregation = take(args.options, "--aggregation")) {
        if (*aggregation != "total" && *aggregation != "per-game") {
            throw std::invalid_argument("--aggregation requires total or per-game");
        }
        query.aggregation = *aggregation == "total" ? Aggregation::total : Aggregation::perGame;
    }
    query.minimumGames = takeLimit(args.options, "--min-games").value_or(1);
    query.limit = takeLimit(args.options, "--limit");
    if (const auto minimum = take(args.options, "--min-value")) {
        query.minimumValue = parseMinimum(*minimum);
    }
    rejectUnknownOptions(args.options);

    const auto rankings = rankPlayers(games, query);
    const bool hasCoverage = reportCoverage(games, args.filters);
    writeRankings(rankings, query);
    if (hasCoverage && rankings.empty()) {
        std::clog << "No players meet the ranking filters.\n";
    }
}

void showGameLog(QueryArguments& args, const std::vector<PlayerGame>& games)
{
    if (!args.filters.playerId) {
        throw std::invalid_argument("Choose a player with --player or --player-id");
    }
    const auto last = takeLimit(args.options, "--last");
    rejectUnknownOptions(args.options);
    const auto logs = findGameLogs(games, args.filters, last);
    const bool hasCoverage = reportCoverage(games, args.filters);

    std::cout << "game_date\tseason\tgame_id\tplayer_id\tplayer\tteam\topponent\tvenue\tminutes";
    for (const auto stat : args.stats) {
        std::cout << '\t' << boxStatColumn(stat);
    }
    std::cout << '\n';
    for (const auto* game : logs) {
        std::cout << game->gameDate << '\t' << game->season << '\t' << game->gameId << '\t' << game->playerId << '\t';
        writeField(game->playerName);
        std::cout << '\t';
        writeField(game->team);
        std::cout << '\t';
        writeField(game->opponent);
        std::cout << '\t' << (game->home ? "home" : "away") << '\t'
                  << std::fixed << std::setprecision(2) << game->minutes;
        for (const auto stat : args.stats) {
            std::cout << '\t' << game->boxScore[static_cast<std::size_t>(stat)];
        }
        std::cout << '\n';
    }
    if (hasCoverage && logs.empty()) {
        std::clog << "No player appearances match the game-log filters.\n";
    }
}

void showThresholdCounts(QueryArguments& args, const std::vector<PlayerGame>& games)
{
    const auto threshold = take(args.options, "--at-least");
    if (!threshold) {
        throw std::invalid_argument("Use --at-least to set an inclusive game threshold");
    }
    ThresholdQuery query;
    query.filters = args.filters;
    query.stat = args.stats.front();
    query.threshold = parseInteger<int>(*threshold, "--at-least", false);
    query.minimumGames = takeLimit(args.options, "--min-games").value_or(1);
    query.limit = takeLimit(args.options, "--limit");
    rejectUnknownOptions(args.options);
    const auto counts = countThresholdGames(games, query);
    const bool hasCoverage = reportCoverage(games, args.filters);

    std::cout << "rank\tplayer_id\tplayer\tgames\tqualifying_games\n";
    for (std::size_t index = 0; index < counts.size(); ++index) {
        const auto& player = counts[index];
        std::cout << index + 1 << '\t' << player.playerId << '\t';
        writeField(player.playerName);
        std::cout << '\t' << player.games << '\t' << player.qualifyingGames << '\n';
    }
    if (hasCoverage && counts.empty()) {
        std::clog << "No players meet the threshold query's game filters.\n";
    }
}

void showPlayerStats(QueryMode mode, QueryArguments& args, const std::vector<PlayerGame>& games)
{
    rejectUnknownOptions(args.options);
    ComparisonQuery query;
    query.filters = args.filters;
    query.stats = args.stats;
    for (const auto& selector : args.players) {
        query.playerIds.push_back(resolve(selector, games));
    }
    if (mode == QueryMode::playerSummary && query.playerIds.size() != 1) {
        throw std::invalid_argument("Choose one player for a summary");
    }
    const auto comparison = mode == QueryMode::playerSummary ? summarizePlayers(games, query) : comparePlayers(games, query);
    reportCoverage(games, args.filters);

    std::cout << "metric";
    for (const auto& player : comparison) {
        std::cout << '\t';
        writeField(player.playerName);
    }
    std::cout << "\nplayer_id";
    for (const auto& player : comparison) {
        std::cout << '\t' << player.playerId;
    }
    std::cout << "\ngames";
    for (const auto& player : comparison) {
        std::cout << '\t' << player.games;
    }
    std::cout << '\n';
    for (std::size_t index = 0; index < comparison.front().stats.size(); ++index) {
        const auto stat = boxStatColumn(comparison.front().stats[index].stat);
        std::cout << "total_" << stat;
        for (const auto& player : comparison) {
            std::cout << '\t' << player.stats[index].total;
        }
        std::cout << '\n' << stat << "_per_game";
        for (const auto& player : comparison) {
            std::cout << '\t';
            if (const auto average = player.stats[index].perGame) {
                std::cout << std::fixed << std::setprecision(1) << *average;
            } else {
                std::cout << "N/A";
            }
        }
        std::cout << '\n';
    }
}

} // namespace

int runQueryCommand(QueryMode mode, int argc, char* const argv[])
{
    try {
        auto args = parseArguments(mode, argc, argv);
        const auto games = loadGameLogs(args.paths);
        if (mode != QueryMode::comparison && mode != QueryMode::playerSummary && !args.players.empty()) {
            args.filters.playerId = resolve(args.players.front(), games);
        }
        switch (mode) {
        case QueryMode::ranking:
            showRankings(args, games);
            break;
        case QueryMode::gameLog:
            showGameLog(args, games);
            break;
        case QueryMode::thresholdCount:
            showThresholdCounts(args, games);
            break;
        case QueryMode::comparison:
        case QueryMode::playerSummary:
            showPlayerStats(mode, args, games);
            break;
        }
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return EXIT_FAILURE;
    }
    return EXIT_SUCCESS;
}

} // namespace nbadb
