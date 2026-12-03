from typing import Annotated, TypedDict
from langgraph.graph.message import add_messages


class GatekeeperState(TypedDict):
    # Automatically appends conversation history and tool call results
    messages: Annotated[list, add_messages]
    # Tracks whether a high-risk action requires human sign-off
    needs_approval: bool