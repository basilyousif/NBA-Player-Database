#include "GameLogs.hpp"
#include "QueryCommand.hpp"

#include <algorithm>
#include <array>
#include <cctype>
#include <cstdlib>
#include <ctime>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace {

struct Player {
    std::string name;
    float height;
    float weight;
    char position;
    int jerseyNumber;
    std::string team;
};

using PlayerFields = std::array<std::string, 6>;
constexpr std::size_t bucketCount = 30;
using PlayerTable = std::array<std::vector<Player>, bucketCount>;

enum class MenuChoice {
    showTable = 1,
    showByName,
    showByLetter,
    add,
    remove,
    count,
    quit,
};

std::size_t bucketIndex(std::string_view name)
{
    std::size_t sum = 0;
    for (unsigned char character : name) {
        sum += character;
    }
    return sum % bucketCount;
}

void addPlayer(PlayerTable& table, Player player)
{
    const auto index = bucketIndex(player.name);
#if defined(PRINTINSERT) && PRINTINSERT
    std::cout << "\nInserting " << player.name << " at index " << index << '\n';
#endif
    table[index].push_back(std::move(player));
}

template <typename Value>
std::optional<Value> parseValue(const std::string& text)
{
    std::istringstream input(text);
    Value value{};
    if (!(input >> value)) {
        return std::nullopt;
    }
    input >> std::ws;
    return input.eof() ? std::optional<Value>{value} : std::nullopt;
}

std::optional<Player> parsePlayer(PlayerFields fields)
{
    auto& [name, heightText, weightText, position, jerseyText, team] = fields;
    const auto height = parseValue<float>(heightText);
    const auto weight = parseValue<float>(weightText);
    const auto jersey = parseValue<int>(jerseyText);
    if (name.empty() || !height || !weight || position.empty() || !jersey || team.empty()) {
        return std::nullopt;
    }
    return Player{std::move(name), *height, *weight, position.front(), *jersey, std::move(team)};
}

std::optional<Player> parseRecord(const std::string& record)
{
    std::istringstream input(record);
    PlayerFields fields;
    for (auto& field : fields) {
        if (!std::getline(input, field, '|')) {
            return std::nullopt;
        }
    }
    if (!input.eof()) {
        return std::nullopt;
    }
    return parsePlayer(std::move(fields));
}

bool readLine(std::istream& input, std::string& line)
{
    if (!std::getline(input, line)) {
        return false;
    }
    if (!line.empty() && line.back() == '\r') {
        line.pop_back();
    }
    return true;
}

bool loadPlayers(PlayerTable& table, const char* path)
{
    std::ifstream input(path);
    if (!input) {
        std::cerr << "Could not open player file: " << path << '\n';
        return false;
    }

    std::string record;
    std::size_t lineNumber = 0;
    while (readLine(input, record)) {
        ++lineNumber;
        if (record.empty()) {
            continue;
        }
        auto player = parseRecord(record);
        if (!player) {
            std::cerr << "Invalid player record in " << path << " at line " << lineNumber << '\n';
            return false;
        }
        addPlayer(table, std::move(*player));
    }
    if (input.bad() || !input.eof()) {
        std::cerr << "Could not finish reading player file: " << path << '\n';
        return false;
    }
    return true;
}

int upperCase(char character)
{
    return std::toupper(static_cast<unsigned char>(character));
}

void showTable(const PlayerTable& table)
{
    for (std::size_t index = 0; index < table.size(); ++index) {
        std::cout << "\nHashTable[" << index << "]-";
        for (const auto& player : table[index]) {
            std::cout << player.name << '|';
        }
    }
}

void showByName(const PlayerTable& table, const std::string& name)
{
#if defined(TIMING) && TIMING
    const auto start = std::clock();
#endif
    const auto& bucket = table[bucketIndex(name)];
    const auto player = std::find_if(bucket.begin(), bucket.end(), [&name](const Player& entry) {
        return entry.name == name;
    });
    if (player == bucket.end()) {
        std::cout << "\n\nNBA player " << name << " not found in Hash Table\n\n";
        return;
    }
#if defined(TIMING) && TIMING
    std::cout << "\n\nSearch took " << std::clock() - start << " ticks\n";
#endif

    std::cout << "\n\n" << player->name
              << "\nHeight\t\t" << std::fixed << std::setprecision(2) << player->height << " inches"
              << "\nWeight\t\t" << std::setprecision(1) << player->weight << " lbs"
              << "\nPosition\t" << player->position
              << "\nJersey Number\t" << player->jerseyNumber
              << "\nTeam\t\t" << player->team << '\n';
}

void showByLetter(const PlayerTable& table, char letter)
{
    const int initial = upperCase(letter);
    for (const auto& bucket : table) {
        for (const auto& player : bucket) {
            if (upperCase(player.name.front()) == initial) {
                std::cout << player.name << '\n';
            }
        }
    }
}

void deletePlayer(PlayerTable& table, const std::string& name)
{
    auto& bucket = table[bucketIndex(name)];
    const auto player = std::find_if(bucket.begin(), bucket.end(), [&name](const Player& entry) {
        return entry.name == name;
    });
    if (player == bucket.end()) {
        std::cout << "\n\nNBA player " << name << " does not exist in the Hash Table\n\n";
        return;
    }
    std::cout << "\nNBA player " << name << " has been deleted from the Hash Table\n\n";
    bucket.erase(player);
}

bool readNewPlayer(PlayerTable& table)
{
    PlayerFields fields;
    std::cout << "\n\nEnter new NBA player's name: ";
    if (!readLine(std::cin, fields.front())) {
        return false;
    }
    const auto& name = fields.front();
    const std::array<std::string, 5> prompts{
        "\nEnter " + name + "'s height in inches: ",
        "\nEnter " + name + "'s weight in pounds: ",
        "\nEnter " + name + "'s position (e.g., G, F, C): ",
        "\nEnter " + name + "'s jersey number: ",
        "\nEnter " + name + "'s team: ",
    };
    for (std::size_t index = 0; index < prompts.size(); ++index) {
        std::cout << prompts[index];
        if (!readLine(std::cin, fields[index + 1])) {
            return false;
        }
    }

    auto player = parsePlayer(std::move(fields));
    if (player) {
        player->position = static_cast<char>(upperCase(player->position));
        addPlayer(table, std::move(*player));
    } else {
        std::cout << "\nInvalid player details. No player added.\n";
    }
    return true;
}

void runMenu(PlayerTable& table)
{
    std::string input;
    while (true) {
        std::cout << "\n\n1. Show Hash Table\n"
                     "2. Show NBA players by name\n"
                     "3. Show NBA players by letter\n"
                     "4. Add a new NBA player to Hash Table\n"
                     "5. Delete an NBA player from Hash Table\n"
                     "6. Count NBA players\n"
                     "7. Quit\n"
                     "Enter Menu Choice: ";
        if (!readLine(std::cin, input)) {
            return;
        }
        const auto choice = parseValue<int>(input);

        switch (static_cast<MenuChoice>(choice.value_or(0))) {
        case MenuChoice::showTable:
            showTable(table);
            break;
        case MenuChoice::showByName:
            std::cout << "\n\nEnter NBA player's name: ";
            if (!readLine(std::cin, input)) {
                return;
            }
            showByName(table, input);
            break;
        case MenuChoice::showByLetter: {
            std::cout << "\n\nEnter a letter of the alphabet: ";
            if (!readLine(std::cin, input)) {
                return;
            }
            const auto letter = parseValue<char>(input);
            if (letter) {
                showByLetter(table, *letter);
            } else {
                std::cout << "Enter a single letter.\n";
            }
            break;
        }
        case MenuChoice::add:
            if (!readNewPlayer(table)) {
                return;
            }
            break;
        case MenuChoice::remove:
            std::cout << "Enter the name of the NBA player to delete from the Hash Table: ";
            if (!readLine(std::cin, input)) {
                return;
            }
            deletePlayer(table, input);
            break;
        case MenuChoice::count: {
            std::size_t count = 0;
            for (const auto& bucket : table) {
                count += bucket.size();
            }
            std::cout << "Your Hash Table contains " << count << " NBA players\n";
            break;
        }
        case MenuChoice::quit:
            return;
        default:
            std::cout << "Invalid menu choice\n\n";
        }
    }
}

int importGameLogs(const std::vector<std::string>& paths)
{
    if (paths.empty()) {
        std::cerr << "Usage: NBADatabase --import-game-logs <csv-file> [<csv-file> ...]\n";
        return EXIT_FAILURE;
    }

    try {
        const auto games = nbadb::loadGameLogs(paths);
        std::cout << "Imported " << games.size() << " player-game records.\n"
                     "Season\tGames\tPlayer-game rows\n";
        for (const auto& coverage : nbadb::summarizeCoverage(games)) {
            std::cout << coverage.season << '\t' << coverage.games << '\t' << coverage.rows << '\n';
        }
    } catch (const std::runtime_error& error) {
        std::cerr << error.what() << '\n';
        return EXIT_FAILURE;
    }
    return EXIT_SUCCESS;
}

} // namespace

int main(int argc, char* argv[])
{
    if (argc >= 2) {
        const std::string_view command(argv[1]);
        if (command == "--import-game-logs") {
            return importGameLogs(std::vector<std::string>(argv + 2, argv + argc));
        }
        if (command == "--rank-players") {
            return nbadb::runQueryCommand(nbadb::QueryMode::ranking, argc - 2, argv + 2);
        }
        if (command == "--game-log") {
            return nbadb::runQueryCommand(nbadb::QueryMode::gameLog, argc - 2, argv + 2);
        }
        if (command == "--count-games") {
            return nbadb::runQueryCommand(nbadb::QueryMode::thresholdCount, argc - 2, argv + 2);
        }
        if (command == "--compare-players") {
            return nbadb::runQueryCommand(nbadb::QueryMode::comparison, argc - 2, argv + 2);
        }
        if (command == "--player-summary") {
            return nbadb::runQueryCommand(nbadb::QueryMode::playerSummary, argc - 2, argv + 2);
        }
    }
    if (argc != 2) {
        std::cerr << "Usage: " << argv[0] << " <player-file>\n"
                  << "       " << argv[0] << " --import-game-logs <csv-file> [<csv-file> ...]\n"
                  << "       " << argv[0] << " <query-command> <csv-file> [<csv-file> ...] [options]\n"
                  << "Query commands: --rank-players, --game-log, --count-games, --compare-players, --player-summary\n";
        return EXIT_FAILURE;
    }

    PlayerTable table;
    if (!loadPlayers(table, argv[1])) {
        return EXIT_FAILURE;
    }
    runMenu(table);
    return EXIT_SUCCESS;
}
