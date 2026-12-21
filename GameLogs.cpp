#include "GameLogs.hpp"

#include <algorithm>
#include <charconv>
#include <cmath>
#include <fstream>
#include <locale>
#include <map>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string_view>
#include <utility>

namespace nbadb {
namespace {

enum Column : std::size_t {
    gameId, gameDate, season, playerId, playerName, team, opponent, home, minutes, firstStat,
};

constexpr std::array<std::string_view, firstStat + static_cast<std::size_t>(BoxStat::count)> columns{
    "game_id", "game_date", "season", "player_id", "player_name", "team", "opponent", "home", "minutes",
    "pts", "reb", "ast", "fgm", "fga", "fg3m", "fg3a", "ftm", "fta", "oreb", "dreb", "stl", "blk",
    "tov", "pf", "plus_minus",
};

std::vector<std::string> splitCsvRecord(std::string_view record)
{
    std::vector<std::string> fields;
    for (std::size_t position = 0;; ++position) {
        std::string field;
        if (position < record.size() && record[position] == '"') {
            ++position;
            bool closed = false;
            while (position < record.size()) {
                const char character = record[position++];
                if (character != '"') {
                    field += character;
                } else if (position < record.size() && record[position] == '"') {
                    field += '"';
                    ++position;
                } else {
                    closed = true;
                    break;
                }
            }
            if (!closed || (position < record.size() && record[position] != ',')) {
                throw std::runtime_error("Invalid quoted CSV field");
            }
        } else {
            const auto comma = record.find(',', position);
            const auto end = comma == std::string_view::npos ? record.size() : comma;
            const auto value = record.substr(position, end - position);
            if (value.find('"') != std::string_view::npos) {
                throw std::runtime_error("Quote in an unquoted CSV field");
            }
            field = value;
            position = end;
        }
        fields.push_back(std::move(field));
        if (position == record.size()) {
            return fields;
        }
    }
}

bool isAsciiDigit(char value)
{
    return value >= '0' && value <= '9';
}

int parseInteger(std::string_view text, std::string_view column)
{
    int value = 0;
    const auto end = text.data() + text.size();
    const auto result = std::from_chars(text.data(), end, value);
    if (result.ec != std::errc{} || result.ptr != end) {
        throw std::runtime_error("Invalid integer for " + std::string(column));
    }
    return value;
}

} // namespace

int parseGameYear(std::string_view date)
{
    if (date.size() != 10 || date[4] != '-' || date[7] != '-' ||
        !std::all_of(date.begin(), date.begin() + 4, isAsciiDigit) ||
        !std::all_of(date.begin() + 5, date.begin() + 7, isAsciiDigit) ||
        !std::all_of(date.begin() + 8, date.end(), isAsciiDigit)) {
        throw std::runtime_error("Expected game_date in YYYY-MM-DD format");
    }
    const int year = parseInteger(date.substr(0, 4), "game_date");
    const int month = parseInteger(date.substr(5, 2), "game_date");
    const int day = parseInteger(date.substr(8, 2), "game_date");
    constexpr std::array<int, 12> monthLengths{31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
    if (year == 0 || month < 1 || month > static_cast<int>(monthLengths.size()) || day < 1) {
        throw std::runtime_error("Invalid calendar date in game_date");
    }
    const bool leapYear = year % 4 == 0 && (year % 100 != 0 || year % 400 == 0);
    const int days = monthLengths[month - 1] + (month == 2 && leapYear ? 1 : 0);
    if (day > days) {
        throw std::runtime_error("Invalid calendar date in game_date");
    }
    return year;
}

int parseSeasonYear(std::string_view value)
{
    if (value.size() != 7 || value[4] != '-' ||
        !std::all_of(value.begin(), value.begin() + 4, isAsciiDigit) ||
        !std::all_of(value.begin() + 5, value.end(), isAsciiDigit)) {
        throw std::runtime_error("Expected season in YYYY-YY format");
    }
    const int start = parseInteger(value.substr(0, 4), "season");
    const int end = parseInteger(value.substr(5, 2), "season");
    if (start == 0 || end != (start + 1) % 100) {
        throw std::runtime_error("Season does not span consecutive years");
    }
    return start;
}

BoxStat parseBoxStat(std::string_view column)
{
    const auto first = columns.begin() + firstStat;
    const auto match = std::find(first, columns.end(), column);
    if (match == columns.end()) {
        throw std::invalid_argument("Unknown box-score stat: " + std::string(column));
    }
    return static_cast<BoxStat>(match - first);
}

std::string_view boxStatColumn(BoxStat stat)
{
    const auto index = static_cast<std::size_t>(stat);
    if (index >= static_cast<std::size_t>(BoxStat::count)) {
        throw std::invalid_argument("Invalid box-score stat");
    }
    return columns[firstStat + index];
}

namespace {

double parseMinutes(const std::string& text)
{
    std::istringstream input(text);
    input.imbue(std::locale::classic());
    double value = 0;
    if (!(input >> std::noskipws >> value) || !input.eof() || !std::isfinite(value) || value < 0) {
        throw std::runtime_error("Invalid minutes");
    }
    return value;
}

PlayerGame parseGame(std::vector<std::string> fields)
{
    if (fields.size() != columns.size()) {
        throw std::runtime_error("Expected " + std::to_string(columns.size()) + " game-log columns");
    }
    if (fields[gameId].size() != 10 || !std::all_of(fields[gameId].begin(), fields[gameId].end(), isAsciiDigit)) {
        throw std::runtime_error("Expected a 10-digit game_id");
    }
    const int seasonYear = parseSeasonYear(fields[season]);
    const int gameYear = parseGameYear(fields[gameDate]);
    if (gameYear != seasonYear && gameYear != seasonYear + 1) {
        throw std::runtime_error("game_date is outside the season years");
    }
    const int id = parseInteger(fields[playerId], "player_id");
    if (id <= 0 || fields[playerName].empty() || fields[team].empty() || fields[opponent].empty()) {
        throw std::runtime_error("Expected a positive player_id, player name, team, and opponent");
    }
    if (fields[home] != "0" && fields[home] != "1") {
        throw std::runtime_error("Expected home to be 0 or 1");
    }

    PlayerGame game{std::move(fields[gameId]), std::move(fields[gameDate]), std::move(fields[season]),
                    id, std::move(fields[playerName]), std::move(fields[team]), std::move(fields[opponent]),
                    fields[home] == "1", parseMinutes(fields[minutes]), {}};
    for (std::size_t index = 0; index < game.boxScore.size(); ++index) {
        const auto column = columns[firstStat + index];
        const int value = parseInteger(fields[firstStat + index], column);
        if (value < 0 && index != static_cast<std::size_t>(BoxStat::plusMinus)) {
            throw std::runtime_error("Negative box-score value for " + std::string(column));
        }
        game.boxScore[index] = value;
    }
    return game;
}

} // namespace

std::vector<PlayerGame> loadGameLogs(const std::vector<std::string>& paths)
{
    std::vector<PlayerGame> games;
    std::set<std::pair<int, std::string>> appearances;
    for (const auto& path : paths) {
        std::ifstream input(path);
        if (!input) {
            throw std::runtime_error("Could not open game logs: " + path);
        }

        std::size_t lineNumber = 0;
        std::string record;
        while (std::getline(input, record)) {
            ++lineNumber;
            if (!record.empty() && record.back() == '\r') {
                record.pop_back();
            }
            try {
                if (lineNumber == 1) {
                    if (record.compare(0, 3, "\xEF\xBB\xBF") == 0) {
                        record.erase(0, 3);
                    }
                    const auto header = splitCsvRecord(record);
                    if (!std::equal(header.begin(), header.end(), columns.begin(), columns.end())) {
                        throw std::runtime_error("Invalid game-log header. See the CSV format in README.md.");
                    }
                } else if (!record.empty()) {
                    auto game = parseGame(splitCsvRecord(record));
                    if (!appearances.emplace(game.playerId, game.gameId).second) {
                        throw std::runtime_error("Duplicate player-game record for player " +
                                                 std::to_string(game.playerId) + " and game " + game.gameId);
                    }
                    games.push_back(std::move(game));
                }
            } catch (const std::runtime_error& error) {
                throw std::runtime_error(path + ":" + std::to_string(lineNumber) + ": " + error.what());
            }
        }
        if (input.bad() || !input.eof()) {
            throw std::runtime_error("Could not finish reading game logs: " + path);
        }
        if (lineNumber == 0) {
            throw std::runtime_error(path + ":1: Missing game-log header");
        }
    }
    return games;
}

std::vector<SeasonCoverage> summarizeCoverage(const std::vector<PlayerGame>& games)
{
    struct Counts {
        std::set<std::string_view> gameIds;
        std::size_t rows = 0;
    };

    std::map<std::string_view, Counts> bySeason;
    for (const auto& game : games) {
        auto& counts = bySeason[game.season];
        counts.gameIds.insert(game.gameId);
        ++counts.rows;
    }

    std::vector<SeasonCoverage> coverage;
    coverage.reserve(bySeason.size());
    for (const auto& [season, counts] : bySeason) {
        coverage.push_back({std::string(season), counts.gameIds.size(), counts.rows});
    }
    return coverage;
}

} // namespace nbadb
