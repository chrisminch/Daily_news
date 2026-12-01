import argparse
import os
from contextlib import closing
from datetime import UTC, datetime
from uuid import uuid4

import httpx
from dotenv import load_dotenv

from .collect import SourceUnavailable, collect
from .diagnostics import error_fields, record, run_log
from .llm import OllamaProvider, SourceProvider, select_provider
from .models import Channel
from .market import market_brief
from .render import DEFAULT_DURATION, SCENE_BOUNDS
from .samples import sample
from .state import connect, produce


def run_live(channel, duration=DEFAULT_DURATION, edition=None, *, diagnose=False):
    run_id = uuid4().hex
    with run_log(run_id) as path, closing(connect()) as db:
        record("run_start", channel=channel, edition=edition,
               mode="diagnose" if diagnose else "live")
        stage = "collection"
        try:
            if channel == Channel.market:
                provider = None if diagnose else select_provider()
                analyze = getattr(provider, "analyze_outlook", None)
                pair, errors = market_brief(edition=edition, analyze_outlook=analyze)
                ranked = [pair] if pair else []
                candidate_count = len(ranked)
            else:
                items, errors = collect(channel)
                candidate_count = len(items)
                ranked = []
                if items and not diagnose:
                    stage = "analysis"
                    keywords = ("python", "mcp", "agent", "coding", "automation")
                    items.sort(key=lambda item: -sum(word in (item.title + item.facts).lower() for word in keywords))
                    provider = select_provider()
                    record("analysis_start", candidates=min(len(items), 5),
                           provider=type(provider).__name__)
                    try:
                        ranked = [(item, provider.analyze(item)) for item in items[:5]]
                    except (ValueError, KeyError, httpx.HTTPError) as error:
                        if not isinstance(provider, OllamaProvider) or os.getenv("STUDIO_ANALYSIS", "auto").lower() != "auto":
                            raise
                        record("analysis_fallback", provider="source", **error_fields(error))
                        ranked = [(item, SourceProvider().analyze(item)) for item in items[:5]]
                    ranked = [(item, story) for item, story in ranked if story.confidence >= 7]
                    ranked.sort(key=lambda pair: -(pair[1].importance + pair[1].usefulness))
                    record("analysis_result", accepted=len(ranked))
            if not errors:
                status = "no_new_information" if not candidate_count else "no_publishable_story"
            else:
                status = "partial_error"
            if diagnose and candidate_count:
                status = "partial_error" if errors else "collection_ok"
            if not diagnose:
                stage = "render"
                for item, story in ranked:
                    _, result = produce(item.model_copy(update={"facts": ""}), story, duration)
                    record("render_result", outcome=result)
                    if result == "ready":
                        status = "ready_with_source_errors" if errors else "collected"
                        break
                    if result == "duplicate":
                        status = "partial_error" if errors else "already_published"
            detail = " / ".join(errors)
        except Exception as error:
            record("run_error", stage=stage, **error_fields(error))
            status = f"{stage}_error"
            detail = str(error) if isinstance(error, SourceUnavailable) else type(error).__name__
        record("run_end", status=status)
        with db:
            db.execute("INSERT INTO runs VALUES (?,?,?,?,?)",
                       (run_id, channel, datetime.now(UTC).isoformat(), status, detail))
    print(f"{channel}: {path}")
    return status


def main():
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("sample", "live", "diagnose", "web-brief", "serve"))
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
        elif args.mode == "web-brief":
            from .web_brief import run_web_brief
            failed |= run_web_brief(channel, args.edition) != "brief_ready"
        else:
            status = run_live(channel, args.duration, args.edition, diagnose=args.mode == "diagnose")
            print(channel, status)
            failed |= status.endswith("_error") or status == "ready_with_source_errors"
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
