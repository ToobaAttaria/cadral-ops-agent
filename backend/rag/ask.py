import argparse
import json
import sys

from backend.rag.answer import answer_question


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("question")
    args = parser.parse_args()
    if not args.question.strip():
        parser.error("question must not be empty")
    debug_callback = None
    if args.debug:
        debug_callback = lambda message: print(f"[debug] {message}", file=sys.stderr)
    result = answer_question(args.question, debug_callback=debug_callback)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
