"""Export a bounded page of journal records to an application-configured tracer."""
def export_page(runtime, key, after=0):
    from opentelemetry import trace
    tracer = trace.get_tracer("stepquarry")
    for event in runtime.replay(key, after):
        timestamp = int(event["time"] * 1e9)
        span = tracer.start_span("stepquarry." + event["event"], start_time=timestamp,
                                 attributes={"sq.status": event["status"], "sq.seq": event["seq"]})
        span.end(end_time=timestamp)
        after = event["seq"]
    return after
