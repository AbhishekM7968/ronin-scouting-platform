"""Collect six teams and display their raw Lovat data by alliance."""

import json
import sys
from pathlib import Path

from dotenv import load_dotenv

from lovat_client import LovatAPIError, LovatClient
from strategy_data import build_strategy_match_data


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
    print("================ RAW LOVAT DATA ================")
    print(json.dumps(raw_match_data, indent=2, ensure_ascii=False))
    print("================ STRATEGY DATA ==================")
    print(json.dumps(strategy_match_data, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
