from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.graph import StateGraph, START, END
from langgraph.prebuilt import ToolNode
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import interrupt, Command

from agent.state import GatekeeperState


async def build_agent():
    # 1. Connect to the decoupled FastMCP server
    mcp_client = MultiServerMCPClient(
        {
            "erp_gatekeeper": {
                "url": "http://127.0.0.1:8000/mcp",
                "transport": "streamable_http",
            }
        }
    )
    # Dynamically convert MCP @mcp.tool definitions into LangChain tools
    tools = await mcp_client.get_tools()

    # 2. Bind LLM with MCP tools
    llm = ChatGoogleGenerativeAI(model="gemini-3.5-flash-lite", temperature=0).bind_tools(tools)

    # --- Define Graph Nodes ---

    # Node A: Reasoning & tool selection
    def call_model(state: GatekeeperState):
        response = llm.invoke(state["messages"])
        return {"messages": [response]}

    # Node B: Human-in-the-Loop approval checkpoint
    def human_approval_node(state: GatekeeperState):
        # Pauses execution until an external approver provides a decision
        decision = interrupt(
            "Sensitive write operation detected (role provisioning or exception ticket). "
            "Manager approval required (approve/reject):"
        )
        if decision != "approve":
            # Reject: bypass tool execution and return control to the agent
            return Command(
                goto="agent",
                update={
                    "messages": [
                        (
                            "system",
                            "The manager rejected this request. Politely inform the user "
                            "and terminate the workflow without calling any write tools.",
                        )
                    ]
                },
            )
        # Approve: proceed to execute the MCP write tool
        return Command(goto="tools")

    # Node C: MCP tool execution
    tool_node = ToolNode(tools)

    # --- Define Routing Logic ---
    def route_after_model(state: GatekeeperState):
        last_msg = state["messages"][-1]
        if not last_msg.tool_calls:
            return END

        # Enforce mandatory human approval for state-changing (write) tools
        write_tools = {"provision_erp_role", "create_exception_ticket"}
        if any(tc["name"] in write_tools for tc in last_msg.tool_calls):
            return "human_approval"

        # Auto-approve read-only tools (profile lookup, SoD simulation)
        return "tools"

    # --- Assemble StateGraph ---
    builder = StateGraph(GatekeeperState)
    builder.add_node("agent", call_model)
    builder.add_node("tools", tool_node)
    builder.add_node("human_approval", human_approval_node)

    builder.add_edge(START, "agent")
    builder.add_conditional_edges(
        "agent",
        route_after_model,
        {
            "tools": "tools",
            "human_approval": "human_approval",
            END: END,
        },
    )
    builder.add_edge("tools", "agent")

    # MemorySaver persists paused state locally (swap for PostgresSaver in production)
    return builder.compile(checkpointer=MemorySaver())