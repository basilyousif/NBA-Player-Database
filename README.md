# NBAdb

NBAdb is a C++17 command-line player directory. It loads player records into a 30-bucket hash table and lets you list, search, add, delete, and count the loaded records.

## Build and run

Use a compiler with C++17 support and GNU Make. From the repository root on Linux or macOS:

```sh
make
./NBADatabase inputfile.txt
```

On Windows with MinGW in PowerShell:

```powershell
mingw32-make
.\NBADatabase.exe inputfile.txt
```

To smoke-test the bundled file, choose **2**, enter `LeBron James`, then choose **6**. The lookup should show his record, and the count should report 30 players. Choose **7** to quit.

## Player file format

Pass a text file with one pipe-delimited record per line and no header. The six fields are name, height in inches, weight in pounds, position, jersey number, and team. Blank lines are skipped. If a record is malformed, the program reports the line number and exits with an error.

Name lookup and deletion match the full name exactly. Letter lookup is case insensitive for ASCII letters. Menu additions and deletions are in memory for the current session.
