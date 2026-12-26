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
                print(
                    f"{alliance}{position} team number: ",
                    end="",
                    file=sys.stderr,
                    flush=True,
                )
                try:
                    team_number = int(input().strip())
                    if team_number <= 0:
                        raise ValueError
                except ValueError:
                    print("Enter a positive integer team number.", file=sys.stderr)
                    continue
                if team_number in entered_teams:
                    print(
                        "That team is already entered. Enter a different team.",
                        file=sys.stderr,
                    )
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
    if any(
        isinstance(team, bool) or not isinstance(team, int) or team <= 0
        for team in all_teams
    ):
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
        print(
            "Error: Could not save match data. Check output/ permissions and disk space.",
            file=sys.stderr,
        )
        return 1
    print("Saved raw data to output/raw_match_data.json")
    print("Saved strategy data to output/strategy_match_data.json")
    try:
        return run_ai_phase(strategy_match_data, OUTPUT_DIR)
    except (OSError, ValueError, DataSafetyError):
        print(
            "Error: Could not prepare or save AI files. Check data validity, output/ permissions and disk space. No automatic retry was made.",
            file=sys.stderr,
        )
        return 1


def cli(argv=None):
    """No-argument behavior stays historical; combined mode reads prepared files only."""
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode", choices=("historical", "combined"), default="historical"
    )
    parser.add_argument(
        "--historical-input", type=Path, help="Saved Phase 5 llm_payload.json"
    )
    parser.add_argument(
        "--current-event",
        action="append",
        default=[],
        metavar="TEAM=FILE",
        help="Saved Phase 6C snapshot; use TEAM=unavailable for an explicit failure",
    )
    parser.add_argument("--tournament", help="Target tournament key for combined mode")
    parser.add_argument(
        "--event-name",
        help="Optional matching display name; otherwise use tournament key",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run", action="store_true", help="Prepare only; default for combined mode"
    )
    mode.add_argument(
        "--generate",
        action="store_true",
        help="Request a consent prompt after successful preflight",
    )
    parser.add_argument("--encoding", help="Optional locally cached tokenizer encoding")
    parser.add_argument("--max-input-tokens", type=int)
    parser.add_argument("--max-request-bytes", type=int)
    args = parser.parse_args(argv)
    if args.mode == "historical":
        if any(
            (
                args.historical_input,
                args.current_event,
                args.tournament,
                args.event_name,
                args.dry_run,
                args.generate,
                args.encoding,
                args.max_input_tokens is not None,
                args.max_request_bytes is not None,
            )
        ):
            parser.error(
                "Combined-only options require --mode combined; historical mode retains its existing consent flow."
            )
        return main()
    if not args.historical_input or not args.tournament:
        parser.error("Combined mode requires --historical-input and --tournament.")
    load_dotenv(Path(__file__).resolve().parent / ".env")
    from combined_ai_workflow import run_combined_phase, load_event_files

    try:
        historical = json.loads(args.historical_input.read_text())
        # Do not carry a Beach Blitz display label into an Orange County sample run.
        historical["matchContext"]["event"] = args.event_name or args.tournament
        historical["matchContext"]["eventHasOccurred"] = (
            None  # Not established by these saved files.
        )
        return run_combined_phase(
            historical,
            load_event_files(args.current_event),
            args.tournament,
            OUTPUT_DIR / "combined",
            dry_run=not args.generate,
            encoding=args.encoding,
            max_input_tokens=args.max_input_tokens,
            max_request_bytes=args.max_request_bytes,
        )
    except (OSError, ValueError, TypeError, KeyError, AttributeError, DataSafetyError):
        print(
            "Error: Combined preflight could not prepare/save valid data. Check input files and configuration. No automatic retry was made.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(cli())
