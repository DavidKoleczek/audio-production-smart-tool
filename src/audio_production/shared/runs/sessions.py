"""Which chat a run goes on in, and which agent session."""

from typing import NamedTuple

from audio_production.schemas import AgentProvider, AudioProductionError, RunRecord


class Continued(NamedTuple):
    """Where a request goes on."""

    chat: str | None  # the id of the chat's first run; None for a new chat
    resumed: RunRecord | None  # the run whose session it resumes; None for a new session


def continued(
    runs: list[RunRecord], chat: str | None, resume_session: bool | str, agent_provider: AgentProvider | None
) -> Continued:
    """Where among `runs` the request goes on, in `chat` when it names one.

    True goes on in the chat, else the one with the last session: in its last session, or in a new one when it has none
    or when `agent_provider` is another than that one ran on, since a session goes on only on the agent provider it
    started on. False starts a new session, in a new chat when none is named. A session named by its ID must be there,
    on that agent provider.
    """
    sessions = [run for run in runs if run.session_id is not None and chat in (None, run.chat)]
    if isinstance(resume_session, str):
        found = _named(sessions, resume_session, agent_provider)
        return Continued(found.chat, found)
    if not resume_session or not sessions:
        return Continued(chat, None)
    last = sessions[-1]
    return Continued(last.chat, last if agent_provider in (None, last.agent_provider) else None)


def _named(sessions: list[RunRecord], session_id: str, agent_provider: AgentProvider | None) -> RunRecord:
    """The last run of the session."""
    found = next((run for run in reversed(sessions) if run.session_id == session_id), None)
    if found is None:
        known = ", ".join(dict.fromkeys(str(run.session_id) for run in reversed(sessions))) or "none"
        raise AudioProductionError(
            f"There is no session {session_id!r}. The sessions, latest first: {known}.", "no-such-session"
        )
    if agent_provider not in (None, found.agent_provider):
        raise AudioProductionError(
            f"Session {found.session_id} ran on the {found.agent_provider} agent provider, and a session goes on only "
            f"on the one it started on. Pass agent_provider={found.agent_provider!r}, or resume_session=False to "
            f"start a new session on {agent_provider}.",
            "provider-mismatch",
        )
    return found
