"""Adapters accept application-owned clients. No credentials enter workflow inputs."""
from .api import Effect, tool


def mcp_tool(session, name, **options):
    @tool(name=name, **options)
    async def call(ctx, **args):
        result = await session.call_tool(name, arguments=args)
        if result.isError:
            raise RuntimeError("MCP error")
        return result.model_dump(mode="json")
    return call


def model_tool(client, model, *, max_tokens, cost_micros, input_token_bound):
    """OpenAI-compatible asynchronous chat client. Bounds are declared by the host."""
    @tool(name="chat", effect=Effect.READ_ONLY, tokens=max_tokens+input_token_bound,
          cost_micros=cost_micros)
    async def chat(ctx, messages):
        response = await client.chat.completions.create(
            model=model, messages=messages, max_tokens=max_tokens)
        return response.choices[0].message.content
    return chat


def langgraph_tool(graph, **options):
    @tool(name="langgraph", **options)
    async def invoke(ctx, state):
        return await graph.ainvoke(state, config={
            "configurable": {"thread_id": ctx.idempotency_key}})
    return invoke


def pydantic_ai_tool(agent, **options):
    @tool(name="pydantic_ai", **options)
    async def invoke(ctx, prompt):
        result = (await agent.run(prompt)).output
        return result.model_dump(mode="json") if hasattr(result, "model_dump") else result
    return invoke


def plugins(allowed):
    from importlib.metadata import entry_points
    return {ep.name: ep.load() for ep in entry_points(group="stepquarry.tools")
            if ep.name in allowed}
