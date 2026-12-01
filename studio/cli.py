import argparse
import os
from contextlib import closing
from datetime import UTC, datetime

from dotenv import load_dotenv

from .collect import collect
from .llm import OpenAIProvider
from .models import Channel
from .market import market_brief
from .render import DEFAULT_DURATION, SCENE_BOUNDS
from .samples import sample
from .state import connect, produce


def run_live(channel, duration=DEFAULT_DURATION, edition=None):
    from uuid import uuid4
    run_id = uuid4().hex
    with closing(connect()) as db:
        try:
            if channel == Channel.market:
                analyze = OpenAIProvider().analyze_outlook if os.getenv("OPENAI_API_KEY") else None
                pair, errors = market_brief(edition=edition, analyze_outlook=analyze)
                ranked = [pair] if pair else []
            else:
                items, errors = collect(channel)
                keywords = ("python", "mcp", "agent", "coding", "automation")
                items.sort(key=lambda item: -sum(word in (item.title + item.facts).lower() for word in keywords))
                provider = OpenAIProvider()
                ranked = [(item, provider.analyze(item)) for item in items[:5]]
                ranked = [(item, story) for item, story in ranked if story.confidence >= 7]
                ranked.sort(key=lambda pair: -(pair[1].importance + pair[1].usefulness))
            status = "partial_error" if errors else "no_new_information"
            for item, story in ranked:
                result = produce(item.model_copy(update={"facts": ""}), story, duration)
                if result[1] == "ready" or (result[1] == "duplicate" and channel == Channel.market):
                    status = "ready_with_source_errors" if errors else (
                        "collected" if result[1] == "ready" else "no_new_information")
                    break
            detail = " / ".join(errors)
        except Exception as error:
            status, detail = "error", str(error) if type(error).__name__ == "SourceUnavailable" else type(error).__name__
        with db:
            db.execute("INSERT INTO runs VALUES (?,?,?,?,?)",
                       (run_id, channel, datetime.now(UTC).isoformat(), status, detail))
    return status


def main():
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("sample", "live", "serve"))
    parser.add_argument("--channel", choices=["all", *Channel], default="all")
    parser.add_argument("--duration", type=int, choices=tuple(SCENE_BOUNDS), default=DEFAULT_DURATION)
    parser.add_argument("--edition", choices=("morning", "close"))
    args = parser.parse_args()
    if args.mode == "serve":
        from .web import app
        app.run(host="127.0.0.1", port=3000)
        return
    channels = tuple(Channel) if args.channel == "all" else (Channel(args.channel),)
    failed = False
    for channel in channels:
        if args.mode == "sample":
            print(channel, *produce(*sample(channel), args.duration))
        else:
            status = run_live(channel, args.duration, args.edition)
            print(channel, status)
            failed |= status in ("error", "partial_error", "ready_with_source_errors")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
