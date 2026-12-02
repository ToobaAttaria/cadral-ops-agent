import json
import sys

from backend.rag.answer import answer_question


def main() -> None:
    if len(sys.argv) != 2 or not sys.argv[1].strip():
        raise SystemExit('Usage: python -m backend.rag.ask "question"')
    result = answer_question(sys.argv[1])
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
