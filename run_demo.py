import asyncio
from langgraph.types import Command
from agent.graph import build_agent


async def stream_and_print(graph, inputs, config):
    """Streams LangGraph execution and prints each node/tool step live."""
    async for event in graph.astream(inputs, config=config, stream_mode="updates"):
        for node_name, output in event.items():
            if node_name == "__interrupt__":
                continue

            print(f"\n[Step: {node_name}]")
            messages = (output or {}).get("messages", [])
            for msg in messages:
                # Print tool calls requested by the LLM
                if getattr(msg, "tool_calls", None):
                    for tc in msg.tool_calls:
                        print(f"  -> Calling MCP Tool: {tc['name']}({tc['args']})")
                # Print tool results returned by FastMCP
                elif getattr(msg, "type", "") == "tool":
                    print(f"  <- MCP Result ({msg.name}): {msg.content}")
                # Print final text response from the LLM
                elif getattr(msg, "content", None):
                    print(f"  Agent: {msg.content}")


async def main():
    graph = await build_agent()
    config = {"configurable": {"thread_id": "demo-sod-001"}}

    user_prompt = (
        "Please grant alex.chen@acme.com the Z_AP_PAYMENT_RUN role for month-end vendor payments. "
        "If there is an SoD conflict, submit an exception approval ticket with the justification: "
        "Finance team is short-staffed for month-end close."
    )

    print(f"\n[User Prompt]: {user_prompt}\n" + "-" * 60)

    # 1. Stream initial execution until completion or interrupt
    await stream_and_print(
        graph,
        {"messages": [("user", user_prompt)], "needs_approval": False},
        config,
    )

    # 2. Check if paused at human_approval
    state = graph.get_state(config)
    if state.next:
        print("\n" + "=" * 60)
        print("[WORKFLOW PAUSED - AWAITING MANAGER APPROVAL]")
        for task in state.tasks:
            for intr in task.interrupts:
                print(f"System Notice: {intr.value}")
        print("=" * 60)

        decision = input("\nEnter manager decision (approve / reject): ").strip().lower()

        print("\n" + "-" * 60 + "\n[Resuming Execution]...")
        await stream_and_print(graph, Command(resume=decision), config)


if __name__ == "__main__":
    asyncio.run(main())