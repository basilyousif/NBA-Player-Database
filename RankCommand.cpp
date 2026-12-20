#include "RankCommand.hpp"

#include "PlayerQueries.hpp"

#include <charconv>
#include <cmath>
#include <cstdlib>
#include <iomanip>
#include <iostream>
#include <locale>
#include <map>
#include <sstream>
#include <stdexcept>

namespace nbadb {
namespace {

struct RankArguments {
    std::vector<std::string> paths;
    RankingQuery query;
    std::optional<std::string> playerName;
};

template <typename Integer>
Integer positiveInteger(std::string_view text, const char* option)
{
    Integer value{};
    const auto end = text.data() + text.size();
    const auto result = std::from_chars(text.data(), end, value);
    if (result.ec != std::errc{} || result.ptr != end || value <= 0) {
        throw std::invalid_argument(std::string(option) + " requires a positive integer");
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

RankArguments parseArguments(int argc, char* const argv[])
{
    RankArguments args;
    std::map<std::string_view, std::string_view> options;
    for (int index = 0; index < argc; ++index) {
        const std::string_view argument(argv[index]);
        if (argument.substr(0, 2) != "--") {
            args.paths.emplace_back(argument);
            continue;
        }
        if (++index == argc || std::string_view(argv[index]).substr(0, 2) == "--") {
            throw std::invalid_argument("Missing value for " + std::string(argument));
        }
        if (!options.emplace(argument, argv[index]).second) {
            throw std::invalid_argument("Repeated option: " + std::string(argument));
        }
    }
    if (args.paths.empty()) {
        throw std::invalid_argument("Usage: NBADatabase --rank-players <csv-file> [<csv-file> ...] [options]");
    }

    const auto take = [&options](std::string_view option) -> std::optional<std::string> {
        const auto found = options.find(option);
        if (found == options.end()) {
            return std::nullopt;
        }
        std::string value(found->second);
        options.erase(found);
        return value;
    };

    auto& query = args.query;
    auto& filters = query.filters;
    filters.firstSeason = take("--from-season");
    filters.lastSeason = take("--to-season");
    filters.firstDate = take("--from-date");
    filters.lastDate = take("--to-date");
    filters.team = take("--team");
    filters.opponent = take("--opponent");
    args.playerName = take("--player");
    if (const auto season = take("--season")) {
        if (filters.firstSeason || filters.lastSeason) {
            throw std::invalid_argument("Use --season or a season range");
        }
        filters.firstSeason = filters.lastSeason = season;
    }
    if (const auto id = take("--player-id")) {
        if (args.playerName) {
            throw std::invalid_argument("Use --player or --player-id");
        }
        filters.playerId = positiveInteger<int>(*id, "--player-id");
    }
    if (const auto venue = take("--venue")) {
        if (*venue != "home" && *venue != "away") {
            throw std::invalid_argument("--venue requires home or away");
        }
        filters.home = *venue == "home";
    }
    if (const auto stat = take("--stat")) {
        query.stat = parseBoxStat(*stat);
    }
    if (const auto aggregation = take("--aggregation")) {
        if (*aggregation != "total" && *aggregation != "per-game") {
            throw std::invalid_argument("--aggregation requires total or per-game");
        }
        query.aggregation = *aggregation == "total" ? Aggregation::total : Aggregation::perGame;
    }
    if (const auto minimum = take("--min-games")) {
        query.minimumGames = positiveInteger<std::size_t>(*minimum, "--min-games");
    }
    if (const auto minimum = take("--min-value")) {
        query.minimumValue = parseMinimum(*minimum);
    }
    if (const auto limit = take("--limit")) {
        query.limit = positiveInteger<std::size_t>(*limit, "--limit");
    }
    if (!options.empty()) {
        throw std::invalid_argument("Unknown option: " + std::string(options.begin()->first));
    }
    return args;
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

void writePlayerName(std::string_view name)
{
    if (name.find_first_of("\t\"") == std::string_view::npos) {
        std::cout << name;
        return;
    }

    std::cout << '"';
    for (const auto character : name) {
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
        writePlayerName(player.playerName);
        std::cout << '\t' << player.games
                  << '\t' << player.total << '\t' << std::fixed << std::setprecision(1) << player.perGame << '\n';
    }
}

} // namespace

int runRankCommand(int argc, char* const argv[])
{
    try {
        auto args = parseArguments(argc, argv);
        const auto games = loadGameLogs(args.paths);
        if (args.playerName) {
            const auto id = resolvePlayerId(games, *args.playerName);
            if (!id) {
                throw std::invalid_argument("No imported player matches: " + *args.playerName);
            }
            args.query.filters.playerId = id;
        }
        const auto rankings = rankPlayers(games, args.query);
        const bool hasCoverage = reportCoverage(games, args.query.filters);
        writeRankings(rankings, args.query);
        if (hasCoverage && rankings.empty()) {
            std::clog << "No players meet the ranking filters.\n";
        }
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return EXIT_FAILURE;
    }
    return EXIT_SUCCESS;
}

} // namespace nbadb
