"""Collect six teams and save their raw and strategy data as readable JSON."""

import json
import sys
from pathlib import Path

from dotenv import load_dotenv

from lovat_client import LovatAPIError, LovatClient
from strategy_data import build_strategy_match_data
from ai_workflow import run_ai_phase
from data_safety import DataSafetyError, ensure_no_credentials


OUTPUT_DIR = Path(__file__).resolve().parent / "output"


def save_match_data(raw_match_data, strategy_match_data):
    """Save complete objects beside the project, regardless of launch directory."""
    ensure_no_credentials(raw_match_data)
    ensure_no_credentials(strategy_match_data)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for filename, data in (
        ("raw_match_data.json", raw_match_data),
        ("strategy_match_data.json", strategy_match_data),
    ):
        with (OUTPUT_DIR / filename).open("w", encoding="utf-8") as output_file:
            json.dump(data, output_file, indent=2, ensure_ascii=False)
            output_file.write("\n")


def prompt_for_teams():
    """Ask again for invalid or duplicate entries so no team gets overwritten."""
    alliances = {"red": [], "blue": []}
    entered_teams = set()
    for alliance, teams in alliances.items():
        print(f"{alliance.title()} Alliance", file=sys.stderr)
        for position in range(1, 4):
            while True:
                print(f"{alliance}{position} team number: ", end="", file=sys.stderr, flush=True)
                try:
                    team_number = int(input().strip())
                    if team_number <= 0:
                        raise ValueError
                except ValueError:
                    print("Enter a positive integer team number.", file=sys.stderr)
                    continue
                if team_number in entered_teams:
                    print("That team is already entered. Enter a different team.", file=sys.stderr)
                    continue
                teams.append(team_number)
                entered_teams.add(team_number)
                break
    return alliances


def get_match_analysis(client, red_teams, blue_teams):
    """Keep each complete response unchanged, or record that team's safe error."""
    all_teams = list(red_teams) + list(blue_teams)
    if len(red_teams) != 3 or len(blue_teams) != 3:
        raise ValueError("Enter exactly three teams per alliance.")
    if any(isinstance(team, bool) or not isinstance(team, int) or team <= 0
           for team in all_teams):
        raise ValueError("Every team number must be a positive integer.")
    if len(set(all_teams)) != 6:
        raise ValueError("Enter six different teams.")

    match = {"red": {}, "blue": {}}
    for alliance, teams in (("red", red_teams), ("blue", blue_teams)):
        for team_number in teams:
            try:
                result = client.get_complete_team_analysis(team_number)
            except LovatAPIError as error:
                result = {"teamNumber": team_number, "error": str(error)}
            match[alliance][str(team_number)] = result
    return match


def main():
    # Load .env beside this file, even when launched from another directory.
    load_dotenv(Path(__file__).resolve().parent / ".env")
    try:
        client = LovatClient()
    except LovatAPIError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    try:
        alliances = prompt_for_teams()
    except (EOFError, KeyboardInterrupt):
        print("\nTeam entry cancelled. No match requests were sent.", file=sys.stderr)
        return 1

    raw_match_data = get_match_analysis(client, alliances["red"], alliances["blue"])
    strategy_match_data = build_strategy_match_data(raw_match_data)
    try:
        save_match_data(raw_match_data, strategy_match_data)
    except (OSError, DataSafetyError):
        print("Error: Could not save match data. Check output/ permissions and disk space.", file=sys.stderr)
        return 1
    print("Saved raw data to output/raw_match_data.json")
    print("Saved strategy data to output/strategy_match_data.json")
    try:
        return run_ai_phase(strategy_match_data, OUTPUT_DIR)
    except (OSError, ValueError, DataSafetyError):
        print("Error: Could not prepare or save AI files. Check data validity, output/ permissions and disk space. No automatic retry was made.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
