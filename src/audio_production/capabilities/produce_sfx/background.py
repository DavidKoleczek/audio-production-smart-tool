"""The process a detached `produce_sfx` run runs in; see shared/runs/detach.py."""

from audio_production.capabilities.produce_sfx import produce
from audio_production.shared.runs import detach


def main() -> int:
    return detach.serve(lambda request: produce.start(produce.ProduceSfxRequest.model_validate_json(request)))


if __name__ == "__main__":
    raise SystemExit(main())
